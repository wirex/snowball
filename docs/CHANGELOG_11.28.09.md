# SnowBall 11.28.09

## SPLIT vertical layout

- Change SPLIT from one wide row per ticker snapshot to a vertical long-form layout.
- Fixed columns: TIMESTAMP_KST, EVENT, TICKER, DIRECTION, BAR_DATE, FIELD, VALUE.
- Each SOXL/SOXS metric, including BUY_DECISION, is appended as its own row.
- On first run after upgrade, preserve the old horizontal SPLIT worksheet in a timestamped SPLIT_LEGACY backup tab, verify the copy, then convert its historical records to vertical rows.
- Keep the SPLIT observer non-trading: this change only changes audit/report storage, not order behavior.

## Version

- `server.py`: `VERSION = "11.28.09"`
