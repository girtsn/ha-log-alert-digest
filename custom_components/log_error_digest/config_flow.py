"""UI configuration for the standalone Log Alert Digest integration.

Matches the notification target discovery and options-flow pattern used by
Device Availability Digest. Configuration is stored in a Home Assistant
ConfigEntry, not in YAML or the public repository.
"""
from __future__ import annotations

from typing import Any
import re

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback

from .notification_settings import DEFAULT_HOURLY_THRESHOLD, DEFAULT_HOURLY_REPEAT_HOURS

DOMAIN = "log_error_digest"
DEFAULTS = {
    "notify_entity": "",
    "email_subject_prefix": "[HASS]",
    "daily_enabled": True,
    "daily_time": "04:00",
    "include_filtered": True,
    "hourly_enabled": True,
    "hourly_threshold": DEFAULT_HOURLY_THRESHOLD,
    "hourly_repeat_hours": DEFAULT_HOURLY_REPEAT_HOURS,
    "include_warnings": True,
}


def discover_defaults(hass: HomeAssistant) -> dict[str, Any]:
    """Prefill email notifier as Device Availability Digest does."""
    candidates = sorted(
        state.entity_id for state in hass.states.async_all()
        if state.entity_id.startswith("notify.")
    )
    email = next((eid for eid in candidates if "email" in eid.lower()), None)
    return {**DEFAULTS, "notify_entity": email or (candidates[0] if candidates else "")}


def _schema(values: dict[str, Any]) -> vol.Schema:
    return vol.Schema({
        vol.Required("notify_entity", default=values.get("notify_entity", "")): str,
        vol.Required(
            "email_subject_prefix",
            default=values.get("email_subject_prefix", "[HASS]"),
        ): vol.All(str, vol.Length(max=80)),
        vol.Required("daily_enabled", default=values.get("daily_enabled", True)): bool,
        vol.Required("daily_time", default=values.get("daily_time", "04:00")): str,
        vol.Required("include_filtered", default=values.get("include_filtered", True)): bool,
        vol.Required("hourly_enabled", default=values.get("hourly_enabled", True)): bool,
        vol.Required("hourly_threshold", default=values.get("hourly_threshold", DEFAULT_HOURLY_THRESHOLD)): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=10000)
        ),
        vol.Required("hourly_repeat_hours", default=values.get("hourly_repeat_hours", DEFAULT_HOURLY_REPEAT_HOURS)): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=168)
        ),
        vol.Required("include_warnings", default=values.get("include_warnings", True)): bool,
    })


def _validate(values: dict[str, Any]) -> dict[str, str]:
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", str(values.get("daily_time", "04:00"))):
        return {"daily_time": "invalid_time"}
    if values.get("hourly_enabled", True) and not str(values.get("notify_entity", "")).startswith("notify."):
        return {"notify_entity": "invalid_notify"}
    return {}


class LogErrorDigestConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Allow a single instance, with detected email notification defaults."""

    VERSION = 2
    MINOR_VERSION = 2

    async def async_step_user(self, user_input: dict | None = None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        defaults = discover_defaults(self.hass)
        if user_input is not None:
            if errors := _validate(user_input):
                return self.async_show_form(
                    step_id="user", data_schema=_schema({**defaults, **user_input}),
                    errors=errors,
                )
            return self.async_create_entry(title="Log Alert Digest", data=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema(defaults))

    async def async_step_import(self, user_input: dict):
        """Import settings from v0.1.0 configuration.yaml exactly once."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if errors := _validate(user_input):
            return self.async_abort(reason="invalid_notify")
        return self.async_create_entry(
            title="Log Alert Digest", data={**DEFAULTS, **user_input}
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return LogErrorDigestOptionsFlow()


class LogErrorDigestOptionsFlow(config_entries.OptionsFlow):
    """Edit email target and digest settings in the Configure UI."""

    async def async_step_init(self, user_input: dict | None = None):
        values = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            if errors := _validate(user_input):
                return self.async_show_form(
                    step_id="init", data_schema=_schema({**values, **user_input}),
                    errors=errors,
                )
            return self.async_create_entry(data={key: user_input[key] for key in DEFAULTS if key in user_input})
        return self.async_show_form(step_id="init", data_schema=_schema(values))
