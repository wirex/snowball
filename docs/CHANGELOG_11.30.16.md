# SnowBall 11.30.16

## Decision Engine profile update

- USA score now allocates 80 points to dynamically weighted SOXX constituent performance and 20 points to macro risk context: US10Y 10, VIX 5, DXY 3, WTI 2.
- Nasdaq futures remain visible as a reference input but no longer receive a separate USA composite weight, reducing double-counting with technology/semiconductor constituents.
- USA macro readiness now requires US10Y and VIX with at least 15 of 20 macro points available. Missing inputs remain neutral and do not redistribute their allocated points.
- Fixed the SOXX holdings classifier so dynamically fetched tickers are placed in the constituent collection even when they are not in the fallback holdings dictionary.

## Korean market US context

- KOR weights are now domestic futures/spot flow + FX/price context 40, Samsung Electronics 20, SK hynix 20, and US market context 20.
- US context weights: PHLX Semiconductor Index (SOX) 8, SOXX ETF 4, Nasdaq futures (NQ) 4, US 10-year yield 2, VIX 2.
- SOX/SOXX/US10Y/VIX snapshots use a five-day 1-minute window to preserve the last completed US cash session during Korean daytime and ordinary weekends. These inputs are accepted up to 72 hours old. NQ futures use a one-day 1-minute window and a 180-second freshness limit.
- At least one valid SOX/SOXX sector source and at least 6 US-context points are required; otherwise KOR direction remains WAIT/DATA_WAIT.
- US source timestamps are included in the KOR completed-bar key to avoid duplicate evaluations and to refresh a decision when a source sample changes.

## Safety and execution

- No order-submission, position-management, BOS exit, or AUTO/session authorization rules were changed by this scoring update.
- This is a direction-scoring change only. Backtest/live validation is still required before relying on the revised profile for unattended real-money execution.
