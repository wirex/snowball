# 12.15.02 — Restore USA six-ETF score as official direction

- Restore the existing six-ETF USA weighted score as the single official direction source.
- Weights: QQQ 25%, SOXX 35%, VIXY 15%, USO 5%, IEF 10%, UUP 10%.
- Each ETF blends completed-bar trend 60% and confirmed 1m/5m/15m momentum 40%.
- Score >= +10 is BULLISH and maps to SOXL BUY; score <= -10 is BEARISH and maps to SOXS BUY. The middle band is WAIT.
- Keep KOR VERTEX_DETECTION_V3 unchanged.
- USA Vertex, STR/PROB and Market Regime ABCD no longer override the six-ETF score.
- Reversal still sells the held opposite ETF first, verifies zero KIS shares and waits in CASH_WAIT for a fresh score signal before buying the new side.
- Preserve AUTO OFF default, session and order gates, KIS quote/account reconciliation, two-sample score confirmation, SOXL entry-loss-prevention checks and independent position risk exits.
