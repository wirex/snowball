# SnowBall 11.21.02 — EMA20 direction source moved to completed 5-minute candles

## Changed

- KOR REGULAR and all USA sessions (REGULAR, AFTER, DAY, PREMARKET) now use EMA20 calculated from exact completed 5-minute candles.
- Existing 1-minute observations remain the raw data source; five consecutive minute observations are grouped into a 5-minute candle, and incomplete buckets are rejected.
- The EMA20 period, five-candle slope lookback, percentage-slope angle formula `atan(slope_pct / 5)`, and strict +/-2.5-degree direction thresholds are unchanged.
- Direction changes still require two consecutive, distinct completed candles. The confirmation unit is now a completed 5-minute candle, not a 1-minute candle.
- Pending 1-minute confirmation state is discarded during the engine-timeframe migration while the last published direction is preserved.
- Cached display angles are reused only when produced by the same EMA/timeframe engine, preventing an old 1-minute angle from appearing as a 5-minute reading.

## Unchanged

- USA REGULAR continues to use same-date PREMARKET history as EMA warm-up.
- NEUTRAL handling, remembered ETF target, sell-before-buy verification, manual-position protection, AUTO/session controls, whipsaw limits, stop-loss, order retries, and risk exits remain unchanged.
- The separate 5-minute BOS/CHoCH observer remains risk-management-only and does not select direction.

## Version

- `server.py`: `VERSION = "11.21.02"`
