# SnowBall 11.28.03 — Remove the 53-bar USA SOXX ORB warm-up gate

## Changes

- Replaced `min_15m_bars = 53` with an explicit 20-bar EMA20 minimum.
- From 20 completed 15-minute SOXX candles, direction is determined using close vs EMA20 and EMA20 slope.
- Until 50 completed 15-minute candles are available, EMA50 is treated as unavailable and does not block the EMA20 direction or an otherwise valid ORB setup.
- From 50 completed 15-minute candles, EMA20/EMA50 alignment becomes an additional direction confirmation.
- The ORB entry rules are unchanged: 30-minute NY opening range, completed 5-minute breakout/retest/continuation, RVOL and risk controls.

## Tests added or updated

- 19 completed 15-minute bars remain in initial warm-up WAIT.
- 20, 24 and 49 completed bars can publish EMA20-only direction.
- 50 completed bars activate EMA20/EMA50 confirmation.
- Version guard tests now expect `VERSION = "11.28.03"`.

## Version

- `server.py`: `VERSION = "11.28.03"`.
- Test cases were updated but have not been executed in this environment.
