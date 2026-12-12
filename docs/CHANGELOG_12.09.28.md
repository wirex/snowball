# 12.09.28 — SOXX live HH/HL/LH/LL crossing monitor

## Behavior
- Reuse the latest confirmed SOXX 1-minute pivot levels (HH/HL or LH/LL) and the already-refreshed USA quote cache; the observer does not make additional KIS quote requests.
- Detect both upward and downward crossings for the active pair: HH breakout/re-entry and HL breakdown/reclaim in HH/HL structure; LH reclaim/rejection and LL breakdown/recovery in LH/LL structure.
- Send an immediate Telegram notice when the live quote crosses a level, clearly marked as unconfirmed.
- Send a separate notice when a newly completed 1-minute close crosses the same level.
- Seed silently at process start and whenever confirmed pivot levels change. Ignore stale quote/bar data and unchanged quote/bar timestamps.
- Keep notifications observation-only: no changes to official direction, Decision Engine scores, SOXL/SOXS entries/exits, AUTO, session/risk gates, or TRADING worksheet rows.

## Version
- `server.py`: `VERSION = "12.09.28"`
- `decision_engine.py`: `VERSION = "12.09.28"`
- `forecast_engine.py`: `VERSION = "12.09.28"`

## Validation
- Added focused unit tests for all four level types, reverse crossings, live alerts, close confirmation, duplicate suppression, and stale quote rejection.
- GitHub Actions results are checked on the pull request; no live broker-order test is performed by this observer.
