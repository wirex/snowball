# 11.30.08 — One entry per market day

## Entry
- KOR monitors from 09:00 KST and makes its only direction decision at 10:30 KST, 90 minutes after the regular-session open.
- USA monitors from NY 09:30 and makes its only direction decision at NY 10:00, 30 minutes after the regular-session open.
- BULLISH selects KODEX 200 / SOXL; BEARISH selects KODEX Inverse / SOXS; NEUTRAL, missing data, or a missed decision window means WAIT for the whole market date.
- The selected direction/date is persisted before a broker order. No later re-entry or opposite-ETF switch is allowed that day.

## Retired entry / exit paths
- Repeated KOR morning/afternoon VWAP entry setups disabled; the 10:30 market/futures/flow/FX assessment is retained as the sole KOR direction source.
- Fast Stochastic BUY calculation and order submission disabled.
- Generic EMA/BOS direction-switch execution disabled.
- Alternate 1m EMA countertrend and 5m EMA/BOS risk-exit queue disabled; the held instrument's completed 3m Bearish BOS manager owns the strategy exit.
- USA SOXX ORB and all other legacy automatic BUY paths are blocked at the broker-order gate unless authorized by the daily strategy.
- Manual Telegram orders remain separately authorized.

## Exit
- The unified manager monitors the ETF actually held, including inverse ETFs, with completed 3-minute Bearish BOS.
- Persisted legacy KOR VWAP / USA SOXX ORB holdings are reconciled and migrated after broker-balance verification.
- KOR forced close at 15:15 KST; USA forced close at NY 15:50.
- Existing pending-order, fresh-balance, manual-protection, /auto, regular-session, and risk checks remain active.

## Version
- `server.py`: `VERSION = "11.30.08"`.
