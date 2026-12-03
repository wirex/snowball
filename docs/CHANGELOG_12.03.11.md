# SnowBall 12.03.11 — Telegram alerts reflect actual BUY/SELL strategy actions

## Telegram market timing
- Send only explicit strategy-confirmed BUY or SELL timing alerts for KOR and USA.
- Do not infer SELL simply because the market direction is BEARISH.
- When there is no held position, either BULLISH or BEARISH is a BUY of the corresponding mapped strategy instrument.
- When an existing holding has a confirmed opposite-direction transition, send SELL for the held position; after the position is flat, send BUY for the new direction when its entry path is confirmed.
- USA's existing direction-aware NEUTRAL-score deterioration exit also produces a SELL timing alert when it triggers.
- Initial entries and direction flips keep the existing distinct-completed-sample confirmation.
- Do not send NEUTRAL-only, low-consensus PARTIAL, DATA_WAIT, ERROR, duplicate-bar, SESSION, startup, or full status messages to Telegram.
- Keep manual command replies and verified broker fills.

## Session and worksheets
- SESSION ACTIVE/START/END notices and the configured KST order window remain visible in Google Sheets only.
- Full Decision Engine scores and input diagnostics continue to be written to Google Sheets.

## Time independence and order safety
- Confirmed market timing alerts are not gated by regular open, exchange session, /auto, or Google-Sheets order hours.
- Alerts do not place orders. Existing /auto, worksheet time, exchange session/holiday, risk, and broker execution gates remain unchanged.
- Continue KOR/USA market analysis 24 hours when data is available.

## Version
- server.py, decision_engine.py, forecast_engine.py: VERSION = "12.03.11".
