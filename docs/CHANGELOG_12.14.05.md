# 12.14.05 — Modularize the SnowBall server runtime

## Extracted without changing function bodies
- Telegram/logging/Google Sheets publication: telegram_notification_runtime.py
- KIS REST transport, OAuth, quotes, and KOSPI200 futures helpers: kis_transport_runtime.py
- Buy sizing, order/fill verification helpers, risk gates, and rapid-move trade guards: trade_risk_runtime.py
- Manual-position, range, and stop-loss monitors: position_guard_runtime.py
- KOR/USA session policy, session transitions, daily reset, and rollover: market_session_runtime.py

All extracted functions are rebound to the original shared server.py globals via bind_server_function. Their function bodies, signatures, order/risk rules, and state structures are preserved. Installers run after shared constants/state paths are initialized and before the first config load.

The actual order-submission, broker fill reconciliation, position adoption, and market-close liquidation supervisor remain in server.py in this phase.

## Validation
Python 3.14.6: compileall passed; full unittest discovery passed 826/826 tests (52.584s). GitHub Actions pending.
