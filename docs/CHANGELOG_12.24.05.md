# 12.24.05 — Strict EMA + ETF direction confirmation

## USA official direction

- Keep the completed SOXL 3-minute EMA12/EMA26 as the first-stage direction proposer.
- Require the weighted ETF Universe to validate the same direction before publishing an official BULLISH/BEARISH signal.
- Require fresh, directionally aligned QQQ and SOXX core inputs.
- Require the ETF weighted score to reach +10 with at least 60% bullish consensus, or -10 with at least 60% bearish consensus.
- Publish WAIT when EMA and ETF directions disagree or the ETF direction is not qualified.
- Publish DATA_WAIT when required EMA or ETF data is missing, stale, or incomplete.
- The ETF Universe cannot reverse an EMA proposal; it can only confirm or block it.

## SOXX rapid movement

- Remove the USA_SOXX_RAPID_SHOCK_V1 official direction and order-bypass path.
- Keep completed SOXX 1-minute rapid-move thresholds (1m ±1.00%, 2m ±1.25%, 3m ±1.50%) as risk observation and logging only.
- SOXX rapid movement cannot create an official BUY/SELL, change the official direction, or bypass EMA/ETF confirmation.
- Retain the independent USA FLASH CRASH GUARD for temporary new-entry protection.

## Preserved

- KOR direction and trading behavior remain unchanged.
- Existing AUTO, session, broker balance, pending-order reconciliation, SELL-to-verified-flat-to-CASH_WAIT, entry-risk, stop-loss, daily-loss, and order protections remain in force.
- Runtime modules and release assertions use VERSION = "12.24.05".
