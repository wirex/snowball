# 12.09.09 — Common strategy signal contract and trade delivery

## Purpose
Separate strategy calculations from SnowBall platform behavior so strategy-only changes do not require repeated Telegram or Google Sheets edits.

## Changes
- Add trade_signal_contract.py with a versioned, validated strategy-output schema.
- Make the USA SOXX/VIXY HH/HL and LH/LL strategy return entry candidates, direction-specific exit conditions, strategy ID, source key, and generic evidence through that schema.
- Make the USA runtime adapter consume only the shared contract for entry/exit decisions; keep the existing two-distinct-sample entry confirmation and all order/position/risk gates.
- Add one shared trade-event formatter/dispatcher that delivers the same confirmed BUY/SELL event to Telegram and TRADING worksheet.
- Record the strategy ID in TRADING column C for confirmed strategy signal rows. Broker requests, fills, and order lifecycle rows continue to use ORDER_EXECUTION.
- Keep all six USA ETF context diagnostics, KOR behavior, existing worksheet columns, AUTO controls, trading windows, broker execution, and risk protections unchanged.

## Contract
A strategy returns:
- market, strategy_id, source_key, and READY/WAIT status
- one optional entry candidate with direction, ticker, reason code, reason, and signal key
- exit conditions keyed by held direction
- generic evidence observations and a human-readable reason

The strategy module does not call Telegram, Google Sheets, KIS, or order execution functions.

## Validation
- Added contract and delivery unit tests plus regression assertions for USA strategy output and worksheet strategy-ID classification.
- The connected local Mac test runner is offline for this session. Python tests and live broker integration have not yet been executed here; verify the PR checks and local unittest suite before enabling live orders from this refactor.

## Version
server.py, decision_engine.py, and forecast_engine.py declare VERSION = "12.09.09".
