# SnowBall 12.12.06

## USA Vertex direction explanation

- Keep the USA BULLISH and BEARISH engines independent and retain strict direction alternation in the coordinator.
- Correct the official BEARISH timing/status explanation to say **a newly confirmed standard-pivot low below the previous standard-pivot low**.
- Keep BULLISH defined by a newly confirmed inverse-pivot high above the previous inverse-pivot high.
- The change is a presentation/contract correction; it does not change either engine's pivot calculations, reversal threshold, order mapping, or AUTO/session/risk gates.
- Keep V3 direction/timing status notices in file logs only; actionable confirmed trade events remain the Telegram/TRADING output.

## Validation

- GitHub Actions compiles the runtime module matrix and runs the complete unit-test suite on the PR head.
- No live broker-order or live-trading validation is implied by CI.
- Source version declarations in `server.py`, `decision_engine.py`, `forecast_engine.py`, and `kor_crash_warning_runtime.py` are aligned to `12.12.06`.
