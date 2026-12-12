# 11.27.14 — Independent USA account range guard

- Reworked `/rg x y` as a separately armed USA account holding monitor.
- The command refreshes the USA account balance, captures every currently held U.S. ticker and replies with quantity, average cost, and current price.
- Each captured holding is monitored independently of `/auto`, `/exit`, `/manual`, and the normal engine running switch.
- A fresh current price strictly below the lower limit or strictly above the upper limit triggers a full-quantity SELL for that ticker.
- The guard persists its thresholds, watched tickers, exchange mapping, and pending orders so monitoring can resume after a server restart.
- Pending orders are reconciled against KIS order fills and account holdings before a second SELL may be submitted.
- `/rg` displays status; `/rg off` stops new price-triggered exits while retaining reconciliation for orders already submitted.

## Validation

- `server.py` source version: `VERSION = "11.27.14"`.
- Added static regression coverage in `tests/test_usa_range_guard.py`.
- The GitHub Actions syntax and unit-test workflow is triggered by updates to `main`; no live broker order or fill test is performed by this change.
