# 12.09.19 — Show running version on confirmed trade signals

## Change

- Append `• SnowBall 버전: <VERSION>` as the final line of each confirmed KOR/USA BUY/SELL event.
- Read the value from the running `server.py` `VERSION` declaration and pass it through both common trade-event dispatch paths.
- The exact same version-labelled signal is delivered to Telegram and the Google Sheets `TRADING` worksheet.
- Preserve the previous trade-signal-only worksheet filter: NEUTRAL/WAIT, direction snapshots, session/startup rows, timing notices, observations, order requests/statuses, and fill rows remain excluded.
- No trading decision, SOXX direction, SOXL/SOXS mapping, execution, session, AUTO, or risk behavior changes.

## Regression coverage

- Assert the formatter puts the source version on the final line.
- Assert Telegram and worksheet receive the same version-labelled trade event.
- Assert both runtime dispatcher call sites pass the live `VERSION` value.

## Version

- `server.py`: `VERSION = "12.09.19"`
- `decision_engine.py`: `VERSION = "12.09.19"`
- `forecast_engine.py`: `VERSION = "12.09.19"`

## Validation

- Source-level review and regression coverage updated.
- Full Python test suite not run in this editing environment.
