# 12.11.20 — USA rapid-move override, Vertex reset, and AUTO reconciliation

## Rapid-move direction and trade routing
- Use completed SOXL 1-minute candles to detect symmetric rapid moves: 1-minute ±1.00%, 2-minute ±1.40%, and 3-minute ±1.70%.
- Keep the classifier capped at three minutes. There is no 4-minute or 5-minute threshold.
- A confirmed rapid move that differs from the current official SOXL Vertex direction creates an actionable VERTEX_DETECTION_V2 strategy signal. BULLISH maps to SOXL BUY; BEARISH maps to SOXS BUY, with the opposite holding routed through the existing SELL-to-verified-flat path.
- The rapid signal is delivered in Telegram and the TRADING worksheet as a normal directional trade event. AUTO OFF continues to block live automatic orders; AUTO ON still requires the existing session, account, pending-order, manual-position, broker, and risk checks.

## Pivot history reset
- On a confirmed rapid direction change, clear accumulated 15-minute direction pivots, 1-minute entry pivots, prior pivot highs/lows, and pending Vertex candidates.
- Record the rapid event's completed 1-minute bar timestamp as the reset boundary.
- Build the new Vertex structure only from completed 1-minute bars strictly after that boundary, preventing pre-shock pivots from contaminating the new direction.

## AUTO ON account reconciliation
- On /auto on, force-refresh the selected KIS account balance and compare actual SOXL/SOXS holdings with the current official direction.
- If the account already holds the matching ETF, adopt and keep it without a duplicate BUY.
- If the account holds the opposite ETF, keep that holding for 180 seconds from AUTO ON. After the grace period, request SELL only if the official direction still conflicts with the holding; submit the target BUY only after KIS confirms the old position is flat.
- Unknown/stale balances, simultaneous long/inverse holdings, pending orders, manual-protected shares, or failed reconciliation remain fail-closed.

## Validation and version
- Extend rapid threshold boundary tests and AUTO ON opposite-holding grace regression coverage.
- Source VERSION values in server.py, decision_engine.py, and forecast_engine.py are `12.11.20`.
