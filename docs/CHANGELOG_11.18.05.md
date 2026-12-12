# SnowBall 11.18.05 — Fix session-state persistence syntax

## Fixed
- Restored the missing opening parenthesis around the KOR-only `LAST_CONFIRMED_SIGNAL` state value in `save_engine_state()`.
- Preserved the existing behavior: KOR persists `LAST_CONFIRMED_SIGNAL`; USA stores an empty value for this KOR-specific field.
- No EMA direction, BOS/CHoCH, entry, exit, order-routing, stop-loss, or session rules were changed.

## Version
- `server.py`: `VERSION = "11.18.05"`
- README current source version aligned to 11.18.05.

## Validation
- Source-level check confirmed the malformed expression was replaced exactly once.
- GitHub Actions syntax / unit-test workflow is triggered by the update; its result is checked separately.
