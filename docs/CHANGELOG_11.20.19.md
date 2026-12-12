# SnowBall 11.20.19

## EMA20 direction threshold

- Apply one consistent neutral band of -2° through +2° (inclusive) to the active session EMA20 angle in KOR REGULAR and all USA sessions.
- BULLISH requires an angle strictly greater than +2°.
- BEARISH requires an angle strictly less than -2°.
- Exactly +2° and -2°, and every value between them, remain NEUTRAL.
- Align the helper's default classifier threshold and Telegram angle signal-light threshold with the same ±2° boundary.
- Preserve the five-completed-candle EMA20 slope calculation, active-session candle selection, completed-candle-only policy, and runtime polling/cache behavior.

The narrower neutral band makes direction signals eligible sooner; it does not change order sizing, session rules, or execution protections.
