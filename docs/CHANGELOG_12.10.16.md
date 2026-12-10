# 12.10.16 — SOXX structure, SOXL reference price

## Display policy

- SOXX remains the sole USA source for HH/HL and LH/LL structure decisions and pivot levels.
- SOXX current price is removed from Telegram structure and confirmed trade-event displays.
- Telegram structure notices, confirmed USA BUY/SELL trade events, live structure-crossing alerts, and USA flash-warning price fields show the KIS SOXL current price and daily percentage change.
- Live structure-crossing alerts retain SOXX only for the structure threshold/crossing evidence. Flash-warning measurements remain explicitly identified as SOXX rapid-move metrics; only the displayed reference quote is SOXL.
- The SOXL reference quote uses KIS `last`, `base`, and `rate` values from the existing quote path/cache. If current price or daily change is unavailable, it is shown as N/A rather than estimated from another instrument.
- The actual order instrument remains explicit and unchanged: BULLISH buys SOXL and closes SOXS when held; BEARISH buys SOXS and closes SOXL when held.

## TRADING worksheet

- USA direction-price rows and SOXX-structure trade rows use SOXL in the `SYMBOL` column and the SOXL event-time quote in `PRICE`, regardless of BULLISH/BEARISH.
- `TREND_DIRECTION` continues to store the SOXX structure direction.
- The SUMMARY contains SOXX structure/pivot information and the SOXL current price/day change.
- Actual broker order/fill records continue to identify the ticker that was actually ordered or filled.
- KOR reference-price mapping remains unchanged.

## Validation

- Regression tests cover both SOXX structure notice directions, SOXL current price/day-change display, actual SOXL/SOXS order labels, and USA worksheet SOXL reference pricing.
- Source version declarations: `server.py`, `decision_engine.py`, and `forecast_engine.py` are `12.10.16`.
