# Changelog — 11.16.08

## Trade-alert second-light matching correction

- Corrected the trade-header regular expressions to match literal `[매매]`, spaces/tabs, and market suffixes.
- Corrected line joining to preserve actual Telegram line breaks.
- Preserved the independent first/current and second/destination direction lights.
- This is a display-only correction; order execution and risk logic are unchanged.

## Version
- `server.py`: `VERSION = "11.16.08"`
- README current source version aligned to 11.16.08.
