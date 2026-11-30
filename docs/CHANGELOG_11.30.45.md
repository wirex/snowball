# SnowBall 11.30.45 — quality-aware USA market data provider fallback

## Changes

- USA SOXX and constituent fallback now tries StockData/API before Yahoo Finance when STOCKDATA_API_KEY is configured.
- A provider is accepted only when its completed 5-minute trend is ready and its latest observation is within the same freshness gate used by scoring: 180 seconds for 1-minute equity data, 300 seconds for native 5-minute data and macro inputs, plus explicitly declared source delay. A successful HTTP response with fewer than 49 contiguous completed 5-minute bars or stale data is rejected and the next provider is tried.
- If StockData/API is not configured or does not provide usable data, Yahoo Finance and the Yahoo backup host are tried in order.
- The same quality-aware provider chain now applies to SOX, VIX, VIX3M, US10Y, DXY, WTI, and NQ external fallbacks. US10Y/VIX FRED daily snapshots remain off-session references and cannot satisfy regular-session live-data requirements.
- KIS's overseas-index minute endpoint is no longer called for SOX/VIX because it has not returned the history required by the four-hour/49-bar structure model. Those indices use external providers directly.
- Diagnostics now show actual provider counts and preserve each rejected provider's reason, including inadequate history and staleness.

## Preserved safety rules

- No change to the 49 completed 5-minute bar requirement, 80% constituent-weight coverage requirement, required US10Y/VIX regular-session freshness, or direction thresholds.
- Missing data still produces DATA_WAIT; missing inputs are never converted into bullish/bearish evidence.
- Automatic orders still require the existing regular-session and /auto on controls.

## Version and validation

- server.py: VERSION = "11.30.45".
- decision_engine.py: VERSION = "11.30.45".
- Regression coverage added for switching away from a provider that returns insufficient completed-bar history.
- Live provider credentials, API entitlements, live market payloads, deployment, and post-deployment provider responses must be verified on the running account.
