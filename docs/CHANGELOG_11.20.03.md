# Version 11.20.03 — Persist the 1-minute primary reversal during 5-minute backup hold

## Changes

- Keep a separate persisted 1-minute EMA primary direction and final selected direction.
- When a 1-minute reversal is held by the existing 5-minute BOS, preserve the 1-minute side across subsequent bars and restarts; do not lose the pending reversal after the original cross bar.
- When the completed 5-minute BOS later confirms that pending side, release the held 1-minute direction and pass it to the regular verified single-position executor.
- When 5-minute data is incomplete or unconfirmed, it does not veto the 1-minute primary signal.
- Keep 30 x 5-minute ordered swing BOS as long-horizon context only.
- Keep stop-loss, urgent risk liquidation, session, AUTO, manual-position, order verification, and whipsaw controls independent.

## Validation

- Updated integration tests for the active 5-minute backup policy and separated saved EMA/selected-direction state.
- Updated the legacy 30-bar BOS checklist wording assertion to match the evidence output.
- Corrected the README overview, current-version labels, Sheets direction source, and historical strategy note.

## Version

- server.py: VERSION = "11.20.03"
- README current source version: 11.20.03
