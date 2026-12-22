# SnowBall 12.22.13 — Pre-BOS 3m Structure Priority

## Scope

USA / SOXL official direction only. KOR direction logic, broker execution, position reconciliation, order sizing, session limits, and risk controls are unchanged.

## Direction rules

- Normal market: a completed 3-minute BOS must agree with the completed 5-minute trend.
- A confirmed HH+HL sequence is a bullish pre-BOS structure candidate; LH+LL is bearish. These become leading candidates before BOS is crossed.
- The latest completed 1-minute bar and rolling three-minute move must both agree with the candidate direction, with the rolling move at least 0.10%.
- The next completed 1-minute bar must continue at least 0.10% in the same direction. Only then can the pre-BOS structure candidate change the official direction, even when the 5-minute trend is still WAIT or lagging.
- While an opposite structure candidate is active but not confirmed, the published direction and worksheet DECISION are WAIT. The previous confirmed direction stays in the strategy state and is reported separately; it is not published as a BUY/SELL decision.
- If the candidate sequence changes, the next 1-minute bar fails to follow through, bars are stale/discontinuous, or a confirmed rapid move conflicts with the structure, no direction flip is emitted and the unresolved opposite-structure state remains WAIT while that structure persists.
- Pending confirmation is discarded on process restart; old pivot history is not restored.

## Diagnostics

The strategy reports the 3-minute swing sequence, pre-BOS candidate direction/active state, latest 1-minute momentum, next-bar continuation percentage, 5-minute trend, BOS levels, last confirmed direction, and whether WAIT overrides the prior-side signal.

## Safety

The strategy remains analysis-only. A confirmed direction event still passes through existing AUTO, session, account, order, and risk gates. No broker or order-management code was changed.
