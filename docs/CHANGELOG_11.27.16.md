# 11.27.16 — KOR 3-minute structure and entry signals

## Changes

- Aggregate exact three-minute candles from three completed KIS one-minute source bars. Incomplete buckets and buckets with missing source minutes are ignored.
- Timestamp each aggregate with its closing minute so the completed-candle decision time is explicit and the 09:57–09:59 candle remains part of the first-hour observation period.
- Replace the KOR 5-minute HH/HL trend filter plus 1-minute BOS trigger with a unified 3-minute HH/HL structure check and 3-minute BOS trigger.
- Use a 30-completed-candle structure/BOS lookback and confirmed swings requiring two completed candles on both the left and right sides.
- Move afternoon KODEX Inverse VWAP breakdown, retest and failure checks to completed 3-minute candles. Preserve a more accurate cumulative VWAP using the raw one-minute source data at each 3-minute close.
- Align the morning signal candle's VWAP comparison with the VWAP sampled at that completed 3-minute candle close.
- Clear persisted legacy 1-minute afternoon retest markers when migrating to the 3-minute state format.
- Preserve the existing KOR session schedule, investor-flow checks, daily-range filter, risk exits and order protections.
- Update README and regression coverage. Source version: VERSION = "11.27.16" in server.py.

## Validation notes

- Regression tests were updated for 3-minute aggregation, missing/incomplete source candles, swing structure, BOS timing, morning observation boundaries and afternoon VWAP retest sequencing.
- Test execution and live KIS/Telegram behavior must still be confirmed in the runtime environment; this changelog does not claim a live-market test.
