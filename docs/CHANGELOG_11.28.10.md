# SnowBall 11.28.10

## SPLIT A/B snapshot layout

- Keep field names fixed in column A.
- Write the latest SOXL/SOXS snapshot in column B.
- Insert a new B column for each completed observation; the previous B and all older snapshots shift right to C, D, and beyond.
- Include BUY_DECISION as a regular field row alongside STATUS, STAGE, RSI14, price levels, risk filters, and audit details.
- Before converting the former horizontal or intermediate FIELD/VALUE SPLIT format, create and verify a timestamped SPLIT_LEGACY backup tab.
- Preserve any user-defined field labels already present in column A.
- This remains an observation sheet only; no order logic is enabled by this storage change.

## Version

- `server.py`: `VERSION = "11.28.10"`
