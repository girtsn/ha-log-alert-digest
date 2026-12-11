# Log Alert Digest

Home Assistant custom integration for grouped ERROR/WARNING log alerts, rate limiting, restart persistence and a single updating persistent notification.

[Releases](https://github.com/girtsn/ha-log-alert-digest/releases) · [Issues](https://github.com/girtsn/ha-log-alert-digest/issues)

## Behaviour

- **Daily (04:00 HA local time by default)** sends one compact Home Assistant notification for the preceding local 04:00–04:00 period. It reports unfiltered error and warning totals, plus filtered category counts by default. Filtered-only days still get a summary when enabled. Empty days stay quiet. There is no daily email.
- The daily display combines known Tuya Local 901/905 status refresh failures across source lines and levels, with counts per code. It shows a single device name or the number of distinct names. Renames and duplicate names can affect that number. It also summarizes specific SMA fetch and timeout messages, FGLair update and refresh timeouts, UniFi Protect connection events and device registry deprecations. Counts measure log entries, not outages or unique physical failures. A restoration count does not establish current connectivity.
- Other messages retain separate rows with shortened text. Source lines and lengthy URLs are omitted. Use **Log Alert Digest → Download JSON** as an administrator for the retained signature breakdown, and **Settings → System → Logs** for available tracebacks. Display grouping leaves stored signatures and hourly email eligibility unchanged.
- **Hourly:** one email for a completed clock hour, only for distinct actionable messages occurring more than 20 times in that hour (configurable), with a six-hour cooldown per successfully emailed signature. A different qualifying signature can still trigger the next hourly email. No HA notification for hourly digests. No email if no eligible signature exceeds the threshold.
- Hourly delivery never resets daily counts. Both channels are independently retryable and persisted. A 30-second correlation grace period applies before delivery. DST days can be 23 or 25 hours.
- Duplicate entries use the existing logger/source/message/final-exception signature. The bounded overflow group is explicitly labelled and is not escalated as an individual hourly fault.
- **Known noise categories** include routine untested-custom-integration notices and 10-second slow updates for `climate.fjac_*` entities. Count-only categories cover exact Fujitsu/FGLair automatic retry warnings for attempts 1 and 2 of 3 (with the observed FGLairBaseException, leaving exhausted retries and other failures actionable), plus Ayla property, device-list and sign-in timeouts, property HTTP 500 errors, and the matching `climate.fjac_*` update exception only when it follows one of those cloud failures within 30 seconds. Exact Fujitsu/Ayla `devices.json` DNS resolver timeouts are tracked separately and included in a daily summary after 24 hours, because they may indicate a recurring local or upstream DNS problem. A correlated `climate.fjac_*` update failure still counts as known fallout. They also cover the three FGLair `FujitsuClimate` temperature deprecations, the Withings port 443 webhook warning, same-identity replacements for seven known SMA sensors, and the Zeroconf `Errno 1` warning on the IPv6 mDNS wildcard socket (`[::]:5353`).
- All existing exact filters and correlation rules remain active. Filtered messages are never eligible for hourly email; their counts remain local and may appear in the daily digest.
- Storage is local, restart-persistent, with up to 200 tracked signature groups and 30-day retention. Missed daily windows are combined into one notification with period labels; qualifying missed hourly windows are retried separately. Old pending totals are shown separately in the first daily digest because their exact historical windows cannot be reconstructed.
- Home Assistant notification ID: `log_error_digest_summary`. This is the HA notification bell, not a mobile push service. No standalone filtered alerts or immediate error alerts.

## Install with HACS / Marketplace

1. Add `https://github.com/girtsn/ha-log-alert-digest` as a custom **Integration** repository in HACS / Marketplace.
2. Install the **latest published GitHub Release** (not a commit snapshot) and restart Home Assistant.
3. Open **Settings → Devices & services → Add integration → Log Alert Digest**.
4. Review the suggested email `notify.*` entity, daily time and hourly threshold. Save.

That's it. No `configuration.yaml` changes, `system_log: fire_event: true`, or manual notification automation are required. The integration switches the already-loaded Home Assistant System Log's event output on at runtime, and restores the previous state when unloaded.

**Compatibility note:** This uses Home Assistant's internal `system_log` handler `fire_event` attribute. The integration explicitly detects when the attribute is unavailable instead of silently missing errors. This API is not officially guaranteed stable by Home Assistant, so future Home Assistant upgrades may require an adaptation.

For manual installation, copy `custom_components/log_error_digest/` into `/config/custom_components/log_error_digest/`, restart, then add the integration through the UI.

## Configure and test

Use **Settings → Devices & services → Log Alert Digest → Configure** to change:

- Hourly email target and title prefix.
- Daily notification enable, local time (04:00), and inclusion of filtered category counts.
- Hourly email and its threshold. The default is 20, so 21 or more occurrences of the same message qualify. The repeat cooldown defaults to 6 hours per signature. Set it to 0 to disable the cooldown.
- Whether WARNING events are monitored.

On upgrade to v0.3.4, a saved threshold of 10 becomes 20 once, including an explicitly saved 10. Older entries that still use the original default of 5 also move to 20. A custom 5 set on v0.3.2 or v0.3.3 stays at 5. You can choose any supported threshold after upgrading.

To test the default, invoke **Developer Tools → Actions → system_log.write** with level `error` and the same distinctive non-sensitive message 21 times during one clock hour. The email is due after that hour closes if the signature is not in cooldown. The daily HA notification contains all 21 occurrences regardless of email delivery.

Use **Settings → System → Logs** for complete tracebacks and Home Assistant's own repeat counts. Errors occurring before setup or while HA is stopped cannot be reconstructed.

## Upgrading from v0.1.0 (YAML)

Existing `log_error_digest:` YAML settings are **automatically imported once** into a Home Assistant config entry when you restart after updating. Existing notification target, prefix and warning preference are preserved. Legacy delay/cooldown settings are superseded by the new schedule. After confirming the integration appears in **Settings → Devices & services**, remove the obsolete `log_error_digest:` YAML block; it is no longer required.

If you previously added `system_log: fire_event: true`, you may remove that setting too (or retain it if other automations need system-log events). If `system_log:` has other settings, keep those.

Never configure the same monitor both by an old manual automation and the new integration; the new integration provides its own deduplication and cooldown.

## Development and releases

~~~bash
python -m compileall -q custom_components tests
python -m unittest discover -s tests -p 'test_*.py' -v
~~~

Each push to `main` runs automated validation. On success for the current commit, the release workflow publishes a **GitHub Release tagged `vX.Y.Z`**, matching the version in `custom_components/log_error_digest/manifest.json` and `RELEASE_NOTES_X.Y.Z.md`. HACS displays this published version, not a commit ID.

Runtime/distribution changes require a new version and matching validated release.
Documentation/test-only changes with identical installable files and HACS metadata
do not require an artificial integration upgrade; see [development guidance](docs/development.md).

The existing validation workflow also runs actual Home Assistant lifecycle
cases on the declared minimum (2025.11.3), recent Core 2026.11.0 and current Core
2026.12.1. It checks native System Log events, unload/reload cleanup, private
on-disk persistence, timer-driven notifications, retry/cooldown and websocket
permissions. The synthetic notifier confirms HA service acceptance, not email
receipt. Tests do not contact household devices or use a household configuration.
