# SnowBall 11.30.43 — USA Decision Engine data integrity

## Changes
- Aggregate only five-minute buckets containing all five completed one-minute source candles.
- Reset intraday trend history after any missing-bucket or overnight gap; require 49 contiguous five-minute candles to calculate the 15m/1h/2h/4h structure.
- Derive day change from the actual prior regular-session close (or same-day regular close after 16:00 ET), avoiding the multi-day Yahoo chart range's chartPreviousClose value.
- Limit off-session intraday quotes to 15 minutes old. Daily FRED observations remain separately identified daily context with a seven-day maximum age; stale daily VIX data cannot trigger a live VIX risk-off override.
- Calculate constituent breadth only from constituents with valid fresh quotes. Missing constituents remain visible as imputed reference rows but do not count as advancing or declining.
- Report constituent trend strength and advancing/declining breadth separately.

## Trading safety
- The change affects direction scoring and data eligibility only.
- Existing order guards remain: USA automatic orders still require REGULAR session and /auto ON.
- Insufficient fresh data returns DATA_WAIT/WAIT; the engine does not turn missing data into BEARISH.

## Version
- `server.py`: `VERSION = "11.30.43"`
- `decision_engine.py`: `VERSION = "11.30.43"`
