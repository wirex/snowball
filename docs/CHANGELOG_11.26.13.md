# 11.26.13 — Dedicated KOR opening-range / VWAP strategy

## Main changes

- Added kor_session_vwap_strategy.py as an isolated deterministic strategy module for KODEX 200 (069500) and KODEX Inverse (114800).
- When KOR_SESSION_VWAP_ENABLED = True (default), the KOR data loop routes to this strategy and skips legacy KOR EMA/BOS direction/order decisions. The USA path is unchanged.
- 09:00–09:10 opening-range measurement uses completed one-minute bars only. Missing opening-range history is latched as a data gap and blocks new entries rather than reconstructing an incomplete range.
- Morning KODEX 200 entry (09:10–11:00) requires a two-completed-bar hold above OR high and VWAP, fresh foreign KOSPI200 futures net buying plus positive KOSPI spot foreign flow or explicit total program net buying, and at least a 0.60% five-session average daily range.
- At 10:30, Telegram receives a separate directional recommendation (KODEX 200 / KODEX Inverse / WAIT) with foreign, institution and individual futures/spot flow, program flow when an explicit total row exists, USD/KRW trend/stability, VWAP and OR levels. The advisory never submits an order. No pre-10:30 comparison snapshot, stale data, or missing core sources results in WAIT.
- Afternoon KODEX Inverse entry (11:30–14:40) requires a completed KODEX 200 VWAP breakdown, a retest from below, and a subsequent completed close below VWAP and the preceding close.
- Morning time exit defaults to 11:15. All strategy-owned positions receive an EOD exit signal/order at 15:15.
- Default settings: 95% of KIS orderable whole-share quantity, 0.40% hard stop, 0.65% take profit, 0.60% five-session average daily-range floor, 0.08% retest tolerance, investor snapshots every 180 seconds, and USD/KRW samples every 60 seconds.
- KOR state (opening bars, investor samples, FX samples, daily limits, pending orders and strategy-owned position) is persisted to kor_vwap_strategy_state.json.
- Existing/manual holdings are not adopted or closed by this strategy. Unknown holdings, stale/missing data, failed balances, or state-file errors fail closed. Pending SELL orders are not blindly resubmitted.
- The system still starts with OBSERVATION_MODE = True. /auto on is required to submit live automatic orders; /auto off leaves the strategy in signal-only mode.

## Data source and caveats

- KIS market investor snapshot: inquire-investor-time-by-market, TR FHPTJ04030000, using KOSPI200 futures (K2I / F001) and KOSPI spot (KSP / 0001).
- KIS program investor flow: investor-program-trade-today, TR HHPPG046600C1. A program total is used only when an explicit total row exists; category rows are not summed.
- KIS mock trading does not provide the required investor-time market flow. The 10:30 recommendation and flow-gated morning entries therefore remain unavailable in mock mode.
- USD/KRW intraday context is sourced from Yahoo Finance KRW=X one-minute chart data and is freshness-checked. The quote can be delayed, interrupted, or unavailable. The data does not identify the actual dollar seller.
- Inverse ETF tax is not approximated as a flat 15.4% per profitable trade. Future backtesting should model actual commissions, bid/ask spread, slippage, distributions and holding-period tax-base effects.

## Validation

- Added deterministic unit tests for completed-bar filtering, opening-range capture, the morning flow gate, afternoon failed-retest setup, time / stop / VWAP / EOD exits, USD/KRW freshness and the 10:30 score.
- Python unit tests and live KIS calls have not been run in the editing session. Real-account KIS validation is still required before enabling /auto on.

## Version

- server.py: VERSION = "11.26.13"
