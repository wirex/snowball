# SnowBall 12.03.05 — Report prior market direction at configured order-window start

## Behavior
- At KOR 10:30 KST and USA 12:00 KST, read the last valid, confirmed Decision Engine direction persisted before evaluating the new start-time sample.
- Send one Telegram status per market and KST calendar date, for BULLISH, BEARISH, or NEUTRAL. When no valid prior result exists, display WAIT/DATA_WAIT rather than fabricating a direction.
- The alert is independent of `/auto`; it is a market-status message and does not submit or authorize orders.
- Run the alert check before the KOR/USA tick scores a new sample, so the opening status represents the preceding state.
- Retry failed Telegram delivery on a later evaluation tick; persist successful daily delivery to prevent duplicates after restarts.
- Keep actual automatic/manual order execution controlled by the same `TRADE_ALLOWED_WINDOWS` table in `trading_time_policy.py`.

## Unchanged
- KOR order window: 10:30~15:20 KST.
- USA order window: 12:00~05:50 the following day KST.
- Post-start direction transitions retain the existing two-distinct-completed-sample confirmation.
- Existing exchange-session, holiday, observation-mode, `/auto`, risk, and order-safety gates remain in force.

## Version
- `server.py`, `decision_engine.py`, and `forecast_engine.py`: `VERSION = "12.03.05"`.

## Tests
- Added regression coverage for pre-start state, start-time boundary, per-day de-duplication, both markets, and notifier execution before new scoring.
