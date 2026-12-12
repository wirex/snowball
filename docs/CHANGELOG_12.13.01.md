# 12.13.01 — Independent AUTO1 RAPID and AUTO2 STR controls

## Strategy selection
- Keep `/auto` as a backward-compatible alias for `/auto1`.
- `/auto1 on|off` enables/disables only the USA RAPID strategy, using completed SOXL 1m/2m/3m changes with thresholds ±1.00% / ±1.25% / ±1.50%.
- `/auto2 on|off` enables/disables only USA STR V1.1.
- Both switches initialize OFF after every process restart.

## Priority and shared execution gate
- If both strategies are enabled, RAPID is evaluated first. Confirmed RAPID_UP/RAPID_DOWN (and conflicting rapid shock samples) take priority over STR for that completed-bar window.
- When RAPID takes priority, STR re-bootstraps through the shock bar and cannot replay that bar as an STR entry/reversal.
- When AUTO2 alone is enabled, the RAPID evaluator is not invoked.
- Shared KIS background account/order access is enabled when AUTO1 OR AUTO2 is enabled. It is blocked only when both are OFF. Disabling one strategy leaves the common gate ON while the other remains enabled.
- Keep KOR's existing engine and all shared account, session, pending-order, broker and risk safeguards.

## Version
- `server.py`: `VERSION = "12.13.01"`
- `decision_engine.py`: `VERSION = "12.13.01"`
- `forecast_engine.py`: `VERSION = "12.13.01"`

## Validation
- GitHub Actions validation is required before merge.
- No live KIS order or production deployment is performed by this source change.
