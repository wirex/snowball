# 12.11.23 — Vertex V3 five-bar bearish confirmation

## USA bearish direction confirmation
- Keep VERTEX_DETECTION_V3 and completed SOXL 1-minute bars as the official USA direction source.
- Use the latest confirmed standard pivot high as the downside anchor. After that pivot, require five consecutive close-to-close declines across completed 1-minute candles before switching BULLISH to BEARISH.
- A higher completed close (or equal close) resets the consecutive-decline counter.
- After restart, if the saved Vertex direction/pivot state is unavailable, allow the latest five consecutive completed close-to-close declines to establish the initial BEARISH direction. Six completed candles (five close-to-close declines) are sufficient for this restart fallback even before a seven-candle standard pivot can be confirmed.
- Emit one stable strategy event per decline sequence; do not repeatedly emit a new entry while the same bearish direction remains active.
- Keep the inverse-pivot higher-high rule for BULLISH. Standard pivot lows are not added as a bullish-direction rule.

## Rapid-move priority
- Evaluate completed SOXL 1m/2m/3m rapid moves before running normal Vertex V3 analysis.
- Preserve thresholds: 1m ±1.00%, 2m ±1.25%, 3m ±1.50%; no 4m/5m threshold.
- A confirmed rapid-move event returns before the normal V3 pivot logic and remains the first direction signal.

## Preserved execution controls
- AUTO OFF remains observation-only.
- AUTO ON, session windows, account adoption, pending-order reconciliation, SELL-to-verified-flat-before-BUY sequencing, manual-position protection, and all risk gates remain unchanged.
- Signals continue through the existing Telegram and TRADING worksheet event path.

## Source versions
- `server.py`: `VERSION = "12.11.23"`
- `decision_engine.py`: `VERSION = "12.11.23"`
- `forecast_engine.py`: `VERSION = "12.11.23"`
