# SnowBall 12.04.10 — Compact USA ETF factor rows

## Change
- Shorten every USA ETF factor row to show raw signal → market contribution.
- Show the actual total-score contribution as market contribution × the fixed base factor weight.
- Keep directional-consensus effective weight separate and label it only when reduced.
- Shorten the latest completed-bar price comparison without changing its values.

## Example
- `🔴 VIXY: +17.1→-17.1 | 12% 반영 -2.05점 | $19.01 (+3.99%, +$0.73 vs 12/03 $18.28)`

## Preserved
- Market scoring, factor weights, direction confirmation, order execution, session controls, AUTO/MANUAL authorization, and risk controls are unchanged.
- KOR factor rows are unchanged.
