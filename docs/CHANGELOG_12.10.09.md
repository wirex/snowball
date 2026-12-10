# 12.10.09 — SOXX STRUCTURE EDGE V1 and USA reference diagnostics

## Strategy identifier
- Rename the USA SOXX swing-structure strategy identifier from `SOXX_HH_HL_LH_LL_V1` to `SOXX_STRUCTURE_EDGE_V1`.
- Use the new identifier consistently in strategy signals, Telegram trade-event messages, and TRADING worksheet algorithm labels.

## File-only reference diagnostics
- Write the USA six-ETF reference score and per-ETF component rows to the local runtime file log every five minutes.
- Include trend-readiness/quality, provider/source, route-fetch and collection-error diagnostics when available.
- Continue writing these diagnostics when the official SOXX structure is WAIT or when the same SOXX status key is being suppressed.
- Keep this path file-log-only: no Telegram delivery, no Google Sheets row, and no input to official SOXX direction, entry/exit qualification, or order execution.

## Preserved trading behavior
- SOXX HH/HL remains BULLISH; SOXX LH/LL remains BEARISH; MIXED or unconfirmed structure remains WAIT.
- BOS/CHoCH confirmation, completed-bar entry/exit timing, SOXL/SOXS direction-to-order mapping, AUTO/session/risk gates, pending-order protection and broker verification are unchanged.
- KOR trading and the six-ETF composite scoring calculations are unchanged. The composite remains reference-only for USA.

## Version
- `server.py`, `decision_engine.py`, and `forecast_engine.py`: `VERSION = "12.10.09"`.

## Validation
- Regression test covers file-only reference diagnostics at five-minute cadence, including when the official status key is already deduplicated.
- GitHub Actions validation is required before merge.
