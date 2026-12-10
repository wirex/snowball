# 12.10.18 — Repair repeated USA SOXX structure Telegram notices

## Fixes
- Export `_market_regime_usa_soxl_reference_quote` and `_market_regime_usa_soxl_quote_text` into the shared `server.py` runtime namespace. The USA structure notifier previously raised a `NameError` before sending its message after the 12.10.17 restart.
- Exempt only the strictly validated `[USA] [SOXX STRUCTURE CONFIRMED]` observer message from the generic inverse-ETF message filter. A confirmed LH/LL notice contains the SOXS directional mapping and was previously suppressed while being incorrectly treated as delivered.
- Preserve pivot-pair deduplication: every distinct newly confirmed HH/HL or LH/LL pair can send one Telegram notice; the same pair is not repeated.
- Structure observer notices remain Telegram-only and do not create worksheet trade rows or authorize broker orders.

## Regression coverage
- Verify a changed HH/HL pivot pair sends a second notice.
- Verify the bearish SOXX structure observer notice bypasses the generic inverse trade-alert filter.
- Exercise SOXL reference-price/day-change formatting through the installed runtime helpers.

## Version
- `server.py`: `VERSION = "12.10.18"`
- `decision_engine.py`: `VERSION = "12.10.18"`
- `forecast_engine.py`: `VERSION = "12.10.18"`
