# 12.09.31 — Startup account-position recovery

## Change
- On process startup and recurring position reconciliation, read the verified KIS account balances for the supported strategy ETFs in both markets:
  - KOR: KODEX 200 (069500) and KODEX Inverse (114800).
  - USA: SOXL and SOXS.
- If exactly one supported ETF is held in a market, import the broker-reported quantity and average purchase price into the existing Decision Engine position ledger.
- Adoption is state recovery only. It does not submit a BUY or SELL and does not change the existing cost basis.
- Reuse a recent 45-second account snapshot so the two-second position monitor does not force an account-ledger request on every loop.
- A bare /se command remains scoped to the selected market. When it is empty, the response checks the other market and reports any positions there without selling them.
- Manual BUY session-block messages now identify the selected market and exact target ticker, including the /mode command to switch markets.
- Telegram market commands resolve the manual override first, then an explicit KOR/USA value in the SETTING worksheet. A fixed KOR/USA selection needs no country argument; AUTO requires a country prefix (for example, `/bu usa inv` or `/se usa`) and never guesses from the temporary runtime `CURRENT_MODE`.

## Safety
- Never overwrite a saved Decision Engine position or a pending order.
- Leave positions already tracked by the manual /b guard untouched.
- Stale/unverified balances, unknown average cost, and simultaneous long/inverse holdings are not adopted.
- Block new strategy entries while an existing position cannot be represented safely in the single-position-per-market ledger.
- Existing AUTO, confirmation, trading-session, order, and risk gates remain unchanged.

## Version
- `server.py`: `VERSION = "12.09.31"`
- `decision_engine.py`: `VERSION = "12.09.31"`
- `forecast_engine.py`: `VERSION = "12.09.31"`
