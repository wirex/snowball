# SnowBall 12.08.12 — Restore USA direction scoring to 12.07.01 behavior

## Problem
The live USA score path required QQQ and SOXX to have a confirmed HH/HL or LH/LL swing structure. When the structure was MIXED, the scorer forcibly replaced an otherwise valid completed-bar trend and momentum score with zero. This could erase both core ETF contributions and leave the market direction incorrectly NEUTRAL.

## Changes
- Match the 12.07.01 public USA scoring path by calling `score_usa_decision(snapshot, now_ts=...)` without the later hard structure gate.
- Keep the common completed-bar trend 60% + confirmed 1m/5m/15m momentum 40% score and the existing fixed six-ETF weights.
- Preserve valid QQQ/SOXX contributions even when swing structure is MIXED; do not invent a replacement score or damping percentage.
- Keep separate timing confirmation, order authorization, session checks, and risk controls unchanged.
- Add regression tests proving MIXED-structure QQQ/SOXX contributions remain in both bullish and bearish scores.

## Version
- `server.py`: `VERSION = "12.08.12"`
- `decision_engine.py`: `VERSION = "12.08.12"`
- `forecast_engine.py`: `VERSION = "12.08.12"`

## Validation
- Added deterministic regression assertions for both directions.
- GitHub Actions status will be checked on the PR; tests should not be reported as passed unless the runner executes them successfully.
