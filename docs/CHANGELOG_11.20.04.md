# Version 11.20.04 — Whipsaw state normalization

## Behavior

- Age and prune the rolling 10-minute direction-flip and completed-whipsaw histories on every completed 1-minute bar, including bars where the direction does not change.
- When the market remains stable longer than the configured recovery window, clear the rolling counts, recovery flag, and consecutive escalation sequence.
- The next completed A→B→A round-trip after normalization starts at the first-stage BUY cooldown.
- Preserve the current cooldown until its own expiry; normalization resets future escalation and stale observations, not an active safety wait.
- Keep the exponential stage limit tied to the live Google Sheets `MAX_DAILY_TRADES` setting. No hard-coded three-stage cap is introduced.
- Keep automatic BUY-only cooldown behavior separate from manual orders, SELL orders, and stop-loss protection.

## Validation

- Added a regression test for stable normalization after the second completed whipsaw and verified the next cycle returns to stage one.
- Expanded the stage-cap test to a configured `MAX_DAILY_TRADES=4` to prove the limit is setting-driven rather than fixed at three.
- Existing round-trip detection, gap reset, KST conversion, duplicate-bar, session reset, and BUY-only execution tests remain in place.

## Version

- `server.py`: `VERSION = "11.20.04"`
- `README.md`: 11.20.04
