# 12.10.12 — Publish SOXX structure confirmations and restore USA trade-event delivery

## Changes
- Send one Telegram-only observer notice when a new SOXX HH/HL or correctly ordered LH/LL pivot pair is confirmed, even while the corresponding BOS remains pending.
- Deduplicate structure notices by the confirmed pivot pair. Persist the dedupe key only after Telegram accepts the message so a failed delivery can be retried.
- Keep structure notices out of the TRADING worksheet; they are not BUY/SELL events and never submit or authorize orders.
- Align the Telegram and TRADING worksheet filters with the current `[USA] [SOXX STRUCTURE SIGNAL] BULLISH/BEARISH` event title emitted by `trade_signal_contract.py`.
- Retain legacy `[USA] [SOXL SIGNAL]` compatibility for previously formatted trade events.
- Preserve SOXX BOS thresholds, completed one-minute confirmation, two-sample entry confirmation, AUTO, session, holdings, pending-order, balance, broker, and risk protections.
- Synchronize source version declarations to `12.10.12`.

## Validation
- Added tests for observer-only structure notices, pivot-pair deduplication, retry after Telegram failure, current trade-event title filters, and TRADING worksheet exclusion of structure-only notices.
