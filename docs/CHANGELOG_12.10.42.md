# SnowBall 12.10.42 — Separate trade-action worksheet audit from AUTO execution

## Behavior

- A confirmed USA Vertex direction reversal records the old-side SELL action and the new-side BUY action in the TRADING worksheet even when AUTO is OFF and no strategy position exists.
- The synthetic old-side SELL action is written to the worksheet only; it does not send a duplicate Telegram alert and does not submit a broker order.
- BUY and SELL action worksheet delivery is retried independently when a Telegram alert was already sent but the worksheet write was not queued.
- AUTO ON/OFF continues to control only actual automatic broker-order execution. Worksheet auditing does not enable, disable, or gate orders.
- Actual broker orders remain subject to the existing AUTO, session, balance, pending-order, and risk controls.

## Validation

- Added source-contract assertions for observation-mode SELL worksheet logging and independent BUY worksheet delivery retry.
- Live Google Sheets writes and live broker orders are not exercised by unit tests.
