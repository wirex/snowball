# 12.14.01 — Use the local project directory for runtime files

## Portable paths
- Derive `SYS_DIR` from the location of `server.py`, not from a specific user's `/Users/...` path.
- Resolve `config.json`, `service_account.json`, KIS token cache, engine state, journals, SQLite market data, logs, and AUTO state under the local project directory.
- Resolve the USA buffer under the same project directory rather than the process working directory.
- Update legacy analysis and backtest utility defaults to locate project data/configuration from their own source-file locations.
- Keep `config.json` and `service_account.json` excluded from Git; they remain local-only credentials.

## Safety and validation
- Preserve the startup default `AUTO_ENABLED=False` and `OBSERVATION_MODE=True`.
- This change does not alter trading signals, order routing, market sessions, or risk rules.
- Regression tests verify local path derivation and machine-independent runtime paths.
- Local full test suite: 817 tests passed before the portability regression tests were added; rerun the complete suite for this release.

## Version
- `server.py`, `decision_engine.py`, `forecast_engine.py`, and aligned active runtime modules: `VERSION = "12.14.01"`.
