# 11.26.12 — Clarify AUTO / MANUAL stop and take-profit behavior

## Changes
- Correct the boot-time trading policy log: general KOR/USA automatic execution is available but starts OFF; SOXL LOOP new cycles and additional staged buys remain temporarily paused.
- Document the distinct behavior of `/auto`, `/manual`/`/man`, and the /b-owned position guard.
- Keep order behavior unchanged.

## Confirmed behavior
- Startup `OBSERVATION_MODE = True`: general strategy live BUY/SELL and automatic hard/soft-stop sells are blocked.
- `/auto on`: turns on the general strategy's automated orders and stop/risk exits; the existing three-minute arming delay remains.
- `/man on`: permits new manual /b entries only; it does not enable the general strategy.
- /b-owned positions continue to use their captured hard-stop and `PROFIT_PCT` take-profit guard independently of /auto and /manual.
- The general KOR/USA algorithm does not use `PROFIT_PCT` as a fixed percentage take-profit target; it uses its strategy direction/risk/stop exits.

## Validation
- Added source-level integration assertions for AUTO-off order blocking, the manual guard's independent stop/take-profit checks, and the three-minute AUTO arming delay.
- Runtime test suite and KIS order execution were not run in this GitHub editing session.

## Version
- `server.py`: `VERSION = "11.26.12"`
