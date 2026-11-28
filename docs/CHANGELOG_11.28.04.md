# SnowBall 11.28.04 — Separate strategy signals from order execution

## Changes

### KOR VWAP
- Notify each qualified completed 3-minute entry signal once per signal candle before checking `/auto`, global risk state, order state, account holdings, quotes, or buying power.
- Keep signal notification separate from the actual order path. Report order blocks, accepted pending orders, verified fills, and unconfirmed/failed results separately.
- Notify each qualifying exit condition before the AUTO/order branch. Report sell attempts, pending status, failures, partial exits, and verified full exits as separate events.

### USA SOXX ORB
- Preserve a completed `ENTRY_1` or `ADD_2` technical candidate and its event key when a daily hard-stop/cooldown or event-blackout gate blocks the order.
- Send `ENTRY SIGNAL`, `ADD SIGNAL`, and `EXIT SIGNAL` notices before order processing. Existing order/acceptance/fill notices remain separate.
- A failed KIS holdings snapshot no longer stops SOXX signal evaluation. The technical signal remains visible, while new exposure is blocked until account holdings can be verified.
- Existing unmanaged-holding and manual-position protections remain in force.
- KOR and USA ORB signal de-duplication keys are committed only after Telegram confirms delivery, allowing failed notices to be retried on a later poll.

## Safety retained
- `/auto OFF` remains observation-only; it never sends automatic broker orders.
- `AUTO_TRADE_REGULAR_SESSION_ONLY` and the KOR/USA regular-session order restrictions are unchanged.
- Existing account, balance, manual-position, order-reconciliation, risk, hard-stop, cooldown, event-blackout, and session-end controls remain active.

## Regression coverage
- Verify KOR entry and exit notices are located before AUTO/order gates.
- Verify USA ORB retains the technical entry candidate when a daily-stop lock blocks the order.
- Verify the same completed 5-minute event is not replayed as a second signal.

## Version
- `server.py`: `VERSION = "11.28.04"`.
