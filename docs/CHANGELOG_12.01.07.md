# SnowBall 12.01.07

## V18 relative weighting integration
- Apply V18 relative multipliers to existing SnowBall trend scores without importing the V18 raw daily-percent scoring method.
- USA SOXX constituents: NVDA ×2.0, MU ×1.5, WDC/STX ×1.0. Tilted issuer weights are normalized back to the original constituent basket total.
- USA macro: IEF/US10Y ×1.0, VIXY/VIX ×2.0, DXY ×1.0, WTI ×0.3. Macro weights are normalized back to the original macro-group total.
- KOR blue chips: Samsung ×1.5 and SK hynix ×2.0, normalized to the existing combined blue-chip budget.
- KOR U.S. context: SOXX ×2.5, NQ ×1.2 (QQQ-like Nasdaq proxy), IEF ×1.0 and VIXY ×2.0. The weights are normalized to the existing U.S.-context group budget.
- KOR USD/KRW trend vote is multiplied by 1.5 in the already inverse risk direction.
- Runtime status displays the adjusted factor weights and original issuer weights where applicable.
- Minimum USA constituent and KOR U.S.-context data-coverage gates use original issuer/sector weights; the new multipliers affect score contribution only and cannot loosen or tighten the required data coverage.

## Preserved safeguards
- USA SOXX / constituent / macro budget remains 50/30/20.
- KOR flow / Samsung / SK hynix / U.S. context group budgets remain 40/20/20/20.
- Existing completed-bar-only trend scores, contiguous 5-minute candle validation, freshness checks, minimum coverage checks, required macro checks, and DATA_WAIT handling are unchanged.
- No new providers, unsupported symbols, or order execution paths are introduced. QQQ, SPY, BTC, USD/JPY, SMH and DRAM are not separately added where SnowBall does not currently collect distinct eligible trend inputs.
