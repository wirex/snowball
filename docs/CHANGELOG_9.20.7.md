# SnowBall 9.20.7

## Trade Intent / Pre-flight / Risk Gate

### Added

- build_trade_intent()
  - standardizes mode, ticker, side, quantity, signal, confidence, source, and reason
  - stores the latest intent in LIVE_CONFIG[LAST_TRADE_INTENT]
- preflight_trade()
  - validates market, ticker, side, quantity, engine state, market-close state, and supplied market-data availability
  - calls the centralized Risk Gate
  - stores the result in LIVE_CONFIG[LAST_PREFLIGHT]
- risk_gate()
  - centralizes BUY safety checks for BUY_DISABLED, daily shutdown, stop-loss in progress, global/ticker cooldown, maximum daily trades, market-close protection, order-lock availability, and AI final-direction consistency
  - stores the result in LIVE_CONFIG[LAST_RISK_GATE]

### Execution integration

- execute_decision() now runs a pre-flight check before an automatic new-entry path.
- execute_order() runs a final pre-flight/risk check immediately before the KIS POST request.
- Forced market-close orders explicitly bypass only the market-close-in-progress check; other safety checks remain active.
- Existing order-fill verification, partial-fill handling, PENDING protection, and Trade Journal recording are retained.

### Safety design

Quant / AI → Trade Intent → Pre-flight → Risk Gate → execute_order → KIS → Fill Verification

### Configuration

- PREFLIGHT_ENABLED = True
- RISK_GATE_ENABLED = True
- TRADE_INTENT_TRACE = True

RISK_GATE_ENABLED is reserved for staged rollout/control; the current pre-flight path continues to use the centralized gate.
