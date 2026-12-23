# SnowBall 12.23.02 — EMA + Six-ETF Direction Confirmation

## Official USA/SOXL direction

- Keep the completed 5-minute EMA12/EMA26 trend engine as the primary direction candidate.
- Keep the existing EMA spread, EMA26 slope, two completed-bar confirmation, and data-quality gates unchanged.
- Add the existing six-ETF weighted score as a confirmation filter only; it cannot create or reverse direction independently.
- Confirm BULLISH only when EMA is BULLISH, the existing six-ETF score/consensus resolves BULLISH, and at least two of the latest three five-minute score changes are positive.
- Confirm BEARISH only when EMA is BEARISH, the existing six-ETF score/consensus resolves BEARISH, and at least two of the latest three five-minute score changes are negative.
- Publish WAIT whenever the two direction sources disagree, the ETF score is not READY, the score/consensus threshold is not met, or the recent score-change trend is not confirmed. Exception: a valid current ETF score change that rounds to 0.00 is FLAT and bypasses ETF confirmation so EMA alone decides.
- Save one observer score sample per five-minute bucket and reuse it on duplicate callbacks/restarts.

## Preserved

- Six-ETF universe and weights are unchanged: SOXX 40%, VIXY 25%, QQQ 20%, USO 5%, IEF 5%, UUP 5%.
- forecast_engine.score_usa_decision calculations and thresholds remain unchanged.
- KOR direction and scheduled trading path, order execution, positions, AUTO, sessions, exits, stops, and risk controls are unchanged.
- No broker/account logic was moved into the strategy module.
