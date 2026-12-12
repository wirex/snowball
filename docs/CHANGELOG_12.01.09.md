# 12.01.09

## AUTO direction transition policy

- USA `NEUTRAL` is now WAIT/hold, not a cash-out signal. An existing SOXL or SOXS position remains held while the Decision Engine is NEUTRAL.
- A READY BULLISH/BEARISH classification uses the Decision Engine's normal ±18 score thresholds; remove the extra ±35 strong-regime entry/hold gate.
- NEUTRAL→BULLISH opens the leveraged ETF when no managed position exists; NEUTRAL→BEARISH opens the inverse ETF.
- For an existing opposite-direction position, require two distinct completed samples, request SELL, verify flat through the existing pending-order/balance reconciliation, then BUY the newly selected ETF.
- Keep the reversal target pending during an interim NEUTRAL sample after the SELL, rather than cancelling the planned BUY.
- Clear legacy persisted `pending_flip_direction=CASH` state without executing the old neutral/weak cash-out behavior.
- Keep KOR transition logic, regular-session-only automatic order gates, manual-position adoption/protection, and the VIX emergency path unchanged.

## Tests

- Add transition-action coverage for no-position entries, same-direction holds, neutral waits, and both reversal directions.
- Update version checks and remove the obsolete ±35 strong-threshold assertions.