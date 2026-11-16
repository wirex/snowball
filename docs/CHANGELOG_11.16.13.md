# Changelog — 11.16.13

## Keep 60-bar structure context from vetoing confirmed EMA direction

- Fixed the countertrend structure wait that kept USA final direction at BEARISH even after the completed 1-minute EMA5/EMA20 reversal had reached its required confirmation.
- 60-bar high/low structure and long EMA20 slope remain diagnostic context; they no longer roll back or suppress a confirmed EMA direction.
- Preserved regular completed-bar reversal confirmation, adaptive FAST scoring, recent-flip/whipsaw protection, the separate 5-minute structure management path, NQ/macro entry safeguards, order execution, and stop-loss handling.
- Updated structure log/reason text to say “context only” instead of incorrectly claiming that the EMA direction is held.

## Version
- `server.py`: `VERSION = "11.16.13"`
- README current source version aligned to 11.16.13.
