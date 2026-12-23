# SnowBall 12.23.13 — Single-sample ETF confirmation

## USA/SOXL signal

- Keep the official completed 5-minute SOXL EMA12/EMA26 trend as the base direction.
- Keep the existing EMA requirements unchanged: two consecutive completed 5-minute confirmations, at least 0.03% EMA12/EMA26 spread, and at least 0.02% EMA26 slope.
- Keep fresh, aligned QQQ/SOXX core ETF confirmation, ±10 weighted-score direction, and 60% consensus as required upstream READY conditions.
- Replace the ETF 2-of-3 recent five-minute score-change majority with the newest completed five-minute score delta as one current directional confirmation sample.
- Keep up to three recent deltas for diagnostics, but only the newest delta determines the current change direction. A latest opposing delta still blocks confirmation.
- Preserve the exact-flat 0.00-point ETF bypass behavior when the full core reference is READY.

## Unchanged

- Optional support ETF freshness and weight rebalancing from 12.23.12.
- Five-minute box observer-only behavior from 12.23.11.
- KOR algorithms, sessions, AUTO state, order execution, position management, exits, and all risk protections.
