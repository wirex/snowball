# SnowBall 11.20.23 — Smart Money Flow observation

## Added

- Added `smart_money_flow.py` as an independent, observation-only early-warning detector.
- Observes SOXL/SOXS during the USA DAY session only.
- Reuses fresh KIS REST quote snapshots already requested by Snowball; no new polling loop or additional REST request is introduced.
- Compares the latest 30-second cumulative-volume increase with the preceding observed baseline (up to 180 seconds).
- Estimates directional pressure using price upticks/downticks. Unchanged-price volume remains unclassified.
- Requires two consecutive qualifying checks and applies a 90-second same-event alert cooldown.
- Sends a separate `[FLOW WATCH]` Telegram alert for buy pressure, sell pressure, possible absorption, or a volume surge with unclear direction.

## Safety and limitations

- FLOW does not modify EMA20, QUANT direction, entry filters, positions, or orders.
- This first version uses REST quote snapshots, not every trade print or Level-2 order-book updates. The estimated trade direction is not proof of aggressive institutional buying/selling or hidden orders.
- The detector waits for its rolling baseline to warm up after startup.

## Validation

- Added unit coverage for session gating, initial state, stale snapshots, cumulative-volume resets, and a synthetic bullish flow sequence.
- Updated version assertions in the existing source-version regression tests.

## Version

- `server.py`: `VERSION = "11.20.23"`
