# SnowBall 12.08.16 — Fix USA session notice syntax

## Fix
- Remove the malformed duplicated conditional expression in the USA session snapshot range fallback.
- Use the existing _usa_session_time_range_label(usa_session) result for DAY/GAP/PREMARKET/REGULAR/AFTER and fall back to "정규 거래시간 외" only when no range label is available.
- Add regression coverage that exercises the USA GAP session label through the session notice function.

## Scope
- Session descriptions only. No session classification, trading hours, direction scoring, alerts, AUTO, order execution, or risk policy changes.

## Version
- `server.py`, `decision_engine.py`, and `forecast_engine.py`: `VERSION = "12.08.16"`.
