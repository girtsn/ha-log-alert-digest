# Log Alert Digest v0.3.5

The daily Home Assistant notification now puts individual errors first and combines recurring connection messages into short rows. Tuya Local status refresh codes 901 and 905 share a row with counts by code and the number of distinct device names. Other Tuya faults remain separate.

SMA fetch and timeout messages, FGLair timeouts, UniFi Protect connection messages and registry deprecations show compact breakdowns. Filtered totals remain visible when enabled. Each count represents log entries. Multiple entries can describe one incident.

The daily schedule, hourly email rules, individual signatures, stored counts, notification ID and settings are unchanged. Use the Log Alert Digest panel's JSON download for individual groups or Settings → System → Logs for available tracebacks. The notification and JSON export also redact WebSocket URLs. Check diagnostic files before sharing them.

Back up Home Assistant, update through HACS and restart. Keep your current integration entry. The next daily notification uses the new layout. No YAML or storage migration is needed from v0.3.4. To restore the previous layout, reinstall v0.3.4 and restart.
