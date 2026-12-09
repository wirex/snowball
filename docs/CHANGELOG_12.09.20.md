# 12.09.20 — Record startup version banner only

## Change

- Preserve confirmed KOR/USA [매매] BUY/SELL <SYMBOL> worksheet rows.
- Add one narrowly scoped SYSTEM row at process startup using the already printed banner: 🚀 [SYSTEM] Starting WaveEngine Control System (<VERSION>)....
- Do not append version text to each trade alert; Telegram and trade-event wording return to their original format.
- Continue excluding other SYSTEM/SESSION events, NEUTRAL/WAIT snapshots, direction/timing summaries, observations, order requests/statuses, and fills.
- Trading direction, SOXX-only USA authority, SOXL/SOXS routing, session, AUTO, execution, and risk logic remain unchanged.

## Regression coverage

- The exact versioned startup banner is accepted as a worksheet row.
- Other SYSTEM/SESSION messages remain rejected.
- Trade-event formatter and Telegram/worksheet payloads do not append a version suffix.

## Version

- server.py: VERSION = "12.09.20"
- decision_engine.py: VERSION = "12.09.20"
- forecast_engine.py: VERSION = "12.09.20"

## Validation

- Source-level regression coverage updated.
- Full Python test suite not run in this editing environment.
