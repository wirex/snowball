# SnowBall 12.24.08

## Unify scheduled SOXX checks with Telegram /ai

- The internal three-hour SOXX schedule now calls the exact same `_semiconductor_news_analyze_soxx_state()` function used by Telegram `/ai`.
- Both paths use the same Gemini model selection, API-key rotation, three-line date-aware prompt, retry behavior, and one-word output contract: `BULLISH`, `BEARISH`, or `NEUTRAL`.
- Google Search and the legacy semiconductor-news sentiment analyzer are removed from the scheduled execution path.
- Keep the existing KST schedule: 05:00, 08:00, 11:00, 14:00, 17:00, 20:00, 23:00, and 02:00.
- A failed analysis or Telegram delivery can be retried during the existing five-minute schedule window. A stale RUNNING slot can be reclaimed after three minutes; SENT slots remain de-duplicated.
- New SOXX AI schedule keys are isolated from legacy news-search records so old results cannot suppress the first unified run.

No trading strategy, official trading direction, order execution, AUTO authorization, KOR rules, session settings, holdings, or risk controls are changed.
