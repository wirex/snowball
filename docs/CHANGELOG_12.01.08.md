# 12.01.08

## USA DAYMARKET → PREMARKET → REGULAR trend warm-up

- Add a data-only USA warm-up during KIS DAYMARKET (KST 10:00 to 17:00 DST / 18:00 standard time). It collects KIS 5-minute candles without running the Decision Engine scorer, publishing direction changes, or placing orders.
- During DAYMARKET, request BAA candles first for SOXX, all SOXX constituents, IEF, and VIXY. At PREMARKET/REGULAR handoff, continue using the native NAS/AMS/NYS route and merge the incoming candles with the persisted BAA history.
- Persist up to 240 completed 5-minute candles per instrument in usa_market_regime_intraday_history.json; restore same-cycle bars after a process restart.
- Use a KST trade-cycle key rather than the raw New York date. Regular/AFTER bars after KST midnight remain attached to the preceding DAYMARKET/PREMARKET date, including DST/standard-time open differences.
- Keep the 49-contiguous-completed-bar requirement. Real missing buckets still break trend continuity; no candles are synthesized.
- Keep direction evaluation at 16:00~08:00 KST and automatic orders restricted to USA REGULAR + /auto on. DAYMARKET warm-up is collection-only.
- If BAA returns no candles for a symbol, try its normal NAS/AMS/NYS route. IEF and VIXY remain KIS-only.

## Tests

- Add a regression test that joins DAYMARKET, PREMARKET, and REGULAR bars across the source/exchange handoff and KST midnight.
- Retain the existing regression that rejects continuity across a real no-trade/data gap.