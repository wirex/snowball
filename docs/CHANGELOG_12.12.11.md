# 12.12.11 — Apply Vertex Detection V3 to KOR

- Apply the same independent BULLISH inverse-pivot-high engine, BEARISH standard-pivot-low engine, and strict direction coordinator to both KOR and USA.
- KOR direction now uses only KODEX 200 (069500) completed KRX 1-minute candles; BULLISH routes to 069500 and BEARISH routes to 114800. USA remains SOXL completed 1-minute candles routed to SOXL/SOXS.
- Preserve V3 confirmation: 4 left bars including the candidate + 3 completed right bars, 0.30% close reversal/rebound, and a five-minute minimum interval between confirmed vertices.
- Add same-day KIS KRX 1-minute collection and per-symbol SQLite persistence for 069500; reject incomplete bars, pre-restart bars, stale bars, and prior-session data.
- Add independent KOR engine/coordinator state and startup direction restoration. Preserve KOR session windows, AUTO, broker balance, pending-order, manual-position, and risk protections.
- Retire KOR composite scoring as a direction authority; no legacy scoring/EMA/BOS/forecast/rapid-move path can override V3.
- Align the source version to `12.12.11`.
