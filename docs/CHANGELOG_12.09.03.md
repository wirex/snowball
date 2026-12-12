# SnowBall 12.09.03 — Restrict TRADING worksheet to trading events

## Changes
- Exclude recurring coloured `[DIRECTION] [DECISION ENGINE]` status snapshots from the TRADING worksheet. The full status remains in runtime log files.
- Exclude startup direction summaries, structure-watch notices, session/system/AI operational events, and normal/FAST timing alerts from TRADING.
- Preserve trade decision rows (`[매매]`), BUY signal/attempt records, manual trade commands, broker order requests and lifecycle results, and verified partial/full fills.
- Stop appending confirmed timing notifications to TRADING after Telegram delivery. They remain alert-only and do not represent an executed trade.
- Do not change market scoring, direction confirmation, Telegram delivery, order authorization, AUTO, session, or risk logic.
- Synchronize all source VERSION constants to `12.09.03`.

## Tests
- Assert coloured KOR/USA Decision Engine status headings are excluded from the worksheet allowlist.
- Assert only trade decisions and order/fill lifecycle events are accepted.
- Assert successful normal and FAST timing alerts do not create TRADING rows.
- Assert the status publisher writes its recurring status snapshot to runtime logs, not the TRADING worksheet.
