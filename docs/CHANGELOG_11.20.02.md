# Version 11.20.02 — 1-minute EMA primary direction with 5-minute BOS backup

## Direction policy

- Restore completed KIS 1-minute EMA5/EMA20 as the primary direction and ETF-selection authority.
- Use the latest valid completed 5-minute BOS direction as a reversal backup only.
- If a confirmed 1-minute reversal conflicts with a valid 5-minute BOS that still agrees with the previously selected side, retain the previous direction and hold the ordinary switch.
- Release the hold when the 5-minute BOS confirms the new direction.
- If 5-minute data is unavailable, building, neutral, or currently represented by a 1-minute price-shock override, it cannot veto the primary 1-minute signal.
- Keep the 30 x 5-minute ordered swing BOS as long-horizon context only; it no longer owns final direction or ETF selection.
- Persist the raw 1-minute primary side separately from the selected side so a held reversal remains available when the 5-minute backup later confirms.
- Preserve stop-loss, urgent risk liquidation, manual orders, whipsaw cooldown, session restrictions, order verification, and single-position switching as independent controls.

## Validation

- Added unit tests for backup hold, release after 5-minute confirmation, neutral/missing backup data, and initial direction selection.
- Updated source integration tests to verify the 1-minute primary source, persistent raw/selected direction state, 5-minute backup-only behavior, and aligned README policy.

## Version

- server.py: VERSION = "11.20.02"
- README current source version: 11.20.02
