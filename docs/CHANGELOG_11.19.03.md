# Version 11.19.03 — 40-bar final swing direction

## Direction authority
- KOR and USA final direction and ETF selection use the latest 40 completed KIS 1-minute bars.
- HH+HL selects BULLISH; LH+LL selects BEARISH. Mixed or incomplete structure holds the saved final direction, or remains NEUTRAL when no prior direction exists.
- The final engine keeps two-bar right-side pivot confirmation and requires the opposite 40-bar structure on two distinct completed bars before reversing.
- The prior saved 20-bar direction is migrated as the starting baseline, preventing an unconfirmed immediate reversal on upgrade/restart.

## Observation-only early warning
- The 20-bar watcher uses a one-bar right-side pivot for faster observation.
- It cannot overwrite the 40-bar final direction, increment the final reversal counter, select the opposite ETF, or submit an order.
- EMA5/EMA20, the 180-bar context, and 5-minute CHoCH/BOS retain their existing diagnostic or risk-management-only roles.

## Regression coverage
- Added tests for 40-bar warm-up, independent final state, two-distinct-bar reversal confirmation, and 20-bar warning isolation.
