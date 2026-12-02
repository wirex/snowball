# 12.02.43 — Align USA route diagnostics regression with age-independent scoring

## Test contract
- Rename the multi-route USA collector regression to state explicitly that it checks freshest-minute selection without an age gate.
- Keep the selected snapshot assertion for the freshest route and its observed quote age.
- Assert per-route completed-bar counts and trend-readiness status instead of the retired route-level `age_sec` / `STALE` scoring classification.

## Preserved behavior
- No market-data collection, quote selection, scoring, weights, session, order, or risk behavior changes.
- USA scoring remains independent of ETF quote/trend age; age remains available on the selected snapshot for diagnostics.
- 12.02.42 IEF/UUP SQLite slow-history runtime-binding and KIS route fixes remain unchanged.

## Validation
- User-reported run on 12.02.42: `test_market_data_runtime.py` ran 32 tests with one error caused by the outdated route-diagnostic expectation.
- The revised test has not yet been run; rerun `python3 -m unittest discover -s tests -p "test_market_data_runtime.py"` on this branch.
