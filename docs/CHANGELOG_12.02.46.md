# 12.02.46 — Align runtime installer contract test

## Test contract
- Include `_symbol_market_db_get_slow_5m_history`, `_symbol_market_db_upsert_trend_context`, and `_symbol_market_db_get_trend_context` in the expected installed market-data function set.
- These three helpers were already exported by `install_market_data_runtime`; the test's expected set had not been updated to include the 12.02.42 additions.

## Preserved behavior
- No production runtime, IEF routing/history, token persistence, scoring, order, or risk behavior changes.
- The 12.02.45 IEF NASDAQ isolation and KIS OAuth cache/403 diagnostics are unchanged.

## Validation
- User-reported 12.02.45 results: token-store suite 7/7 passed; market-data runtime suite 32/32 passed; server runtime module suite had one failure caused by the stale expected installer set.
- The expected-set assertion is corrected in this release; rerun all three focused suites.
- `server.py`, `decision_engine.py`, and `forecast_engine.py` declare `VERSION = "12.02.46"`.
