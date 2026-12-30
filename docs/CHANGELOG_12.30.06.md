# SnowBall 12.30.06 — Manual USA /se reconciliation

## Changed

- After a successful manual USA `/se` market sell or filled/partial limit sell, wait for a new KIS account-balance response received after the SELL fill.
- Require a complete, verified KIS snapshot and verify both SOXL and SOXS quantities are zero before changing the USA strategy position state.
- Clear the matching SOXL/SOXS Decision Engine position and transition the USA position state to `CASH_WAIT`, with `requires_fresh_entry=True`.
- Clear stale automatic reversal latches after a verified manual full liquidation. A later distinct completed EMA+BOS signal may open the corresponding ETF, subject to AUTO, session, account, pending-order, and risk checks.
- If either ETF remains held, an order is pending, or the post-SELL account snapshot is missing/stale, preserve the existing position state and do not authorize an opposite BUY.

## Validation

- Added regression tests for market and limit `/se` command wiring, verified-flat reconciliation, CASH_WAIT transition, and the no-order side-effect guarantee.

## Version

- `server.py`: `VERSION = "12.30.06"`
- `decision_engine.py`: `VERSION = "12.30.06"`
