# Version 11.19.07 — 30-bar swing high/low final direction

## Direction policy

- The final KOR/USA ETF direction is selected from the latest **30 completed KIS 1-minute bars**.
- Local swing highs and lows are confirmed only after two completed bars have closed to the right of each candidate pivot.
- The latest two confirmed swing highs and the latest two confirmed swing lows are compared:
  - HH + HL selects BULLISH.
  - LH + LL selects BEARISH.
  - Mixed/equal structure holds the saved direction; without a saved direction, the result remains NEUTRAL.
- After initialization, an opposite 30-bar structure must be present on two distinct completed 1-minute bars before the final direction changes. Repeated polling of the same bar does not advance confirmation.
- The 20-bar watcher remains a separate observation-only early warning. It cannot change the 30-bar final direction, selected ETF, reversal counter, or orders.

## Upgrade compatibility and integration

- The previous saved 40-bar final direction is migrated to the new 30-bar state so an upgrade does not discard the currently selected side.
- Any pending reversal count from the old 40-bar calculation is cleared. The new 30-bar structure must earn its own two distinct completed-bar confirmations before changing sides.
- The final direction event source is now `SWING30_STRUCTURE_30`; Telegram evidence, operational logs, internal result keys, and tests use the 30-bar naming.
- EMA5/EMA20, 180-bar trend context, and the 20-bar watcher remain diagnostic/observation-only. The 5-minute CHoCH remains an early warning, while a fresh confirmed countertrend BOS remains a risk-only exit and never buys the opposite ETF.
- Verified single-position switching, manual-position protection, AUTO/session controls, stop-loss handling, order/fill verification, daily risk limits, and the whipsaw circuit breaker remain unchanged.

## Regression coverage

- Confirm that 29 completed bars remain in warmup and 30 completed bars make the 30-bar structure window ready.
- Verify that final direction is sourced from the 30-bar HH/HL or LH/LL structure, not raw EMA5/EMA20 crosses.
- Verify that the separate 20-bar watcher remains observation-only and that the README version matches `server.py`.

## Version

- `server.py`: `VERSION = "11.19.07"`
- README current source version: `11.19.07`
