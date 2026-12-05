# Log Alert Digest v0.3.2

- Hourly email threshold raised to more than 10 occurrences per distinct actionable signature.
- Six-hour repeat cooldown per successfully emailed signature (configurable; 0 disables).
- New qualifying signatures are not blocked by another signature's cooldown.
- Restart-persistent cooldown; failed emails do not start it. Cooldown begins with successful deliveries after upgrading.
- Existing threshold 5 is migrated once to 10; other custom thresholds remain unchanged.
- Daily 04:00 notification, filtered counts, history, JSON export and filtering rules are unchanged.
