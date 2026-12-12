# 11.26.03 — LOOP-only automatic trading

## Changes

- Added the code-level `SOXL_LOOP_ONLY_MODE = True` policy.
- Blocked all non-manual, non-LOOP calls to the shared order executor, including legacy strategy BUY/SELL, automatic stop-loss, and market-close orders.
- Granted an explicit `is_soxl_loop=True` authorization only to the LOOP's BUY and SELL execution calls.
- Suppressed legacy KOR/USA observation-mode virtual trades so their virtual BUY messages cannot be confused with LOOP fills.
- Kept Telegram manual orders available.
- Kept LOOP LIVE order eligibility behind the existing AUTO-on, regular-session, balance, and KIS order-safety checks. PAPER-mode LOOP simulation remains independent of AUTO.

## Safety notes

- With this policy enabled, non-LOOP holdings are not automatically traded or liquidated by legacy strategy/stop/market-close routines.
- Before LIVE operation, confirm there are no unmanaged SOXL/SOXS holdings. The LOOP's own cycle/account checks continue to apply.

## Version

`VERSION = "11.26.03"`
