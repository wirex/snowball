# SnowBall 12.06.06 — Restore KOR market-regime runtime

## Fix
- Restore the missing `_market_regime_kor_tick()` handler referenced by the KOR decision-engine entry point and runtime installer.
- Run KOR scoring, bidirectional flash protection, status publishing, and normal direction handling in the same order as the established USA tick path.
- Add a regression test covering installation and execution of each KOR tick stage.

## Version
- `server.py`: `VERSION = "12.06.06"`
- `decision_engine.py`: `VERSION = "12.06.06"`
- `forecast_engine.py`: `VERSION = "12.06.06"`

## Validation
- Regression test added to `tests/test_market_regime_scoring.py`.
- Runtime startup and the test suite must be confirmed by the repository CI before live trading.
