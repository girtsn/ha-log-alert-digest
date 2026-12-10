"""Administrator-only local log analysis panel and read-only export."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig

from .export_history import selected_windows, MAX_ARCHIVE_GROUPS

DOMAIN = "log_error_digest"
PANEL = "log-alert-digest"
VERSION = json.loads((Path(__file__).parent / "manifest.json").read_text())["version"]
ASSET = f"/{DOMAIN}/assets/{VERSION}/analysis-panel.js"


def _panel_exists(hass):
    """Use the current API while retaining the declared older Core minimum."""
    if exists := getattr(frontend, "async_panel_exists", None):
        return exists(hass, PANEL)
    return PANEL in hass.data.get(frontend.DATA_PANELS, {})


async def async_setup_export(hass):
    await hass.http.async_register_static_paths([
        StaticPathConfig(ASSET, str(Path(__file__).parent / "www" / "analysis-panel.js"), cache_headers=False)
    ])
    websocket_api.async_register_command(hass, ws_export)


async def async_register_export_panel(hass):
    if not _panel_exists(hass):
        await panel_custom.async_register_panel(
            hass, frontend_url_path=PANEL, webcomponent_name="log-alert-digest-v" + VERSION.replace(".", "-"),
            sidebar_title="Log Alert Digest", sidebar_icon="mdi:text-box-alert-outline",
            module_url=ASSET, config={"integration_version": VERSION}, require_admin=True,
        )


def async_remove_export_panel(hass):
    if _panel_exists(hass):
        frontend.async_remove_panel(hass, PANEL)


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/analysis_export",
    vol.Required("start_date"): str,
    vol.Required("end_date"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_export(hass, connection, msg):
    monitor = next(iter(hass.data.get(DOMAIN, {}).values()), None)
    if monitor is None:
        connection.send_error(msg["id"], "not_ready", "Log Alert Digest is not loaded")
        return
    state = monitor.state
    now = datetime.now(timezone.utc)
    try:
        first, last = date.fromisoformat(msg["start_date"]), date.fromisoformat(msg["end_date"])
        if first > last or last > now.astimezone(state.zone).date() or (last-first).days > 30:
            raise ValueError("Select up to 31 calendar dates, no later than today.")
        start = datetime.combine(first, state.daily_time, state.zone).astimezone(timezone.utc)
        end = datetime.combine(last + timedelta(days=1), state.daily_time, state.zone).astimezone(timezone.utc)
        observed = min(end, now)
        if observed <= start:
            raise ValueError("No elapsed time in the selected reporting period.")
    except ValueError as exc:
        connection.send_error(msg["id"], "invalid_dates", str(exc))
        return
    # No await or delivery mutation while taking the in-memory snapshot.
    days = selected_windows(state.completed_days, state.days, start, observed)
    hours = selected_windows(state.completed_hours, state.hours, start, observed)
    connection.send_result(msg["id"], {
        "schema_version": 1, "integration": DOMAIN, "integration_version": VERSION,
        "exported_at": now.isoformat(), "timezone": str(state.zone),
        "period": {"start": start.isoformat(), "end_exclusive": end.isoformat(), "observed_end_exclusive": observed.isoformat(),
                   "resolution": "reporting_window", "daily_cutoff_local": state.daily_time.isoformat()},
        "daily_windows": days, "hourly_windows": hours,
        "summary": {"daily_windows_returned": len(days), "hourly_windows_returned": len(hours)},
        "configuration": {"current_daily_time": monitor.daily_time, "current_hourly_threshold": monitor.hourly_threshold,
                          "daily_enabled": monitor.daily_enabled, "hourly_enabled": monitor.hourly_enabled,
                          "include_filtered": monitor.include_filtered, "include_warnings": monitor.include_warnings},
        "coverage": {"archive_started_at": state.archive_started_at, "retention_days": 30,
                     "completed_signature_row_limit": MAX_ARCHIVE_GROUPS},
        "limitations": [
            "Completed-window history starts at this upgrade; previously removed windows cannot be recovered.",
            "Daily and hourly groups count the same actionable occurrences; do not add them together.",
            "Filtered categories are available in daily windows only; legacy counts have no exact occurrence times.",
            "A bucket overlapping a selected boundary is not prorated; missing windows do not prove zero errors.",
            "Accepted delivery means Home Assistant accepted the service call, not email receipt.",
            "Log text is best-effort redacted; review before sharing externally.",
        ],
    })
