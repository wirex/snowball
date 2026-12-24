# SnowBall 12.24.10

## Stronger USA EMA direction confirmation

- Keep the completed SOXL 3-minute EMA12/EMA26 engine as the first-stage direction proposer.
- Increase minimum EMA12/EMA26 spread from 0.03% to 0.10%.
- Increase minimum EMA26 slope (three completed 3-minute bars) from 0.02% to 0.05%.
- Require the same directional EMA conditions on two consecutive completed 3-minute bars before the EMA proposal can be BULLISH or BEARISH.
- Continue requiring the USA ETF Universe to independently confirm the same direction before publishing the official direction.
- A one-bar price spike or brief EMA alignment remains WAIT. Diagnostics expose the raw EMA candidate, number of passed confirmation bars, required bars, and active spread/slope thresholds.
- This change applies only to the USA/SOXL direction strategy. KOR direction, ETF scoring, order execution, AUTO behavior, sessions, position management, and risk controls are unchanged.
