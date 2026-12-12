# 12.09.11 — USA direction unified on SOXX/VIXY structure

## Purpose
Make the user's displayed USA BULLISH/BEARISH direction match the same two-ETF structure strategy that controls USA entries and exits.

## Direction first
- BULLISH only when SOXX confirms HH/HL and VIXY independently confirms LH/LL.
- BEARISH only when SOXX confirms LH/LL and VIXY independently confirms HH/HL.
- Mixed, disagreeing, stale, unavailable, GAP, or non-analysis-session structure returns WAIT.
- Public direction, status logs, startup notices, and timing diagnostics use this SOXX/VIXY structure direction.
- The six-ETF composite (QQQ, SOXX, VIXY, USO, IEF, UUP) remains visible only as reference diagnostics. It no longer overrides the public USA direction.

## Entry after direction
- BULLISH: wait for SOXX to break the confirmed HH (upward BOS), with VIXY LH/LL confirmation; then require two distinct completed one-minute samples before the SOXL BUY event.
- BEARISH: wait for SOXX to break the confirmed LL (downward BOS), with VIXY HH/HL confirmation; then require two distinct completed one-minute samples before the SOXS BUY event.
- If the pair structures disagree, no new direction or entry is produced.

## Exits and safety
- Keep existing SOXL/SOXS structural exit conditions: SOXX HL/LH invalidation, adverse VIXY swing break, and opposite paired structure.
- Keep position reconciliation, pending-order checks, verified sell-before-flip behavior, /auto authorization, session/order windows, balance verification, daily risk limits, stop-loss and broker execution safeguards unchanged.
- KOR behavior is unchanged.
- The USA 5-minute alignment diagnostic now checks SOXX and VIXY only.

## Validation
- Added regression cases for bullish/bearish direction classification before BOS, WAIT on mismatched structures, pair-only 5-minute alignment, and structure direction taking precedence over a conflicting six-ETF diagnostic direction.
- Local Python suite was not run because the connected development workstation is offline. GitHub Actions results must be checked before merge; no live-broker execution or fill test is claimed.
