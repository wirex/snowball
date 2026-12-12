# 11.26.17 — USA SOXX ORB risk-monitoring hardening

## Included
- Keep SOXX as the sole technical signal source during the USA regular session; SOXL/SOXS are execution instruments only.
- Keep the 30-minute opening range, 15-minute EMA20/EMA50 regime, completed 5-minute breakout/retest/add logic, and completed-bar data policy.
- Fix the neutral-regime early return so an existing strategy-owned position continues to receive stop, 1.5R partial-profit, ATR trail, structure-reversal, and 15:50 ET time-exit checks. A neutral regime still blocks new entries and adds.
- Fix the 15:15 ET entry cutoff so it blocks only new entries/adds; it no longer skips active-position risk processing on completed 5-minute bars.
- Keep the existing central KIS pre-flight/risk gate and account-equity daily-loss limit on each live order.

## Settings and operation
- `USA_SOXX_ORB_ENABLED=TRUE`
- `USA_SOXX_ORB_MAX_ALLOC_PCT=50` (1–100% of current KIS orderable quantity; not total equity).
- Server startup remains observation mode / AUTO OFF; real orders require `/auto on`.
- Existing/untracked SOXL/SOXS positions are not automatically adopted.

## Validation limits
- Source-level change and GitHub commit verified.
- No live KIS order, broker fill, or historical profitability test was run in this change.
- Macro/earnings event blackout and a dedicated two-stop-per-day lock are not included in this patch.
- Prior 11.26.16 synthetic test claims were documented in its changelog; they were not rerun here.

## Version
- `server.py`: `VERSION = "11.26.17"`
