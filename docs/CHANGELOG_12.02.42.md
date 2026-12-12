# 12.02.42 — Fix slow ETF runtime bindings and route regressions

## Runtime fix
- Export `_symbol_market_db_upsert_trend_context` and `_symbol_market_db_get_trend_context` through the market-data runtime installer.
- Rebound `_fetch_kis_usa_instrument_snapshot` now resolves its slow-trend SQLite read/write helpers from the shared server namespace.

## Regression test alignment
- Add the two helper functions to the runtime install contract.
- Update IEF/UUP route tests to match the corrected route table: DAY uses BAA; PREMARKET/REGULAR/AFTER use AMS.
- Keep the route table itself unchanged in this release.

## Preserved behavior
- 12.02.41 slow 5m history aggregation remains in place: native 5m bars plus only complete 1m-derived 5m buckets, with no synthetic candles.
- No USA score weights, freshness policy, order, session, or risk behavior changes.

## Validation
- Added/updated regression expectations for runtime binding and IEF/UUP routes.
- Awaiting a user-side run of `python3 -m unittest discover -s tests -p "test_market_data_runtime.py"` and the GitHub Actions result.
