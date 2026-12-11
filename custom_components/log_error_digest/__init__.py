"""Restart-safe ERROR/WARNING digests with Home Assistant UI configuration.

The system_log handler is switched to emit system_log_event messages for
this integration's lifetime, without requiring configuration.yaml changes.
"""
from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta
import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.exceptions import ConfigEntryNotReady

from .event_source import enable_system_log_events, restore_system_log_events
from .model import utcnow
from .notification_settings import migrate_settings, DEFAULT_HOURLY_THRESHOLD, DEFAULT_HOURLY_REPEAT_HOURS
from .schedule import ScheduledState, daily_message, hourly_message
from .export_api import async_setup_export, async_register_export_panel, async_remove_export_panel

DOMAIN = "log_error_digest"
LOGGER = logging.getLogger(__name__)

# Support old 0.1.0 YAML configurations by importing their settings into a
# config entry once. New installations are fully UI configured.
_LEGACY_SCHEMA = vol.Schema({
    vol.Required("notify_entity"): cv.entity_id,
    vol.Optional("initial_minutes", default=2): vol.All(vol.Coerce(int), vol.Range(min=1, max=60)),
    vol.Optional("cooldown_minutes", default=60): vol.All(vol.Coerce(int), vol.Range(min=1, max=1440)),
    vol.Optional("repeat_hours", default=24): vol.All(vol.Coerce(int), vol.Range(min=1, max=720)),
    vol.Optional("include_warnings", default=True): cv.boolean,
    vol.Optional("warning_digest_hours", default=24): vol.All(vol.Coerce(int), vol.Range(min=1, max=168)),
    vol.Optional("email_subject_prefix", default="[HASS]"): str,
})
CONFIG_SCHEMA = vol.Schema({vol.Optional(DOMAIN): _LEGACY_SCHEMA}, extra=vol.ALLOW_EXTRA)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the domain and migrate legacy YAML options when present."""
    await async_setup_export(hass)
    if legacy := config.get(DOMAIN):
        await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "import"}, data=legacy
        )
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Upgrade the previous default once, preserving other chosen settings."""
    if entry.version > 2:
        return False
    if (entry.version, entry.minor_version) < (2, 2):
        data, options = migrate_settings(entry.data, entry.options, version=entry.version)
        hass.config_entries.async_update_entry(
            entry, data=data, options=options, version=2, minor_version=2
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Start one UI-managed log monitor; enable System Log events at runtime."""
    options = {**entry.data, **entry.options}
    monitor = LogErrorDigest(hass, options)
    await monitor.load()

    try:
        handler, previous = enable_system_log_events(hass)
    except RuntimeError as exc:
        raise ConfigEntryNotReady(str(exc)) from exc
    monitor._system_log_handler = handler
    monitor._previous_fire_event = previous
    monitor.started = True
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = monitor

    @callback
    def on_error(event: Event) -> None:
        if monitor.started:
            monitor.observe(event)

    @callback
    def on_timer(_: datetime) -> None:
        if monitor.started:
            hass.async_create_task(monitor.tick())

    @callback
    def on_stop(_: Event) -> None:
        if monitor.started:
            hass.async_create_task(monitor.persist())

    entry.async_on_unload(hass.bus.async_listen("system_log_event", on_error))
    entry.async_on_unload(
        async_track_time_interval(hass, on_timer, timedelta(seconds=30))
    )
    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, on_stop))
    entry.async_on_unload(entry.add_update_listener(async_update_options))
    await async_register_export_panel(hass)
    return True


async def async_update_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply changes from the Configure/Options UI."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Detach listeners and restore the initial System Log event setting."""
    monitor = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    async_remove_export_panel(hass)
    if monitor:
        monitor.started = False
    # Core runs the registered async_on_unload callbacks after we return.
    if monitor:
        await monitor.persist()
        restore_system_log_events(
            hass, monitor._system_log_handler, monitor._previous_fire_event
        )
    return True


class LogErrorDigest:
    """Collect quickly; save/deliver from a serialized 30-second timer."""

    def __init__(self, hass: HomeAssistant, options: dict) -> None:
        self.hass = hass
        self.notify_entity = options["notify_entity"]
        self.prefix = options["email_subject_prefix"].strip()
        self.daily_enabled = options.get("daily_enabled", True)
        self.daily_time = options.get("daily_time", "04:00")
        self.include_filtered = options.get("include_filtered", True)
        self.hourly_enabled = options.get("hourly_enabled", True)
        self.hourly_threshold = options.get("hourly_threshold", DEFAULT_HOURLY_THRESHOLD)
        self.hourly_repeat_hours = options.get("hourly_repeat_hours", DEFAULT_HOURLY_REPEAT_HOURS)
        self.include_warnings = options.get("include_warnings", True)
        self.store = Store(hass, 1, DOMAIN, private=True, atomic_writes=True)
        self.state = ScheduledState(None, hass.config.time_zone, self.daily_time)
        self.lock = asyncio.Lock()

    async def load(self) -> None:
        self.state = ScheduledState(await self.store.async_load(), self.hass.config.time_zone, self.daily_time)

    def observe(self, event: Event) -> None:
        # Synchronous in-memory counting is deliberate: 9,000 identical log
        # events must not create 9,000 file writes or background tasks.
        if event.data.get("level") == "WARNING" and not self.include_warnings:
            return
        self.state.observe(event.data, utcnow())

    async def persist(self) -> None:
        async with self.lock:
            if self.state.dirty:
                revision = self.state.revision
                await self.store.async_save(deepcopy(self.state.snapshot()))
                if self.state.revision == revision:
                    self.state.dirty = False

    async def tick(self) -> None:
        async with self.lock:
            now = utcnow()
            self.state.prune(now)
            # Save before delivery so a restart preserves even a failed attempt.
            if self.state.dirty:
                revision = self.state.revision
                await self.store.async_save(deepcopy(self.state.snapshot()))
                if self.state.revision == revision:
                    self.state.dirty = False

            daily = self.state.due("daily", now)
            if daily:
                batch = deepcopy(daily)
                message = daily_message([bucket for _, bucket in batch], self.state.zone, self.include_filtered)
                try:
                    if self.daily_enabled and message:
                        await self.hass.services.async_call(
                            "persistent_notification", "create",
                            {"title": f"{self.prefix} Daily Log Digest".strip(),
                             "message": message,
                             "notification_id": "log_error_digest_summary"},
                            blocking=True,
                        )
                except Exception:
                    LOGGER.warning("Daily log digest delivery failed; retrying in 5 minutes", exc_info=True)
                    self.state.failed("daily", now)
                else:
                    for key, _ in batch:
                        self.state.finish_day(key, "disabled" if not self.daily_enabled else "accepted" if message else "empty")

            # A failed daily delivery must not block email, and vice versa.
            for key, bucket in self.state.due("hourly", now):
                qualifying = self.state.escalated(bucket, self.hourly_threshold)
                groups = self.state.hourly_eligible(
                    bucket, self.hourly_threshold, utcnow(), self.hourly_repeat_hours
                )
                if not self.hourly_enabled or not groups:
                    delivery = ("disabled" if not self.hourly_enabled
                                else "cooldown_suppressed" if qualifying else "below_threshold")
                    self.state.finish_hour(key, delivery)
                    continue
                try:
                    await self.hass.services.async_call(
                        "notify", "send_message",
                        {"title": f"{self.prefix} Hourly Log Digest".strip(),
                         "message": hourly_message(bucket, groups, self.state.zone)},
                        target={"entity_id": self.notify_entity},
                        blocking=True,
                    )
                except Exception:
                    LOGGER.warning("Hourly log digest delivery failed; retrying in 5 minutes", exc_info=True)
                    self.state.failed("hourly", now)
                else:
                    self.state.mark_hourly_sent(groups, utcnow())
                    self.state.finish_hour(key, "accepted")
                # One email per tick even after downtime; older windows drain first.
                break

            if self.state.dirty:
                revision = self.state.revision
                await self.store.async_save(deepcopy(self.state.snapshot()))
                if self.state.revision == revision:
                    self.state.dirty = False
