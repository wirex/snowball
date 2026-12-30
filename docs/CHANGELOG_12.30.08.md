# SnowBall 12.30.08

## AUTO OFF-safe stale SELL latch cleanup

- Allow `/clearpending usa confirm` while AUTO is OFF through a temporary read-only KIS account-balance scope.
- Keep the operation explicitly confirmation-gated. It fetches a fresh USA account snapshot and requires the existing SOXL holding and Decision Engine SOXL SELL latch/position to match before clearing anything.
- Clear only the internal Decision Engine pending SELL and exit latch. Preserve the KIS-reported SOXL quantity and existing average-cost/position fields.
- Do not call KIS order, cancel, or fill-history endpoints; do not submit or cancel a broker order.
- Keep `/range` and all background KIS trading/reconciliation functions blocked while AUTO is OFF. The read-only scope is limited to GET account-balance endpoints and is removed when the Telegram command returns.
