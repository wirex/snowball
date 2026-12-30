# SnowBall 12.30.09

## Prevent stale USA reversal liquidation

- Before processing a stored USA reversal, compare its target with the current qualified official direction.
- Cancel an outdated reversal target before submitting its SELL leg when the live direction has changed.
- Preserve in-flight KIS orders and independent risk/stop-loss exit requests.

## Restore worksheet-selected market mode on startup

- Run `update_hybrid_market_mode()` immediately after `sync_sheet_settings()`.
- Apply the explicit KOR/USA selection from the SETTING worksheet to runtime market globals before worker threads start.

## Tests

- Add regression coverage for stale reversal cancellation, active-order preservation, independent stop-exit preservation, and worksheet mode initialization order.

## Version

- `server.py`: `VERSION = "12.30.09"`
- `decision_engine.py`: `VERSION = "12.30.09"`
- `market_regime_runtime.py`: `VERSION = "12.30.09"`
- `strategy_plugin.py`: `VERSION = "12.30.09"`
- `telegram_notification_runtime.py`: `VERSION = "12.30.09"`
- `trading_strategy.py`: `VERSION = "12.30.09"`
- `forecast_engine.py`: `VERSION = "12.30.09"`
- `market_regime_sheet_runtime.py`: `VERSION = "12.30.09"`
