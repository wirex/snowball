# SnowBall 11.21.01 — two completed-bar EMA direction confirmation

## Changed

- BULLISH/BEARISH direction changes require two consecutive, distinct completed 1-minute candles whose calculated EMA20 angles both pass the same strict +/-2.5-degree threshold.
- The first qualifying bar records a pending direction (1/2) and keeps the currently published direction.
- The second consecutive qualifying bar confirms and publishes the new direction.
- Reprocessing the same completed bar cannot increase the confirmation count.
- A NEUTRAL bar clears a pending directional candidate immediately. A different directional candidate restarts the count at 1/2.
- The pending candidate, count, current direction, and last processed bar key are persisted and restored on restart. A pending count does not carry across a new market date.
- Confirmation state is market-specific and survives USA session changes.

## Unchanged

- EMA20 period, 1-minute completed-candle interval, five-bar slope lookback, +/-2.5-degree directional thresholds, and USA REGULAR same-date PREMARKET warm-up.
- Neutral/target retention, order execution, switching verification, stop-loss, whipsaw, and risk controls.

## Version

- `server.py`: `VERSION = "11.21.01"`
