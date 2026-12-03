# 12.03.27 — Recover KIS market-data requests after explicit token expiry

## Changes
- When a KIS market-data response explicitly returns `msg_cd=EGW00123`, invalidate the rejected in-memory and persisted token, obtain a replacement token, and retry that same read-only request once.
- Serialize refreshes through the shared KIS token lock. Concurrent requests that receive the same expired token reuse a token already refreshed by another worker instead of issuing duplicate token requests.
- Reuse a newer valid token already written by another SnowBall process when available.
- Do not refresh tokens for other KIS errors, HTTP status codes alone, parsing failures, or transport timeouts.
- If token refresh fails, keep the original market-data error visible and do not loop retries.

## Preserved behavior
- No order request is retried or replayed.
- KIS normal token caching and the existing retry cooldown remain in effect.
- Per-symbol SQLite candle history is untouched. A token refresh changes API authentication only; it neither deletes nor rewrites stored market data.
- USA scoring, data-age handling, market sessions, entry/exit confirmation, and order/risk rules are unchanged.

## Tests
- Added coverage for a successful one-time retry after EGW00123.
- Added coverage proving non-expiry token errors do not trigger refresh.
- Added coverage proving a failed refresh does not retry the market-data request.
