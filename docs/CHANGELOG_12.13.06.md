# 12.13.06 — KOR STR observer and KODEX history collection

## KOR parallel strategy pipeline
- Add a KOR-specific adapter around the shared completed-bar STR logic. It uses independent persisted state and maps BULLISH/BEARISH to KODEX 200 (069500) / KODEX inverse (114800).
- Run KOR RAPID first using the shared 1m ±1.00%, 2m ±1.25%, and 3m ±1.50% shock thresholds. A first shock is only a priority/exit observation; a next contiguous completed 1m bar must follow through by at least 0.10% before it becomes an entry candidate.
- Run STR only when RAPID does not hold priority. STR uses completed 5m EMA5/EMA13 trend qualification and completed 1m EMA9 pullback/breakout or failed-rebound structure.
- Run a separate KODEX 200 PROB wrapper using only completed 069500 bars, plus the shared relative-volatility/price-action entry-risk evaluator. Both gates are entry-only; they do not modify the official KOR execution path in this release.
- Persist up to 20,000 completed KODEX 200 1m bars in symbol_market_db/069500.sqlite3 across sessions for KOR PROB training and future historical comparison.

## Rollout safety
- Existing KOR VERTEX V3 remains the official direction and trade-signal engine.
- New KOR RAPID/STR/PROB/risk pipeline is observation-only. Its snapshots are written to server.log; it does not call the broker order adapter or publish trade events.
- Official replacement is intentionally deferred until KODEX 200 history is accumulated and a reproducible VERTEX-vs-STR replay can be completed. No profitability claim is made.
- AUTO state and existing order/risk safeguards are unchanged.

## Version
- server.py: VERSION = "12.13.06"
- decision_engine.py: VERSION = "12.13.06"
- forecast_engine.py: VERSION = "12.13.06"
- str_probability_engine.py: VERSION = "12.13.06"
- New KOR modules: VERSION = "12.13.06"
