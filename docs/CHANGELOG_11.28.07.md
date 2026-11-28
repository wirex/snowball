## 11.28.07 — KOR pre-open directional analysis

### Main changes

- KOR direction analysis starts during the 08:00 pre-open monitoring window, not only after 09:00.
- The initial directional bias combines the KOSPI 200 night-session close, 08:45–08:59 F-session futures quotes, available 5-minute and 10-minute futures momentum, and the 08:59 KODEX 200 indicative auction gap.
- Futures direction uses a weighted vote across all available horizons. A single short 5-minute move no longer overrides the broader 10-minute, day-session, and overnight context by itself.
- Agreement between futures and the KODEX 200 indicative auction price produces a strong bias. One directional source produces a moderate bias. A direct disagreement is recorded as a conflict and waits for regular-session structure.
- The pre-open bias is published separately as market direction. Trade direction remains NEUTRAL and pre-open direction is explicitly non-actionable.
- After 09:00, completed regular-session 3-minute structure and BOS supersede the pre-open candidate. A disagreement stays visible as a wait state until regular-session confirmation.

### Order safety

- No synthetic regular-session candles are created from pre-open prices.
- No KOR VWAP/BOS or new-order evaluation runs before 09:00 KST.
- Actual KOR new orders remain restricted to the regular session and retain the existing /auto on, balance, order-safety, risk, VWAP, BOS, and flow checks.
- The USA trading path is unchanged.

### Tests

- Updated KOR strategy tests verify multi-horizon futures voting, pre-open directional state, and conflict handling.
