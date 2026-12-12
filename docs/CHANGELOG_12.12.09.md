# 12.12.09 — Apply Vertex Detection V3 to KOR

## Official KOR direction
- Retire the KOR composite-score direction as the authority for market direction and ETF entry/reversal.
- Use completed KODEX 200 (069500) KIS 1-minute OHLC bars as the sole official KOR direction input.
- Reuse the same VERTEX_DETECTION_V3 independent BULLISH/BEARISH engines and strict alternation coordinator already used by USA.
- Confirm pivots from a four-left-including-candidate plus three-right completed-bar structure, a close-based 0.30% reversal/rebound, and a five-minute minimum interval between eligible pivot vertices.
- Apply the same completed-bar rapid-move thresholds: 1m ±1.00%, 2m ±1.25%, and 3m ±1.50%. Rapid moves use the same side engines and coordinator and cannot bypass strict alternation.
- Give KOR its own persisted pivot-engine histories, coordinator state, and process-start fresh-bar cutoff. Do not reuse old KOR composite-score direction as V3 state.
- Keep KOSPI200 futures, Samsung, SK hynix, U.S. ETF context, foreign flow, USD/KRW and composite scores as diagnostic references only.
- Retire the competing KOR flash-flip order route; retain the separate KOR crash early-warning observer.

## Execution safeguards
- BULLISH maps to KODEX 200 BUY; BEARISH maps to KODEX Inverse BUY.
- On a direction switch, retain SELL → verified zero balance → BUY sequencing.
- Preserve KIS holdings reconciliation, manual-position protection, pending-order handling, /auto gate, trading sessions, worksheet order windows, daily risk limits and order verification.
- A V3-confirmed KOR structure event is the official direction trigger; remove the legacy extra two-sample direction delay for confirmed V3 events.
- Align active source VERSION declarations at 12.12.09.
