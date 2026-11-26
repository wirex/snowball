# 11.26.07 — Independent manual trading mode with stop-loss and take-profit

## Manual mode and commands
- /manual and /man are identical. Status query, on, and off are supported. Default: OFF.
- /manual on permits new /b orders. /manual off blocks only new /b orders; existing tracked positions remain monitored.
- /b lev and /b inv are explicit market-side selections. Existing /buy and /bu aliases remain unchanged.

## Maximum-available entry
- /b calls the existing execute_buy multi-attempt top-up path with reserve_cash=0 and is_manual=True. It uses live KIS orderable quantity to buy the maximum whole-share quantity currently available.
- A fresh account snapshot is required before and after the order. Existing untracked holdings are not adopted.
- PROFIT_PCT is read from the unified Google Sheets SETTING worksheet and must be in the 0.1–100% range.

## Independent automated exits
- Capture PROFIT_PCT and HARD_STOP_PERCENT_USA (USA) or HARD_STOP_PERCENT (KOR) at entry.
- A dedicated persistent guard monitors the KIS average cost and the live best bid every five seconds.
- At or below the stop price it submits a full-position limit SELL; at or above the take-profit target it submits a full-position limit SELL.
- The guard uses the existing manual-order authorization so stop/take-profit sells work while /auto off. It never enables /auto.
- The general stop monitor skips /b-tracked positions to prevent duplicate stop orders.
- Accepted or uncertain SELL orders are persisted and not blindly duplicated. The monitor waits for the KIS balance to show zero before clearing the tracked position.
- Market-close bulk liquidation excludes /b-managed positions, leaving the independent guard responsible for their exits.

## USA stop default
- Change HARD_STOP_PERCENT_USA code default, empty-setting fallback, monitor fallback, and log fallback from 5.0% to 3.0%. An explicit non-empty SETTING value still takes precedence.

## SOXL LOOP
- Temporarily pause new LOOP cycles and staged add-on buys. Existing active-cycle TP/protective exit management remains available.

## Validation
- Add regression tests for /manual-/man aliases, /b choices, maximum-available sizing, captured stop/target rules, /auto off exits, and LOOP pause.
- GitHub Actions compile and unit tests are the final validation gate.

## Version
- server.py: VERSION = "11.26.07"
