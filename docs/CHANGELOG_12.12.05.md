# SnowBall 12.12.05

## USA Vertex and trade notifications

- Keep the USA official direction on completed SOXL 1-minute candles using independent BULLISH inverse-pivot-high and BEARISH standard-pivot-low engines.
- Keep pivot histories isolated and use the direction coordinator as the only publisher of accepted direction events.
- Enforce strict BULLISH/BEARISH alternation; rapid 1m/2m/3m candidates use the same side engines and coordinator and cannot bypass the alternating event contract.
- Preserve the `VERTEX_DETECTION_V3` platform trade-event schema and order, AUTO, session, balance, and risk gates.
- Correct the USA trade-event formatter and filtering so the SOXL Vertex reference is identified as SOXL rather than the retired SOXX structure reference.
- Retain SOXL as the displayed reference quote in Telegram and TRADING worksheet trade events.

## Validation

- GitHub Actions compiles all selected runtime modules and runs the complete unit-test suite on the PR head.
- No live broker-order validation or live-trading result is implied by CI.
- Source version declarations: `server.py`, `decision_engine.py`, `forecast_engine.py`, and `kor_crash_warning_runtime.py` are aligned to `12.12.05`.
