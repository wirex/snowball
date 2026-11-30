# 12.01.04 — KIS-only IEF/VIXY macro ETF collection

- Added direct KIS overseas-stock 5-minute candle collection for IEF (US10Y proxy) and VIXY (VIX proxy).
- IEF uses the KIS NAS route. VIXY tries AMS first and NAS second because KIS does not expose a separate Cboe BZX exchange code.
- Disabled Databento, Alpaca, Twelve Data, Yahoo Finance, and Yahoo backup fallback for these two critical macro ETF inputs.
- A missing, stale, or shorter-than-49-contiguous-completed-5-minute-bars KIS result remains missing/partial and keeps the USA Decision Engine in DATA_WAIT. No external series is substituted.
- Other SOXX constituent, SOXX, SOX-index, NQ, WTI, DXY, and existing fallback routes remain unchanged.
- Added regression tests for KIS-only IEF/VIXY routing and the no-external-fallback contract.

Live KIS access was not available in this editing session; the collector is wired to the existing KIS overseas-stock minute endpoint, but the first real response for IEF/VIXY still needs runtime verification.
