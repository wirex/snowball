# 12.11.16 — AUTO OFF KIS isolation

## Policy
- AUTO OFF is the default state after every server restart.
- While AUTO OFF, no KIS account/trading endpoint under `/trading/` is sent: balance inquiry, order submission, fill/pending-order inquiry, and order cancellation are blocked at the common KIS REST boundary.
- `account_balance()` does not refresh through KIS while AUTO OFF. It exposes only the last local snapshot for internal state continuity; `/status` clearly reports that the account was not queried.
- All order paths are blocked before preflight and balance synchronization, including explicit Telegram `/b`, `/buy`, `/sell`, and switch commands.
- Position guards, range guards, and market-close supervision pause their KIS account/order work while AUTO OFF.
- Existing market-data quotation/candle collection, direction analysis, Telegram diagnostics, and worksheet diagnostic logging continue. These are not account or trading operations.

## AUTO ON transition
- `/auto on` is the only command that reopens KIS account and trading access.
- The transition is serialized against in-flight order transactions, account-balance reads, and KIS REST requests.
- Cached account snapshots are invalidated on enable, then fresh balance inquiries are made for the selected KOR/USA market(s).
- Existing session, preflight, position, pending-order, and risk checks remain in force before orders are sent.

## Validation
- Replaced the previous AUTO OFF tests, which allowed balance reads and manual broker orders, with regression checks for the full account/trading API boundary.
- Source version declarations: `server.py`, `decision_engine.py`, and `forecast_engine.py` are all `12.11.16`.
