# Version 11.20.14 — Session EMA direction cleanup

## Session direction rules

- USA REGULAR: EMA20 on completed 1-minute candles.
- USA AFTER: EMA20 on completed 3-minute candles.
- USA DAY: EMA20 on completed 5-minute candles.
- USA PREMARKET: EMA30 on completed 3-minute candles.
- KOR REGULAR: EMA20 on completed 1-minute candles.
- The active session's configured EMA is the only direction source. No other timeframe confirms or delays it.
- The normalized EMA-angle rule remains: above +3° is BULLISH, below -3° is BEARISH, and the inclusive -3° to +3° range is NEUTRAL.
- Direction is recalculated on each newly completed configured candle. Forming candles and incomplete 3-minute / 5-minute aggregations are excluded.
- EMA warm-up uses only the same session type; different USA sessions are never mixed.

## Timestamp and reporting cleanup

- USA DAY data is converted to KST only to filter the Korean DAY-market window, then restored to New York exchange time before candle aggregation. Event ordering and whipsaw windows therefore use a consistent exchange-time bar key across USA sessions.
- Direction entry metadata and the displayed USA candle-close time use the active session interval (1, 3, or 5 minutes).
- Startup direction notices show only the active session EMA setting and one of BULLISH, BEARISH, or NEUTRAL.
- Removed the legacy EMA candidate-story scheduler from the live server path.
- Removed the obsolete MA120 startup-warmup text and duplicate previous-direction/evidence details.
- The Local AI approval-gate status log remains removed.

## Preserved execution safety

- A NEUTRAL direction blocks a new directional entry and does not default to the inverse ETF or force-close an existing position.
- Verified sell-before-buy switching, KIS fill / refreshed-balance checks, manual-position protection, AUTO and session gates, stop-loss handling, daily risk limits, whipsaw cooldowns, order retries, and market-close liquidation remain in place.
- The separate structure-based risk-only exit path remains independent of direction selection. It cannot confirm a direction or open the opposite ETF.

## Validation

- Added regression checks for the four USA session mappings, exact completed-candle aggregation, DAY KST filtering with New York event timestamps, three-state reporting, and active-session entry interval metadata.
- server.py version: VERSION = "11.20.14".