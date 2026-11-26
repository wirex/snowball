# 11.26.23 — Preserve SPLIT headers and calculate grid width dynamically

- Read the existing SPLIT worksheet row 1 before choosing the destination columns.
- Reuse matching existing schema headers at their current positions.
- Preserve unrelated/custom existing headers and append only missing schema headers after the existing header range.
- Calculate the required worksheet column count from the actual header row plus the missing fields; it may exceed AY only when existing custom columns require it.
- Expand the existing grid before writing headers or appending records; preserve all existing cell contents.
- Keep the minimum row count at 1,000.
- Add regression coverage for both an existing partial schema and 15 unrelated custom columns.

## Version
- `server.py`: `VERSION = "11.26.23"`
