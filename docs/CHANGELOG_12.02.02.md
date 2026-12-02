# SnowBall 12.02.02 — Unused code cleanup

## Removed
- Removed the disconnected GainzAlgo-style signal calculator, its local state, and the unused `snowball_gainz_context.py` module.
- Pruned unused Yahoo/Alpaca/StockData/Databento fallback collectors, provider credential loading, SOXX constituent weights, and the retired constituent/legacy scoring engine; retained KIS ETF snapshot handling and completed-bar trend helpers.
- Removed unused `usa_direction_state.py` and `strategy_liquidation.py` adapters and their isolated tests.
- Removed the unused secondary KOR worker-selection helper and its tests. The active KOR Decision Engine collector thread is retained.
- Removed the always-false market-open quiet guard and its unused setting.
- Removed unreferenced session/backtest/EMA warm-up helpers, redundant imports, and the commented-out legacy market-data implementation.

## Preserved
- KOR futures, investor-flow, and USD/KRW collection feeding the shared Decision Engine.
- USA KIS ETF-only Decision Engine and completed-bar warm-up/history.
- Order submission, fill/balance verification, pending-order recovery, ORB legacy holding/order migration, manual-position protection, range guard, and position exits.

## Version
- `server.py`: `VERSION = "12.02.02"`
- `decision_engine.py`: `VERSION = "12.02.02"`

## Validation
- Source-level reference audit performed across `server.py` and active runtime modules.
- Tests were updated to remove assertions for retired code while preserving current USA history and routing checks.
- Runtime test suite was not executed through the GitHub repository connector in this change.
