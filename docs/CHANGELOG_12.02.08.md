# SnowBall 12.02.08

## Release update

- Synchronize the source version across `server.py`, `decision_engine.py`, and `forecast_engine.py`.
- Update the README production architecture and current-version references.
- No trading thresholds, session schedules, blackout windows, or order-execution behavior are changed by this version-label update.
- The centralized USA order-blackout timetable remains: KST 07:00–10:00, KST 11:20–12:20, and New York 08:30–10:30 ET (DST-aware). USA analysis and monitoring continue 24 hours a day; only orders are blocked during those windows.

## Validation

- User-reported full test run: 326 tests passed, 20.235 seconds, `OK`.
- The focused USA blackout tests passed, covering the centralized three-window table, KST boundaries, New York DST and standard time, and timezone-equivalent instants.
- Version metadata was checked in all three Python source modules before updating.

## Version

- `server.py`: `VERSION = "12.02.08"`
- `decision_engine.py`: `VERSION = "12.02.08"`
- `forecast_engine.py`: `VERSION = "12.02.08"`
