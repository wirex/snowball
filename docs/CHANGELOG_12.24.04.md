# 12.24.04 — Automatic SELL cancel and reprice

## Automatic SELL lifecycle

- After an AUTO SELL is accepted, verify the same KIS order for the configured sell-fill window.
- If the order remains pending or partially filled, request cancellation of its unfilled remainder.
- Verify that the exact order number has disappeared from KIS's dedicated cancellable/unfilled-order list, and re-query its cumulative KIS-confirmed fills before deciding what remains.
- Only after the cancellation request is acknowledged and the same order's cumulative fill state is confirmed may the engine submit another SELL.
- A retry sells only the still-unfilled remainder. USA retries fetch a fresh quote and use the current Bid1 limit; KOR retains the existing market-order behavior.
- Limit the flow to three total submissions by default (the original order plus at most two retries).

## Fail-closed conditions and exclusions

- If cancel acknowledgement or the order's post-cancel fill state cannot be confirmed, persist the order number and do not submit another SELL. On the next sell cycle (including after restart), retry cancellation and query the same order before allowing a new SELL.
- If the pending-state file cannot be read, block AUTO SELL. If writing an uncertain order fails, turn AUTO off as a process-wide fail-safe.
- Manual SELL, market-close SELL, and range-guard SELL paths are not wrapped in this automatic retry policy.
- BUY behavior is unchanged.
- Strategy-level sell-to-flat balance verification remains in place; no opposite ETF BUY may proceed until the prior position is confirmed flat.

## Configuration

- `ORDER_SELL_CANCEL_VERIFY_TIMEOUT_SEC`: 5 seconds.
- `ORDER_SELL_CANCEL_VERIFY_INTERVAL_SEC`: 0.75 seconds.
- `ORDER_SELL_MAX_ATTEMPTS`: 3 total attempts, capped at 3 in the executor.
