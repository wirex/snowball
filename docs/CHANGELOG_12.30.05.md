# SnowBall 12.30.05 — USA reversal SELL then BUY

## Behavior

- A newly confirmed USA EMA12/EMA26 + same-direction BOS reversal is latched as a target direction.
- The held opposite ETF is sold first.
- A pending SELL, unresolved order, or incomplete/stale KIS balance keeps the switch locked.
- CASH_WAIT is entered only after a fresh KIS balance snapshot confirms both SOXL and SOXS quantities are zero.
- The latched target survives CASH_WAIT. The same confirmed direction does not need a second independent direction-change event.
- A later completed source sample must still be newer than the verified exit source. The current official direction must remain the latched target and the SOXL entry-risk gate must return ALLOW.
- After the BUY is accepted or pending, the latch is consumed so duplicate BUYs are not emitted.

## Safety retained

- No reverse BUY before SELL reconciliation and verified flat.
- Both-side holdings, cash/quantity limits, account snapshot checks, duplicate/pending order guards, AUTO, market session, daily limits, entry risk, and broker gates remain authoritative.
- If the official direction changes before the target BUY, the latched target is cancelled.
- Non-reversal exits (neutral deterioration, stop-loss, hard-stop, and other protective exits) do not automatically open the opposite ETF; they continue to require an independent new entry signal.
- KOR behavior is unchanged.

## Release

- Code version: `12.30.05`
- Base main commit: `60694488181343c51113dc760ea9c1316933bcf0`
