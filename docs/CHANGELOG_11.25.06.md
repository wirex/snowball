# 11.25.06 — Daily SOXL score report, including WAIT

## Daily reporting
- Send one Telegram summary whenever a new completed SOXL daily bar is evaluated, even if the state remains `WAIT`.
- Show the current close, 0–100 accumulation-attractiveness score, drawdown from the 52-week high/low, RSI14, ATR/volatility, interest price band, and the three stage reference prices.
- Explain that the score is a weighted reference indicator, not a probability or an independent buy trigger.

## Notification safety
- Keep one alert latch per completed daily bar to avoid duplicate daily reports.
- Stage transitions and invalidations remain independently notifiable.
- When Telegram delivery fails, restore the prior alert-date latch and retry the same daily report after a cooldown instead of silently marking it delivered.

## Trading isolation
- The SOXL accumulation watcher remains independent from the intraday BOS/CHoCH and EMA trading algorithms.
- BUY1/BUY2/BUY3 are review alerts only. No automatic order is submitted.

## Validation
- Add regression coverage for daily notification in `WAIT`, duplicate suppression for the same bar, and notification on the next completed bar.
- Update current-version assertions to match the source.

## Version
- `server.py`: `VERSION = "11.25.06"`
