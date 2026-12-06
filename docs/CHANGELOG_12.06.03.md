# SnowBall 12.06.03 — Bidirectional KOR/USA rapid-move protection

## Direction map
- KOR underlying: KODEX 200 (069500) down move targets KODEX 200 long; up move targets KODEX Inverse (114800).
- USA underlying: SOXX primary and QQQ same-direction cross-check; down move targets SOXL long; up move targets SOXS inverse.
- Never liquidate both sides merely because a market move is detected. The risk exit targets only the position adversely exposed to the confirmed move.

## Detection
- Reuse completed 1-minute market proxy candles only.
- Calculate 1m/3m/5m returns, lower-low/higher-high breaks, EMA5/EMA12, 15-minute drawdown/run-up, and relative volume.
- Keep separate DOWN and UP warnings, confirmations, emergency flags, and recovery conditions.
- KOR keeps its own threshold set; USA uses its faster symmetric threshold set.
- USA QQQ emergency movement confirms only when SOXX already warns in the same direction.
- Do not confirm on insufficient or discontinuous recent candles or stale market data.

## Execution and protection
- Directional latches are distinct from the ordinary Decision Engine direction score and do not change its weights.
- A confirmed direction runs a sell-flat-buy rotation: sell the adverse ETF, wait for pending-order reconciliation and KIS balance confirmation that the sold ETF is zero, then buy the ETF aligned with the confirmed direction. If the target ETF is already held, do not add to it. If an adverse holding or sell order remains, do not buy the opposite ETF.
- KRX ETF exits: limit SELL five won below the live best bid, falling back to latest KIS price minus five won when the bid is unavailable.
- U.S. ETF exits: limit SELL one cent below the live best bid, falling back to latest KIS price minus one cent. Because the KIS overseas order route serializes limit prices to two decimals, prices below USD 1 fail closed.
- Keep existing AUTO/session routing, pending-order reconciliation, manual-position protections, and post-order balance verification.
- A confirmed opposite-direction event can switch the latch and target the other ETF even before the earlier risk latch has been released.
- Release only after three completed market-proxy closes reclaim EMA5 in the opposite direction with matching 3-minute momentum, KIS verifies the targeted ETF holding is zero, and a further three-minute cooldown expires.
- Preserve the active direction through KST/NY market-date rollover.

## Tests
- KOR/USA market-specific DOWN and UP detector thresholds.
- KOR 069500/114800 and USA SOXL/SOXS target selection.
- Long-only / inverse-only sell routing by adverse market direction.
- Opposite-direction latch persistence, date rollover, and recovery behavior.
- Existing one-tick aggressive limit-price and runtime-installer tests.

## Version
- `server.py`: `VERSION = "12.06.03"`
- `decision_engine.py`: `VERSION = "12.06.03"`
- `forecast_engine.py`: `VERSION = "12.06.03"`
