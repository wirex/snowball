# SnowBall 12.22.12 — Counter-trend 3m BOS confirmation

## Scope

USA / SOXL official direction only. KOR direction logic, broker execution, position reconciliation, order sizing, session limits, and risk controls are unchanged.

## Direction rules

- Normal market: completed 3-minute BOS must agree with the completed 5-minute trend.
- Counter-trend structure exception: when a 3-minute BOS opposes the last official direction (or establishes the initial direction), the latest four completed 1-minute bars must be contiguous/fresh; the latest 1-minute close change and rolling 3-minute change must both agree with the BOS direction, with the rolling 3-minute move at least 0.10%.
- The counter-trend BOS remains a candidate until the next completed 1-minute bar continues at least 0.10% in the same direction. Only then can the 3-minute structure override a lagging or WAIT 5-minute trend.
- If the rapid-move detector reports the opposite direction to the 3-minute BOS, or simultaneous up/down shock conditions, the official candidate remains WAIT.
- Missing, stale, forming, or discontinuous 1-minute bars cannot confirm the exception.
- A pending follow-through candidate is held only in the current strategy process and is discarded on restart; old pivot history is not restored.

## Diagnostics

The strategy reports the 1-minute rolling 3-minute change, latest 1-minute change, rapid direction/category, pending/confirmed/cancelled exception status, and next-bar continuation percentage.

## Safety

The strategy remains analysis-only. A confirmed direction event still passes through the existing AUTO, session, account, order, and risk gates. No broker or order-management code was changed.