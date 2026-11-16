# 11.16.01 — Restore EMA decision history in Google Sheets

## Problem
The Google Sheets TRADING logger returned early unless a message described a verified BUY/SELL fill. This unintentionally filtered the EMA decision notices that were already being sent to the logger:
- `🎯 [BUY SIGNAL]`
- `📌 [매매]`

Telegram could therefore show the signal while the TRADING sheet remained unchanged.

## Change
- Allow verified BUY/SELL fills, confirmed `[BUY SIGNAL]` rows, and confirmed `[매매]` rows.
- Classify both EMA decision message types as `EMA520_CROSS_1M`.
- Keep decision signals separate from verified execution/fill history; a signal row does not imply an order or a fill.
- Continue excluding BOS/CHoCH observation notices, raw order requests, pending/failure notices, and general system messages.

## Safety
- No change to EMA direction calculation, signal confirmation, AUTO state, order submission, position management, or stop-loss logic.
- Version verified in `server.py`: `VERSION = "11.16.01"`.
