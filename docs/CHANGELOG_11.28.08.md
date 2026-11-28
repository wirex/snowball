# SnowBall 11.28.08

## SPLIT BUY_DECISION column

- Add `BUY_DECISION` to the SPLIT worksheet schema and daily SOXL/SOXS audit rows.
- Show `DATA_WAIT` when the watcher has insufficient data.
- Show `BLOCKED` when entry risk is blocked or the current staged setup is invalidated.
- Otherwise show `WAIT`, `WATCH`, `BUY1 검토`, `BUY2 검토`, or `BUY3 검토` from the watcher stage.
- This is an observation/review label only. It does not place or change orders.
- The SPLIT sheet writer appends missing headers without overwriting existing/custom columns.

## Version

- `server.py`: `VERSION = "11.28.08"`
