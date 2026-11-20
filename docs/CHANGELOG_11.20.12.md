# 11.20.12 — Unified EMA20 1-minute direction for every session

## Direction authority

- Unify KOR regular trading and every USA active session (REGULAR, AFTER, DAY, PREMARKET) on the completed 1-minute EMA20.
- Remove the session-specific 3-minute and 5-minute EMA periods from direction selection.
- Remove the 5-minute EMA confirmation requirement. No other timeframe votes on BULLISH, BEARISH, or NEUTRAL.
- Use the same normalized EMA slope calculation and strict ±3° neutral band everywhere:
  - angle > +3°: BULLISH
  - angle < -3°: BEARISH
  - exactly ±3° or inside the band: NEUTRAL
- Exclude the forming 1-minute candle from the EMA and angle calculation.

## User-facing output

- Use the canonical direction engine name \`EMA20_1M\` in the TRADING sheet and signal messages.
- Show only the session, EMA20 1-minute angle, and final direction in normal direction diagnostics.
- Do not show BOS/CHoCH as direction evidence or include 3-minute/5-minute EMA confirmation details.

## Separate protections

- Keep the verified single-position order executor, manual-position protection, stop-loss handling, AUTO/session gates, daily trade limits, and whipsaw cooldown protections.
- Any independently retained structure-based risk-only exit remains separate from direction selection and cannot create an opposite-side BUY.
