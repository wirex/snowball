# 11.25.09 — Add 10Y nominal/real yields and high-yield credit spread

## FRED sources
- Fetch `DGS10` (10-year nominal Treasury yield), `DFII10` (10-year TIPS real yield), and `BAMLH0A0HYM2` (ICE BofA US High Yield OAS) from the public FRED graph CSV endpoint.
- Parse each series separately, merge observations by date, skip missing values, validate the CSV header, and log failures per series.
- Retain daily reporting when a FRED series is unavailable; unavailable macro data contributes no score and does not create a false rate-peak signal.

## Rate-peak confirmation
- A nominal or real yield is a peak candidate when it is at least 10 basis points below its latest 20-observation high and down at least 5 basis points over five observations.
- The combined rate-peak candidate requires both nominal and real yields to meet that condition.
- A combined rate peak is confirmed when both five-observation declines are at least 10 basis points.
- Require at least 21 valid observations per series before assessing the 20-observation high; insufficient data remains `DATA_WAIT` rather than treating a short sample as a 20-day peak.
- A rate peak alone does not create a buy stage.

## Credit-spread risk priority
- Add a macro score: nominal yield easing +2 / rising -2; real yield easing +2 / rising -2; HY OAS tightening +2, moderate widening -2, sharp widening -4.
- Credit stress is flagged on HY OAS widening by at least 35 basis points over five observations, 60 basis points over 20 observations, or a current level of at least 5.00%.
- Credit stress blocks new BUY1, BUY2 and BUY3 stage advancement even when nominal and real yields are falling.
- Telegram includes the individual series observation dates/values/changes, rate-peak assessment, macro score, and credit gate.

## Isolation and safety
- The macro layer is only an auxiliary filter for the independent SOXL accumulation watcher.
- It does not modify the main BOS/CHoCH/EMA direction engine or the live trading decision path.
- The watcher remains observation-only. No KIS order is created, changed, or cancelled.

## Validation
- Added synthetic tests for a joint nominal/real rate-peak candidate, credit-spread widening override, missing macro data, and BUY1 blocking under credit stress.
- Existing source-version regression assertions updated to 11.25.09.
- Python test suite was not executed in this change session.

## Version
- `server.py`: `VERSION = "11.25.09"`
