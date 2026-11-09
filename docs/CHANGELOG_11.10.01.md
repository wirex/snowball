# SnowBall 11.10.01

- Removed the SNOWBALL SLM news-sentiment engine, module, test suite, background thread, cache, and Telegram direction reports.
- Removed SLM-derived news scoring from manual `/ai` diagnostics and the USA final-direction heartbeat.
- Disabled Naver news sentiment classification and its EMA cross-direction confirmation gate. Naver publication metadata/raw briefing text remains reference-only and cannot vote on market direction.
- Preserved the completed-bar SWING_BOS_5M BOS/CHoCH direction and entry authority, existing Quant filters, order execution/risk controls, and the price-based PHLX SOX/SOXX plus macro monitor.
- Ported the deterministic price/macro summary helper into `server.py` so the USA MACRO MONITOR does not depend on the removed SLM package.
