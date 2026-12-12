# SnowBall 11.30.42 — Exclusive KOR / USA Decision Engine schedule

## Schedule (KST)

- KOR Decision Engine evaluates from **08:00 inclusive to 16:00 exclusive**.
- USA Decision Engine evaluates from **16:00 inclusive to 08:00 the following day exclusive**.
- The two windows cover the full day without overlap or a gap.

## Runtime enforcement

- Both worker loops check the shared KST window helper before collecting/scoring market data.
- Direct KOR/USA tick calls return `OUTSIDE_ENGINE_WINDOW` without evaluating, publishing a result, or mutating Decision Engine state when invoked outside their assigned window.
- The direction-application and BUY helpers enforce the same window as a final strategy-level guard.
- The KOR strategy entry point also rejects calls outside 08:00–16:00 KST before updating or fetching its scoring inputs.
- Startup messages and worker transition logs report each engine's assigned schedule and ACTIVE/SUSPENDED state.

## Position safety retained

- The independent Decision Engine position-exit monitor continues to poll KOR and USA holdings.
- Stop-loss, manual-position protection, pending-order reconciliation, and regular-session order gates are not disabled by the scoring schedule.
- This change does not alter score weights, direction thresholds, reversal confirmation, position sizing, or the regular-session trading windows.

## Version

- `server.py`: `VERSION = "11.30.42"`
- `decision_engine.py`: `VERSION = "11.30.42"`
