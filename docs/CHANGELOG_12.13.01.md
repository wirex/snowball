# 12.13.01 — USA Rapid Move gets first priority over STR

## USA decision sequence

- Run evaluate_usa_rapid_move on completed SOXL 1-minute candles before calling STR V1.1.
- Preserve the thresholds: 1 minute ±1.00%, 2 minutes ±1.25%, 3 minutes ±1.50%.
- BULLISH rapid move maps to SOXL BUY; BEARISH rapid move maps to SOXS BUY.
- Suppress STR on every RAPID_UP/RAPID_DOWN bar. MIXED and DATA_WAIT also fail closed and do not fall through to STR.
- Only a NORMAL rapid-move classification with no unresolved rapid event allows STR V1.1 to analyze the bar.
- Synchronize STR direction and processed-bar watermark after a rapid signal to prevent the same shock candle from generating a second STR signal.
- Deduplicate each continuous rapid episode. Keep one pending event and retry it through the existing USA strategy adapter; expire an unstarted event after 180 seconds, but preserve a SELL/order transition already in progress until the target side is accepted.

## Removed USA FLASH CRASH path

- Stop creating the USA flash_crash snapshot in the USA tick.
- Stop applying the USA FLASH CRASH latch or its Telegram warning from the USA decision tick.
- Make the legacy flash-crash buy block KOR-only so stale USA latch data cannot block new USA entries.
- Preserve KOR flash-crash protection and KOR VERTEX V3.

## Order and message integration

- Add USA_RAPID_MOVE_V1 as an allowed priority strategy in the existing USA protected adapter.
- A rapid direction reversal can initiate the existing SELL → KIS verified-flat → BUY sequence.
- Keep AUTO, session, daily-risk, broker reconciliation, manual holding, pending-order and duplicate-order gates unchanged.
- Label Telegram and TRADING worksheet events as [RAPID MOVE V1 SIGNAL], distinct from STR V1.1.

## Source versions

- server.py: VERSION = 12.13.01
- decision_engine.py: VERSION = 12.13.01
- forecast_engine.py: VERSION = 12.13.01

## Validation

- GitHub Actions validation is required on this PR.
- No live broker order or production deployment/restart is performed by this source change.