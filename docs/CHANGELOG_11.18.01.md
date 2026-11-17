# SnowBall 11.18.01 — Telegram color semantics

## Telegram header color contract

- The first colored circle on a directional alert is the current confirmed market direction:
  - 🟢 BULLISH
  - 🔴 BEARISH
  - 🟡 NEUTRAL / observation state
  - ⚪ UNKNOWN
- The second colored circle is the candidate or event state:
  - Active bullish candidate / upward rapid move: 🟢
  - Active bearish candidate / downward rapid move: 🔴
  - Candidate invalidated, expired, cancelled, withdrawn, or otherwise ended: 🟡
  - CHoCH / structure observation without a direction change: 🟡
  - Trade notice: destination/trade direction remains the second light.
- Rapid Move Guard recovery now uses the current market direction as the first light and 🟡 as the second light. Recovery does not imply a bullish direction.
- Active Rapid Move Guard alerts always show two independent lights, even when market direction and shock direction match (for example, `🟢 🟢`).
- KOR/USA [SESSION] lifecycle headers remain fixed as 🔵 ⚪.
- [USA 정규장 통계], [당일 누적 실현수익률], and [당일 가상매매 집계] report headers use 🔵, independent of the market direction.
- Combined messages normalize each SESSION/statistics title consistently, and repeated formatting replaces stale first lights instead of appending duplicates.

## Validation

- Added regression tests for current-direction / candidate-state separation, yellow terminal states, CHoCH observation, rapid-guard recovery, SESSION headers, and blue statistics reports.
- Updated candidate narrative tests to require yellow for both EXPIRED and INVALIDATED.
- No trading signals, thresholds, entry/exit logic, order handling, or risk controls were changed.

## Version

- `server.py`: `VERSION = "11.18.01"`
- README current source version aligned to 11.18.01.
