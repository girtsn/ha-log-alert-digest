"""Pure-Python, bounded, restart-safe model for Home Assistant error digests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import re
from typing import Any

MAX_GROUPS = 200

# Home Assistant emits this standard notice for every third-party integration.
# It is not a fault in the named integration and should not trigger an alert.
_CUSTOM_INTEGRATION_NOTICE = re.compile(
    r"We found a custom integration [a-z0-9_]+ which has not been tested "
    r"by Home Assistant\. This component might cause stability problems, "
    r"be sure to disable it if you experience issues with Home Assistant"
)


# Match the specific FGLair Ayla EU requests seen failing transiently.
# Do not filter other endpoints, authentication rejections or device failures.
_FUJITSU_AYLA_PROPERTY_URL = (
    r"https://ads-field-eu\.aylanetworks\.com/apiv1/"
    r"(?:dsns/[^/\s]+/properties\.json|properties/\d+/datapoints\.json)"
)
_FUJITSU_AYLA_DEVICES_URL = (
    r"https://ads-field-eu\.aylanetworks\.com/apiv1/devices\.json"
)
_FUJITSU_AYLA_SIGNIN_URL = (
    r"https://user-field-eu\.aylanetworks\.com/users/sign_in\.json"
)
_FUJITSU_AYLA_TIMEOUT = re.compile(
    r"Timeout error fetching information from (?:"
    + _FUJITSU_AYLA_PROPERTY_URL + "|" + _FUJITSU_AYLA_DEVICES_URL
    + "|" + _FUJITSU_AYLA_SIGNIN_URL
    + r")\s*-?\s*"
)
_FUJITSU_AYLA_PROPERTY_500 = re.compile(
    r"Error fetching information from (?P<url>"
    + _FUJITSU_AYLA_PROPERTY_URL
    + r") - 500, message='Internal Server Error', url='(?P=url)'"
)
# DNS failure at this one endpoint is different from an Ayla server timeout:
# give it a daily known-noise summary so recurring resolver failures remain visible.
_FUJITSU_AYLA_DNS_TIMEOUT = re.compile(
    r"Error fetching information from "
    + _FUJITSU_AYLA_DEVICES_URL
    + r" - Cannot connect to host ads-field-eu\.aylanetworks\.com:443 "
    + r"ssl:default \[Timeout while contacting DNS servers\]"
)
# A generic FGLairGeneralException is not independently safe to ignore.
# Count it only when the known cloud failure preceded it within 30 seconds.
_FUJITSU_FAILED_ENTITY_UPDATE = re.compile(
    r"Update for climate\.fjac_[a-z0-9_]+ fails"
)
_FUJITSU_FAILED_ENTITY_EXCEPTION = (
    "pyfujitsugeneral.exceptions.FGLairGeneralException: "
    "FGLairBaseException has been raised"
)
_FUJITSU_CLOUD_CAUSE_WINDOW = timedelta(seconds=30)

# The same unsuccessful coordinator refresh is logged twice: first by FGLair
# and then by Home Assistant. Generic FGLairBaseException alone is NOT proof
# of a network problem, so only the duplicate warning is unconditionally
# removed when the matching coordinator ERROR is also present.
_FUJITSU_COORDINATOR_WARNING = (
    "Failed to update coordinator data: FGLairBaseException has been raised"
)
_FUJITSU_COORDINATOR_ERROR = "Error fetching fglair_heatpump_controller data:"
_FUJITSU_COORDINATOR_WARNING_SOURCE = re.compile(
    r"custom_components/fglair_heatpump_controller/__init__\.py(?:[: ]\d+)?"
)
_FUJITSU_COORDINATOR_ERROR_SOURCE = re.compile(
    r"(?:homeassistant/)?helpers/update_coordinator\.py(?:[: ]\d+)?"
)

# These are *intermediate* retries, not exhausted attempts. Keep final failures,
# other exceptions and unrelated modules actionable.
_FUJITSU_RETRY_WARNING = re.compile(
    r"API call failed \(attempt [12]/3\): "
    r"FGLairBaseException has been raised\. "
    r"Retrying in \d+(?:\.\d+)?s\.\.\."
)
_FUJITSU_CLIMATE_LOG_SOURCE = re.compile(
    r"custom_components/fglair_heatpump_controller/climate\.py(?:[: ]\d+)?"
)

# Match the three temperature deprecations from the FGLair climate class.
_FUJITSU_TEMPERATURE_DEPRECATION = re.compile(
    r"custom_components\.fglair_heatpump_controller\.climate::FujitsuClimate "
    r"provides the deprecated (?P<attribute>current_temperature|target_temperature|temperature_unit), "
    r"this will stop working in Home Assistant \d{4}\.\d{1,2}, use native_(?P=attribute) instead, "
    r"please report it to the custom integration author"
)
# Some FGLair/Ayla-backed climate entities take longer than HA's 10-second
# warning threshold. Limit filtering to the known fjac_* entity family.
_FUJITSU_SLOW_ENTITY_UPDATE = re.compile(
    r"Update of climate\.fjac_[a-z0-9_]+ is taking over 10 seconds"
)
_WITHINGS_WEBHOOK_PORT_WARNING = (
    "Webhook not registered - port 443 is required. See "
    "https://www.home-assistant.io/integrations/withings/#webhook-requirements"
)
# Both sensor identities fit in the stored 320-character message, even when
# the second representation is cut off. Match only known same-identity replacements.
_SMA_SENSOR_REPLACEMENT = re.compile(
    r"Replacing sensor Sensor\(key='(?P<key>[^']+)', name='(?P<name>[^']+)', [^)]*\) "
    r"with Sensor\(key='(?P=key)', name='(?P=name)', "
)
_SMA_REPLACEMENT_SENSORS = {
    ("Metering.GridMs.TotWhIn.Bat", "battery_charge_total"),
    ("Metering.GridMs.TotWhOut.Bat", "battery_discharge_total"),
    ("DcMs.TotDcEnCntWh.1", "pv_total_power_a"),
    ("DcMs.TotDcEnCntWh.2", "pv_total_power_b"),
    ("DcMs.TotDcEnCntWh.3", "pv_total_power_c"),
    ("Operation.BckStt", "backup_mode_status"),
    ("GridMs.A.phsA", "current_l1"),
}
_ZEROCONF_LOG_SOURCE = re.compile(r"(?:^|/)zeroconf/_logger\.py(?:[: ]\s*\d+)?$")
_ZEROCONF_MDNS_PERMISSION_WARNING = re.compile(
    r"Error with socket \d+ \(\('::', 5353, 0, 0\)\)\): "
    r"\[Errno 1\] Operation not permitted"
)
IGNORED_CATEGORIES = {
    "untested_custom_integration": ("WARNING", "Routine untested custom integration notices"),
    "fujitsu_ayla_timeout": ("ERROR", "Fujitsu/Ayla known cloud request failures"),
    "fujitsu_ayla_dns_timeout": ("ERROR", "Fujitsu/Ayla DNS resolution timeouts"),
    "fujitsu_ayla_climate_update": ("ERROR", "Fujitsu climate update failures following Ayla errors"),
    "fujitsu_ayla_coordinator_error": ("ERROR", "Fujitsu coordinator errors following Ayla failures"),
    "fujitsu_ayla_coordinator_warning": ("WARNING", "Fujitsu coordinator warnings following Ayla failures"),
    "fujitsu_coordinator_duplicate_warning": ("WARNING", "Duplicate Fujitsu coordinator warnings alongside errors"),
    "fujitsu_slow_climate_update": ("WARNING", "Fujitsu climate updates taking over 10 seconds"),
    "fujitsu_api_retry": ("WARNING", "Fujitsu FGLair automatic API retry warnings"),
    "fujitsu_temperature_deprecation": ("WARNING", "Fujitsu climate temperature deprecation notices"),
    "withings_webhook_port": ("WARNING", "Withings webhook port 443 warnings"),
    "sma_sensor_replacement": ("WARNING", "SMA known sensor replacement warnings"),
    "zeroconf_mdns_permission": ("WARNING", "Zeroconf IPv6 mDNS socket permission warnings"),
}
_COUNT_ONLY_CATEGORIES = {
    "fujitsu_ayla_timeout",
    "fujitsu_ayla_climate_update",
    "fujitsu_ayla_coordinator_error",
    "fujitsu_ayla_coordinator_warning",
    "fujitsu_coordinator_duplicate_warning",
    "fujitsu_api_retry",
    "fujitsu_temperature_deprecation",
    "withings_webhook_port",
    "sma_sensor_replacement",
    "zeroconf_mdns_permission",
}
IGNORED_SUMMARY_INTERVAL = timedelta(hours=24)


def _ignored_category(level: str, logger: str, source: str,
                      message: str, exception: str) -> str | None:
    """Recognize precise log signatures, not broad logger names or all timeouts."""
    if (level == "WARNING" and logger == "homeassistant.loader"
            and not exception and _CUSTOM_INTEGRATION_NOTICE.fullmatch(message)):
        return "untested_custom_integration"
    if (level == "ERROR" and logger == "pyfujitsugeneral"
            and source.startswith("custom_components/fglair_heatpump_controller/")
            and not exception and (
                _FUJITSU_AYLA_TIMEOUT.fullmatch(message)
                or _FUJITSU_AYLA_PROPERTY_500.fullmatch(message))):
        return "fujitsu_ayla_timeout"
    if (level == "ERROR" and logger == "pyfujitsugeneral"
            and source.startswith("custom_components/fglair_heatpump_controller/")
            and not exception and _FUJITSU_AYLA_DNS_TIMEOUT.fullmatch(message)):
        return "fujitsu_ayla_dns_timeout"
    if (level == "WARNING"
            and logger == "custom_components.fglair_heatpump_controller.climate"
            and _FUJITSU_CLIMATE_LOG_SOURCE.fullmatch(source)
            and not exception and _FUJITSU_RETRY_WARNING.fullmatch(message)):
        return "fujitsu_api_retry"
    if (level == "WARNING" and logger == "homeassistant.helpers.entity"
            and source.startswith(("helpers/entity.py", "homeassistant/helpers/entity.py"))
            and not exception and _FUJITSU_SLOW_ENTITY_UPDATE.fullmatch(message)):
        return "fujitsu_slow_climate_update"
    if (level == "WARNING"
            and logger == "custom_components.fglair_heatpump_controller.climate"
            and source.startswith(("helpers/deprecation.py", "homeassistant/helpers/deprecation.py"))
            and not exception and _FUJITSU_TEMPERATURE_DEPRECATION.fullmatch(message)):
        return "fujitsu_temperature_deprecation"
    if (level == "WARNING" and logger == "homeassistant.components.withings"
            and source.startswith(("components/withings/__init__.py",
                                   "homeassistant/components/withings/__init__.py"))
            and not exception and message == _WITHINGS_WEBHOOK_PORT_WARNING):
        return "withings_webhook_port"
    if (level == "WARNING" and logger == "pysmaplus.sensor"
            and source.startswith("custom_components/pysmaplus/__init__.py")
            and not exception):
        replacement = _SMA_SENSOR_REPLACEMENT.match(message)
        if replacement and replacement.groups() in _SMA_REPLACEMENT_SENSORS:
            return "sma_sensor_replacement"
    if (level == "WARNING" and logger == "zeroconf"
            and exception == "PermissionError: [Errno 1] Operation not permitted"
            and _ZEROCONF_MDNS_PERMISSION_WARNING.fullmatch(message)
            and _ZEROCONF_LOG_SOURCE.search(source)):
        return "zeroconf_mdns_permission"
    return None



def _fujitsu_cloud_followup(level: str, logger: str, source: str,
                            message: str, exception: str) -> bool:
    """Recognize only the exact Home Assistant failure after an Ayla error."""
    return (
        level == "ERROR"
        and logger == "homeassistant.helpers.entity"
        and source.startswith(("helpers/entity.py", "homeassistant/helpers/entity.py"))
        and bool(_FUJITSU_FAILED_ENTITY_UPDATE.fullmatch(message))
        and exception == _FUJITSU_FAILED_ENTITY_EXCEPTION
    )

def _fujitsu_coordinator_kind(level: str, logger: str, source: str,
                              message: str, exception: str) -> str | None:
    """Match exactly the paired FGLair/HA coordinator refresh messages."""
    if logger != "custom_components.fglair_heatpump_controller" or exception:
        return None
    if (level == "WARNING" and message == _FUJITSU_COORDINATOR_WARNING
            and _FUJITSU_COORDINATOR_WARNING_SOURCE.fullmatch(source)):
        return "warning"
    if (level == "ERROR" and message == _FUJITSU_COORDINATOR_ERROR
            and _FUJITSU_COORDINATOR_ERROR_SOURCE.fullmatch(source)):
        return "error"
    return None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _short(value: Any, limit: int) -> str:
    if isinstance(value, (list, tuple)):
        value = " ".join(str(item) for item in value)
    return " ".join(str(value or "").split())[:limit]


def _last_exception_line(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        value = "\n".join(str(item) for item in value)
    lines = [line.strip() for line in str(value or "").splitlines() if line.strip()]
    return _short(lines[-1] if lines else "", 350)


class ErrorDigestState:
    """Aggregate log events without one persistent write or action per error."""

    def __init__(self, stored: dict[str, Any] | None = None) -> None:
        stored = stored or {}
        self.groups: dict[str, dict] = dict(stored.get("groups", {}))
        # Only fixed category names are persisted, never device IDs or cloud URLs.
        self.ignored: dict[str, dict] = {
            key: dict(value) for key, value in stored.get("ignored", {}).items()
            if key in IGNORED_CATEGORIES
        }
        self.last_ignored_summary: str | None = stored.get("last_ignored_summary")
        self.last_sent: str | None = stored.get("last_sent")
        self.retry_after: str | None = stored.get("retry_after")
        self.dirty = False
        self.revision = 0
        # Migrate previously stored actionable groups now covered by these
        # categories. Count only pending occurrences to avoid double reporting.
        for key, group in list(self.groups.items()):
            category = _ignored_category(
                group.get("level", ""), group.get("logger", ""),
                group.get("source", ""), group.get("message", ""),
                group.get("exception", ""),
            )
            if category:
                pending = group.get("unreported", 0)
                if pending:
                    self._track_ignored(category, parse(group["last"]), pending)
                del self.groups[key]
                self.dirty = True
                self.revision += 1
        # Once cloud errors have been migrated, their timestamps can explain
        # pending Home Assistant entity-update errors from the same outage.
        for key, group in list(self.groups.items()):
            if not _fujitsu_cloud_followup(
                group.get("level", ""), group.get("logger", ""),
                group.get("source", ""), group.get("message", ""),
                group.get("exception", ""),
            ):
                continue
            if self._recent_fujitsu_ayla_failure(parse(group["last"])):
                pending = group.get("unreported", 0)
                if pending:
                    self._track_ignored("fujitsu_ayla_climate_update", parse(group["last"]), pending)
                del self.groups[key]
                self.dirty = True
                self.revision += 1

        # Reclassify saved pending coordinator messages on upgrade. A known
        # immediately preceding Ayla failure explains both. Otherwise retain
        # the actionable HA ERROR but eliminate its duplicate FGLair WARNING.
        for key, group in list(self.groups.items()):
            kind = _fujitsu_coordinator_kind(
                group.get("level", ""), group.get("logger", ""),
                group.get("source", ""), group.get("message", ""),
                group.get("exception", ""),
            )
            if kind and self._recent_fujitsu_ayla_failure(parse(group["last"])):
                pending = group.get("unreported", 0)
                if pending:
                    self._track_ignored(
                        f"fujitsu_ayla_coordinator_{kind}", parse(group["last"]), pending
                    )
                del self.groups[key]
                self.dirty = True
                self.revision += 1
        for group in list(self.groups.values()):
            if _fujitsu_coordinator_kind(
                group.get("level", ""), group.get("logger", ""),
                group.get("source", ""), group.get("message", ""),
                group.get("exception", ""),
            ) == "error":
                self._retire_recent_coordinator_warning(parse(group["last"]))

    def _recent_fujitsu_ayla_failure(self, now: datetime) -> bool:
        """Correlate climate failures with recent Ayla or DNS request errors."""
        for category in ("fujitsu_ayla_timeout", "fujitsu_ayla_dns_timeout"):
            last = self.ignored.get(category, {}).get("last")
            if last:
                delta = now - parse(last)
                if timedelta(0) <= delta <= _FUJITSU_CLOUD_CAUSE_WINDOW:
                    return True
        return False

    def _recent_coordinator_error(self, now: datetime) -> bool:
        return any(
            _fujitsu_coordinator_kind(
                group.get("level", ""), group.get("logger", ""),
                group.get("source", ""), group.get("message", ""),
                group.get("exception", ""),
            ) == "error"
            and timedelta(0) <= now - parse(group["last"]) <= _FUJITSU_CLOUD_CAUSE_WINDOW
            for group in self.groups.values()
        )

    def _retire_recent_coordinator_warning(self, now: datetime,
                                           *, cloud_related: bool = False) -> None:
        """Remove one pending duplicate warning, not older unrelated incidents."""
        for key, group in list(self.groups.items()):
            if (_fujitsu_coordinator_kind(
                    group.get("level", ""), group.get("logger", ""),
                    group.get("source", ""), group.get("message", ""),
                    group.get("exception", ""),
                ) != "warning" or group.get("unreported", 0) <= 0):
                continue
            delta = now - parse(group["last"])
            if not timedelta(0) <= delta <= _FUJITSU_CLOUD_CAUSE_WINDOW:
                continue
            self._remove_actionable(key, parse(group["last"]))
            group["unreported"] -= 1
            if not group["unreported"]:
                group["pending_since"] = None
                if group["total"] == 1:
                    del self.groups[key]
            self._track_ignored(
                "fujitsu_ayla_coordinator_warning" if cloud_related
                else "fujitsu_coordinator_duplicate_warning", now,
            )
            break

    def snapshot(self) -> dict:
        return {
            "groups": self.groups,
            "ignored": self.ignored,
            "last_ignored_summary": self.last_ignored_summary,
            "last_sent": self.last_sent,
            "retry_after": self.retry_after,
        }

    def observe(self, event: dict, now: datetime) -> bool:
        """Observe native ERROR/WARNING entries; ignore this monitor's logs."""
        level = str(event.get("level", "")).upper()
        if level not in ("ERROR", "WARNING"):
            return False
        logger = _short(event.get("name"), 160)
        source = _short(event.get("source"), 180)
        if "log_error_digest" in logger or "log_error_digest" in source:
            return False
        message = _short(event.get("message"), 320)
        exception = _last_exception_line(event.get("exception"))
        ignored_category = _ignored_category(level, logger, source, message, exception)
        coordinator_kind = _fujitsu_coordinator_kind(
            level, logger, source, message, exception
        )
        cloud_related = bool(coordinator_kind and self._recent_fujitsu_ayla_failure(now))
        if coordinator_kind == "error":
            # A single failed update should not create two actionable alerts.
            # A standalone/unexplained coordinator ERROR remains actionable.
            self._retire_recent_coordinator_warning(now, cloud_related=cloud_related)
        if cloud_related:
            ignored_category = f"fujitsu_ayla_coordinator_{coordinator_kind}"
        elif coordinator_kind == "warning" and self._recent_coordinator_error(now):
            ignored_category = "fujitsu_coordinator_duplicate_warning"
        if (not ignored_category
                and _fujitsu_cloud_followup(level, logger, source, message, exception)
                and self._recent_fujitsu_ayla_failure(now)):
            ignored_category = "fujitsu_ayla_climate_update"
        if ignored_category:
            self._track_ignored(ignored_category, now)
            return False
        identity = "\x00".join((logger, source, message, exception))
        key = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
        if key not in self.groups and len(self.groups) >= MAX_GROUPS - 2:
            # Reserve a bounded overflow bucket if very many distinct errors occur.
            stale = [k for k, v in self.groups.items()
                     if not v.get("unreported") and not k.startswith("other_")]
            if stale:
                self.groups.pop(min(stale, key=lambda k: self.groups[k].get("last", "")))
            else:
                key = f"other_{level}"
                logger, source, message, exception = (
                    "Multiple integrations", "Various", f"Other distinct {level.lower()} messages (limit reached)", ""
                )
        ts = now.isoformat()
        if key not in self.groups:
            self.groups[key] = {
                "level": level,
                "logger": logger,
                "source": source,
                "message": message,
                "exception": exception,
                "first": ts,
                "last": ts,
                "total": 0,
                "unreported": 0,
                "pending_since": ts,
                "notified_at": None,
            }
        group = self.groups[key]
        group["last"] = ts
        group["total"] += 1
        group["unreported"] += 1
        self._record_actionable(key, group, now)
        if not group.get("pending_since"):
            group["pending_since"] = ts
        self.dirty = True
        self.revision += 1
        return True

    def _track_ignored(self, category: str, now: datetime, count: int = 1) -> None:
        """Track known noise in two bounded restart-persistent counters."""
        if count <= 0:
            return
        ts = now.isoformat()
        record = self.ignored.setdefault(category, {
            "level": IGNORED_CATEGORIES[category][0],
            "total": 0,
            "pending": 0,
            "pending_since": ts,
            "last": ts,
        })
        if not record.get("pending"):
            record["pending_since"] = ts
        record["pending"] += count
        record["total"] += count
        self._record_ignored(category, now, count)
        record["last"] = ts
        self.dirty = True
        self.revision += 1

    # Scheduling hooks keep the exact existing filtering and correlation logic.
    def _record_actionable(self, key: str, group: dict, now: datetime) -> None:
        pass

    def _remove_actionable(self, key: str, now: datetime) -> None:
        pass

    def _record_ignored(self, category: str, now: datetime, count: int) -> None:
        pass

    def pending_ignored(self, *, include_count_only: bool = True) -> dict[str, dict]:
        """Return unreported known-noise categories for a single digest."""
        return {
            key: value for key, value in self.ignored.items()
            if value.get("pending", 0) > 0
            and (include_count_only or key not in _COUNT_ONLY_CATEGORIES)
        }

    def ignored_due(self, now: datetime, min_interval: timedelta,
                    interval: timedelta = IGNORED_SUMMARY_INTERVAL) -> bool:
        """Send ignored-only summaries once daily; don't flood or block errors."""
        pending = self.pending_ignored(include_count_only=False)
        if not pending or (self.retry_after and now < parse(self.retry_after)):
            return False
        if self.last_sent and now < parse(self.last_sent) + min_interval:
            return False
        if (self.last_ignored_summary
                and now < parse(self.last_ignored_summary) + interval):
            return False
        oldest = min(parse(group["pending_since"]) for group in pending.values())
        return now >= oldest + interval

    def acknowledge_ignored(self, reported: dict[str, dict], now: datetime) -> None:
        """Preserve additional events arriving during email delivery."""
        for key, snapshot in reported.items():
            record = self.ignored.get(key)
            if record:
                record["pending"] = max(0, record["pending"] - snapshot["pending"])
                record["pending_since"] = now.isoformat() if record["pending"] else None
        self.last_ignored_summary = now.isoformat()
        self.retry_after = None
        self.dirty = True
        self.revision += 1

    def ready(self, now: datetime, initial_delay: timedelta,
              min_interval: timedelta, repeat_after: timedelta,
              warning_delay: timedelta = timedelta(hours=24)) -> list[tuple[str, dict]]:
        """Urgent errors email quickly; warnings alone email at daily cadence."""
        if self.retry_after and now < parse(self.retry_after):
            return []
        eligible = [(k, v) for k, v in self.groups.items()
                    if v.get("unreported", 0) > 0 and (
                        not v.get("notified_at")
                        or now >= parse(v["notified_at"]) + repeat_after
                    )]
        if not eligible:
            return []
        if self.last_sent and now < parse(self.last_sent) + min_interval:
            return []
        due = any(now >= parse(g.get("pending_since") or g["first"]) + (
            warning_delay if g.get("level") == "WARNING" else initial_delay
        ) for _, g in eligible)
        if not due:
            return []
        return sorted(eligible, key=lambda item: (
            0 if item[1].get("level") == "ERROR" else 1,
            -item[1]["unreported"], item[0]
        ))

    def acknowledge(self, entries: list[tuple[str, dict]], now: datetime) -> None:
        """Only clear counts included in the successful email snapshot."""
        for key, reported in entries:
            group = self.groups.get(key)
            if not group:
                continue
            group["unreported"] = max(0, group["unreported"] - reported["unreported"])
            group["pending_since"] = now.isoformat() if group["unreported"] else None
            group["notified_at"] = now.isoformat()
        self.last_sent = now.isoformat()
        self.retry_after = None
        self.dirty = True
        self.revision += 1

    def mark_failed(self, now: datetime, minutes: int = 5) -> None:
        self.retry_after = (now + timedelta(minutes=minutes)).isoformat()
        self.dirty = True
        self.revision += 1

    def prune(self, now: datetime) -> None:
        cutoff = (now - timedelta(days=30)).isoformat()
        for key, group in list(self.groups.items()):
            if group.get("last", "") < cutoff and group.get("unreported", 0) == 0:
                del self.groups[key]
                self.dirty = True
                self.revision += 1

