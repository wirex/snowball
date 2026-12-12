# 11.26.10 — Harden SOXL DCA FRED macro data retrieval

## Changes
- Fetch DGS10, DFII10 and BAMLH0A0HYM2 concurrently so a slow series does not add its timeout sequentially to the other FRED requests.
- Use separate connect/read timeouts (4/18 seconds) for the background watcher.
- Persist each successful series to `soxl_dca_fred_cache.json`; a failed series falls back to its prior successful data only when the newest observation is at most 10 calendar days old.
- Preserve successful series even when another series fails; reject stale or malformed cache data.
- Report macro data as not ready when any required series has fewer than 21 valid observations, matching the actual macro scoring requirement.

## Isolation
- This is limited to the independent, observation-only SOXL/SOXS DCA watcher.
- It does not change BULLISH/BEARISH direction selection, standard KOR/USA trading, entry/exit rules, or KIS order execution.
- The SOXL DCA watcher has no order authority.

## Validation
- Updated source-level regression coverage for parallel FRED fetch, persisted cache, freshness limit, timeout, and the 21-observation readiness gate.
- Runtime integration and external FRED connectivity were not executed from this GitHub editing session.

## Version
- `server.py`: `VERSION = "11.26.10"`
