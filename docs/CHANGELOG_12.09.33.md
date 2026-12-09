# 12.09.33 — SOXX-only trade-event direction

## Trade signal semantics
- Use the SOXX structure event direction for the trade-event direction sent to Telegram and written to the TRADING worksheet.
- Keep the held position direction separately as `held_direction`; it must not replace the SOXX direction.
- A closing event caused by confirmed SOXX HH/HL is recorded as BULLISH.
- A closing event caused by confirmed SOXX LH/LL is recorded as BEARISH.

## Signal identity
- Build exit signal IDs from the SOXX structure direction, structure pattern, and the actual confirmed pivot that caused the event.
- Do not emit zero-timestamp/zero-price IDs when a matching SOXX pivot is present.
- Display only SOXX in Telegram and TRADING trade-event text; hide order action and leveraged-instrument labels. Remove VIXY from trade-event evidence.

## Preserved behavior
- SOXX remains the authoritative USA structure source.
- Preserve the existing SOXL/SOXS direction-to-order mapping, protective position exits, and all AUTO, session, pending-order, account-balance, risk, and broker verification gates.
- No change to KOR trading.

## Version
- `server.py`, `decision_engine.py`, and `forecast_engine.py`: `VERSION = "12.09.33"`.
