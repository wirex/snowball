# 11.30.11 — Keep KOR fixed-time assessment independent

- The KOR 10:30 KST futures/spot-flow/USD-KRW assessment now runs regardless of the retired `KOR_SESSION_VWAP_ENABLED` switch.
- The old KOR VWAP entry setting defaults to OFF; the main KOR data/report path is invoked explicitly with automatic legacy entries disabled.
- KOR's only daily entry remains the saved 10:30 decision: BULLISH → KODEX 200; BEARISH → KODEX Inverse; otherwise WAIT.
- USA remains one decision at NY 10:00: BULLISH → SOXL; BEARISH → SOXS; otherwise WAIT.
- Existing daily decision lock, broker-level legacy BUY block, held-ETF 3m Bearish BOS exit, and EOD liquidation remain unchanged.
- Source version: `VERSION = "11.30.11"`.
