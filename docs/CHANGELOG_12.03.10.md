# SnowBall 12.03.10 — Telegram market buy/sell timing only

## Telegram policy
- Send only confirmed KOR/USA market BUY timing (BULLISH) and SELL timing (BEARISH).
- Send alerts independently of regular-session start, exchange session, /auto, and Google-Sheets order windows.
- Require READY or PARTIAL with directional consensus >= 60%, plus two distinct completed samples in the same direction.
- Send each confirmed change once; stable direction, duplicate bars, NEUTRAL, low-consensus PARTIAL, DATA_WAIT, and ERROR remain silent.
- Keep manual command replies and verified broker fills.

## Session and status reporting
- SESSION ACTIVE/START/END notices, with worksheet-backed order hours, are written to Google Sheets only.
- Full Decision Engine score/status messages continue to be written to Google Sheets.
- Remove the every-minute Decision Engine Telegram status feed.

## Trading behavior unchanged
- This notifier does not submit orders.
- /auto, the Google-Sheets trade-time window, exchange-session/holiday checks, two-sample entry/flip logic, risk limits, and broker execution gates remain unchanged.
- Telegram timing is informational and is not a promise that an order can execute at that time.

## Version
- server.py, decision_engine.py, forecast_engine.py: VERSION = "12.03.10".
