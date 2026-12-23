# SnowBall 12.23.15

## Gemini direct semiconductor-news search for SOXX

- Gemini independently searches the current web using Google Search via the Gemini Interactions API.
- Schedule: every day at KST 10:00, 17:00, and 22:00 (three calls per day).
- Prompt asks for the net near-term effect of current semiconductor news on SOXX.
- Gemini must return exactly one word: BULLISH, BEARISH, or NEUTRAL.
- Telegram receives only the one-word sentiment label. The file log records the slot, model, result, Google Search use, and delivery state.
- Do not collect RSS or news articles in SnowBall; news search is performed by Gemini.
- Persist each scheduled KST slot in semiconductor_news.sqlite3 to prevent duplicate calls after restart.
- If Gemini credentials are quota-limited or the response does not confirm a Google Search call, record an error and do not send a fabricated NEUTRAL label.
- The observer is independent of official USA ETF direction, TRADING sheet rows, entries, exits, AUTO, and risk controls.
- Existing adaptive-weight Gemini remains disabled.
