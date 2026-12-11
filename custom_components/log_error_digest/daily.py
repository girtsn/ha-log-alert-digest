"""Short, presentation-only summaries of the daily log groups."""
from collections import Counter, defaultdict
import re

from .export_history import safe_text
from .model import IGNORED_CATEGORIES, _FUJITSU_AYLA_PROPERTY_URL

_TUYA = re.compile(
    r"Failed to refresh device state for (.+)\. Device reported error "
    r"(901: Network Error: Unable to Connect|905: Network Error: Device Unreachable)"
)
_FGLAIR = re.compile(
    r"Failed to (update|request a refresh for) unit [\w-]+: "
    r"(?:FGLairGeneralException: )?FGLairBaseException, Timeout fetching "
    + _FUJITSU_AYLA_PROPERTY_URL
)
_REGISTRY_WARNING = re.compile(
    r"Detected that custom integration '([a-z0-9_]+)' "
    r"(?:accesses ChildDeviceEntry\.(\w+), which does not exist on child devices"
    r"|sets DeviceInfo\['(\w+)'\]; set the attribute instead, which is deprecated)"
)
_FILTER_LABELS = {
    "untested_custom_integration": "custom integration notices",
    "fujitsu_temperature_deprecation": "Fujitsu deprecations",
    "withings_webhook_port": "Withings port warnings",
    "zeroconf_mdns_permission": "mDNS permissions",
}
_TUYA_LABEL = "Tuya Local refresh failures"


def _summary_key(group):
    """Match specific symptoms only. Never infer outages or recovery from counts."""
    logger, msg = group["logger"], group["message"]
    level, exc = group["level"], group.get("exception")
    if logger == "custom_components.pysmaplus" and level == "WARNING":
        if (not msg and exc == "TimeoutError") or (
            not exc and re.fullmatch(r"Update Failed <class 'TimeoutError'> localhost/speedwireem/\d+", msg)
        ):
            return "SMA", "timeout warnings"
    if exc:
        return None
    if logger == "custom_components.fglair_heatpump_controller" and level == "WARNING":
        if match := _FGLAIR.fullmatch(msg):
            return "FGLair timeouts", "updates" if match[1] == "update" else "refresh requests"
    if (logger == "custom_components.pysmaplus" and level == "ERROR"
            and msg == "Error fetching pysmaplus data:"):
        return "SMA", "fetch errors"
    if logger == "homeassistant.components.unifiprotect.data":
        if level == "ERROR" and msg.endswith(": Connection lost"):
            return "UniFi Protect", "lost"
        if level == "WARNING" and msg.endswith(": Connection restored"):
            return "UniFi Protect", "restored"
    if logger == "uiprotect.websocket" and level == "ERROR" and re.fullmatch(
        r"Websocket disconnect error: wss?://\S+: Cannot write to closing transport", msg
    ):
        return "UniFi Protect", "socket errors"
    if logger == "homeassistant.helpers.frame" and level == "WARNING":
        if match := _REGISTRY_WARNING.match(msg):
            name = match[1].replace("_", " ").title()
            return f"{name} deprecations", match[2] or match[3]
    return None


def _short(text, limit):
    cleaned = safe_text(text)
    return cleaned if len(cleaned) <= limit else cleaned[:limit - 1] + "…"


def _brief(group):
    """Preserve a line for every other signature, including unfamiliar errors."""
    logger = group["logger"]
    message = group["message"]
    if logger == "homeassistant.components.home_connect.coordinator" and re.fullmatch(
        r"Error while listening for events: Unknown HTTP error \(Status code: 503\): "
        r"upstream connect error or disconnect/reset before headers\. reset reason: connection timeout \(unknown\)",
        message,
    ):
        logger, message = "Home Connect", "Event stream timed out (HTTP 503)"
    elif logger == "homeassistant.components.google_assistant.report_state" and message == (
        "Unable to send notification with result code: 204, check log for more info"
    ):
        logger, message = "Google Assistant", "Notification failed (204)"
    elif logger == "uiprotect.api" and message == (
        "Console rejected the external arm profile websocket (close code 4500)"
    ):
        logger, message = "UniFi Protect", "External arm profile socket rejected (4500)"
    logger = logger.removeprefix("homeassistant.components.").removeprefix("custom_components.")
    exc = group.get("exception")
    parts = [_short(message, 75 if exc else 110), _short(exc, 65) if exc else ""]
    text = " · ".join(filter(None, parts)) or _short(group.get("source") or "See logs", 90)
    return f"{_short(logger or 'System log', 50)} — {text}"


def daily_rows(groups):
    """Keep unfamiliar errors prominent even when a known warning is very frequent."""
    counts = defaultdict(Counter)
    levels = defaultdict(set)
    devices = set()
    rows = []
    for group in groups.values():
        level, count = group["level"], group["count"]
        if (group["logger"] == "custom_components.tuya_local.device" and not group.get("exception")
                and (match := _TUYA.fullmatch(group["message"]))):
            devices.add(match[1])
            key = _TUYA_LABEL, match[2][:3]
        else:
            key = _summary_key(group)
        if key:
            label, detail = key
            counts[label][detail] += count
            levels[label].add(level)
        else:
            rows.append((level != "ERROR", False, -count, f"{level} · {_brief(group)}"))
    for label, totals in counts.items():
        severity = levels[label]
        detail = ", ".join(f"{n}× {part}" for part, n in totals.most_common())
        if label == _TUYA_LABEL:
            target = _short(next(iter(devices)), 40) if len(devices) == 1 else f"{len(devices)} named devices"
            detail = f"{target}, {detail}"
        level = "/".join(sorted(severity))
        rows.append(("ERROR" not in severity, True, -totals.total(), f"{level} · {label} ({detail})"))
    return [f"- {-n}× {text}" for _, _, n, text in sorted(rows)]


def filtered_line(ignored):
    parts = [
        f"{count}× {_FILTER_LABELS.get(key, IGNORED_CATEGORIES[key][1])}"
        for key, count in sorted(ignored.items(), key=lambda item: (-item[1], item[0]))
        if key in IGNORED_CATEGORIES and count
    ]
    return f"Filtered · {quantity(sum(ignored.values()), 'occurrence')}  \n" + " · ".join(parts)


def quantity(count, noun):
    return f"{count} {noun}{'' if count == 1 else 's'}"
