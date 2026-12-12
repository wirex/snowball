# 12.12.14 — STR V1.1 becomes the official USA strategy

## Direction and entry authority

- Promote `STEADY_TREND_REVERSAL_V1` from shadow observation to the only official USA SOXL/SOXS direction and trade-signal source.
- The USA decision tick no longer invokes the USA VERTEX V3 snapshot or uses VERTEX direction results.
- Keep KOR VERTEX V3 active on completed KODEX 200 (069500) 1-minute candles; STR is SOXL/SOXS-specific and is not applied to KOR.

## STR rules

- Use completed SOXL 1-minute bars and only completed 5-minute trend context.
- Require completed 5-minute EMA5 > EMA13, rising EMA5, close above EMA5 and an eight-bar efficiency ratio of at least 0.45 for a steady uptrend.
- BULLISH: after a fresh pullback to/below 1-minute EMA9, require a completed green close above the preceding three-bar high. After a direction change, require at least three completed bars and a fresh post-change pullback before another bullish continuation.
- BEARISH: after the highest green candle, confirm a rebound pivot; if its high does not exceed the stored preceding green-candle reference high, confirm the failed rebound and select SOXS.
- Preserve the existing bootstrap rule: do not replay historical trade events after process restart. Completed same-cycle bars can warm up trend context.

## Trade integration and safety

- Translate each confirmed STR event into the standardized strategy trade contract. BULLISH maps to SOXL; BEARISH maps to SOXS.
- Send confirmed event decisions through the existing USA protected adapter. Keep account-position adoption, broker pending-order reconciliation, SELL-to-verified-flat-before-BUY, session checks, /auto authorization, and risk controls.
- Persist pending STR events and retry on later completed bars while an order is blocked or unresolved. Remove an event only after the target side is accepted/adopted; process restart clears stale pending STR events to prevent replay.
- Disable the USA VERTEX structure-notice/order route. The six-ETF composite and completed 1m/2m/3m rapid-move checks remain diagnostic/alert context only and do not create official USA directions or orders.
- Update Telegram and TRADING worksheet allowlists for `[STR V1.1 SIGNAL]` events; keep the same confirmed BUY/SELL event contract for both channels.
- Keep AUTO OFF as observation-only: confirmed STR events may be logged and delivered, but automatic KIS submission remains blocked until /auto is enabled and all execution gates pass.

## Source versions

- `server.py`: `VERSION = "12.12.14"`
- `decision_engine.py`: `VERSION = "12.12.14"`
- `forecast_engine.py`: `VERSION = "12.12.14"`

## Validation

- GitHub Actions validation is required on this PR before merge.
- No live broker order or production process deployment is performed by this source change.
