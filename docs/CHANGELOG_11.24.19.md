# 11.24.19 — Keep the 5-minute EMA as the published primary trend

## Cause
- The direction resolver published NEUTRAL whenever the 1-minute EMA was neutral/opposite or a reversal watch was active, even when the completed 5-minute primary trend remained confirmed.
- This made the displayed trend light disappear during ordinary 1-minute pullbacks and countertrend observations.
- Angle explanation text inferred threshold status from the confirmed direction label, so a positive angle above +2.50° could be described as below threshold while a 5-minute reversal awaited its second confirmation.

## Changes
- Keep a ready, directional completed 5-minute EMA as the published trend.
- Use 1-minute EMA alignment strictly as an entry-readiness gate: ALIGNED may pass; NEUTRAL, COUNTERTREND, or DATA_WAIT blocks new entries.
- Keep the 5-minute trend visible during 1-minute reversal watch; retain reversal-watch metadata and risk-only exit behavior.
- Publish NEUTRAL only when the 5-minute primary direction itself is not ready or is not directional.
- Change Telegram angle explanations to compare the numeric angle directly with the +/-2.50° threshold and separately show the confirmed 5-minute trend.
- Change Telegram decision wording so 1-minute disagreement says the 5-minute trend is maintained and new entry is waiting, rather than claiming the final trend is NEUTRAL.
- Keep the existing two-completed-bar 5-minute direction-change confirmation and order safety checks.

## Validation
- Updated resolver regression tests for 5-minute primary authority, 1-minute entry gating, missing data, and active reversal watch.
- Updated repository version assertions to 11.24.19.
- Runtime test execution was not available through the connected repository interface in this session; changes were verified by re-fetching the committed source and test files.

## Version
- server.py: VERSION = 11.24.19