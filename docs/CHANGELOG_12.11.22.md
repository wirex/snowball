# 12.11.22 — USA Vertex Detection V3

## Active direction strategy
- Retire VERTEX_DETECTION_V2 as an active strategy and activate VERTEX_DETECTION_V3 for USA SOXL.
- Use completed SOXL 1-minute bars only. Do not aggregate them into 15-minute bars for official direction.
- Confirm inverse pivots from a seven-bar structure: 4 left bars including the candidate and 3 completed right bars. The earliest possible confirmation is after the third right-side 1-minute bar completes; missing/stale bars delay confirmation.
- Preserve the existing 0.3% close-reversal filter for inverse-pivot confirmation. This filter can require more than the minimum three-minute right-side wait.
- A newly confirmed inverse-pivot high above the preceding confirmed inverse-pivot high establishes BULLISH.
- A lower inverse-pivot high alone does not reverse BULLISH. BEARISH is confirmed when one completed 1-minute candle closes below the previously confirmed inverse-pivot-high level. Intrabar wick penetration does not count.
- V3 does not calculate or depend on standard pivots, pivot lows, or standard-pivot ATR early exits.

## Trading integration
- BULLISH maps to SOXL; BEARISH maps to SOXS.
- Rapid-move thresholds remain 1m ±1.00%, 2m ±1.25%, and 3m ±1.50%, with no 4m/5m threshold. Confirmed rapid moves remain V3 overrides.
- Preserve existing AUTO OFF observation-only behavior, AUTO ON account adoption and 180-second opposite-holding grace, SELL-to-broker-confirmed-flat-before-BUY sequence, session windows, pending-order checks, manual-position protection, and risk controls.

## Source versions
- `server.py`: `VERSION = "12.11.22"`
- `decision_engine.py`: `VERSION = "12.11.22"`
- `forecast_engine.py`: `VERSION = "12.11.22"`
