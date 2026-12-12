# SnowBall 12.03.12 — Direction and second-NEUTRAL total-score Telegram signals

## Telegram market timing
- Two distinct completed BULLISH samples in a row => BUY timing alert.
- Two distinct completed BEARISH samples in a row => SELL timing alert.
- The first consecutive NEUTRAL sample stores its total score.
- On the second and later distinct consecutive NEUTRAL samples:
  - Current total score higher than the previous NEUTRAL total => BUY timing.
  - Current total score lower than the previous NEUTRAL total => SELL timing.
  - Equal total scores => no alert.
- Directional PARTIAL samples require >=60% consensus.
- NEUTRAL accepts READY/PARTIAL when the numeric total score is available, even when consensus is below 60%.
- Duplicate bars, DATA_WAIT, ERROR, low-consensus directional PARTIAL, repeated same-action alerts, SESSION, startup, and full score/status messages stay silent on Telegram.

## Session and status reporting
- SESSION ACTIVE/START/END and worksheet-backed KST order hours remain in Google Sheets only.
- Full Decision Engine status and score diagnostics remain in Google Sheets.

## Time independence and order safety
- Telegram timing alerts do not depend on regular-session open/close, exchange session, or worksheet order hours.
- Alerts do not submit orders. /auto, worksheet time, exchange-session/holiday, risk, and broker execution protections remain unchanged.
- KOR/USA analysis remains 24 hours when data is available.

## Version
- server.py, decision_engine.py, forecast_engine.py: VERSION = "12.03.12".
