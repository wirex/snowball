# SnowBall 12.02.24

## USA supporting ETF stale-context scoring
- Keep QQQ and SOXX strict at 180 seconds for 1-minute data; retain the existing 120-second grace only for a native 5-minute-only SOXX snapshot.
- Allow VIXY, USO, IEF, and UUP to contribute the last completed KIS candle for at most 15 minutes.
- Apply freshness multipliers to both score contribution and directional-consensus weight: up to 3 minutes 100%, 3–5 minutes 80%, 5–10 minutes 50%, 10–15 minutes 25%, and beyond 15 minutes 0%. Use the older of the latest completed price candle and the trend-history candle as the effective age, plus any configured source delay.
- Mark delayed supporting inputs as PARTIAL and show their age band and effective weight. Never relabel delayed data as FRESH.
- When normal sparse trend analysis is not ready, supporting ETFs may use a regression fallback over real completed 5-minute candles only, requiring at least four bars spanning at least 15 minutes in a recent bounded window. No synthetic candles are created.
- Keep QQQ/SOXX on the common strict trend model. A supporting symbol with fewer than four valid real 5-minute bars remains unavailable; no score is fabricated from a single candle.
- Telegram direction-change status omits the long per-route trend-quality diagnostic line. The full diagnostic remains in the file log and Google Sheets.

## Unchanged
- Fixed USA weights: QQQ 30%, SOXX 30%, VIXY 12%, USO 8%, IEF 12%, UUP 8%.
- The 70% completed-bar trend + up to 30% real momentum blend, ±10 direction thresholds, 60% weighted directional-consensus threshold, two-distinct-sample confirmations, KIS-only per-symbol SQLite data, /auto policy, order/session gates, and KOR scoring are unchanged.
