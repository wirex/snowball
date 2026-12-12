# Version 11.20.08 — 1-minute EMA20 direction + 5-minute EMA20 confirmation

## Direction engine

- Replace the completed 1-minute EMA5/EMA20 crossover and legacy 30 x 5-minute swing direction with `EMA20_1M_5M_CONFIRM`.
- Use only completed KIS candles. The 1-minute EMA20 determines the primary candidate; completed 5-minute EMA20 independently confirms it.
- Map the configured EMA20 slope threshold to a normalized ±3° angle.
- Strictly greater than +3° is BULLISH; strictly less than -3° is BEARISH. Exactly ±3° and every angle between them are NEUTRAL.
- Final direction is BULLISH/BEARISH only when both timeframes are ready, both are outside the neutral band, and both point in the same direction. Otherwise final direction is NEUTRAL.
- Persist NEUTRAL as the current selected state so a return to a confirmed direction after a neutral period creates a fresh directional event.

## Structure and risk management

- Remove the active SWING30 direction configuration and any SWING30 final-direction fallback.
- Build completed 5-minute EMA20 candles independently from BOS/CHoCH availability.
- Keep 5-minute BOS/CHoCH as a separate observation and risk-only liquidation path. It cannot choose the final side, confirm an EMA20 direction, or buy the opposite ETF.
- Preserve order verification, single-position sell-first switching, manual-position protection, AUTO/session gates, whipsaw cooldown, stop-loss, and market-close liquidation.

## Reporting

- Use `EMA20_1M_5M_CONFIRM` for new Google Sheets direction rows and Telegram direction explanations.
- Show both EMA20 angles and the 5-minute confirmation status.
- Accept old EMA/SWING labels only as legacy aliases; historical rows are not rewritten.
- Update README and regression coverage to the new policy.

## Version

- `server.py`: `VERSION = "11.20.08"`
- `README.md`: current source version 11.20.08
