# SnowBall 11.18.14 — Verified single-position ETF switching

## Changed

- Keep the 240-completed-1-minute-bar primary trend as the only authority for selecting the LEV or INV side in KOR and USA.
- A confirmed primary-trend reversal uses one transaction sequence: sell the old strategy-managed side, verify the KIS sell fill, verify a fresh account balance of zero, then buy the new target side.
- Do not add to an already-held target ETF and do not buy an opposite ETF while any old-side balance remains.
- A NEUTRAL or unknown direction no longer falls through to the inverse-side target. It blocks new entries and switching sells while preserving any existing holding.
- Preserve manual-position protection, AUTO/session gates, stop/risk controls, and KIS fill/balance verification.
- Keep the 5-minute countertrend BOS as a separate risk-only exit path. It can flatten strategy-managed holdings but does not select or buy the opposite ETF; the 240-bar primary trend remains the direction authority.
- Update README and regression tests to describe and check the execution policy.

## Version

- `server.py`: `VERSION = "11.18.14"`
- README current source version aligned to 11.18.14.
