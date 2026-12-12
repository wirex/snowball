# 12.03.29 — Shorten USA AUTO ON Telegram notice

## Changes
- Keep only the current SETTING order-window and supported USA session rule.
- Keep the KIS GAP (KST 07:00~10:00) order pause.
- Keep the holding policy: session close and New York date rollover alone do not force liquidation.
- Keep the concise strategy-exit and risk-management rule.
- Remove obsolete Decision Engine hours, the 17:00~18:00 pause claim, the incorrect three-minute stop-loss grace claim, and directional stop-loss exceptions.
- No order execution, session gate, position exit, or risk logic was changed.

## Validation
- Added a regression test for required current notice content and removed outdated claims.
- Runtime version declarations aligned to `12.03.29`.
- Local Python tests and GitHub Actions checks are not claimed until execution results are available.
