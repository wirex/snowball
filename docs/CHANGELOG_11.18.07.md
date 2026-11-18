# SnowBall 11.18.07 — Restore USA direction logging block

## Fixed
- Restored the missing `log_to_file(` call around the USA Quant-direction status message.
- Preserved the existing condition: the status is logged only for a non-warmup USA directional signal.
- No direction, entry, exit, order, or risk decision was changed.

## Version
- `server.py`: `VERSION = "11.18.07"`
- README current source version aligned to 11.18.07.

## Validation
- GitHub Actions `py_compile` identified an orphaned log-message fragment at line 20336 after the prior syntax fixes.
- A new syntax / unit-test workflow run is triggered by this update.
