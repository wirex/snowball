# 11.12.01 — Confirm USA FAST reversals across three completed 1m bars

## Direction confirmation
- A USA FAST EMA5/EMA20 reversal opposite to the current EMA direction is now a pending candidate, not an immediate final-direction change.
- Require at least three distinct completed 1-minute bars aligned with the candidate direction.
- The configured reversal-confirmation count may increase the wait, but cannot reduce this USA FAST minimum below three.
- If a following completed bar no longer aligns with the pending direction, the existing pending-confirmation logic cancels the candidate and retains the last confirmed direction.
- Same-direction signals and ordinary non-FAST direction changes keep their existing behavior.

## Scope and safety
- KOR fast-reversal behavior is unchanged.
- BOS/CHoCH event ordering, order execution, strategy position restrictions, stop-loss, liquidation retry, and whipsaw protection are unchanged.
- The pending reason is logged as EMA520_FAST_CONFIRM_<DIRECTION>_1/<N>.

## Tests
- Added tests for USA bullish-to-bearish and bearish-to-bullish FAST reversals, the hard three-bar minimum, unchanged KOR behavior, and no guard for same-direction/non-FAST cases.
