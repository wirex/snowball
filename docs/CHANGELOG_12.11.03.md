# SnowBall 12.11.03 — USA cycle-wide SOXL pivot history

## Changes
- Accumulate confirmed SOXL 1-minute pivot highs and lows for the active USA trading cycle.
- Compare the latest two accumulated highs and lows instead of limiting structure detection to a rolling 15-bar window.
- Persist pivot history in the V2 state snapshot and restore it after process restart and KST date rollover.
- Read up to 1,600 completed SOXL 1-minute bars to rebuild current-cycle history when available.
- Update Decision Engine status and Telegram wording to describe cycle-wide accumulated pivots.

## Direction rules
- HH + HL = BULLISH.
- LH + LL = BEARISH.
- Mixed, equal, or insufficient pivots = WAIT.
- Six-ETF scores remain reference-only and do not affect official USA direction.

## Safety preserved
- Completed 1-minute bars and the existing strict 2-left/1-right pivot confirmation remain required.
- No forced BULLISH/BEARISH fallback is introduced.
- AUTO, session, balance verification, pending-order protection, duplicate-order protection, broker reconciliation, and risk guards are unchanged.
- No broker orders are submitted by pivot-history collection.

## Validation
- Regression tests updated for accumulated pivots, rolling-window deduplication, and runtime persistence.
- Automated test execution and GitHub Actions status are pending PR validation.
- No live broker orders were submitted.

## Version
- `server.py`: `VERSION = "12.11.03"`
- `decision_engine.py`: `VERSION = "12.11.03"`
- `forecast_engine.py`: `VERSION = "12.11.03"`
