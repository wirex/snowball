# Version 11.20.01 — Consecutive whipsaw cooldown

## Behavior

- Count one whipsaw only after a completed direction round-trip (A→B→A), using distinct completed direction-change bars.
- The first and second consecutive whipsaw cycles both use the base wait (the configured 10-minute recovery window).
- Beginning with the third consecutive cycle, double the wait for each additional completed cycle: 20, 40, 80 minutes, and so on.
- A gap longer than the recovery window breaks the consecutive run. The next completed whipsaw returns to the first-stage wait.
- The maximum exponential escalation level is controlled by the live `MAX_DAILY_TRADES` setting, not a hardcoded count of three.
- During the active wait, automatic BUY orders are rejected. Manual BUY, SELL, and stop-loss paths remain separate and are not blocked by this cooldown.
- Persist the per-market sequence and expiry timestamp so restarting the server cannot bypass an active cooldown.

## Validation

- Added unit coverage for one and two whipsaw cycles, third-cycle exponential escalation, `MAX_DAILY_TRADES` capping, non-consecutive resets, session reset, KST conversion across the New York date boundary, and duplicate-bar protection.
- Added source integration checks for automatic BUY-only blocking and state save/restore.
- Source syntax and automated test results are reported after the commit validation.

## Version

- `server.py`: `VERSION = "11.20.01"`
- README current source version: `11.20.01`
