"""Bounded local export archive; notification delivery remains independent."""
from __future__ import annotations

from datetime import datetime, timedelta
import re

MAX_ARCHIVE_GROUPS = 20000
ARCHIVE_RETENTION = timedelta(days=30)


def safe_text(value):
    """Best-effort removal of common secret/address patterns, not a guarantee."""
    text = str(value or "")
    text = re.sub(r"(?:https?|wss?)://[^\s<>\"']+", "[redacted URL]", text, flags=re.I)
    text = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "[redacted IP]", text)
    text = re.sub(r"\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b", "[redacted MAC]", text, flags=re.I)
    text = re.sub(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", "[redacted email]", text, flags=re.I)
    text = re.sub(r"\bBearer\s+[^\s,;]+", "Bearer [redacted]", text, flags=re.I)
    text = re.sub(r"(?i)(password|passwd|secret|access[_ -]?token|refresh[_ -]?token|api[_ -]?key|local[_ -]?key|authorization|cookie)\s*[:=]\s*[^\s,;]+", r"\1=[redacted]", text)
    text = re.sub(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b", "[redacted JWT]", text)
    return text


def safe_bucket(bucket, delivery):
    def group_data(groups):
        return {
            key: {**{field: safe_text(group.get(field)) for field in
                     ("level", "logger", "source", "message", "exception")},
                  "count": group.get("count", 0)}
            for key, group in groups.items()
        }

    legacy = bucket.get("legacy") or {}
    return {
        "start": bucket["start"], "end": bucket["end"], "delivery": delivery,
        "groups": group_data(bucket.get("groups", {})),
        "ignored": dict(bucket.get("ignored", {})),
        "legacy": {"groups": group_data(legacy.get("groups", {})),
                   "ignored": dict(legacy.get("ignored", {}))},
    }


def trim_archive(days, hours, now):
    """Bound both age and signature rows; oldest completed windows go first."""
    changed = False
    cutoff = now - ARCHIVE_RETENTION
    for buckets in (days, hours):
        for key in list(buckets):
            if datetime.fromisoformat(key) <= cutoff:
                del buckets[key]
                changed = True
    entries = sorted(
        [(key, channel, len(bucket.get("groups", {})) +
          len(bucket.get("legacy", {}).get("groups", {})))
         for channel, buckets in (("day", days), ("hour", hours))
         for key, bucket in buckets.items()]
    )
    count = sum(row[2] for row in entries)
    for key, channel, size in entries:
        if count <= MAX_ARCHIVE_GROUPS:
            break
        del (days if channel == "day" else hours)[key]
        count -= size
        changed = True
    return changed


def selected_windows(completed, pending, start, end):
    rows = []
    for key, bucket in sorted({**completed, **pending}.items()):
        first = datetime.fromisoformat(bucket["start"])
        last = datetime.fromisoformat(bucket["end"])
        if first >= end or last <= start:
            continue
        row = safe_bucket(bucket, "pending" if key in pending else bucket.get("delivery", "unknown"))
        row["overlaps_period_boundary"] = first < start or last > end
        rows.append(row)
    return rows
