# 12.01.05 — KIS ETF context and partial-source diagnostics

- Reused one KIS overseas-stock 5-minute collector for IEF and VIXY in both the USA Decision Engine and KOR U.S.-market context.
- Kept the KIS-only rule: no Databento, Alpaca, Twelve Data, Yahoo Finance, or Yahoo backup substitution for IEF/VIXY.
- Preserved real KIS ETF price, source, exchange, and completed 5-minute bar count in diagnostics even when the 49-bar trend gate is not ready. Partial observations remain excluded from macro scoring.
- Changed session diagnostics to show IEF/VIXY as KIS-collected with their current bar counts, rather than incorrectly labelling partial KIS results as external/unavailable.
- Added regression coverage for partial quote visibility and KOR-context KIS routing.

Live KIS account access was not available in this editing session. The next running-server log is still needed to verify the actual values returned by KIS.
