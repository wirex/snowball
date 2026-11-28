# SnowBall 11.28.12

## SPLIT final buy decision

- Add the single `DECISION` field alongside the existing `BUY_DECISION` readiness stage.
- Daily criteria and complete supporting data must pass before an intraday entry can be considered.
- During US regular hours, require a completed 5-minute candle to retest the applicable stage price (BUY1 breakout level, BUY2 EMA20, or BUY3 SMA50), close back above that level, and close above regular-session VWAP.
- Ignore incomplete 1-minute/5-minute candles and refuse to calculate VWAP when the current process lacks data from the 09:30 New York open.
- Record `DECISION=BUY` once per ticker per NY trading date. Otherwise the cell remains `WAIT` or `BLOCK`.
- This decision monitor is observation-only: it does not submit or modify orders.

## Validation

- Added unit coverage for the separate decision field, incomplete-data/risk blocks, and the completed 5-minute retest/VWAP reclaim condition.
- GitHub Actions status should be checked independently; code commits are not proof that CI passed.
