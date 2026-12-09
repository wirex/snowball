# 12.09.32 — SOXX pivot reasons and USA exit quote fallback

## SOXX structure diagnostics
- Keep the existing 0.05% minimum movement threshold and all HH/HL, LH/LL, pivot-order, BOS, direction, entry, and exit decisions unchanged.
- Report high-pivot and low-pivot movement independently, including exact percentage deltas and the corresponding confirmation thresholds.
- Explain one-sided structures (for example, LL confirmed while LH is not) separately from conflicting structures (for example, HH with LL).
- Include the actionable reason in the WAIT status line and retain the full pivot diagnostic in the strategy log.

## USA automatic exit execution
- For ordinary USA Decision Engine exits, use Bid1 when available and fall back to the latest KIS Last price when Bid1 is missing.
- Keep flash-crash exits fail-closed unless a live Bid1 is available for the existing one-tick-aggressive limit.
- Log broker status and rejection reason when a requested exit is not verified, instead of recording only a generic retry.
- Preserve AUTO, session/window, manual-position protection, preflight, pending-order, KIS balance verification, and duplicate-order safeguards.

## Version
Runtime declarations in `server.py`, `decision_engine.py`, and `forecast_engine.py` are aligned at `VERSION = "12.09.32"`.
