# SnowBall 12.03.17 — Retired worksheet settings cleanup

## Removed inactive SETTING variables
- Remove `STOCKDATA_API_KEY`; it was copied into runtime configuration but no active market-data provider read it.
- Remove the `MARKET_TYPE` policy setting and its parser. The active market is selected by `CURRENT_MODE`; the Decision Engine remains the active signal engine.
- Remove `SIGNAL_CONFIRM_COUNT` and its obsolete `STMultHigh` / `STMultLow` update-log side effects. The active KOR/USA confirmation policy uses its own market-specific confirmation controls and Decision Engine confirmation rules.

## Preserved active control
- Keep `DUAL_MARKET_MONITOR_ENABLED`. It is read from SETTING, participates in KOR/USA mode routing, and gates the dual-market monitoring loop. Removing it would change the KOR context worker behavior while USA is active.
- Keep the USA-specific `USA_PREMARKET_SIGNAL_CONFIRM_COUNT` and `USA_REGULAR_SIGNAL_CONFIRM_COUNT` controls.
- Keep the legacy TRADING column-C migration from `MARKET_TYPE` to `DIRECTION_ALGORITHM`; this is a historical output-header migration, not a SETTING variable.

## Version
- `server.py`: `# Version: 12.03.17` and `VERSION = "12.03.17"`.
- `decision_engine.py`: `VERSION = "12.03.17"`.
- `forecast_engine.py`: `VERSION = "12.03.17"`.

## Validation
- Extend `tests/test_retired_risk_settings_removed.py` to cover removal of the unused worksheet keys and preservation of dual-market monitoring and USA-specific confirmation settings.
- Existing GitHub Actions runner-allocation failures occurred before any test steps; CI execution still needs to be observed on this PR update.
