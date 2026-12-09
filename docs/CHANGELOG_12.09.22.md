# SnowBall 12.09.22 — Restore file-only session notices

## Fix

- Restore KOR/USA ACTIVE, START, and END session lifecycle notices to dated runtime file logs only.
- Remove the TRADING worksheet write path from `notify_market_session_boundaries()`.
- Remove the 30-second SHEET retry loop and clear legacy session worksheet retry markers.
- Keep the existing session detection, New York/KST time conversion, configured order-window display, boot ACTIVE notice, START/END transition tracking, and KOR session key update.
- Do not send session lifecycle messages to Telegram.
- Preserve TRADING worksheet records for confirmed BUY/SELL events and the single process-start version banner.

## Regression coverage

- Verify session changes and order-window details are file-logged only.
- Verify no TRADING worksheet calls, no Telegram sends, and no session retry events.
- Replace the contradictory worksheet-persistence assertion with a file-only policy assertion.
- Align application source versions and runtime-version assertions to `12.09.22`.

## Version

- `server.py`: `VERSION = "12.09.22"`
- `decision_engine.py`: `VERSION = "12.09.22"`
- `forecast_engine.py`: `VERSION = "12.09.22"`
- `kor_crash_warning_runtime.py`: `VERSION = "12.09.22"`

## Validation

- Source-level structure and regression assertions updated.
- Full Python test suite not executed in this GitHub editing session.
