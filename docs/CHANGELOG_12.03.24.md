# SnowBall 12.03.24 — Worksheet CLOSE sell-only liquidation

## Policy
- KOR and USA both read their execution close boundary from the existing SETTING worksheet:
  - `REGULAR_TRADING_HOURS_CLOSE_KOR`
  - `REGULAR_TRADING_HOURS_CLOSE_USA`
- At the configured CLOSE time, all BUY orders are blocked for both automatic and manual order paths.
- SELL is allowed only from CLOSE (inclusive) through CLOSE+10 minutes (exclusive).
- The close supervisor checks KIS account holdings for SnowBall strategy symbols and /b-tracked manual symbols. It submits full-position SELL orders, verifies fills against order numbers and fresh broker balances, and cancels any unfilled remainder before attempting another SELL.
- If the deadline is reached with any balance remaining or a broker state cannot be verified, the system reports the unresolved quantity and does not claim successful liquidation.
- Market analysis remains 24 hours. Existing /auto, holiday, exchange-session, risk, and broker safeguards remain in force.
- /auto OFF still blocks strategy-owned automatic execution. /b-managed manual-position handling remains independently managed.

## Default examples
- KOR CLOSE 15:20 KST -> sell-only interval 15:20~15:30 KST.
- USA CLOSE 05:50 KST -> sell-only interval 05:50~06:00 KST.

## Validation
- Add side-aware worksheet-order-window tests for KOR and USA, including midnight-wrap handling.
- Add close-window boundary tests and source-level regression checks for the close supervisor.
