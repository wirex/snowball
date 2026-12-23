# SnowBall 12.23.21

## Simplify manual /ai SOXX direction prompt

- Shorten the manual `/ai` prompt and require exactly one label: BULLISH, BEARISH, or NEUTRAL.
- Remove the KIS SQLite snapshot read and all KIS price/trend fields from the manual `/ai` analysis path.
- Keep web search, Google Search, and news lookup disabled for manual `/ai`.
- Ask Gemini to return NEUTRAL when current-day information is insufficient.
- Keep the scheduled three-hour semiconductor news search path separate and unchanged.
- Add regression coverage proving manual `/ai` does not read KIS data or pass a market snapshot to Gemini.
- No changes to trading signals, order routing, AUTO, sessions, positions, or risk controls.
