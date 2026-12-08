# SnowBall 12.09.02 — Restore USA FAST TIMING notifier delivery

## Changes
- Wire the existing `_market_regime_notify_fast_usa_timing` helper into the USA direction publication path. The helper was defined and exported by the runtime installer but was not called by the active notifier.
- Preserve its separate two-distinct-completed-1-minute confirmation. FAST TIMING remains informational only and does not change the official Decision Engine direction or submit orders.
- Return a successful FAST alert delivery to the publisher even when the ordinary 5-minute timing path is still waiting for aligned bars.
- Keep the regular USA timing alert gates unchanged: READY, 60%+ consensus, score ±15 or stronger, aligned QQQ/SOXX/VIXY completed 5-minute context, and two consecutive 5-minute buckets.
- Update outdated test assertions and supply explicit aligned 5-minute bucket keys in tests that exercise normal USA timing.

## Tests
- Exercise actual FAST USA notifier delivery after two distinct completed 1-minute samples.
- Preserve tests proving normal USA timing only sends after two consecutive completed 5-minute buckets.
- Update startup-direction wording expectation for a PARTIAL sample below the 60% quality threshold.
