# Log Alert Digest v0.3.3

- Fix unloading and options reload: let Home Assistant run the registered
  cleanup callbacks. The previous call to an unavailable ConfigEntry method
  interrupted saving pending counts and restoring the prior System Log setting.
- Preserve the declared Core 2025.11.3 minimum with a compatible panel-presence
  query; recent/current Core use the current frontend API.
- Add actual Core config-entry, native System Log, timer, private on-disk Store,
  reload, notification/retry/cooldown and websocket authorization regressions.
  These now gate the existing release validation on Core 2025.11.3, 2026.11.0
  and 2026.12.1 using exactly matched fixtures. Empty/skipped/xfail suites fail.

The 04:00 daily notification, strict hourly threshold, per-signature cooldown,
filtering, existing counters/history, storage format, entry identity and admin
requirements are preserved. No new runtime dependency or manual YAML is needed.
Update through HACS and restart Home Assistant, keeping the existing entry and
local storage. No historical measurements or equipment settings are changed.

Validation uses synthetic messages and temporary storage. It verifies Home
Assistant service acceptance, not email receipt or the household installation.
It does not constitute a full HA process restart, hardware or Recorder test.
