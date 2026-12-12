# 11.27.17 — Repeatable KOR and USA intraday trade cycles

## Changes

### KOR 3-minute VWAP strategy
- Remove the once-per-session morning/afternoon entry flags from the entry gates. Keep at most one managed position or pending order at a time; a fresh signal may enter after a previous position has fully closed.
- Notify once per distinct completed 3-minute signal candle in observation mode instead of once per session phase.
- Consume each afternoon 3-minute VWAP breakdown/retest/failure sequence after it produces a signal. A new afternoon entry requires a fresh VWAP breakdown and a new retest/failure sequence.
- A pending entry that remains unfilled for 120 seconds no longer permanently closes that time window; later distinct 3-minute setups may be evaluated again.

### USA SOXX ORB strategy
- Permit a fresh first-stage SOXL/SOXS entry during the afternoon window when no strategy position is open, using the same completed 5-minute breakout → retest → continuation confirmation.
- Continue to allow the 11:30 ET second 50% add only when an existing first-stage trade is still open and a new qualifying 5-minute structure breakout occurs.
- When an active position is fully closed, re-arm the strategy for another distinct opening-range breakout/retest/continuation cycle until the 15:15 ET entry cutoff.
- Remove the first-stage 11:30 ET order gate; retain 11:30 as the time after which an existing position can qualify for its second-stage add.
- Preserve one-active-position safety, pending-order reconciliation, event blackouts, existing stop cooldown, daily hard-stop shutdown, account risk limits, /auto, manual-position guard, and mandatory 15:50 ET liquidation.

## Tests and validation

- KOR tests cover legacy phase flags no longer blocking new signals and consuming each afternoon VWAP sequence once.
- USA tests create fresh afternoon breakout/retest/continuation sequences and a second independent cycle after a prior cycle is closed.
- Test code was updated but has not yet been run against the live trading environment. No live broker fills or profitability claims are implied.

Source version: VERSION = "11.27.17" in server.py.
