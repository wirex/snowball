# Version 11.19.12 — Observation-only FVG and entry-quality metrics

## Changes

- Preserve the existing 30 x 5-minute ordered BOS as the sole final direction authority.
- Add 5-minute volume to completed candle records.
- Detect the latest active direction-aligned 3-candle FVG within the latest 30 completed 5-minute candles:
  - Bullish FVG: first candle high is below the third candle low, with a bullish middle candle.
  - Bearish FVG: first candle low is above the third candle high, with a bearish middle candle.
  - Minimum gap size: 0.02%.
  - Report WAIT_RETEST, IN_ZONE, or RETESTED_HOLD; a close beyond the far edge invalidates the zone.
- Compare the latest completed 5-minute volume with the previous 20 contiguous completed 5-minute candles. Report ELEVATED at 1.5x and SURGE at 2.0x.
- Observe liquidity sweeps against the previous 20 contiguous completed 5-minute candles. A sweep requires a wick beyond the prior range and a close back inside it.
- Calculate ATR14 and the BOS close distance from the break level in ATR units for later performance comparison.
- Emit one [SWING ENTRY OBSERVATION] server-log record per unique completed 5-minute candle. Non-contiguous or incomplete samples are reported as insufficient.

## Execution and direction safety

- FVG, relative volume, liquidity sweep, and ATR values are observation-only.
- They do not modify BOS confirmation, final direction, ETF selection, Telegram trade signals, Google Sheets decision history, entry permissions, order submission, exits, stops, session gates, or risk controls.
- The fixed BOS close buffer remains unchanged. ATR is measured for comparison only.
- No Order Block detection or Order Block-based trading rule was added.

## Tests

- Added tests/test_swing_entry_observations.py for bullish/bearish FVG detection, retest status, invalidation, relative volume, liquidity sweep, ATR, incomplete data, and neutral-direction handling.

## Version

- server.py: VERSION = 11.19.12
- README current source version: 11.19.12
