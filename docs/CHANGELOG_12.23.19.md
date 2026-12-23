# 12.23.19 — Fix manual /ai retry runtime binding

- Export `_semiconductor_news_retry_after_seconds`, `_semiconductor_news_http_error_detail`, and `_semiconductor_news_retry_delay` to the rebound server namespace.
- Export the timezone and HTTP-date parser dependencies used by the retry helpers.
- Retain bounded retries for transient Gemini 5xx/network failures and sanitized diagnostics.
- Keep /ai restricted to the KIS SOXX snapshot; no web/news search.
- Align executable module version declarations with `server.py` VERSION = 12.23.19.
