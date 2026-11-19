# Version 11.20.01 — Consecutive whipsaw exponential cooldown

## Changes

- The first rapid reversal starts a 180-second wait for new automatic BUY orders.
- A further whipsaw during the active wait doubles the delay exponentially: 180, 360, 720 seconds, and so on.
- The maximum wait stage is taken from the live `MAX_DAILY_TRADES` setting; the previous hard-coded two-whipsaw shutdown threshold is removed.
- If no new direction change occurs for one full base-wait interval, the sequence normalizes. The next whipsaw starts again at stage one.
- A whipsaw outside the active consecutive sequence also starts at stage one.
- Only new automatic BUY orders are delayed. SELL, stop-loss, and risk-liquidation paths are unchanged.
- Each market's whipsaw wait state is saved and restored for the current session.

## Regression coverage

- First rapid reversal starts at the base wait.
- Consecutive reversals increase the wait exponentially.
- A normalized or non-consecutive sequence restarts at stage one.
- The stage cap follows `MAX_DAILY_TRADES`, not a fixed count.
- Existing KST conversion, duplicate-bar protection, and session-reset behavior remain covered.

## Version

- `server.py`: `VERSION = "11.20.01"`
- README current source version: `11.20.01`
