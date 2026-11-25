# 11.25.15 — SOXL LOOP Telegram status reporting

- Added deduplicated Telegram reports for SOXL/SOXS LOOP state changes and a 30-minute status heartbeat.
- Active-cycle reports show PAPER/LIVE mode, session, held ticker and direction, QUANT direction, current price, average entry, quantity, return percentage, unrealized P&L, realized P&L, and combined cycle P&L when the quote is available.
- Reports show the next BUY1/BUY2/BUY3 tranche budget, the watcher stage/status, and whether the loop is waiting for a tranche, monitoring exits, or waiting for the next REGULAR session to execute a triggered sell.
- With no active cycle, reports explain whether the loop is waiting for the regular session, a confirmed direction, watcher readiness/reset, cooldown, account equity, valid tranche allocation, or safe account holdings.
- Order/position state-change notifications are deduplicated and periodic reports are limited to one every 30 minutes. A failed/suppressed delivery can retry no more than once per 60 seconds.
- No entry, sizing, exit, session, or order-execution rules are changed by this telemetry update.
