# 12.14.04 — Remove unreachable legacy server code

## Removed
- Removed the unreferenced KOR/USA virtual-observation portfolio functions. Static call-graph inspection found no runtime, module, or test entry point to these routines.
- Removed the unused check_market_time() legacy session router and its unreachable NY time-label and daily realized-summary helpers.
- Removed the orphaned observation-journal path constants and virtual-capital/slippage defaults.
- Removed the now-unused format_usa_ny_kst_time_label import from server.py.

## Preserved
- Live KOR/USA Decision Engine, USA STR/PROB, KOR Vertex, rapid-move handling, KIS data collection, order execution, fill recording, pending-order reconciliation, position adoption, session policy, AUTO authorization, and all risk guards.
- _trade_currency_amount remains because the order-execution runtime uses it for actual fill notifications.
- Existing observation_trade_journal.json and usa_observation_trade_journal.json files, if present, are left untouched. This change removes code only; it does not delete persisted user data.

## Validation
- Static AST call-graph and cross-module reference inspection performed against the exact main source.
- Python 3.14.6: compileall checks passed; full unittest discovery passed 826/826 tests in 42.886s.
