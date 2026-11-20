# Version 11.20.16 — Use five completed candles for EMA20 slope

## Direction angle

- Keep EMA20 calculated from completed 1-minute candle closes in every session.
- Measure the EMA20 slope from the current EMA20 to the EMA20 five completed 1-minute candles earlier.
- Fix the slope lookback at 5 candles; stale external `SESSION_EMA_SLOPE_LOOKBACK_BARS` values no longer override it.
- Keep the existing direction thresholds: BULLISH above +3°, BEARISH below -3°, and NEUTRAL from -3° through +3°.
- Require at least 25 completed 1-minute candles to initialize the EMA20 and its five-candle slope comparison.
- Show the five-candle lookback explicitly in the QUANT diagnostic log.

## Validation coverage

- Update the source-version and README assertions to 11.20.16.
- Add a regression test that enforces the fixed five-candle slope window and warm-up requirement.
