# Version 11.19.13 — Correct Google Sheets direction MARKET_TYPE

## Changes

- Change Google Sheets TRADING `MARKET_TYPE` for confirmed direction, startup direction, BUY SIGNAL, and direction-based `[매매]` rows from `EMA520_CROSS_1M` to `SWING30_BOS_5M`.
- Normalize legacy `EMA520_CROSS_1M` and `SWING30_STRUCTURE_30` values when they appear as the engine label on direction-related messages.
- Preserve explicit `SOX_TREND_PULLBACK` and other explicitly named entry strategies when the message identifies them.

## Unchanged

- Verified order request, fill, and order lifecycle rows remain `ORDER_EXECUTION`.
- CHoCH observer rows remain `BOS_CHOCH_WATCH_5M`.
- EMA5/EMA20 continue as diagnostic inputs; this change only corrects the Google Sheets row label and does not alter signal calculations or orders.
- Historical rows already stored in Google Sheets are not rewritten automatically.

## Tests

- Extend `tests/test_trading_sheet_history.py` to verify structure-based direction labels, legacy EMA label normalization, and preservation of order/CHoCH row types.

## Version

- `server.py`: `VERSION = "11.19.13"`
- README current source version: `11.19.13`
