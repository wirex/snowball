# SnowBall 12.12.04

## USA SOXL Vertex Detection — independent side engines and coordinator

The USA direction path is split into three active components:

1. `vertex_bullish_engine.py` — BULLISH only. It owns inverse-pivot-high detection, history, and BULLISH rapid-up candidates.
2. `vertex_bearish_engine.py` — BEARISH only. It owns standard-pivot-low detection, history, and BEARISH rapid-down candidates.
3. `vertex_direction_coordinator.py` — the only component that publishes the accepted direction and creates the strategy signal contract.

### Turn hand-off

- Before the first accepted signal, both configured engines may observe completed SOXL 1-minute bars. The first unambiguous confirmed event establishes the starting direction.
- After BULLISH is accepted, only the BEARISH engine is active. The BULLISH engine is paused, including its pivot calculations and state updates.
- After BEARISH is accepted, only the BULLISH engine is active.
- The sequence therefore alternates strictly: BULLISH → BEARISH → BULLISH.
- If the next required engine is disabled, the controller waits. It does not allow the other side to repeat.
- The coordinator state survives process restarts and USA session-date rollovers. The individual engine pivot histories are isolated and rebuilt for a new process/cycle.

### Independent settings

The SETTING worksheet can control these independently:

- `USA_VERTEX_BULLISH_ENABLED` — default TRUE.
- `USA_VERTEX_BEARISH_ENABLED` — default TRUE.

Turning one off pauses that engine and suppresses its pivot and rapid-move signals. It does not switch the other engine on out of turn.

### Detection rules

- BULLISH: a confirmed inverse-pivot high is at least 0.30% above the prior inverse-pivot high.
- BEARISH: a confirmed standard-pivot low is at least 0.30% below the prior standard-pivot low.
- Both use completed SOXL 1-minute bars with a 4-left (candidate included) / 3-right pivot confirmation.
- BULLISH inverse-pivot reversal sensitivity continues to use the existing `VERTEX_REVERSAL_PERCENT` worksheet setting (0.05–5.0%, default 0.30%).
- Rapid up/down events are delivered only to their matching side engine and must also pass the coordinator's turn check.

The existing AUTO, KIS balance/order reconciliation, session, and risk gates remain the authority for actual orders. AUTO OFF continues to record signals without sending live orders.
