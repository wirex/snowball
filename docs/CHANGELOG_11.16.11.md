# Changelog — 11.16.11

## Session lifecycle Telegram indicators

- Normalize all KOR/USA `[SESSION] ACTIVE`, `START`, and `END` title lines to a fixed two-light format: `🔵 ⚪ [MARKET] [SESSION] ...`.
- The first blue circle marks a session/operational lifecycle notice; the second white circle is intentionally direction-neutral.
- Apply the normalization to every session title in a combined transition message, including the previous session END and next session START.
- Session colors no longer inherit the current BULLISH/BEARISH/NEUTRAL direction.
- No changes to session timing, session detection, trade direction, AUTO state, order execution, or risk management.

## Version
- `server.py`: `VERSION = "11.16.11"`
- README current source version aligned to 11.16.11.
