# Version 11.19.06 — Remove legacy 20-bar final-direction references

- All final-direction comments and operational messages now identify the 40-bar swing authority.
- Internal gates use `SWING40_FINAL_AUTHORITY`; the legacy `SWING20_FINAL_AUTHORITY` result key remains only as a compatibility alias in the result payload.
- The 20-bar window remains an observation-only watcher with two-right-bar pivot confirmation.
- Updated integration tests to assert the 40-bar final engine and the separate 20-bar watcher.
