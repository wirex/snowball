# 12.11.19 — Independent USA rapid-move detection through three minutes

## Detection
- Add a separate SOXL rapid-move classifier using completed KIS 1-minute candles.
- Confirm rapid downside at 1-minute -1.00%, 2-minute -1.25%, or 3-minute -1.50%; confirm rapid upside symmetrically at +1.00%, +1.25%, or +1.50%.
- The detector stops at 3 minutes. It defines no 4-minute or 5-minute rapid-move thresholds.
- Require four contiguous, fresh completed 1-minute candles. Missing, repeated, or stale bars return DATA_WAIT; conflicting simultaneous up/down hits return MIXED/WAIT.
- Send one Telegram observer alert per same-direction rapid-move episode; reset the latch after a normal completed sample.

## Separation and safety
- Rapid detection runs independently of SOXL Vertex pivot confirmation, so an abrupt move can be reported without waiting for a new pivot.
- Rapid alerts do not change official Vertex direction, submit orders, or create trade worksheet rows.
- Existing AUTO authorization, session windows, balance reconciliation, pending-order checks, broker execution, and risk protections remain unchanged.

## Version
server.py, decision_engine.py, and forecast_engine.py declare VERSION = "12.11.19".
