# SnowBall 12.01.02 — read provider credentials from config.json

## Changes
- Read DATABENTO_API_KEY, ALPACA_API_KEY, ALPACA_API_SECRET, and TWELVE_DATA_API_KEY from the existing server CONFIG object loaded from config.json.
- Environment variables override config.json; LIVE_CONFIG is only a last-resort runtime fallback.
- Export _market_regime_provider_keys through install_market_regime_runtime so function rebinding can resolve CONFIG/os in the server namespace.
- Remove duplicate empty market-data credential entries from LIVE_CONFIG; credentials remain in config.json.
- Never expose API-key values in diagnostics or commit them into source.
- Reject any pre-existing native macro input not explicitly identified as IEF/VIXY; fetch the requested ETF proxy instead.

## Preserved guards
- IEF remains the US10Y proxy; VIXY remains the volatility proxy.
- 49 contiguous completed 5-minute bars, 80% constituent coverage, 15 actual constituent minimum and trading-session order controls remain unchanged.

## Version
- server.py: VERSION = "12.01.02".
- decision_engine.py: VERSION = "12.01.02".
