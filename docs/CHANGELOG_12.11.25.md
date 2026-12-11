# 12.11.25 — Vertex V3 trigger fix and seven-bar diagnostics

## Runtime exception repair
- Assign `trigger_type` before constructing the `exit_by_direction` mapping in `analyze_usa_vertex_detection_v3`.
- This prevents `UnboundLocalError` when a bearish direction transition is being translated into a trade signal.

## Bearish confirmation consistency
- Remove the remaining single-close break of an inverse-pivot price as a BEARISH trigger, including the restart/bootstrap path.
- Keep BEARISH confirmation limited to five consecutive completed close-to-close declines after the latest confirmed standard pivot high.
- When no direction state is recoverable after restart, retain the separate five-consecutive-decline bootstrap.
- A lower inverse-pivot high alone remains observation-only.

## Seven completed 1-minute bar diagnostics
- Log the latest seven completed SOXL 1-minute candles before rapid-move and regular Vertex V3 evaluation.
- Each candle line includes KST timestamp, bullish/bearish/flat body state, close-to-close percentage, and OHLC values.
- Throttle this diagnostic event to once per minute; it is file-log only and does not generate Telegram trade alerts, worksheet trade rows, or orders.

## Source versions
- `server.py`: `VERSION = "12.11.25"`
- `decision_engine.py`: `VERSION = "12.11.25"`
- `forecast_engine.py`: `VERSION = "12.11.25"`
