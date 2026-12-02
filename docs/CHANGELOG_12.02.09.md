# SnowBall 12.02.09 — Fix shared trend analyzer import

## Fixed
- Replace the stale `market_regime_strategy.analyze_trend` import in `server.py` with the active `analyze_completed_close_points` adapter.
- Route KOR USD/KRW context through the shared `analyze_usa_trend` / `analyze_completed_trend` implementation instead of a removed legacy price-only analyzer.
- Convert Yahoo KRW=X close-only minute samples into timestamp-preserving flat OHLC source bars. Exclude the currently forming minute and retain the shared engine's complete-five-minute-bucket requirement.

## Regression coverage
- Assert that the server imports the currently exported adapter and does not import the retired `analyze_trend` symbol.
- Verify that 60 completed minute samples produce 12 completed five-minute trend bars while a forming minute is excluded.

## Version alignment
- `server.py`: `VERSION = "12.02.09"`
- `decision_engine.py`: `VERSION = "12.02.09"`
- `forecast_engine.py`: `VERSION = "12.02.09"`

## Validation
- Pending GitHub Actions on this pull request.
