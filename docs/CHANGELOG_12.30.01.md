# 12.30.01 — USA ETF weighted-score movement light

## Telegram / TRADING DIRECTION display
- Display the six-ETF weighted aggregate score in the USA ETF UNIVERSE detail section.
- Show the score delta against the immediately preceding completed three-minute sample.
- Use 🟢 for a positive delta, 🔴 for a negative delta, and 🟡 for a zero delta.
- When a valid comparison is not yet available, show the baseline/data-wait state rather than inventing a direction.

## Calculation and safety
- Reuse the existing persisted three-minute ETF score history and composition signature.
- Keep duplicate updates within the same three-minute bucket idempotent.
- Preserve resets when the contributor composition changes or the prior sample is too old.
- This is a reference-only diagnostic. It does not change the EMA+BOS official direction, BUY/SELL signal, order execution, AUTO, sessions, holdings, or risk controls.

## Version
- Align the core server and strategy/runtime version declarations to `12.30.01`.
