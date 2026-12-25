# SnowBall 12.26.01

## USA ETF diagnostic WAIT lights and startup title placement

- Render the USA ETF diagnostic `참고 점수방향` and `ETF 방향` as `🟡WAIT` whenever the value is WAIT.
- Preserve green BULLISH and red BEARISH labels in those same diagnostic fields.
- Move the SYSTEM RESTART checkmark to the beginning of the title, before `[USA]` or `[KOR]`.
- Preserve that startup title order during Telegram market-title normalization.
- Display-only changes. EMA thresholds, confirmation requirements, official direction values, orders, AUTO, sessions, positions, and risk controls are unchanged.

## Verification

- Main server and runtime VERSION declarations are aligned to `12.26.01`.
- Regression coverage added for yellow ETF WAIT labels and startup title placement.
- The Mac mini test environment could not be used during this update, so the full test suite has not yet been executed.
