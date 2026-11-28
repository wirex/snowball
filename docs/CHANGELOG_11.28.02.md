# SnowBall 11.28.02 — Restore USA ORB signals during initial SOXX warmup

## Fixes

- USA SOXX ORB no longer waits indefinitely for 53 completed 15-minute bars before publishing any direction. After 20 completed bars, it uses a clearly labelled provisional EMA20-only regime; after 53 bars it automatically returns to the full EMA20/EMA50 regime.
- A valid USA ORB ENTRY_1/ADD_2 signal is now reported even when the account contains an unregistered SOXL/SOXS holding. The signal is explicitly marked as blocked; the ORB engine does not adopt, add to, or sell the existing holding.
- An unregistered holding no longer causes the USA ORB function to return before the normal WAIT/WATCH and SOXX regime-confirmation notifications run.

## Safety

- The SOXX 30-minute opening range, completed 5-minute breakout/retest/continuation checks, RVOL gates, event blackouts, daily-stop limits, order verification and regular-session-only execution policy are unchanged.
- Existing unregistered holdings remain outside ORB position management. A signal notification does not mean an order was placed or filled.

## Version

- `server.py`: `VERSION = "11.28.02"`.
