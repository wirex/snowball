# SnowBall 11.30.46 — preserve the best available partial source

## Changes

- When KIS returns an incomplete trend and external providers return even fewer completed bars, keep the source with the greatest completed 5-minute bar count for diagnostics instead of overwriting it with a worse fallback.
- A retained partial KIS response is explicitly labelled KIS OpenAPI (partial), is excluded from the ready-KIS count, and is never eligible for scoring while its trend is not ready.
- The provider diagnostics explicitly report when STOCKDATA_API_KEY is not configured. This makes it clear why the StockData/API provider is skipped.
- The prior KIS snapshot is passed into both the regular and critical-macro fallback paths so the same best-source rule applies to constituents, SOXX, and KIS VIX context.

## Preserved safety rules

- The 49 completed contiguous 5-minute bar requirement remains unchanged.
- The 80% constituent-weight coverage requirement remains unchanged.
- Required US10Y/VIX live-data requirements during the USA regular session remain unchanged.
- Incomplete, stale, or daily-only data does not authorize a regular-session direction or order.
- /auto and regular-session order gates are unchanged.

## Version

- server.py: VERSION = "11.30.46".
- decision_engine.py: VERSION = "11.30.46".
