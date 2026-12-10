# 12.10.44 — Expand Vertex Detection V2 scan window to 15 bars

## Changes

- Expand the rolling SOXL structure scan from the latest 10 to the latest 15 completed 1-minute bars.
- Continue comparing only the latest two confirmed pivot highs and latest two confirmed pivot lows using the existing 2-left/1-right rule.
- Treat 15 bars as the maximum lookback window, not a minimum warm-up requirement. Accept a confirmed HH/HL or LH/LL structure as soon as two confirmed pivots of each type are available.
- Reduce the runtime data-presence gate to six completed bars; the V2 pivot-pair requirement remains the actual readiness gate.
- Preserve WAIT for mixed/equal structures or insufficient confirmed pivot pairs.
- Preserve SOXL/SOXS direction mapping, AUTO/session/order/risk gates, worksheet behavior, and independent ATR early-exit handling.

## Regression coverage

- Confirm a valid two-pivot structure is accepted with fewer than 15 completed bars.
- Confirm analysis is restricted to the latest 15 completed bars.
- Confirm flat bars remain WAIT without two confirmed pivots of each type.

## Version

- `server.py`, `decision_engine.py`, and `forecast_engine.py`: `VERSION = "12.10.44"`.
