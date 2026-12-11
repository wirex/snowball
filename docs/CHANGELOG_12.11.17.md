# 12.11.17 — AUTO OFF manual-order exception

## Policy
- AUTO OFF remains the default after server restart.
- AUTO OFF continues to block background KIS account/trading calls, periodic balance polling, strategy orders, pending-order reconciliation, order cancellation, and position/market-close broker supervisors.
- Explicit Telegram manual-order commands /b, /bu, /buy, /sell, /se, /sw, /switch, and /swich are allowed while AUTO OFF.
- The manual command wrapper serializes the complete command against AUTO ON/OFF transitions and sets a thread-local authorization scope only for the duration of that command.
- Within that scope only, KIS balance/order/fill requests needed for pre-order sizing, submission, and post-order verification are allowed. The scope is always restored in finally and is not visible to background workers.
- /clearpending and /range controls remain blocked while AUTO OFF.
- Market-data quotations/candles and direction diagnostics continue independently of AUTO.

## Safety
- AUTO OFF does not enable strategy-originated automatic trades.
- Existing manual order validation, session/time rules, quantity checks, preflight, risk checks, and fill verification remain in place.
- If the command fails or raises, its temporary manual KIS permission is still removed.
- AUTO ON retains its fresh-balance initialization and normal automatic order gates.

## Version
server.py, decision_engine.py, and forecast_engine.py declare VERSION = "12.11.17".
