# SnowBall 12.30.10 — 30-second BUY/SELL cancel and retry

## Order lifecycle

- Keep each KIS BUY or SELL order active for up to 30 seconds while polling the exact order's cumulative fill quantity.
- Continue waiting through partial fills until the 30-second window expires or the order is fully filled.
- On timeout, request cancellation of the entire unfilled remainder.
- Confirm the order's final cumulative fills and verify that the same order is absent from the KIS cancellable/unfilled-order list before retrying.
- Preserve confirmed fills and submit only the remaining quantity, with a maximum of three total attempts.
- Automatic retries obtain a fresh quote (USA Ask1 for BUY / Bid1 for SELL; the existing KOR routing remains in place). An explicit manually entered limit price is preserved.
- Persist uncertain order IDs and block new orders for that ticker, including an opposite-side order, until the prior order is reconciled. Legacy persisted records without a side field are interpreted as SELL.
- If cancellation or fill status remains uncertain, do not resubmit. If the durable uncertainty state cannot be saved, turn AUTO off and enter observation mode.
- Explicit single_attempt=True calls remain one-shot.

## Configuration

- ORDER_RETRY_TIMEOUT_SEC = 30.0
- ORDER_CANCEL_VERIFY_TIMEOUT_SEC = 8.0
- ORDER_MAX_ATTEMPTS = 3
- Account balance verification is paced at five-second intervals during the working-order window.

## Regression coverage

Adds static regression coverage for BUY and SELL cancellation, partial-fill waiting, remaining-quantity retry, legacy SELL state compatibility, and cross-side pending-order blocking.
