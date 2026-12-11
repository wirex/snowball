# 12.11.26 — USA Vertex seven-bar logger runtime export fix

## Runtime NameError repair
- Export `_market_regime_usa_vertex_seven_bar_state_log` through the `install_market_regime_runtime` function list.
- The USA Vertex snapshot is rebound to the shared `server.py` namespace. It therefore resolves helper calls through that namespace, not the original `market_regime_runtime.py` module globals.
- The missing export caused `NameError: name '_market_regime_usa_vertex_seven_bar_state_log' is not defined` while evaluating the USA Decision Engine.
- Add a regression test confirming that the rebound snapshot and its helper resolve through the same shared namespace.

## Unchanged behavior
- No changes to Vertex direction rules, pivot confirmation, rapid-move thresholds, AUTO authorization, KIS order routing, session windows, or risk guards.
- The seven-bar diagnostic remains file-log only and throttled to once per minute.

## Source versions
- `server.py`: `VERSION = "12.11.26"`
- `decision_engine.py`: `VERSION = "12.11.26"`
- `forecast_engine.py`: `VERSION = "12.11.26"`
