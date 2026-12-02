# 12.02.15 — Per-symbol market database

## Architecture
- Create an individual SQLite database for each ETF symbol: QQQ, SOXX, VIXY, USO, IEF, and UUP.
- Each symbol database stores the latest KIS snapshot, fetch state/error, source exchange, actual completed-bar timestamp, and its own completed 1-minute and 5-minute OHLC history.
- The USA collection cycle refreshes the symbol databases once, reads the stored symbol records back, and publishes one shared aggregate snapshot.
- Both KOR U.S.-context scoring and USA scoring read the same USA aggregate/cache; separate KOR/USA U.S.-ETF fetch/cache slots are removed.
- Recalculate snapshot age from the stored candle timestamp at read time. A failed/empty fetch preserves the last good row but records the latest failure; existing freshness gates still reject stale candles.
- SQLite 5-minute rows become the primary per-symbol trend-history source; the existing JSON history remains as an upgrade/migration fallback.

## Safety and scope
- No receive-time timestamps are fabricated for missing candles.
- Existing KIS exchange routes, source restrictions, trend scoring weights, freshness thresholds, and order/position behavior are unchanged.
- Live KIS account behavior still requires runtime verification after deployment.
