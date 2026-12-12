# SnowBall 11.18.12 — Two-day rolling engine state

## Changed

- KOR and USA now keep independent persisted engine-reset dates.
- Confirmed direction, EMA5/EMA20 crossover state, and saved 5-minute BOS/structure context carry over the intermediate market date.
- A full direction/EMA/structure reset occurs only after two calendar dates have elapsed since that market's last full reset.
- KOR regular-session open/close boundaries now mark the daily session without clearing rolling engine state.
- Daily trade/loss counters, daily equity baselines, market-close flags, and scheduled liquidation retain their daily cadence.
- Explicit `/reset kor` and `/reset usa` commands remain immediate and market-scoped.

## Safety and scope

- KOR and USA reset clocks remain independent; one market's rollover cannot clear the other market's active direction or state.
- KST and New York market-date handling remain unchanged.
- No EMA thresholds, reversal confirmation rules, BOS/CHoCH decisions, order sizing, order routing, AUTO controls, or stop-loss settings were changed.

## Validation

- Added regression tests for the two-calendar-day reset interval.
- Added checks that daily risk resets remain separate from the two-day strategy-state reset.
- Added checks that KOR open/close session markers no longer perform daily engine resets.
- Added checks for saved EMA/direction carry-over and immediate manual reset behavior.

## Version

- `server.py`: `VERSION = "11.18.12"`
- README current source version aligned to 11.18.12.
