# 12.09.36 — Restore USA SOXX direction Telegram alerts

## Cause
- The USA runtime produced official BULLISH/BEARISH directions from SOXX structure, but the status publisher skipped the normal direction-timing notifier for USA.
- The notifier already had a SOXX-only completed-5-minute bucket and two-consecutive-bucket confirmation, but the USA publisher never invoked it.

## Fix
- Route both KOR and USA direction results through the existing direction-timing notifier.
- For USA, keep SOXX HH/HL = BULLISH and SOXX LH/LL = BEARISH as the sole official direction basis.
- Send a dedicated SOXX structure direction message only after two distinct consecutive completed SOXX 5-minute buckets agree.
- Keep the alert separate from order authorization: SOXX BOS and two completed 1-minute confirmations remain required for a new entry.
- Do not create a timing-alert worksheet row for this SOXX direction notice. Confirmed strategy trade-event worksheet logging remains unchanged.

## Version
- `server.py`: `VERSION = "12.09.36"`
- `decision_engine.py`: `VERSION = "12.09.36"`
- `forecast_engine.py`: `VERSION = "12.09.36"`

## Regression coverage
- USA SOXX direction notification requires two consecutive completed 5-minute buckets.
- Same-bucket minute refreshes do not count as additional samples.
- Direction reversals require two new consecutive buckets.
- SOXX structure direction alerts do not depend on the six-ETF reference score and do not create worksheet timing rows.
- USA publisher now invokes the direction-timing notifier.
- BOS and completed-1-minute entry confirmation behavior is unchanged.
