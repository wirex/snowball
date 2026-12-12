# SnowBall 12.05.10 — Immediate opposite-holding exit after explicit AUTO enable

## Behavior
- Server restart remains AUTO OFF. No position is sold merely because the process restarts.
- After the user explicitly runs `/auto on`, the runtime arms a one-time position/direction reconciliation for each selected market.
- On the next fresh, qualified Decision Engine sample, an existing strategy-owned holding opposite to the current BULLISH/BEARISH direction is submitted for immediate SELL. It does not wait for the normal two-sample reversal confirmation.
- The recovery check is exit-only. A reverse ETF BUY is not submitted as part of this recovery action; normal entry/flip rules continue after the holding is reconciled flat.
- Pending orders are reconciled before another order is submitted. KIS balance freshness, exchange/session order windows, manual `/b` protection, and duplicate-order safeguards remain in force.
- NEUTRAL, WAIT, invalid/low-confidence PARTIAL results, and unavailable account balances do not trigger an exit. The reconciliation remains pending until a valid direction and verifiable account state are available.
- Regular in-session reversal behavior is unchanged.

## Validation
- Regression tests cover the AUTO-on pending marker and ensure the immediate mismatch exit is evaluated before normal two-sample flip logic.
- Version aligned to `12.05.10` in `server.py`, `decision_engine.py`, and `forecast_engine.py`.
