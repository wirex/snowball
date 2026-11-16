# Changelog — 11.16.16

## Keep multiline formatting local to QUANT diagnostics

- Retained the labeled multiline QUANT diagnostic output introduced in 11.16.15.
- Kept the shared `quant_result["REASON"]` compact so trade alerts, Telegram messages, and downstream consumers do not unexpectedly inherit the debug log's multi-line formatting.
- The QUANT file log still prints separate fields for direction transition, bar count, market, entry filter, final direction, reason, EMA520 direction, 5-minute BOS direction, current relationship, and structure details.
- Preserved the clearer labels that distinguish EMA520 direction from the independent 5-minute BOS structure direction.

## Validation
- Added a regression assertion that multiline output is used by the QUANT log, while the common `REASON` field remains separate.
- Updated README and `server.py` version together.

## Version
- `server.py`: `VERSION = "11.16.16"`
