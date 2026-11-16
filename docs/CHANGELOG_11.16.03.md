# 11.16.03 — Restore 11.14.19 Google Sheets TRADING history policy

## Change
- Restore the full 11.14.19 TRADING row allow-list.
- Record BOOT, SYSTEM, SESSION and MODE operational events again.
- Keep confirmed `[시작 방향]`, `[매매]`, `[DIRECTION]`, order request/status, buy-attempt, CHoCH observation and verified-fill rows.
- Preserve the current emoji-tolerant startup-direction matcher and per-message MARKET_TYPE classification.

## Exclusions
- Unclassified general chatter and unrelated debug logs remain excluded.
- Restoring history logging does not authorize or execute any additional orders.

## Version
- `server.py`: `VERSION = "11.16.03"`
- README version aligned to 11.16.03.
