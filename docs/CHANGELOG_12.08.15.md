# SnowBall 12.08.15

## USA 5-minute HH/HL + BOS/CHoCH structure observer

- Preserve the existing confirmed swing-pivot classification: HH/HL for bullish structure and LH/LL for bearish structure.
- Add explicit 5-minute BOS detection when a completed candle closes beyond the latest already-confirmed swing high or swing low. Wick-only crossings do not qualify.
- A normal break requires a minimum 0.15 ATR move with at least 1.20x relative volume and a hold on the next contiguous completed 5-minute candle. When volume is unavailable, require at least 0.35 ATR and the same next-bar hold.
- A strong break can confirm on its completed candle when the close clears the level by at least 0.40 ATR and relative volume is at least 2.00x.
- Classify a break in the same direction as the current HH/HL or LH/LL bias as BOS; classify a break against that bias as CHoCH.
- Send observation-only BOS/CHoCH alerts for QQQ and SOXX to Telegram and the TRADING worksheet. Failed channel deliveries remain queued briefly and retry without duplicating the successful channel.
- Record these rows as `BOS_CHOCH_WATCH_5M`. They do not change Decision Engine direction, trade timing confirmation, AUTO state, or KIS orders.

## USA timing alert wording

- Clarify that QQQ/SOXX must share a completed 5-minute bucket while VIXY may lag by one completed bucket.

## Startup syntax repair

- Fix the invalid conditional expression in `server.py` USA session range display so the server can start.
- Synchronize source versions in `server.py`, `decision_engine.py`, and `forecast_engine.py` to `12.08.15`.

## Tests

- Add regression tests for HH/HL retention, strong BOS, normal next-bar confirmation, wick-only rejection, CHoCH classification, and Telegram/worksheet delivery retry.
- The local Desktop Commander device was offline during this change, so runtime tests were not executed here. GitHub Actions on the repository have recently failed before actual test steps; do not treat that as a passing test run.
