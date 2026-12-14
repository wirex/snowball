# 12.14.13 — Market Regime ABCD becomes the single KOR/USA direction authority

## Official signal contract
- Make MARKET_REGIME_DETECTOR_V1 the only official direction authority for KOR and USA.
- A/B/C/D owns both market-regime selection and final direction. The canonical direction and final trade signal are always BULLISH, BEARISH, or WAIT.
- Preserve regime_direction and candidate fields as diagnostic-only context. An observed/candidate trend cannot be routed to orders before its entry gates pass.
- Evaluate D first (calibrated rapid-move and strict-sideways risk); select C volume-confirmed breakout before B volatility expansion, then A trend following. D is selected when no A/B/C setup qualifies.
- Require each A/B/C entry trigger, two distinct completed 5-minute confirmations, and the full rolling calibration threshold (22,500 prior contiguous 1m/3m returns and 3,500 completed 5m EMA-gap observations). Insufficient/stale data and incomplete calibration fail closed to WAIT.
- On USA, require evaluate_usa_entry_risk() to return status=ALLOW and allowed=True; otherwise final signal is WAIT.

## Direction and execution routing
- KOR uses completed KIS 1-minute 069500 bars; BULLISH maps to 069500 and BEARISH to 114800.
- USA uses completed KIS 1-minute SOXL bars; BULLISH maps to SOXL and BEARISH to SOXS.
- Route both official results through the shared _market_regime_apply_direction position/entry/reversal engine. The USA STR V1.1 trade-contract adapter is no longer called by the live direction worker.
- Keep SELL-before-BUY, verified-flat/CASH_WAIT, KIS balance and pending-order reconciliation, live quote validation, AUTO, session/blackout, daily-trade, and account/risk gates.
- Keep stop-loss, hard-stop, market-close liquidation, and existing-position risk exits independent of D's new-entry block.
- Keep STR+PROB, Vertex and the old KOR flash-flip path diagnostic-only. The USA flash warning may remain a risk/new-entry guard but cannot change the canonical direction.
- Restart sends WAIT and does not replay a stale STR/Vertex direction as the current official signal.

## Publication and observability
- Use the same canonical final signal in Decision Engine status, direction Telegram notices, LIVE_CONFIG TREND_DIRECTION, LIVE_CONFIG FINAL_SIGNAL_DIRECTION, and TRADING column B.
- Keep G/H as MARKET_REGIME and REGIME_STRATEGY; M reports READY/WAIT; N records the observed candidate, selected strategy, confirmation, calibration, D blocks, USA entry-risk result, and rationale.
- Remove the misleading OBSERVE_ONLY label from official ABCD rows. Retain meaningful-state deduplication.
- Keep the A:O layout and existing order/audit columns intact.

## Validation
- Update ABCD evaluator, runtime, worksheet and direction-contract regression tests to assert the single canonical signal and fail-closed behavior.
- Preserve unrelated broker, AUTO, account, session, stop-loss and risk protections.
