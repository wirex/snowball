# SnowBall 12.06.01 — KOR flash-crash protection

## Scope
- Add an independent one-minute KODEX 200 (069500) downside-risk detector for KOR regular hours.
- Keep the existing KOR/USA Decision Engine score, factor weights, and two-sample direction confirmation unchanged.

## Detection
- Use only completed KODEX 200 1m OHLCV bars; never use a forming candle.
- Measure 1m/3m/5m returns, recent lower-low breaks, EMA5/EMA12, 15-minute high drawdown, and relative volume when present.
- Confirm on an extreme 3m/5m price shock, a 3m drop with lower-low and EMA5 break, a 5m drop plus 15m drawdown and EMA5 break, or a volume-backed 1m low break.
- Missing/repeated/gapped recent minute bars do not confirm a flash crash.

## Protection and execution
- A confirmed crash latches the KOR risk guard, clears unfinished KOR entry/flip candidates, and blocks further KOR BUY requests.
- If the Decision Engine holds KODEX 200, request immediate protective liquidation without waiting for the standard two-sample direction reversal.
- Submit the KRX ETF limit SELL one tick below the live best bid. KRX ETF tick size is 1 won below 2,000 won and 5 won at/above 2,000 won.
- If the best bid is unavailable, use a fresh KIS last price as the one-tick reference; if both are unavailable, do not submit a price-less order.
- Keep existing AUTO/session gates, pending-order reconciliation, manual protection, and post-order balance verification.
- Keep the buy lock until EMA5 reclaim and positive 3m momentum are confirmed on three completed closes, the KODEX 200 position is cleared, and the additional three-minute cooldown expires.

## Tests
- Unit tests for rapid downside detection, missing-bar protection, recovery conditions, and KRX ETF one-tick pricing.
- Runtime installer regression updated for the new aggressive exit-price helper.

## Version
- `server.py`: `VERSION = "12.06.01"`
- `decision_engine.py`: `VERSION = "12.06.01"`
- `forecast_engine.py`: `VERSION = "12.06.01"`
