# Version 11.20.07 — Google Sheets direction algorithm classification

## Fix

- Correct the TRADING column C classification for confirmed direction, startup direction, BUY SIGNAL, and direction-based `[매매]` rows to `EMA520_CROSS_1M`.
- Normalize legacy `SWING30_STRUCTURE_30`, `SWING30_BOS_5M`, and BOS-labeled aliases to `EMA520_CROSS_1M` on direction rows.
- Keep explicit entry-strategy labels such as `SOX_TREND_PULLBACK` intact.
- Keep verified order requests, fills, and order lifecycle rows as `ORDER_EXECUTION`.
- Keep 5-minute CHoCH observations as `BOS_CHOCH_WATCH_5M`.
- No changes to direction calculation or actual order behavior.

## Regression coverage

- Replace tests that previously required direction rows to use `SWING30_STRUCTURE_30`.
- Verify EMA520_CROSS_1M is used for direction row types and legacy aliases.
- Verify order execution and CHoCH observer labels remain separate.

## Version

- `server.py`: `VERSION = "11.20.07"`
- `README.md`: 11.20.07
