# Log Alert Digest v0.3.1 — local reporting history and JSON export

- Retain completed daily and hourly reporting windows for up to 30 days, subject to a 20,000 completed signature-row cap. Delivery and pending queues remain independent. Archive starts at upgrade; old removed windows cannot be reconstructed.
- New admin-only Log Alert Digest sidebar with reporting-date selector, period review and local JSON download. Includes actionable signature counts, filtered daily categories, delivery states and bounded coverage metadata.
- Date-based filenames and preparation/initiation/failure feedback. Best-effort redaction of log text; review before external sharing. No change to daily or hourly notification scheduling or external API calls.
- Existing release-gating tests plus frontend syntax validation. Live HA verification required.
