# 12.02.47 — Direction-aware USA NEUTRAL exit confirmation

## Behavior change
- Replace the unconditional two-NEUTRAL-sample USA exit with a rolling score comparison while a USA ETF position is held.
- For a BULLISH position, request exit only when the next eligible NEUTRAL score is lower than the previous NEUTRAL score.
- For a BEARISH position, request exit only when the next eligible NEUTRAL score is higher than the previous NEUTRAL score.
- Equal or improving scores keep the position and roll the reference score forward.
- Once score deterioration triggers an exit request, preserve the trigger and retry the exit manager on later fresh samples until the exit is resolved.
- Returning to the held BULLISH/BEARISH direction, a non-scoreable/data-wait sample, or having no open managed position clears the unfinished neutral-score comparison.
- The existing opposite-direction two-sample reversal path remains unchanged. KOR behavior is unchanged.
- Actual order submission still uses the existing exit manager, observation-mode check, regular-session sell gate, balance validation, and pending-order reconciliation.

## Examples
- BULLISH: 5 → 8 (hold, update reference) → 8 (hold) → 7 (exit request).
- BEARISH: -5 → -8 (hold, update reference) → -8 (hold) → -7 (exit request).

## Tests
- Added tests for bullish and bearish score direction, equality, rolling reference updates, sticky exit confirmation, and missing-score reset.
- User-reported 12.02.46 focused tests passed: 54/54. The new 12.02.47 tests have been added but were not executed in this remote editing session.
- Source declarations are aligned at `VERSION = "12.02.47"` in server.py, decision_engine.py, and forecast_engine.py.
