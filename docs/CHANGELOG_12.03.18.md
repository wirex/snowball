# SnowBall 12.03.18 — USA ETF latest completed-data fallback

## Shared missing-data handling
- Generalize the previous-cycle fallback from QQQ/SOXX-only DAY anchors and slow IEF/UUP context to all six USA ETF inputs: QQQ, SOXX, VIXY, USO, IEF, and UUP.
- When an ETF has no usable current-session trend, search that symbol's own SQLite database for the newest completed 5-minute session/cycle group with a valid trend.
- If that cycle has only 1-minute candles, aggregate its own completed 1-minute bars into real 5-minute candles and run the same trend-quality checks.
- Keep exchange, source session, and trade-cycle groups separate; never splice candles across a session or venue to manufacture continuity.
- Use the common 10-candle trend model for QQQ/SOXX and the existing support-ETF sparse regression (at least 4 real 5-minute candles spanning 15 minutes) for VIXY/USO/IEF/UUP.
- Retain a newer current-session quote when available. Fill missing quote/time and missing momentum horizons from that ETF's latest valid stored history. If there is no current snapshot, rebuild it from the newest valid per-symbol history.
- Preserve the existing per-factor scoring, fixed weights, and DATA_WAIT behavior when an ETF has no valid stored history at all.
- Record the fallback basis, source exchange/session/cycle, candle counts, timestamp, and age in `usa_latest_history_fallback`.

## Validation
- Add a market-data regression test covering all six USA ETFs in a DAY session with only one current 5-minute candle and a complete previous REGULAR session in each symbol DB.
- Assert each ETF receives the latest valid prior-cycle trend and that the USA forecast no longer stops at DATA_WAIT.
- Source versions synchronized to `12.03.18`.
