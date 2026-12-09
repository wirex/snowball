# 12.09.29 — SOXX live crossing close outcomes

- Keep every live HH/HL/LH/LL crossing pending until the next completed 1-minute candle.
- Send a distinct confirmation when the candle closes beyond the crossed level.
- Send an explicit failure confirmation when the candle closes back across the level.
- Continue to detect completed-candle crossings if the live quote sampler did not observe the intrabar cross.
- Re-seed the live-price baseline after quote gaps over 8 seconds to avoid reporting missed movement as a fresh live event.
- Observer remains isolated from official direction, Decision Engine scores, SOXL/SOXS order flow, risk/session gates, and TRADING worksheet logging.

## Version
- `server.py`: `VERSION = "12.09.29"`
- `decision_engine.py`: `VERSION = "12.09.29"`
- `forecast_engine.py`: `VERSION = "12.09.29"`
