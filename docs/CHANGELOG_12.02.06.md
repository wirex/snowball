# 12.02.06 — Unified KOR/USA Forecast Engine

## Architecture

- Added `forecast_engine.py` as the single KOR/USA forecast scoring authority.
- Kept KOR and USA KIS collection paths separate, but standardized their trend features: both normalize completed 1m OHLC bars, aggregate only complete 5m buckets, and call the same multi-horizon return + HH/HL/LH/LL completed-bar analyzer.
- Removed the separate KOR EMA20/50 trend scorer from the active data path. KOR futures, Samsung, Hynix, and USA ETFs now share the same completed-bar trend algorithm.
- Applied the same blend to every factor: 70% completed-bar trend + 30% 1m/5m/15m momentum.
- Kept market-specific source weights and directional transforms in the input profiles:
  - KOR: KOSPI200 futures 40%, Samsung 20%, SK hynix 20%, the six-ETF U.S. group 20%.
  - USA: QQQ 30%, SOXX 30%, VIXY 12%, USO 8%, IEF 12%, UUP 8%.

## Strict data sufficiency and direction confidence

- Every configured input is mandatory. Missing, stale, non-KIS, incomplete trend, or missing 1m/5m/15m momentum data returns `DATA_WAIT` with a null score.
- KOR U.S. context now requires all six ETFs and limits their age to 72 hours.
- USA keeps its session-specific freshness windows but now requires all six ETFs, not just QQQ/SOXX plus one risk ETF.
- Removed trend-only fallback when momentum is missing.
- KOR 1m/5m/15m momentum is calculated from timestamps, not row positions. A horizon with a minute-data gap larger than 90 seconds remains unavailable and forces DATA_WAIT.
- Momentum inputs must originate from an actual completed 1m snapshot. A 5m-only fallback cannot be relabeled as 1m/5m/15m momentum.
- `PARTIAL` results are normalized to `DATA_WAIT`; Telegram direction-change notifications and automatic direction application accept `READY` only.
- Direction still needs a score of at least +10 / at most -10 and at least 60% weighted factor consensus in the same direction.
- The displayed consensus ratio is not a probability estimate; calibration requires a separate historical out-of-sample backtest.

## Execution and recovery

- Kept order submission, fill verification, pending-order reconciliation, balance/position recovery, hard-stop monitoring, and manual-position protection in their existing runtime modules.
- This change does not rewrite broker execution or position-state persistence.

## Tests added/updated

- Assert missing KOR required inputs return `DATA_WAIT`.
- Assert every one of the six USA ETFs is required.
- Assert missing 15-minute momentum cannot fall back to the trend score.
- Assert a `PARTIAL` result cannot become a direction.
- Assert weak weighted consensus stays NEUTRAL even when the aggregate score crosses the numerical threshold.

## Version

- `server.py`: `VERSION = "12.02.06"`
- `decision_engine.py`: `VERSION = "12.02.06"`
- `forecast_engine.py`: `VERSION = "12.02.06"`

## Validation note

The changes are committed to a feature branch for review. GitHub Actions runner availability has been unreliable in recent runs; do not treat this changelog as evidence that the full test suite or live KIS collection passed. The live-data behavior and forecast accuracy still require separate validation and historical backtesting.
