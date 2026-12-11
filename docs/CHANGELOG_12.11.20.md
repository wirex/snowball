# 12.11.20 — USA rapid-move priority thresholds

## USA Vertex Detection V2
- Use only completed SOXL 1-minute candles to measure 1m, 2m, and 3m close-to-close movement.
- Defaults: 1m ±1.00%, 2m ±1.25%, 3m ±1.50%; values remain configurable through the existing SETTING-backed runtime configuration.
- The shortest window that meets its threshold determines the rapid-move direction, so a final sharp impulse takes priority over older opposite movement.
- USA rapid-move detection no longer uses 4m, 5m, or candle-range triggers.
- A rapid move remains the first direction authority; its event resets all pre-shock 1m/15m pivot history.
- After the guard recovers, V2 rebuilds its structure only from fully completed post-shock candles. It never reuses pre-shock pivots.
- KOR rapid-move thresholds and handling remain unchanged.
- Existing AUTO, order verification, exit, hard-stop, and risk gates remain in force.

## Diagnostics
- Rapid-move status reports the triggering 1m/2m/3m window, signed move, and configured threshold.
- Regression coverage includes exact threshold boundaries, alternating direction sequences, and rejection of 4m-only moves.

## Version
- server.py, decision_engine.py, and forecast_engine.py declare VERSION = "12.11.20".
