# SnowBall 12.01.21 — Retire orphaned strategies and duplicate execution paths

## Removed
- Deleted the unused GainzAlgo 1-minute BUY/SELL algorithm, its local state, completed-5-minute context module, and dedicated tests.
- Removed the old USA 1-minute KIS price-buffer/volume collector and session-archive recovery path. The KOR KIS constituent minute adapter remains.
- Removed the inactive USA AFTER-to-DAY backtest/observer and its Telegram commands.
- Removed the duplicate EMA/BOS `execute_decision()` switch engine, which had no live call sites. The actual KIS broker execution path remains.
- Removed the old CHOP breaker and rapid-move guard, which were called only from that detached execution engine.
- Removed unused AUTO-OFF shadow portfolios and their virtual daily P&L summaries; AUTO-OFF broker-order blocking remains unchanged.
- Removed the orphaned backtest event writer and legacy runtime modules/tests.

- Extracted Google Sheets settings synchronization and worksheet logging into `google_sheets_runtime.py`.
- Extracted Telegram transport, filtering, and log fan-out into `telegram_delivery_runtime.py`.

## Retained
- Decision Engine KOR/USA completed-source market snapshots and score computation.
- KOR KIS constituent minute collection, futures/spot flow, and USD/KRW context.
- Daily Decision Engine order submission, current account-position adoption and pending-order reconciliation.
- KIS order submission, fill/partial-fill verification, fresh-balance checks, manual positions, risk controls, stop/exit management and market-close handling.
- Existing USA session continuity and completed 5-minute context used by the active Decision Engine.

## Version
Both source declarations were `12.01.20` before editing. Both `server.py` and `decision_engine.py` now declare `VERSION = "12.01.21"`.
