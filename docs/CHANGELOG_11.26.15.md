# 11.26.15 — Remove SOXL LOOP trading engine

## Removed
- Removed the separate SOXL/SOXS LOOP trading thread, cycle state machine, staged-buy manager, five-stage fixed-profit manager, LOOP worksheet writer, and LOOP-only order authorization.
- Removed all `SOXL_LOOP_*` runtime settings from the SETTING parser.
- The standard USA QUANT strategy is now the only automatic intraday strategy for SOXL/SOXS. Existing `/auto`, risk limits, order verification, whipsaw protection, market-close handling, and `/b` manual-position protection remain in place.

## Preserved
- The daily SOXL/SOXS accumulation watcher remains observation-only and never submits orders.
- Its previous watch-state persistence was decoupled from the LOOP state and moved to `soxl_accumulation_state.json`.
- The `SPLIT` worksheet audit output, SOXX/PHLX SOX confirmation, macro/seasonality inputs, Telegram alerts, and existing SOXL/SOXS observer remain active.
- KOR VWAP and dual-market AUTO routing are unchanged.

## Migration notes
- Old `SOXL_LOOP_*` rows in the vertical `SETTING` sheet are no longer read and can be deleted.
- On first observer startup, only the `watch_states` field is copied from an existing `soxl_loop_state.json` into `soxl_accumulation_state.json`. Any `active_cycle` and order/trade fields are ignored; the legacy file is left untouched.
- Existing SOXL/SOXS holdings remain subject to the standard USA strategy, manual-position protection, and market-close rules; there is no longer a separate LOOP ownership exemption.

## Version
- `server.py`: `VERSION = "11.26.15"`
