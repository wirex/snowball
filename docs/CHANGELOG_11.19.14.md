# Version 11.19.14 — Rename Google Sheets direction algorithm field

## Changes

- Rename the TRADING tab's column C header from `MARKET_TYPE` to `DIRECTION_ALGORITHM`.
- Automatically migrate the existing C1 header on the next successful TRADING write; historical row values are not rewritten.
- Normalize confirmed direction, startup direction, BUY SIGNAL, and direction-based `[매매]` rows to `SWING30_STRUCTURE_30`, matching the source identifier used by the final-direction engine.
- Continue accepting the legacy incoming message label `SWING30_BOS_5M`, but store it under the canonical algorithm name.
- Rename the internal TRADING row-classifier variables from market-type terminology to direction-algorithm terminology.

## Preserved

- `SETTING.MARKET_TYPE` remains the separate `AUTO/TREND/SIDEWAYS` market-state policy setting and is not renamed.
- Verified order request/fill/status rows remain `ORDER_EXECUTION`.
- CHoCH observation rows remain `BOS_CHOCH_WATCH_5M`.
- Explicit entry strategies such as `SOX_TREND_PULLBACK` remain independently classified.
- Direction calculations, ETF selection, order execution, risk controls, session rules, and historical sheet values are unchanged.

## Tests

- Update `tests/test_trading_sheet_history.py` to require `SWING30_STRUCTURE_30` for confirmed direction rows.
- Verify the TRADING C1 header migration and preservation of `SETTING.MARKET_TYPE`.
- Preserve backward compatibility for incoming `SWING30_BOS_5M` labels.

## Version

- `server.py`: `VERSION = "11.19.14"`
- README current source version: `11.19.14`
