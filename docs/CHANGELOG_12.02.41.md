# 12.02.41 — Restore IEF/UUP slow ETF trend history

## Change
- Build IEF/UUP's bounded slow 5-minute trend history from both native KIS 5-minute candles and completed 5-minute buckets aggregated from persisted KIS 1-minute candles in the same symbol SQLite database.
- Prefer native KIS 5-minute candles when both inputs cover the same bucket.
- Aggregate only when all five actual 1-minute observations (minute offsets 0–4) exist. Missing observations remain gaps; no synthetic candles are created.
- Apply the same merged history at both the instrument-level slow-context calculation and the macro scoring-boundary calculation.
- Keep IEF/UUP trend-only scoring; no cached 1-minute momentum is replayed.

## Preserved behavior
- USA age-based freshness gates remain removed.
- QQQ/SOXX primary trend criteria and support-ETF sparse-regression requirements are unchanged.
- ETF weights, score calculation, consensus, two-sample confirmation, sessions, order authorization, and risk controls are unchanged.

## Validation
- Added a regression test proving native 5m bars and complete 1m-derived 5m buckets combine to ten real bars, while an incomplete bucket is excluded.
- Local execution was unavailable because the connected Desktop Commander device is offline. CI results will be reported separately.
