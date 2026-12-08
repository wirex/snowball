# 12.08.13 — USA 23-hour trading schedule and 05:50 KST liquidation

## Target schedule (KST)

| Session | U.S. standard time | U.S. daylight time |
|---|---|---|
| DAY / overnight | 11:00~18:00 | 10:00~17:00 |
| PREMARKET | 18:00~23:30 | 17:00~22:30 |
| REGULAR | 23:30~06:00 | 22:30~05:00 |
| AFTER | 06:00~10:00 | 05:00~09:00 |
| GAP / maintenance | 10:00~11:00 | 09:00~10:00 |

Session mapping follows New York exchange time and shifts automatically for U.S. DST.

## Orders and liquidation
- USA SETTING OPEN is 11:00 KST as the standard-time anchor and shifts to 10:00 KST during DST.
- USA CLOSE remains fixed at 05:50 KST. BUY is blocked from 05:50.
- 05:50~06:00 KST is SELL-only. The common verified close supervisor now runs for USA tracked strategy and manual positions as well as KOR.
- The common close workflow retains fresh-balance verification, pending-order query/cancel/reconciliation, duplicate-sell protection, deadline enforcement, and residual-position reporting.
- Real strategy-owned liquidation requires AUTO ON. AUTO OFF and observation mode remain hard blocks.
- AFTER order permission resumes at 06:00 KST. NY 20:00~21:00 GAP remains monitor-only using last real completed bars.

## Code and version
- Updated USA session and order-time policy, server session labels and close supervisor, market-data GAP diagnostics, Telegram /auto schedule, and operating docs.
- Source-declared versions in server.py, decision_engine.py, and forecast_engine.py are 12.08.13.

## KIS order-routing note
- The new DAY/overnight window retains the existing `daytime-order` API path and its existing TR IDs. PREMARKET/REGULAR/AFTER retain the normal overseas-stock order path. No undocumented overnight TR ID is assumed.
- Broker availability and account enrollment remain authoritative. The currently published KIS guide describes AFTER extended trading only through 09:00 KST with the required service application; the requested standard-time 09:00~10:00 tail must be verified against the user's actual KIS account/API eligibility before assuming fills.

## Validation
- Regression coverage updated for standard-time/DST session boundaries, the fixed 05:50~06:00 sell-only window, AFTER resumption, and the USA close supervisor.
- GitHub Actions must execute tests successfully before they can be reported as passing.

## Follow-up — 12.08.14 USA market-timing alert alignment
- Keep READY, consensus >= 60%, score threshold ±15, and two consecutive distinct completed 5m samples.
- QQQ and SOXX remain mandatory synchronized timing anchors. VIXY remains a required supporting 5m context input but may lag by one completed 5m bucket, within the existing 10-minute completed-bar freshness bound.
- USA timing logs now show source frequency, bucket number, completion age, and the exact reason when a timing bucket is not available.
- This follow-up changes timing-alert publication only; actual order entry, position confirmation, session and risk gates remain unchanged.
- Source-declared release version is now 12.08.14 in server.py, decision_engine.py, and forecast_engine.py.
