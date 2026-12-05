"""Notification defaults and one-time config entry migration."""

DEFAULT_HOURLY_THRESHOLD = 10
DEFAULT_HOURLY_REPEAT_HOURS = 6


def migrate_settings(data, options):
    """Treat the old value 5 as the former default, even if explicitly saved."""
    data, options = dict(data), dict(options)
    if "hourly_threshold" in options:
        if options["hourly_threshold"] == 5:
            options["hourly_threshold"] = DEFAULT_HOURLY_THRESHOLD
    elif data.get("hourly_threshold", 5) == 5:
        data["hourly_threshold"] = DEFAULT_HOURLY_THRESHOLD
    return data, options
