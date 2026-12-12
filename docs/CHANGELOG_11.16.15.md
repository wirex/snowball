# Changelog — 11.16.15

## Multiline QUANT diagnostics

- Changed the final direction explanation from a single pipe-delimited line into labeled lines.
- The diagnostic now displays final direction, direction reason, EMA520 confirmed direction, 5-minute BOS structure direction, current EMA/structure alignment, and supporting structure details separately.
- Replaced the ambiguous `EMA 후보=BULLISH/BEARISH` field. The second value was the 5-minute structure direction, not a second EMA candidate.
- Split the QUANT log header into separate lines for direction transition, completed-bar count, market, and entry-filter status.
- Trading logic and order authority are unchanged.

## Validation
- Added a regression test for the labeled multiline diagnostic fields.
- Updated README and `server.py` version together.

## Version
- `server.py`: `VERSION = "11.16.15"`
