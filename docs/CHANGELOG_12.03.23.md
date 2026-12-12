# SnowBall 12.03.23 — KOR overnight holding; remove scheduled liquidation

> **Superseded by 12.03.24 and 12.03.25:** The overnight-hold-only policy described below was an intermediate change and is not the current execution policy. Current behavior is worksheet CLOSE-driven SELL-only liquidation for both KOR and USA, with BUY blocked at CLOSE and liquidation allowed through CLOSE+10 minutes. See `docs/CHANGELOG_12.03.24.md` and `docs/CHANGELOG_12.03.25.md`.


## Changes
- Remove the KOR 15:15 Decision Engine exit trigger and the 15:20~15:30 bulk market-close liquidation path.
- Remove bulk liquidation of /b-managed manual positions at the KOR close.
- Remove KOR calendar-date rollover exits. Existing positions remain tracked across the KOR session boundary and into following dates.
- Clear only legacy `EOD_*` / `OVERNIGHT_*` exit requests persisted by older versions so a deploy does not trigger a stale forced sale.
- Preserve confirmed direction/reversal exits, NEUTRAL strategy exits, Hard Stop, stop-loss/take-profit, daily risk limits, broker fill reconciliation, and duplicate-order protections.
- Keep 24-hour KOR/USA market analysis and the existing exchange-session, holiday, /auto, worksheet order-time, and broker execution gates unchanged.
- Keep USA DAY/PREMARKET/REGULAR/AFTER holding and execution behavior unchanged.

## Validation
- Add regression coverage proving KOR positions are not scheduled for sale at 15:15 or at a KST calendar-date change.
- Add regression coverage proving the KOR session-context rollover preserves an existing tracked holding.
- Add regression coverage proving manual-position stop-loss/take-profit monitoring remains while scheduled market-close liquidation is absent.
