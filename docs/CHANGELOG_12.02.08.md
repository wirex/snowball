# SnowBall 12.02.08 — Rename KOR Decision Engine context collector

## Changed
- Rename the KOR worker from `kor_session_vwap_thread` to `kor_decision_engine_thread`.
- Rename the KOR tick functions, serialization lock, state variables, and flow/FX helper functions to describe their actual Decision Engine context-collection role.
- Rename runtime log labels from KOR VWAP to KOR CONTEXT where they describe the active collector.
- Rename the account-runtime KOR holdings adapters to Decision Engine ownership names.

## Compatibility preserved
- Keep the existing `kor_vwap_strategy_state.json` on-disk filename so legacy KOR position/pending-order state can still be loaded and reconciled before migration.
- Keep historical Google Sheet setting keys intact; this change does not change their values or runtime behavior.
- Preserve the shared KOR/USA forecast calculation, market data, order path, position management, and execution safeguards.

## Version
- `server.py`: `VERSION = "12.02.08"`
- `decision_engine.py`: `VERSION = "12.02.08"`
- `forecast_engine.py`: `VERSION = "12.02.08"`

## Validation
- Source-level rename assertions added. Local full test suite must pass before merge.


## USA 24-hour analysis and centralized order blackouts

- Keep USA analysis and position monitoring active 24 hours a day.
- Block BUY and SELL orders, including protective and risk-management orders, during all three centralized blackout windows.
- Preserve KST 07:00~10:00, KST 11:20~12:20, and New York 08:30~10:30 ET (DST-aware).
- Notify Telegram and Google Sheets independently when each blackout starts and ends.
- Preserve the KOR Decision Engine context-collector naming cleanup.

## Validation

- Python compilation passed.
- Full test suite: 326 tests passed.
