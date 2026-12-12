# 11.30.09 — BOS-only strategy exit

- Remove the remaining 1-minute EMA countertrend and 5-minute BOS exit queue from automatic strategy execution.
- Retain only the held ETF's completed 3-minute Bearish BOS as the structure-based exit trigger.
- Retain KOR 15:15 KST and USA 15:50 New York forced-close safeguards.
- Remove the stale Stochastic BUY callback reference.
- Entry times remain KOR 10:30 KST (90 minutes after open) and USA 10:00 New York (30 minutes after open).
- The daily direction/date lock and broker-level legacy automatic BUY block remain active.

Source version: `VERSION = "11.30.09"`.