def summarize(entries: list[tuple[str, dict]],
              ignored: dict[str, dict] | None = None) -> tuple[str, str]:
    """Build a bounded digest and aggregate excluded categories without raw IDs."""
    ignored = ignored or {}
    count = sum(group["unreported"] for _, group in entries)
    errors = sum(g["unreported"] for _, g in entries if g.get("level") == "ERROR")
    warnings = count - errors
    ignored_errors = sum(g["pending"] for g in ignored.values() if g["level"] == "ERROR")
    ignored_warnings = sum(g["pending"] for g in ignored.values() if g["level"] == "WARNING")
    if entries:
        headline = f"Home Assistant log digest: {errors} ERROR(s), {warnings} WARNING(s)"
        lines = [
            f"{len(entries)} distinct error types; {count} occurrences since their last alert.",
            "Repeated messages are subject to the configured suppression period.",
            "For full tracebacks open Settings > System > Logs.", "",
        ]
    else:
        headline = (f"Home Assistant known log noise: {ignored_errors} ignored ERROR(s), "
                    f"{ignored_warnings} ignored WARNING(s)")
        lines = ["Daily summary of known, filtered log messages.",
                 "No actionable entries are included in this digest.",
                 "Original messages remain in Settings > System > Logs.", ""]
    for i, (_, group) in enumerate(entries[:12], 1):
        lines.extend([
            f"{i}. [{group.get('level', 'ERROR')}] {group['logger']} ({group['source']})",
            f"   Count: {group['unreported']} (total recorded: {group['total']})",
            f"   Error: {group['message']}",
            f"   Exception: {group['exception'] or 'No traceback supplied'}",
            f"   First: {group['first']} | Last: {group['last']}",
            "",
        ])
    if len(entries) > 12:
        lines.append(f"... and {len(entries)-12} more distinct error types (see Home Assistant logs).")
    if ignored:
        lines.append("Known messages filtered from actionable alerts:")
        for category in IGNORED_CATEGORIES:
            if category in ignored:
                level, label = IGNORED_CATEGORIES[category]
                lines.append(f"- {label}: {ignored[category]['pending']} {level}(s)")
        lines.append("These events were counted, not silently discarded.")
    return headline, "\n".join(lines)
