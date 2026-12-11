"""Run the actual integration, Core event bus, timers and Store on synthetic data."""

from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from homeassistant.components import frontend
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component

from ha_support import LEGACY_MINIMUM, load_common

common = load_common()

DOMAIN = "log_error_digest"
MESSAGE = "Synthetic lifecycle fault remains unavailable"
pytestmark = pytest.mark.freeze_time("2026-12-10T10:15:00+00:00")


def panel_registered(hass):
    if LEGACY_MINIMUM:
        return "log-alert-digest" in hass.data.get(frontend.DATA_PANELS, {})
    return frontend.async_panel_exists(hass, "log-alert-digest")


async def setup_monitor(hass, *, fire_event=False, **options):
    """Use Core's component loader and config-entry manager, not setup stubs."""
    from custom_components.log_error_digest.config_flow import DEFAULTS

    await hass.config.async_set_time_zone("UTC")
    assert await async_setup_component(hass, "system_log", {"system_log": {"fire_event": fire_event}})
    entry = common.MockConfigEntry(
        domain=DOMAIN, version=2, minor_version=2, title="Synthetic log monitor",
        data={**DEFAULTS, "notify_entity": "notify.synthetic_email", **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry, hass.data[DOMAIN][entry.entry_id]


async def write_errors(hass, count, message=MESSAGE):
    for _ in range(count):
        await hass.services.async_call(
            "system_log", "write",
            {"level": "error", "logger": "custom_components.synthetic_lifecycle", "message": message},
            blocking=True,
        )
    await hass.async_block_till_done()


def count_in(buckets, message=MESSAGE):
    return sum(group["count"] for bucket in buckets.values()
               for group in bucket["groups"].values() if group["message"] == message)


async def advance(hass, freezer, value):
    now = datetime.fromisoformat(value).astimezone(timezone.utc)
    freezer.move_to(now)
    common.async_fire_time_changed(hass, now)
    await hass.async_block_till_done()


@pytest.mark.parametrize("original", [False, True])
async def test_native_events_unload_reload_restore_setting_and_private_store(hass, freezer, original):
    freezer.move_to("2026-12-10T10:15:00+00:00")
    original_listeners = hass.bus.async_listeners().get("system_log_event", 0)
    entry, monitor = await setup_monitor(hass, fire_event=original)
    handler = hass.data["system_log"]
    assert handler.fire_event is True
    assert hass.bus.async_listeners()["system_log_event"] == original_listeners + 1
    assert panel_registered(hass)
    await write_errors(hass, 3)
    assert count_in(monitor.state.hours) == count_in(monitor.state.days) == 3

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert handler.fire_event is original
    assert not panel_registered(hass)
    assert monitor.started is False
    assert hass.bus.async_listeners().get("system_log_event", 0) == original_listeners
    saved = Path(hass.config.path(".storage", DOMAIN))
    assert saved.is_file(), "Must exercise actual Store IO, not the fixture's in-memory substitute"
    assert saved.stat().st_mode & 0o077 == 0
    stored = json.loads(saved.read_text())
    assert stored["version"] == 1
    assert count_in(stored["data"]["schedule"]["hours"]) == 3

    await write_errors(hass, 2)
    assert count_in(monitor.state.hours) == 3, "Unloaded listeners must stop observing"
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    reloaded = hass.data[DOMAIN][entry.entry_id]
    assert reloaded is not monitor
    assert hass.bus.async_listeners()["system_log_event"] == original_listeners + 1
    assert count_in(reloaded.state.hours) == 3
    await write_errors(hass, 1)
    assert count_in(reloaded.state.hours) == 4, "Reload must attach exactly one event listener"


@pytest.mark.parametrize("version,threshold,expected", [(1, 5, 20), (2, 10, 20), (2, 5, 5)])
async def test_upgrade_preserves_options_and_later_threshold_edits(hass, version, threshold, expected):
    from custom_components.log_error_digest.config_flow import DEFAULTS

    assert await async_setup_component(hass, "system_log", {})
    entry = common.MockConfigEntry(
        domain=DOMAIN, version=version, minor_version=1,
        data={**DEFAULTS, "notify_entity": "notify.synthetic_email", "hourly_threshold": 15},
        options={"hourly_threshold": threshold, "hourly_repeat_hours": 2},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert (entry.version, entry.minor_version) == (2, 2)
    assert entry.data["hourly_threshold"] == 15
    assert entry.options == {"hourly_threshold": expected, "hourly_repeat_hours": 2}
    assert hass.data[DOMAIN][entry.entry_id].hourly_threshold == expected

    hass.config_entries.async_update_entry(entry, options={**entry.options, "hourly_threshold": 10})
    await hass.async_block_till_done()
    assert hass.data[DOMAIN][entry.entry_id].hourly_threshold == 10
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("occurrences,expected_emails", [(20, 0), (21, 1)])
async def test_real_timer_applies_strict_hourly_threshold_without_resetting_daily(hass, freezer, occurrences, expected_emails):
    freezer.move_to("2026-12-10T10:15:00+00:00")
    emails = common.async_mock_service(hass, "notify", "send_message")
    entry, monitor = await setup_monitor(hass)
    await hass.async_start()
    await write_errors(hass, occurrences)
    await advance(hass, freezer, "2026-12-10T11:00:31+00:00")
    assert len(emails) == expected_emails
    if emails:
        assert emails[0].data["entity_id"] == "notify.synthetic_email"
        assert MESSAGE in emails[0].data["message"]
    assert count_in(monitor.state.hours) == 0
    assert count_in(monitor.state.days) == occurrences
    completed = [b for b in monitor.state.completed_hours.values()
                 if any(g["message"] == MESSAGE for g in b["groups"].values())]
    assert len(completed) == 1
    assert completed[0]["delivery"] == ("accepted" if expected_emails else "below_threshold")
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.freeze_time("2026-12-10T03:15:00+00:00")
async def test_daily_notification_and_hourly_cooldown_survive_real_store_reload(hass, freezer):
    freezer.move_to("2026-12-10T03:15:00+00:00")
    emails = common.async_mock_service(hass, "notify", "send_message")
    entry, monitor = await setup_monitor(hass)
    await hass.async_start()
    await write_errors(hass, 21)
    await advance(hass, freezer, "2026-12-10T04:00:31+00:00")
    notifications = common.async_get_persistent_notifications(hass)
    assert "log_error_digest_summary" in notifications
    assert MESSAGE in notifications["log_error_digest_summary"]["message"]
    assert len(emails) == 1
    assert monitor.state.last_hourly_email
    assert count_in(monitor.state.completed_days) == 21

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    reloaded = hass.data[DOMAIN][entry.entry_id]
    assert reloaded is not monitor
    assert reloaded.state.last_hourly_email == monitor.state.last_hourly_email
    assert count_in(reloaded.state.completed_days) == 21
    await advance(hass, freezer, "2026-12-10T04:15:00+00:00")
    await write_errors(hass, 21)
    await advance(hass, freezer, "2026-12-10T05:00:31+00:00")
    assert len(emails) == 1, "A restart must not restart hourly emails during the saved cooldown"
    assert count_in(reloaded.state.days) == 21
    await advance(hass, freezer, "2026-12-10T05:15:00+00:00")
    await write_errors(hass, 21, "Synthetic distinct lifecycle fault")
    await advance(hass, freezer, "2026-12-10T06:00:31+00:00")
    assert len(emails) == 2, "A different qualifying signature remains independently deliverable"


async def test_failed_email_retries_after_reload_without_starting_cooldown(hass, freezer):
    attempts = []

    async def delivery(call):
        attempts.append(dict(call.data))
        if len(attempts) == 1:
            raise HomeAssistantError("Synthetic email service is temporarily unavailable")

    hass.services.async_register("notify", "send_message", delivery)
    entry, monitor = await setup_monitor(hass)
    await hass.async_start()
    await write_errors(hass, 21)
    await advance(hass, freezer, "2026-12-10T11:00:31+00:00")
    assert len(attempts) == 1
    assert not monitor.state.last_hourly_email
    assert "hourly" in monitor.state.retries
    assert count_in(monitor.state.hours) == 21
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    reloaded = hass.data[DOMAIN][entry.entry_id]
    assert not reloaded.state.last_hourly_email
    assert reloaded.state.retries == monitor.state.retries
    await advance(hass, freezer, "2026-12-10T11:02:31+00:00")
    assert len(attempts) == 1
    await advance(hass, freezer, "2026-12-10T11:05:32+00:00")
    assert len(attempts) == 2
    assert reloaded.state.last_hourly_email
    assert "hourly" not in reloaded.state.retries
    assert count_in(reloaded.state.hours) == 0
    assert count_in(reloaded.state.days) == 21


async def test_options_update_reloads_once_and_preserves_pending_counts(hass, freezer):
    entry, monitor = await setup_monitor(hass)
    await write_errors(hass, 1)
    hass.config_entries.async_update_entry(entry, options={
        "notify_entity": "notify.synthetic_backup", "include_warnings": False,
        "daily_enabled": False,
    })
    await hass.async_block_till_done()
    reloaded = hass.data[DOMAIN][entry.entry_id]
    assert reloaded is not monitor
    assert monitor.started is False
    assert reloaded.notify_entity == "notify.synthetic_backup"
    assert reloaded.daily_enabled is False
    assert count_in(reloaded.state.hours) == 1
    await hass.services.async_call("system_log", "write", {
        "level": "warning", "message": MESSAGE, "logger": "custom_components.synthetic_lifecycle",
    }, blocking=True)
    await write_errors(hass, 1)
    assert count_in(reloaded.state.hours) == 2
    assert count_in(reloaded.state.days) == 2
    assert hass.bus.async_listeners()["system_log_event"] == 1


async def test_missing_internal_event_api_is_a_retryable_setup_failure(hass, monkeypatch):
    from custom_components.log_error_digest.config_flow import DEFAULTS

    assert await async_setup_component(hass, "system_log", {})
    # Simulate the documented unsupported internal API boundary, while keeping
    # Core's actual config-entry setup/retry/cleanup machinery intact.
    monkeypatch.setitem(hass.data, "system_log", object())
    entry = common.MockConfigEntry(domain=DOMAIN, version=2, data={
        **DEFAULTS, "notify_entity": "notify.synthetic_email",
    })
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not hass.data.get(DOMAIN)
    assert not panel_registered(hass)
    assert hass.bus.async_listeners().get("system_log_event", 0) == 0
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_export_uses_actual_websocket_auth_and_is_read_only(hass, hass_ws_client, hass_read_only_user):
    entry, monitor = await setup_monitor(hass)
    await write_errors(hass, 2)
    client = await hass_ws_client(hass)
    request = {"type": DOMAIN + "/analysis_export", "start_date": "2026-12-09", "end_date": "2026-12-10"}
    before = json.dumps(monitor.state.snapshot(), sort_keys=True)
    await client.send_json({"id": 1, **request})
    result = await client.receive_json()
    assert result["success"] is True
    assert result["result"]["schema_version"] == 1
    assert result["result"]["integration"] == DOMAIN
    assert json.dumps(monitor.state.snapshot(), sort_keys=True) == before

    refresh = await hass.auth.async_create_refresh_token(
        hass_read_only_user, client_id="https://synthetic.example.invalid"
    )
    read_client = await hass_ws_client(hass, access_token=hass.auth.async_create_access_token(refresh))
    await read_client.send_json({"id": 1, **request})
    denied = await read_client.receive_json()
    assert denied["success"] is False
    assert denied["error"]["code"] == "unauthorized"
    assert await hass.config_entries.async_unload(entry.entry_id)
    await client.send_json({"id": 2, **request})
    unloaded = await client.receive_json()
    assert unloaded["success"] is False
    assert unloaded["error"]["code"] == "not_ready"
