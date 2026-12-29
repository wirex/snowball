# 12.29.07 — Fresh post-sell balance verification for SWITCH and manual BUY

## Problem addressed
- A SELL fill invalidates the local balance timestamp, while KIS balance queries are rate-limited to one request every 10 seconds even when `force=True`.
- SWITCH used an 8-second immediate-fill timeout and could read the old cached holdings before a post-fill ledger response arrived.
- Manual `/bu` rejected a zero/old cache immediately instead of waiting for the next permitted KIS account query.

## Changes
- Record the time of every confirmed SELL fill and invalidate the affected market's balance timestamp.
- Add a shared wait helper that accepts only a KIS balance request and response both newer than the most recent SELL fill; wait up to 90 seconds while respecting account-query backoff and rate limits.
- Use that helper before manual BUY and before calculating SWITCH sell quantities.
- Require a terminal KIS order result and post-fill balance snapshots for SWITCH. A cached/rate-limited response is not a verification sample.
- For positive post-fill balances, require two independent snapshots. Ignore quantities greater than the expected remainder calculated from the pre-sell broker/journal quantity minus the confirmed fill.
- After a terminal order and a twice-confirmed residual, submit a separate SELL for only the verified remaining quantity (up to two residual rounds). Do not retry while the previous order is pending or its terminal state is uncertain.
- Keep all BUY operations blocked until both LEV/INV balances are confirmed flat.

## Preserved behavior
- The 10-second global KIS account-ledger request throttle is unchanged.
- No order is duplicated; an uncertain order remains blocked.
- Manual BUY still requires a fresh balance no older than 15 seconds.
- AUTO, KOR/USA session rules, EMA/ETF/BOS direction calculations, price/quantity calculation, stop-loss/take-profit rules, and risk limits are unchanged.

## Validation
- Regression tests cover post-fill-only snapshots, the stale pre-fill balance being ignored when its quantity exceeds the expected remainder, and manual BUY waiting for the new account response.

## Version
- `server.py`: `VERSION = "12.29.07"`
- The main runtime and strategy version declarations are aligned to `12.29.07`.
