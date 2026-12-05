# Log Alert Digest v0.3.0

- Daily HA notification at 04:00 local time with all actionable groups and counts, including filtered-category counts by default.
- Hourly email only for unfiltered signatures exceeding five occurrences in the completed clock hour.
- Independent persisted daily and hourly counters, retries and DST-aware local daily windows; all existing filtering rules retained.
- Existing email target, title prefix and warning preference retained. Old cooldowns and delays are no longer used.
- Legacy unreported counts appear separately at the first daily cutoff, not as invented hourly or daily history.
- No immediate alerts, hourly HA notification, daily email or empty digests.
