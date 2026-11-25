# 11.26.02 — Separate LOOP trading audit and SPLIT accumulation watch

## Changes
- SOXL/SOXS swing-loop lifecycle, waiting/position status, order-pending, balance reconciliation, confirmed buy/sell fills, and cycle-close events are appended to the existing Google Sheets worksheet named LOOP.
- The independent daily SOXL/SOXS accumulation/DCA watcher records are appended to the existing SPLIT worksheet.
- LOOP rows include KST time, cycle/ticker/direction, PAPER/LIVE mode, session, tranche/order/fill details, position/average/current price, return and P&L, equity allocation, watcher state, and reason/details.
- SPLIT rows include ticker/direction, completed daily bar date, stage/score, drawdown, RSI/ATR, price zones and BUY1/BUY2/BUY3 reference prices, risk gates, selling-pressure easing, SOXX/PHLX SOX, macro rates/credit, seasonality, score components, and detail JSON.
- Existing headers are preserved; missing audit columns are appended to the right. Empty sheets receive a header row.
- Google Sheets operations run in background writer threads and use the existing sheet-write lock/quota guard.

## Safety
- Both writers target only the user-created LOOP and SPLIT worksheets. They never create replacement worksheets.
- No entry, exit, tranche allocation, risk limit, KIS order, or market-session decision was changed.
- Existing Telegram/TRADING summaries are retained; LOOP and SPLIT are additional audit destinations.
- LOOP status rows are emitted only on changes or a 30-minute heartbeat; no row is appended on every 5-second poll.
- Uncertain broker-order outcomes are marked ORDER_PENDING/ORDER_RECONCILED rather than being labelled as verified fills.

## Validation
- Added tests/test_soxl_loop_split_sheet_logging.py for sheet targeting, header preservation, missing-tab handling, SPLIT metrics, and lifecycle routing.
- Source-level post-edit checks confirm the VERSION constant and both worksheet targets. Runtime tests have not yet been executed in the user's deployment environment.

## Version
- server.py: VERSION = 11.26.02
