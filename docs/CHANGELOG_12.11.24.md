# 12.11.24 — USA runtime startup indentation fix

## Startup repair
- Remove the orphaned empty `if not isinstance(position, dict):` statement in `market_regime_runtime.py` that caused an `IndentationError` during import.
- Preserve the existing entry-signal validation and the subsequent no-position account-holding adoption flow.
- No changes to direction calculations, AUTO behavior, session rules, order routing, pending-order reconciliation, or risk gates.

## Source versions
- `server.py`: `VERSION = "12.11.24"`
- `decision_engine.py`: `VERSION = "12.11.24"`
- `forecast_engine.py`: `VERSION = "12.11.24"`
