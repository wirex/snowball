# SnowBall 12.24.13

## SOXX Gemini failure notification

- Send `SOXX .FAIL` to Telegram whenever manual `/ai` analysis fails or the result cannot be delivered.
- Scheduled SOXX checks also send `SOXX .FAIL` when Gemini analysis or Telegram delivery fails.
- Persist a per-slot failure-notification flag in `semiconductor_news_runs`. Existing databases are migrated safely, and each scheduled slot sends at most one failure marker while the five-minute retry window remains available.
- Continue retrying failed scheduled slots. A later successful retry still sends exactly one `BULLISH`, `BEARISH`, or `NEUTRAL` result.

## Direction display markers

- Add `🟢` before each complete `BULLISH` label and `🔴` before each complete `BEARISH` label in the shared official direction status message sent to Telegram and TRADING.
- Direction values, trading decisions, orders, AUTO, KOR/USA strategy, sessions, positions, and risk controls are unchanged.

## Version

- Align all deployable runtime module declarations with `server.py` `VERSION = "12.24.13"`.
