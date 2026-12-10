# 12.10.43 — Symmetric two-pivot Vertex Detection V2

- Analyze only the latest 10 completed 1-minute SOXL bars.
- Detect standard pivot highs and inverse pivot lows with the same 2-left / 1-right confirmation rule.
- Compare the latest two confirmed highs and latest two confirmed lows.
- Higher highs + higher lows = BULLISH (SOXL BUY); lower highs + lower lows = BEARISH (SOXS BUY).
- Mixed/equal structures or fewer than two pivots of either type = WAIT.
- Remove the former 0.3% ZigZag reversal filter from the official USA direction path.
- Keep the existing ATR-based early-exit diagnostic independent of the official direction.
- Preserve AUTO order gating and worksheet signal recording behavior.
