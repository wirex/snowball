# SnowBall 12.09.04 — Keep session notices out of TRADING

## Changes
- Fix the recurring `USA ACTIVE SHEET 실패 — 30초 후 재시도` (and corresponding KOR session notice) caused by session notices still calling the trade-only TRADING worksheet logger.
- Write session ACTIVE/START/END details to dated runtime logs only.
- Treat a logged session transition as complete and clear retry state left by older releases; do not retry a non-trading worksheet write.
- Preserve session calculations, KST order-window display, session state tracking, and existing Telegram policy (session notices remain file-only, not Telegram).
- Synchronize source VERSION constants to `12.09.04`.

## Tests
- Verify START/END session details and configured order windows are kept in file logs.
- Verify session notices make no TRADING worksheet writes and do not produce retry events.
- Verify a completed transition is not logged again on subsequent polling.
