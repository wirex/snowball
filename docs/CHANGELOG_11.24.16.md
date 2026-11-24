# 11.24.16 — Retry transient Telegram delivery failures

## Changes
- Retry Telegram connection errors and request timeouts up to three total attempts: initial attempt, then 1-second and 2-second delays.
- Retry Telegram HTTP 429 and 5xx responses with the same bounded retry policy; respect the 429 `retry_after` value when present, capped at 10 seconds.
- Preserve the existing HTML 400 fallback to plain-text delivery and apply the same retry policy to that fallback.
- Return delivery success only after a successful HTTP response; return `False` when credentials are missing or delivery ultimately fails.
- Avoid logging raw `requests` exception strings because they may contain the full Telegram bot-token URL. Log the exception type and redact the token from unexpected exception details.
- Add regression tests for connection reset, HTTP 502, HTTP 429, non-retryable HTTP 400, and exhausted retries.

## Delivery caveat
- A connection reset or timeout can occur after Telegram accepted a message but before its response reached SnowBall. Since Telegram `sendMessage` does not provide an idempotency key, retrying an ambiguous failure can rarely result in a duplicate alert.

## Scope
- No trend, EMA, reversal-watch, entry, stop-loss, risk-limit, order, or position-management rules changed.

## Version
- `server.py`: `VERSION = "11.24.16"`
- `README.md`: current version aligned to `11.24.16`
