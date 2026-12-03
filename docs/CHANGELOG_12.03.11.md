# SnowBall 12.03.11 — Superseded

The 12.03.11 position-aware BUY/SELL interpretation was superseded by 12.03.12 at the user's clarification.

Current rule:
- Two distinct completed BULLISH samples => BUY timing.
- Two distinct completed BEARISH samples => SELL timing.
- First NEUTRAL saves its total score; from the second consecutive distinct NEUTRAL, rising total score => BUY and falling total score => SELL; equal score => no alert.
- Full status and SESSION messages are not sent to Telegram.
- See `docs/CHANGELOG_12.03.12.md`.
