# SnowBall 11.18.11 — Target-market candidate reset preservation

## Fixed

- Removed USA-only legacy candidate latch fields from the shared runtime snapshot used to preserve the active market during another market's reset.
- Removed USA-only legacy candidate latch fields from the generic explicit-reset restore list. Resetting USA while KOR is active now leaves the USA target latches cleared instead of reintroducing their pre-reset values.
- KOR-only and USA-only candidate latches remain owned by their respective target market reset routines.

## Version

- `server.py`: `VERSION = "11.18.11"`
- README current source version: 11.18.11

## Regression coverage

- Shared runtime snapshot excludes USA-only candidate latches.
- Explicit market reset snapshot excludes target-market USA candidate fields.
- Python 3.12 syntax compilation and full unit test suite.
