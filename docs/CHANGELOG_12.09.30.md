# 12.09.30 — USA confirmed-direction persistence

## Cause
- The USA restart snapshot writer persisted every `READY` SOXX structure direction immediately.
- That was looser than the USA direction confirmation policy, which requires reference consensus of at least 60% and two distinct consecutive completed 5-minute buckets.
- A saved low-consensus value (the reported BEARISH snapshot showed 51%) could therefore be restored on restart even though it had not passed the direction confirmation gate.

## Fix
- Persist a USA direction only after the same SOXX structure direction qualifies on two distinct consecutive completed 5-minute buckets and has at least 60% reference consensus.
- Do not count repeated evaluations inside the same 5-minute bucket as new confirmation.
- Reset the pending candidate on an unqualified new bucket or a direction change.
- Reject pre-12.09.30 saved USA direction entries that lack the confirmation count/bucket metadata or are below the 60% threshold.
- Label any valid restored direction as the **last confirmed direction**, while explicitly stating that the current direction is being rechecked from new completed bars.
- Exclude composite ETF direction from the official USA startup direction. SOXX structure remains authoritative.

## Version
- `server.py`: `VERSION = "12.09.30"`
- `decision_engine.py`: `VERSION = "12.09.30"`
- `forecast_engine.py`: `VERSION = "12.09.30"`

## Tests
- Low consensus does not persist BEARISH.
- Two consecutive distinct 5-minute buckets are required.
- A direction reversal requires two new consecutive buckets.
- An old low-confidence saved BEARISH is rejected on restart.
- A valid saved direction is shown as historical last-confirmed state, not current live direction.
