# 11.11.17 — Require EMA baseline for structural actions

## Safety fix
- Preserve the prior safety behavior: when EMA has no valid BULLISH/BEARISH baseline, a BOS/CHoCH event alone cannot create an entry or exit action.
- Once a valid EMA-based final direction exists, newer completed BOS/CHoCH events can update that direction according to event ordering.
- A temporary EMA data gap does not erase an already established final direction.

## Validation
- Added a regression test ensuring NEUTRAL EMA plus a fresh structural event does not create a structural exit.
