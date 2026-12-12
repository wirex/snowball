# 12.09.21 — Align SnowBall application build version

## Change

- Bump the application version from `12.09.20` to `12.09.21` after the SnowBall startup branding and version-isolation correction.
- Align `server.py`, `decision_engine.py`, `forecast_engine.py`, and `kor_crash_warning_runtime.py` on the same version.
- Keep the SnowBall Engine startup and Telegram branding introduced in 12.09.20.
- Keep the KOR crash-warning runtime installer from exporting its module version into the shared server namespace.
- No trading strategy, signal, order, session, or risk behavior changes in this version bump.

## Regression coverage

- Update source-version assertions to require `12.09.21`.
- Preserve checks for the SnowBall startup banner and runtime version isolation.

## Version

- `server.py`: `VERSION = "12.09.21"`
- `decision_engine.py`: `VERSION = "12.09.21"`
- `forecast_engine.py`: `VERSION = "12.09.21"`
- `kor_crash_warning_runtime.py`: `VERSION = "12.09.21"`

## Validation

- Source and regression assertions updated.
- Python test suite not executed in this GitHub editing session.
