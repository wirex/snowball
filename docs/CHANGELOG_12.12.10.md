# 12.12.10 — VERTEX_DETECTION_V3.1 signal-frequency improvements

- Split KOR and USA pivot-reversal and pivot-to-pivot direction-change settings. Initial defaults: KOR 0.18% / 0.15%; USA 0.25% / 0.20%. The existing VERTEX_REVERSAL_PERCENT SETTING column remains a backward-compatible USA alias.
- Reduce pivot confirmation from 4-left/3-right to 4-left/2-right; six fresh completed 1-minute bars are sufficient for the first eligible pivot confirmation.
- Reduce the minimum interval between major pivot vertices from five minutes to three minutes.
- Keep BULLISH and BEARISH engines continuously observing and updating their independent baselines. The coordinator alone enforces strict alternating admission, and simultaneous same-timestamp conflicting signals still wait.
- Preserve the completed-bar rapid-move thresholds (1m ±1.00%, 2m ±1.25%, 3m ±1.50%), AUTO OFF observation-only behavior, AUTO ON order gate, verified-flat SELL-before-BUY sequence, market sessions, and all risk/broker guards.
- Target about five confirmed signals per active market day as a measured average, not a forced daily quota; validate with historical replay before assessing quality.
- Align server.py, decision_engine.py, and forecast_engine.py to VERSION = 12.12.10.
