# Changelog — 11.16.07

## Standard trade-alert header lights

- The first light before `[매매]` is the currently active final direction.
- The second light is the destination direction shown by the alert's `방향: OLD → NEW` transition.
- For the supplied bearish transition, the heading is `🔴 🔴 [매매] USA — 🔴 [BEARISH]`.
- Trade execution, sizing, and risk rules are unchanged.
- Added tests proving the active light and destination light remain independent.

## Version
- `server.py`: `VERSION = "11.16.07"`
- README current source version aligned to 11.16.07.
