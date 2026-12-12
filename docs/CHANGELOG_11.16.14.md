# Changelog — 11.16.14

## EMA520 owns reversals; 5-minute BOS/CHoCH is context-only

- Removed the active 5-minute countertrend structure gate that could roll a completed EMA5/EMA20 direction change back to the previous direction.
- EMA520 completed 1-minute confirmation and the existing adaptive FAST / three-bar confirmation policy now decide the final direction without a 5-minute structural veto.
- Each fresh 5-minute BOS/CHoCH event stores the EMA520 direction present at event time, its relation to the structure event (ALIGNED / COUNTERTREND / NO_BASELINE), and its EMA-relative context label.
- Fresh opposite-direction BOS or CHoCH events are reported as observation-only countertrend structure notices. The original 5-minute structural event type remains available separately.
- No BOS/CHoCH event independently changes final direction, submits an order, or liquidates a position.
- Preserved completed-bar processing, KST/NY source-time conversion, price-action shock freshness checks, EMA confirmation, FAST scoring, 10-minute whipsaw protection, AUTO/session/order gates, stop-loss and liquidation safeguards.

## Validation
- Added unit coverage for aligned, countertrend, and missing-baseline EMA/BOS relationships.
- Added regression coverage proving the 5-minute structure gate is absent from the EMA520 direction path.
- Updated README and `server.py` version together.

## Version
- `server.py`: `VERSION = "11.16.14"`
