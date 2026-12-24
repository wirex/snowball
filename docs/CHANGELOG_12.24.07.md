# SnowBall 12.24.07

## Recover stale Decision Engine SELL latches

### Problem
A Decision Engine SELL latch could remain in `pending_orders` after an order's initial fill check. The next position poll returned `WAIT` whenever the balance had not changed, so it never reached the shared AUTO SELL cancel/reprice path. A valid BEARISH direction could therefore be published while the existing position remained blocked behind an old pending latch.

### Changes
- Persist the KIS order number, original-order number, requested quantity, status, and known fill quantity in the Decision Engine SELL latch.
- After a 15-second verification grace period, transfer legacy pending SELL records into the durable AUTO SELL uncertainty registry when needed.
- Reconcile the same KIS order using the existing cancel, open-order-presence, and cumulative-fill lookups.
- Require a balance snapshot received after the broker confirms the original order is terminal.
- Retry only the still-held quantity, using the existing fresh-quote and maximum-three-attempt AUTO SELL path.
- Keep the exit blocked when the order ID is missing, the uncertainty-state file is unreadable, the broker still reports an open/unknown order, or the post-cancel balance disagrees with confirmed fills.

### Safety and scope
- Never blindly delete an uncertain SELL latch.
- Never submit another SELL while the old order may still be working.
- A broker fill is not treated as a completed position update until a newer account-balance snapshot confirms the remaining shares.
- No market-direction, EMA/ETF confirmation, session, AUTO authorization, position carry, KOR strategy, or risk-limit rules are changed.
