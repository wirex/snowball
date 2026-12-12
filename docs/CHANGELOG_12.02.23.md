# SnowBall 12.02.23

## USA ETF freshness
- Keep the USA Decision Engine scheduled 24 hours a day.
- Require fresh completed ETF data for directional scoring in every session: 180 seconds for QQQ, SOXX, VIXY, USO, IEF, and UUP when sourced from 1-minute snapshots.
- Keep the existing 120-second native 5-minute-only SOXX completion grace, for a 300-second total freshness limit.
- Ignore the legacy `off_session` flag in USA scoring so previous-session cached quotes cannot be counted as current directional inputs.
- When feeds are stale or unavailable, retain the existing PARTIAL/DATA_WAIT behavior and do not synthesize candles. Re-score repeated completed-bar keys for freshness only, returning `evaluated=False` so they do not count as new confirmation samples.

## Neutral exit notifications
- Continue requiring two distinct consecutive NEUTRAL samples before requesting a USA holding exit.
- Persist the same `MARKET_REGIME_NEUTRAL_2_SAMPLES` exit reason and announce the initial request once.
- Continue calling the exit manager on later fresh samples so a request preserved while `/auto OFF` can execute after the user enables automatic trading.
- Preserve `/auto OFF` order blocking and all existing order/session/risk gates.

## Unchanged
- Forecast weights, the 70% trend + up to 30% momentum blend, ±10 direction thresholds, 60% weighted directional consensus, per-symbol SQLite storage, and overnight USA position holding are unchanged.
