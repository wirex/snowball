# Version 11.20.18 — Completed-bar Quant caching

## Change

- Keep the existing USA 2-second live price and risk-monitoring loop.
- Identify the newest completed 1-minute candle using the same forming-bar removal helper as the EMA engine.
- Recompute `master_quant_engine()` only when the active market, session, ticker, or completed-bar key changes.
- Reuse the previous Quant result between completed candles.
- Clear one-shot EMA direction-change and 5-minute BOS event flags on cache reuse, preventing an already processed event from being replayed.
- Write the `[QUANT]` diagnostic only when a new completed 1-minute candle is processed.
- If the completed-bar timestamp cannot be identified, fail open and keep recalculating; emit a throttled diagnostic instead of trusting a potentially stale cache.

## Preserved behavior

- USA polling remains at 2 seconds.
- Existing live quote checks, rapid-move guard, early-reversal observation, stop-loss thread, execution rules, EMA20 thresholds, and whipsaw protections remain unchanged.

## Version

`11.20.18` — confirmed by `VERSION = "11.20.18"` in `server.py`.
