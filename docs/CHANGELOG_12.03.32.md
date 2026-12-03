# SnowBall 12.03.32 — Direct Telegram orders independent of AUTO/MANUAL

## Changes
- Treat an explicit `/b`, `/bu`, or `/buy` command as the user's direct order authorization.
- Remove `MANUAL_TRADING_ENABLED` as a prerequisite for new direct BUY commands.
- Keep `/auto` solely as the switch for strategy-originated automatic orders.
- Retain `/manual on/off` as a legacy compatibility/status setting; it no longer grants or blocks direct order commands.
- Update Telegram help and status replies so they no longer instruct users to enable `/manual` before a direct BUY.

## Safety retained
- Direct orders continue through the existing KOR/USA session and SETTING worksheet order-time gates.
- Fresh account-balance checks, existing-holding and duplicate-position protection, maximum orderable quantity sizing, KIS order verification, and position registration remain unchanged.
- Registered direct-order positions continue to use the captured stop-loss and `PROFIT_PCT` take-profit guard.
- Strategy-originated orders remain governed by `/auto` and the existing session, risk, and broker safeguards.

## Regression coverage
- Verify `/b`, `/bu`, and `/buy` share one handler and do not inspect `MANUAL_TRADING_ENABLED`.
- Verify direct BUY continues to set the explicit manual-order authorization on the broker bridge.
- Verify the source version is `12.03.32`.

## Validation
- Source-level regression assertions updated.
- Runtime test suite and live KIS order execution have not been run in this editing session.

## Version
- `server.py`: `VERSION = "12.03.32"`
- `decision_engine.py`: `VERSION = "12.03.32"`
- `forecast_engine.py`: `VERSION = "12.03.32"`
