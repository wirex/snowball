# SnowBall 11.18.06 — Fix USA state restore syntax

## Fixed
- Removed the orphaned leading `and` in the USA fixed-trend-state restore predicate.
- Retained all restore checks: matching session date, valid current / initial directions, and a positive reference price.
- No market direction, EMA, BOS/CHoCH, entry, exit, order-routing, or stop-loss behavior was changed.

## Version
- `server.py`: `VERSION = "11.18.06"`
- README current source version aligned to 11.18.06.

## Validation
- GitHub Actions `py_compile` had exposed this second syntax error after the 11.18.05 state-dictionary fix.
- A new syntax / unit-test workflow run is triggered by this update.
