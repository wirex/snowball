# 11.26.11 — Direction-aware default for manual /b

## Manual command behavior
- Bare `/b` reads the active market's published `FINAL_SIGNAL_DIRECTION`; when that field is absent only, it falls back to `TREND_DIRECTION`.
- `BULLISH` selects the leveraged ETF, making bare `/b` equivalent to `/b lev`.
- `BEARISH` selects the inverse ETF, making bare `/b` equivalent to `/b inv`.
- `NEUTRAL` or an unknown direction blocks the automatic side selection and asks the user to wait for a confirmed direction or specify `lev` / `inv` explicitly.
- Explicit `/b lev` and `/b inv` behavior remains unchanged. The same parsing applies to the `/bu` and `/buy` aliases.

## Safety retained
- `/manual on` remains required for new manual /b buys; `/auto` is not changed.
- PROFIT_PCT, market-specific hard stop, session eligibility, fresh KIS balance checks, duplicate position protection, whole-share max orderable sizing, fill verification, persistent stop/profit monitoring, and market-close liquidation remain unchanged.
- The Telegram order notice now records why the side was selected.

## Validation
- Updated source-level tests for BULLISH/BEARISH default selection, NEUTRAL blocking, explicit overrides, and release version.
- Runtime test suite and KIS order execution were not run in this GitHub editing session.

## Version
- `server.py`: `VERSION = "11.26.11"`
