# SnowBall 12.01.01 — IEF/VIXY ETF proxies and market-data provider failover

## Data mapping
- Replace the live US10Y input with IEF (iShares 7–10 Year Treasury Bond ETF).
- Replace the live spot-VIX input with VIXY (short-term VIX futures ETF).
- Keep the existing internal scoring keys and configured weights (US10Y 10, VIX 5 in USA; US10Y 2, VIX 2 in KOR) so the parameter schema remains stable.
- IEF rising is treated as yields easing and therefore risk-supportive; VIXY rising is treated as volatility pressure and therefore risk-negative.
- VIXY is trend-only: spot-VIX percentage thresholds, VIX/VIX3M term-structure checks, and the forced Risk-Off override are not applied to VIXY.

## Provider routing
- Remove STOCKDATA_API_KEY from the live provider configuration.
- IEF/VIXY: Databento (EQUS.MINI by default), then Alpaca, Twelve Data, Yahoo Finance, and Yahoo backup.
- Other KIS-missing USA stocks/ETFs: Alpaca, Twelve Data, Yahoo Finance, and Yahoo backup.
- Alpaca defaults to IEX; SIP can be selected with ALPACA_DATA_FEED only when the account subscription supports it.
- Twelve Data requests one-minute bars with pre/post data enabled, subject to plan access.
- Provider credentials are read from LIVE_CONFIG/SETTING or environment variables. Credentials are never included in diagnostics.

## Preserved guards
- Completed and contiguous 5-minute structure still requires 49 bars.
- Constituent coverage remains at least 80%, with at least 15 actual names.
- API responses with insufficient history or stale candles remain diagnostic only and cannot authorize a direction or order.
- KOR and USA score weights and order-execution gates are unchanged.

## Version
- server.py: VERSION = "12.01.01".
- decision_engine.py: VERSION = "12.01.01".
