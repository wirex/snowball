# 12.02.45 — IEF NASDAQ route isolation and persistent KIS OAuth

## IEF exchange routing and history isolation
- Correct IEF's KIS chart/current-quote route mapping to NAS (standard PREMARKET/REGULAR/AFTER) and BAQ (DAY/NASDAQ daytime feed).
- Restrict IEF's slow-context history to NAS and BAQ rows, preventing legacy AMS candles from contaminating the 72-hour trend.
- Keep UUP on its configured AMS/BAA routes and isolate 1m-to-5m aggregation per exchange; all five real 1m observations must belong to the same exchange.
- Native 5m bars continue to take precedence over 1m aggregates within a bucket.

## KIS AccessToken persistence
- Persist access tokens locally under `SYS_DIR/.kis_auth/`, keyed by a non-reversible fingerprint of API URL plus APP_KEY and APP_SECRET so production and VTS environments cannot share tokens.
- Write atomically with owner-only file permissions (0600) and a private cache directory (0700); add the cache path to `.gitignore`.
- Restore only a token with more than 10 minutes remaining; otherwise follow the existing guarded issuance path. Preserve KIS `expires_in` rather than assuming an arbitrary cache lifetime.
- Record the HTTP 403 endpoint path, response content type/request ID, sanitized KIS response code/message, and Retry-After value when present. Honor Retry-After without logging APP_KEY, APP_SECRET, or access tokens.

## Validation
- Added tests for cache persistence/permissions, URL+app-key isolation, expiry, corrupted cache handling, HTTP 403 diagnostics, and credential redaction.
- Updated IEF route tests and added a regression case proving that legacy AMS rows are excluded from IEF history.
- Version declarations in `server.py`, `decision_engine.py`, and `forecast_engine.py` are aligned at `12.02.45`.
- Local/GitHub test execution remains pending.
