# 12.13.04 — USA three-state cash-wait entries and loss prevention

## Stage 1 — Position state model
- Replace automatic USA direction switching with HOLD_SOXL, CASH_WAIT, and HOLD_SOXS.
- Reconcile the state against the order ledger on every USA tick.
- A SELL request is only exit_pending; do not declare cash until the actual position is flat.
- On a confirmed flat transition, clear the previous directional-cycle entry latch and all pending flip intent.

## Stage 2 — Exit and entry separation
- Direction reversal, RAPID shock reversal, and USA flash-crash protection request liquidation only.
- Remove the unheld-ticker SELL audit and the startup mismatch path that could auto-buy the other ETF.
- The exit-triggering signal is consumed. A later independent signal with a newer completed-bar timestamp is required to enter from CASH_WAIT.
- Keep existing KIS holdings checks, pending-order reconciliation, and opposite-side balance blocks.

## Stage 3 — Entry loss-prevention gate
- Add entry_loss_prevention.py, a deterministic completed-OHLC pre-entry risk evaluator.
- Fail closed on insufficient/stale/gapped bar data.
- Score overextension, entry-candle rejection wick, opposing/overextended short momentum, volatility spikes, excessive stop distance and short-trend conflict.
- ALLOW is required; WAIT and BLOCK consume the candidate and do not create a delayed order.

## Stage 4 — RAPID / STR candidate integration
- Both RAPID and STR remain independent observation/signal producers.
- Both compute the same risk evaluation from completed SOXL 1-minute bars.
- Both route through one shared USA position-state and final entry gate.
- BUY worksheet/Telegram trade events are emitted only after a BUY has been accepted or recorded as pending; candidate-only signals do not masquerade as trades.
- USA flash-crash path is liquidation-only. KOR's existing inverse-pair behavior is unchanged.

## Stage 5 — Verification
- Add unit tests for verified-flat transitions, no reuse of exit signals, independent post-exit entry, duplicate pending entry prevention, risk scoring and fail-closed data handling.
- Run focused unit tests and a 186-session SOXL/SOXS regular-session replay with separate training (126), validation (30), and test (30) segments.
- Full-sample replay: no-gate return -49.56%, MDD -54.17%; risk-gate return -18.85%, MDD -45.03%.
- Held-out test segment: no-gate return -10.09%, MDD -19.19%; risk-gate return -4.17%, MDD -15.95%.
- The gate reduced activity from 786 to 589 filled buys and rejected 353 of 942 evaluated candidates (235 WAIT, 118 BLOCK).
- Profitability is not established: the final test and full sample both remain negative. The replay is a historical policy simulation, not a broker-fill exact execution replay. Do not merge or enable live AUTO on this evidence alone.
- Detailed assumptions and split results: docs/BACKTEST_12.13.04.md.

## Version
- server.py: VERSION = "12.13.04"
- decision_engine.py: VERSION = "12.13.04"
- forecast_engine.py: VERSION = "12.13.04"
