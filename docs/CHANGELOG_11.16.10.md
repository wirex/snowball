# Changelog — 11.16.10

## Rapid Move Guard Telegram indicators

- Active guard headings show two independent lights: the first is the current confirmed market direction, and the second is the rapid-move direction (red for downward shock, green for upward shock).
- Guard recovery headings use a fixed blue circle before the existing check mark: `🔵 ✅ [RAPID MOVE GUARD] USA 정상화`.
- The recovery marker no longer inherits the current trend color.
- Added regression tests for both rapid-move directions and recovery-header color.
- No changes to rapid-move thresholds, cooldown/stability confirmation, AUTO state, order submission, position management, or stop-loss behavior.

## Version
- `server.py`: `VERSION = "11.16.10"`
- README current source version aligned to 11.16.10.
