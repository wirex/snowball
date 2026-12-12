# SnowBall 12.04.09 — Arm startup notices for all selected markets

## Change
- Initialize `_STARTUP_DIRECTION_NOTICE_PENDING` from the existing KOR/USA market-selection helper.
- When `CURRENT_MODE=AUTO` and `DUAL_MARKET_MONITOR_ENABLED=TRUE`, arm both KOR and USA startup notices independently.
- Do not derive the startup-notice set from `_daily_risk_start_mode`, which is only the one market restored by the daily-risk startup path.

## Preserved
- Explicit KOR or USA selection remains single-market.
- Telegram `/mode` overrides remain higher priority.
- `DUAL_MARKET_MONITOR_ENABLED=FALSE` continues to select only the resolved market.
- Market scoring, direction confirmation, order execution, AUTO/MANUAL authorization, sessions, and risk controls are unchanged.

## Version
- `server.py`: `VERSION = "12.04.09"`
- `decision_engine.py`: `VERSION = "12.04.09"`
- `forecast_engine.py`: `VERSION = "12.04.09"`

## Validation
- Added regression assertions that AUTO + dual monitoring arms both markets, while explicit USA selection arms only USA.
