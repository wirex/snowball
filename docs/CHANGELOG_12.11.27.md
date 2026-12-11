# 12.11.27 — USA Vertex clean restart and fresh-minute-bar rebuild

## Restart behavior
- Do not restore a prior USA SOXL VERTEX_DETECTION_V3 direction, inverse-pivot high history, or first-entry state when a new server process starts.
- Clear prior Vertex-derived direction confirmation, pivot/entry deduplication, and pending rapid-move signal state once per Python process.
- Preserve actual broker positions, broker pending orders, last executed trade direction, and existing risk guards.

## Fresh-bar boundary
- Capture the process start timestamp when market_regime_runtime.py is imported by the server process.
- Only completed SOXL 1-minute bars whose minute starts at or after the next full minute boundary after process start are eligible for Vertex analysis.
- Apply the same fresh-only input to the seven-bar diagnostic and 1m/2m/3m rapid-move evaluation.
- Wait for enough newly collected bars: six fresh closes are required for the five-consecutive-decline restart test; seven fresh bars are required for the 4-left/3-right inverse-pivot confirmation.

## Data retention
- Historical SOXL SQLite minute rows are not physically deleted. They are excluded from Vertex analysis after restart, while remaining available to other historical diagnostics.
- Preserve the fresh-bar epoch across New York session-date rollover within the same running process.

## Version
- server.py: VERSION = "12.11.27"
- decision_engine.py: VERSION = "12.11.27"
- forecast_engine.py: VERSION = "12.11.27"
