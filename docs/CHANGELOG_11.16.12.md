# Changelog — 11.16.12

## Remove repetitive USA quote diagnostics

- Removed the per-symbol `📡 [USA DATA]` line emitted by `fetch_yahoo_last_change()`.
- Kept Yahoo quote retrieval, returned price/reference/change/timestamp values, and the live NQ + semiconductor breadth confirmation used by the USA risk filter.
- Removed the now-unused Telegram background marker for `[USA DATA]`.
- No changes to NQ thresholds, semiconductor breadth thresholds, entry blocking, EMA direction, AUTO state, order execution, or stop-loss behavior.

## Version
- `server.py`: `VERSION = "11.16.12"`
- README current source version aligned to 11.16.12.
