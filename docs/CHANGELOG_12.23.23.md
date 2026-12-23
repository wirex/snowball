# SnowBall 12.23.23

## SOXX rapid shock has the highest USA direction priority

- Read SOXX's own completed KIS 1-minute candles from the symbol market database.
- Reuse the established rapid thresholds: 1-minute ±1.00%, 2-minute ±1.25%, 3-minute ±1.50%.
- When SOXX meets a rapid-up threshold, issue an immediate BULLISH direction; when it meets a rapid-down threshold, issue an immediate BEARISH direction.
- A confirmed SOXX rapid signal bypasses the SOXL EMA12/EMA26 proposal and ETF-universe direction agreement. This is the only bypass.
- Ignore forming, stale, gapped, conflicting-direction, duplicate-source, and non-SOXX rapid events.
- Keep one official direction event and publish the algorithm as USA_SOXX_RAPID_SHOCK_V1 to Telegram and TRADING.
- A repeated rapid signal in the already accepted direction does not create a duplicate entry event. An opposite rapid signal creates an immediate reversal event.
- Existing AUTO, session, broker balance, pending-order reconciliation, SELL-to-verified-flat-to-CASH_WAIT, entry-risk, stop-loss, daily-loss, and order protections remain mandatory.
- Normal non-rapid USA operation remains: completed SOXL 3-minute EMA12/EMA26 direction proposal plus matching ETF-universe direction confirmation.
- KOR strategy is unchanged.
