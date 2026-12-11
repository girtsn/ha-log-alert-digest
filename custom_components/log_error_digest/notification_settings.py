"""Notification defaults and one-time config entry migration."""

DEFAULT_HOURLY_THRESHOLD = 20
DEFAULT_HOURLY_REPEAT_HOURS = 6


def migrate_settings(data, options, *, version):
    """Upgrade the effective setting once. A 5 chosen on version 2 is custom."""
    data, options = dict(data), dict(options)
    settings = options if "hourly_threshold" in options else data
    threshold = settings.get("hourly_threshold")
    if threshold is None or threshold == 10 or (version == 1 and threshold == 5):
        settings["hourly_threshold"] = DEFAULT_HOURLY_THRESHOLD
    return data, options
