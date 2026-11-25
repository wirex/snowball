# 11.25.12 — Unified vertical SETTING for SOXL/SOXS LOOP

## Google Sheets configuration
- Integrate the SOXL/SOXS LOOP parameters into the existing `SETTING` worksheet.
- Remove the runtime lookup of a separate `SETTING_LOOP` worksheet.
- Add a single SETTING reader that detects vertical key/value rows and applies both existing engine settings and LOOP settings from one mapping.
- Keep compatibility with the legacy horizontal SETTING layout.
- Support common English/Korean key/value column labels and headerless vertical key/value rows.
- Keep existing runtime values when LOOP rows are blank or missing.
- Block new LOOP cycles when BUY1 + BUY2 + BUY3 does not equal 100%.

## Safety
- `SOXL_LOOP_ENABLED` remains FALSE by default.
- `SOXL_LOOP_PAPER_MODE` remains TRUE by default.
- No live orders are enabled by this sheet-parser change alone.

## Version
- `server.py`: `VERSION = "11.25.12"`
