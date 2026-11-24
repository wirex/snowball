# 11.25.02 — Add BOS/CHoCH priority direction algorithm

## Strategy authority
- Add `BOS_CHOCH_5M_ALGORITHM_ENABLED` (default `True`) as a distinct 5-minute structure direction algorithm.
- A confirmed completed 5-minute BOS/CHoCH event has higher priority than the existing session EMA20 direction.
- Once BOS/CHoCH owns direction, EMA angle changes, EMA crosses, 1-minute persistence changes, and EMA reversal-watch signals cannot flip the final direction or request an EMA-only exit.
- The structural direction remains latched until a new confirmed 5-minute BOS/CHoCH event changes it.
- On a confirmed new structural event, emit a `BOS_CHOCH_5M` trade event so the selected ETF follows the structural direction, even when EMA points the other way.
- If no confirmed 5-minute structural direction exists, retain the session EMA20 direction as the fallback.
- Keep the 1-minute price-shock detector observation-only. A price shock is not treated as a completed 5-minute BOS/CHoCH event.

## Safety and execution
- Keep AUTO/session-time gates, whipsaw shutdown/cooldown, daily risk limits, order verification/retries, manual-position protection, Hard Stop, and market-close controls unchanged.
- Do not use the KOR EMA/RSI secondary BOS filter to veto a confirmed `BOS_CHOCH_5M` direction event.
- The executor repeats the BOS trigger requirement and skips EMA-only persistence gating while BOS/CHoCH owns direction.

## Validation status
- Updated source-level integration tests and manager tests for bullish BOS overriding a later bearish EMA event, EMA flips being ignored while the structural latch is active, and an opposite CHoCH being the only event that releases/flips the latch.
- Runtime broker execution and live Telegram behavior were not exercised by this change.

## Version
- `server.py`: `VERSION = "11.25.02"`
