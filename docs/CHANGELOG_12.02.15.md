# 12.02.15 — Per-symbol market database

## Architecture
- Create an individual SQLite database for each ETF symbol: QQQ, SOXX, VIXY, USO, IEF, and UUP.
- Each symbol database stores completed 1m/5m OHLC candles, source exchange/session, trade-cycle key, raw KIS `xymd/xhms` and `kymd/khms` timestamps, latest snapshot, and per-route fetch state including row counts, response code/message, and returned field names.
- The USA collection cycle refreshes the symbol databases once, reads the stored symbol records back, and publishes one shared aggregate snapshot.
- Both KOR U.S.-context scoring and USA scoring read the exact same six per-symbol DB records at evaluation time. There is no second KOR-specific USA ETF snapshot or separate USA/KOR bar source.
- Recalculate snapshot age from the stored candle timestamp at read time. A failed/empty fetch preserves the last good row but records the latest failure; existing freshness gates still reject stale candles.
- SQLite completed 5-minute rows are the primary trend source and SQLite 1-minute rows the momentum source. Both trend and momentum are recomputed from rows read from each symbol DB; the existing JSON 5-minute history is imported only once when that symbol's DB has no matching cycle.

## Safety and scope
- No receive-time timestamps are fabricated for missing candles. During DAYMARKET the parser uses KIS Korea-time fields `kymd/khms` when present; it retains the exchange-local fields too. Other sessions prefer exchange-local `xymd/xhms`, with a KST fallback only if local fields are absent.
- Existing KIS exchange routes, source restrictions, trend scoring weights, freshness thresholds, and order/position behavior are unchanged.
- Live KIS account behavior still requires runtime verification after deployment.

- Existing broker order, fill, position, risk, and trade-direction policies are not modified by the storage change.
