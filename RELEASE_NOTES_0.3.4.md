# Log Alert Digest v0.3.4

The default hourly email threshold rises from 10 to 20. Exactly 20 occurrences
of one unfiltered message in a local clock hour stay quiet. From 21 onward,
that message qualifies after the hour closes, subject to the existing cooldown.
Different messages still count separately.

On upgrade, a saved threshold of 10 moves to 20 once, even if set manually.
Older installations still using the original default of 5 also move to 20.
A custom 5 set on v0.3.2 or v0.3.3 and other custom thresholds are preserved.
You can set the threshold back to 10 under **Log Alert Digest → Configure**.
The daily 04:00 summary, filtering, six-hour default cooldown, retries and
stored history are unchanged.

Back up Home Assistant, update through HACS and restart. Keep the existing
entry and storage. No YAML changes are needed. To restore the old behaviour,
set the threshold to 10. If reverting to v0.3.3, the saved value remains
in effect after restart.
