# SnowBall 12.23.03 — Clarify flat ETF confirmation exception

## Changes
- Correct the shared official USA direction message so it describes EMA12/EMA26 as the base direction.
- State that non-flat ETF confirmation requires the six-ETF score direction to agree with EMA and at least two of the latest three five-minute score changes to point in the same direction.
- Explicitly state the flat exception: when a valid ETF score's change versus the previous sample is 0.00 points, bypass ETF confirmation and use EMA12/EMA26 alone.
- Explicitly state that incomplete, missing, or stale ETF data does not qualify for the flat bypass and remains WAIT.
- Add regression coverage for the exact shared message sent to logs, Telegram, and the TRADING worksheet.

## Unchanged
- EMA12/EMA26 calculations, thresholds, completed-bar confirmation, six-ETF scoring, and ETF weights.
- KOR direction and trading path.
- Entry qualification, broker execution, AUTO, sessions, positions, stops, exits, and risk controls.
- This is an explanatory-text and regression-test update only; it does not alter a trading decision.
