# 12.02.04 — KIS-only market-data test alignment

## Fixed

- Replaced an obsolete startup test that required the retired `_market_regime_provider_keys` helper and Databento/Alpaca credentials.
- The test now verifies that the market-data runtime exposes active KIS USA ETF snapshot adapters and does not reinstall the retired external-provider helper.
- The KIS-only runtime behavior and market-data implementation were not changed.

## Version

- `server.py`: `VERSION = "12.02.04"`
- `decision_engine.py`: `VERSION = "12.02.04"`

## Validation

- Re-run the 17-test Decision Engine startup suite.
- Run the market-data installer tests and complete unit test suite.
- Do not merge until the required checks pass.
