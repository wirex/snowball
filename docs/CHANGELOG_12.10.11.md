# 12.10.11 — Fix USA startup banner syntax

## Fix
- Close the missing string quote in the USA AFTER/GAP schedule segment of the startup banner in `server.py`.
- This resolves the `SyntaxError: unterminated string literal` raised while Python parses `server.py`.
- No session boundaries, trading permissions, liquidation logic, order behavior, or risk controls are changed.

## Version
- `server.py`, `decision_engine.py`, and `forecast_engine.py`: `VERSION = "12.10.11"`

## Validation
- Confirm the malformed source fragment is replaced and the three runtime version constants are aligned.
- Runtime Python compilation/test execution is still required in CI or the deployment environment.
