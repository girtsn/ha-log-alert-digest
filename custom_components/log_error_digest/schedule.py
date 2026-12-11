"""Independent local-calendar daily and clock-hour counters."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .daily import daily_rows, filtered_line, quantity
from .model import ErrorDigestState, parse
from .export_history import safe_bucket, trim_archive

GRACE = timedelta(seconds=30)  # allow the existing Fujitsu correlation window
RETENTION = timedelta(days=30)


def new_bucket(start: datetime, end: datetime) -> dict:
    return {"start": start.isoformat(), "end": end.isoformat(), "groups": {}, "ignored": {}, "legacy": {}}


def add_group(target, key, group, count=1):
    record = target.setdefault(key, {
        name: group.get(name, "") for name in ("level", "logger", "source", "message", "exception")
    })
    record["count"] = record.get("count", 0) + count


class ScheduledState(ErrorDigestState):
    """Reuse the existing event classification; persist independent reporting windows."""

    def __init__(self, stored, zone, daily_time="04:00", now=None):
        stored = stored or {}
        self.zone = ZoneInfo(zone)
        self.daily_time = time.fromisoformat(daily_time)
        self.collect = False
        super().__init__(stored)
        schedule = stored.get("schedule")
        self.days = dict((schedule or {}).get("days", {}))
        self.hours = dict((schedule or {}).get("hours", {}))
        self.retries = dict((schedule or {}).get("retries", {}))
        self.last_hourly_email = dict((schedule or {}).get("last_hourly_email", {}))
        self.completed_days = dict((schedule or {}).get("completed_days", {}))
        self.completed_hours = dict((schedule or {}).get("completed_hours", {}))
        self.archive_started_at = (schedule or {}).get("archive_started_at")
        if not self.archive_started_at:
            self.archive_started_at = (now or datetime.now(timezone.utc)).isoformat()
            self.changed()
        self.collect = True
        if schedule is None:
            # Old versions only have aggregate pending totals, not occurrence times.
            # Report them separately at the first daily cutoff, never as hourly events.
            pending = {key: group for key, group in self.groups.items() if group.get("unreported", 0)}
            ignored = {key: group["pending"] for key, group in self.ignored.items() if group.get("pending", 0)}
            if pending or ignored:
                bucket = self._bucket(self.days, self.daily_bounds(now or datetime.now(timezone.utc)))
                legacy = bucket["legacy"]
                legacy["groups"] = {}
                for key, group in pending.items():
                    add_group(legacy["groups"], key, group, group["unreported"])
                legacy["ignored"] = ignored
                self.changed()

    def changed(self):
        self.dirty = True
        self.revision += 1

    def snapshot(self):
        return {**super().snapshot(), "schedule": {
            "days": self.days, "hours": self.hours, "retries": self.retries,
            "last_hourly_email": self.last_hourly_email,
            "completed_days": self.completed_days, "completed_hours": self.completed_hours,
            "archive_started_at": self.archive_started_at,
        }}

    def daily_bounds(self, now):
        local = now.astimezone(self.zone)
        day = local.date()
        boundary = datetime.combine(day, self.daily_time, self.zone)
        if now < boundary.astimezone(timezone.utc):
            day -= timedelta(days=1)
        start = datetime.combine(day, self.daily_time, self.zone)
        end = datetime.combine(day + timedelta(days=1), self.daily_time, self.zone)
        return start.astimezone(timezone.utc), end.astimezone(timezone.utc)

    def hourly_bounds(self, now):
        local = now.astimezone(self.zone)
        start = local.replace(minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        return start, start + timedelta(hours=1)

    @staticmethod
    def _bucket(buckets, bounds):
        start, end = bounds
        return buckets.setdefault(end.isoformat(), new_bucket(start, end))

    def _record_actionable(self, key, group, now):
        if not self.collect:
            return
        add_group(self._bucket(self.days, self.daily_bounds(now))["groups"], key, group)
        add_group(self._bucket(self.hours, self.hourly_bounds(now))["groups"], key, group)

    def _remove_actionable(self, key, now):
        if not self.collect:
            return
        for buckets, bounds in ((self.days, self.daily_bounds(now)), (self.hours, self.hourly_bounds(now))):
            bucket = buckets.get(bounds[1].isoformat())
            if bucket and key in bucket["groups"]:
                record = bucket["groups"][key]
                record["count"] -= 1
                if record["count"] <= 0:
                    del bucket["groups"][key]
                self.changed()

    def _record_ignored(self, category, now, count):
        if not self.collect:
            return
        counts = self._bucket(self.days, self.daily_bounds(now))["ignored"]
        counts[category] = counts.get(category, 0) + count

    def due(self, channel, now):
        if channel in self.retries and now < parse(self.retries[channel]):
            return []
        buckets = self.days if channel == "daily" else self.hours
        return [(key, buckets[key]) for key in sorted(buckets) if parse(key) + GRACE <= now]

    @staticmethod
    def escalated(bucket, threshold):
        # Overflow combines unrelated signatures: never treat it as a single recurring fault.
        return {key: group for key, group in bucket["groups"].items()
                if not key.startswith("other_") and group["count"] > threshold}

    def hourly_eligible(self, bucket, threshold, now, repeat_hours):
        """Suppress only signatures successfully emailed within their own cooldown."""
        cutoff = now - timedelta(hours=repeat_hours)
        return {
            key: group for key, group in self.escalated(bucket, threshold).items()
            if key not in self.last_hourly_email or parse(self.last_hourly_email[key]) <= cutoff
        }

    def mark_hourly_sent(self, groups, now):
        for key in groups:
            self.last_hourly_email[key] = now.isoformat()
        self.changed()

    def failed(self, channel, now):
        self.retries[channel] = (now + timedelta(minutes=5)).isoformat()
        self.changed()

    def finish_hour(self, key, delivery="unknown"):
        bucket = self.hours.pop(key, None)
        if bucket is not None and delivery != "expired":
            self.completed_hours[key] = safe_bucket(bucket, delivery)
        self.retries.pop("hourly", None)
        self.changed()

    def finish_day(self, key, delivery="unknown"):
        bucket = self.days.pop(key)
        if delivery != "expired":
            self.completed_days[key] = safe_bucket(bucket, delivery)
        for part in (bucket, bucket["legacy"]):
            for signature, record in part.get("groups", {}).items():
                group = self.groups.get(signature)
                if group:
                    group["unreported"] = max(0, group.get("unreported", 0) - record["count"])
                    if not group["unreported"]:
                        group["pending_since"] = None
            for category, count in part.get("ignored", {}).items():
                group = self.ignored.get(category)
                if group:
                    group["pending"] = max(0, group.get("pending", 0) - count)
                    if not group["pending"]:
                        group["pending_since"] = None
        self.retries.pop("daily", None)
        self.changed()

    def prune(self, now):
        # Expire old unsent windows rather than retaining unbounded outage history.
        for key in list(self.days):
            if parse(key) < now - RETENTION:
                self.finish_day(key, "expired")
        for key in list(self.hours):
            if parse(key) < now - RETENTION:
                self.hours.pop(key)
                self.changed()
        for key, last in list(self.last_hourly_email.items()):
            if parse(last) < now - RETENTION:
                del self.last_hourly_email[key]
                self.changed()
        if trim_archive(self.completed_days, self.completed_hours, now):
            self.changed()
        super().prune(now)


def format_period(bucket, zone):
    return " – ".join(parse(bucket[key]).astimezone(zone).strftime("%Y-%m-%d %H:%M %Z")
                      for key in ("start", "end"))


def format_groups(groups):
    lines = []
    for group in sorted(groups.values(), key=lambda g: (g["level"] != "ERROR", -g["count"], g["logger"], g["message"])):
        lines.append(f'{group["count"]}× [{group["level"]}] {group["logger"]}: {group["message"]}')
        if group.get("source"):
            lines.append(f'  Source: {group["source"]}')
        if group.get("exception"):
            lines.append(f'  Exception: {group["exception"]}')
    return lines


def daily_message(buckets, zone, include_filtered):
    lines = []
    for bucket in buckets:
        groups, ignored, legacy = bucket["groups"], bucket["ignored"], bucket["legacy"]
        if not (groups or legacy.get("groups") or (include_filtered and (ignored or legacy.get("ignored")))):
            continue
        lines += [format_period(bucket, zone), ""]
        if groups:
            total = sum(g["count"] for g in groups.values())
            errors = sum(g["count"] for g in groups.values() if g["level"] == "ERROR")
            lines += [" · ".join((quantity(total, "occurrence"), quantity(errors, "error"),
                                  quantity(total - errors, "warning"))), ""]
            lines += daily_rows(groups)
        else:
            lines.append("No actionable messages.")
        if include_filtered and ignored:
            lines += ["", filtered_line(ignored)]
        if legacy.get("groups") or (include_filtered and legacy.get("ignored")):
            lines += ["", "Pending from previous integration version (period unknown; excluded from daily totals):"]
            lines += ["", *daily_rows(legacy.get("groups", {}))]
            if include_filtered and legacy.get("ignored"):
                lines += ["", filtered_line(legacy["ignored"])]
        lines += [""]
    if not lines:
        return ""
    return "\n".join(lines + ["Details in Log Alert Digest and Settings > System > Logs."])


def hourly_message(bucket, groups, zone):
    return "\n".join([format_period(bucket, zone), "",
                      f"{len(groups)} recurring actionable groups; {sum(g['count'] for g in groups.values())} occurrences.",
                      *format_groups(groups), "", "Full tracebacks: Settings > System > Logs."])
