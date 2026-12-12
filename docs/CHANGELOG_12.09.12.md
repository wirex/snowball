# SnowBall 12.09.12 — Bounded VIXY last-good cache

## USA structure input policy
- Keep SOXX as the live primary structure and breakout source. Its latest completed 1-minute bar must be no more than 180 seconds old.
- Reuse VIXY's latest successfully persisted completed 1-minute bars from the current USA trade-cycle key only.
- VIXY age through 180 seconds is LIVE; over 180 through 300 seconds is CACHED and may confirm the inverse HH/HL or LH/LL structure; over 300 seconds is unavailable.
- Never query VIXY without the current usa_market_cycle_key; do not reuse a prior U.S. trading day's bars.
- In CACHED mode, use the cached completed close for structure evidence and suppress VIXY price-based live exit triggers.
- When VIXY is unavailable, official paired direction is WAIT and new entries are blocked. Continue evaluating SOXX HL/LH invalidation and confirmed opposite HH/HL–LH/LL structure exits for an existing position.
- Keep the two-distinct-completed-SOXX-1m-sample entry confirmation, AUTO/session checks, account/position reconciliation, order authorization, stop-loss, and risk controls unchanged.

## Diagnostics
- USA structure logs identify VIXY as LIVE, CACHED with age in seconds, or MISSING.
- The status line explicitly indicates that cached VIXY does not generate real-time VIXY price exits.
