# 12.10.13 — Immediate bidirectional SOXX structure trading

## Trading rule
- A newly confirmed, correctly ordered SOXX HH/HL pivot pair immediately produces the BULLISH signal and SOXL BUY direction.
- A newly confirmed, correctly ordered SOXX LH/LL pivot pair immediately produces the BEARISH signal and SOXS BUY direction.
- Both structures are recorded and sent as Telegram structure notices. New pivot-pair identity is used for deduplication.
- BOS price breaks and the extra two-completed-one-minute entry confirmation are not required for these structure signals.
- Only one entry is allowed per directional cycle. New same-direction pivot pairs can still be recorded/notified but do not create repeated add-on buys.
- On a direction reversal, the held ETF is sold first. The reverse ETF is bought only after sell-fill/balance reconciliation and pending-order checks complete.

## Safety retained
- AUTO authorization, allowed trading windows, BUY/SELL restrictions, broker-side validation, live balance checks, pending-order reconciliation, daily risk controls, and existing order cooldowns remain active.
- Structure notices are not worksheet trade rows. The TRADING worksheet receives the separate BUY/SELL event only.
- VIXY remains reference/diagnostic data and does not gate SOXX structure signals.

## Validation
- Updated structure analysis tests to prove HH/HL and LH/LL signals do not wait for BOS.
- Updated tests to ensure HL/LH price breaks alone do not trigger a trade instead of an opposite confirmed structure.
- Updated Telegram notice tests for both directions and pivot-key deduplication.
- Updated runtime wiring tests for immediate structure confirmation.
