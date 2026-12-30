# SnowBall 12.30.03

## KIS account snapshot and order reconciliation

- /auto on now remains fail-closed until every selected market has a recent, complete KIS account snapshot.
- A recent verified snapshot may be reused; otherwise the runtime requests a fresh KIS balance response. KIS rate-limit/backoff protections remain in force.
- AUTO ON is rejected and the shared AUTO/KIS gate is closed if any selected account cannot be verified.
- Store all KIS holdings, not only SOXL/SOXS or KODEX strategy ETFs, together with account cash and total evaluation in the shared in-memory account ledger.
- Cash-only accounts are valid empty-position baselines when the KIS response includes a positive cash/equity amount.
- Automatic and manual orders share the same post-fill ledger path. Confirmed BUY fills update quantity and weighted-average cost; confirmed SELL fills reduce/remove holdings. Cash is adjusted provisionally using gross fill value.
- Provisional balances are never treated as verified orderable funds. A new complete KIS balance response must reconcile the account before a subsequent order is allowed.
- Preserve the existing sell-fill timestamp used by post-SELL balance verification.
- Non-strategy stocks remain recorded in the account ledger but are not adopted as strategy-owned positions or automatically traded by the direction engine.
