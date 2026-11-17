# SnowBall 11.17.04 — CHoCH warning / opposite BOS exit-only

## Direction and structure policy

- Keep completed KIS 1-minute EMA5/EMA20 as the final direction and entry authority for both KOR and USA.
- Keep the shared three-vote 5-minute swing confirmation as a symmetric guard for a new EMA direction transition.
- Treat a fresh countertrend 5-minute CHoCH as an early warning only. CHoCH does not change the EMA final direction and does not automatically sell.
- Treat only a fresh, latest, completed, confirmed 5-minute BOS opposite to the active EMA final direction as an exit-only liquidation event.
- The BOS exit event does not set the final direction to the BOS direction and does not initiate a same-cycle opposite ETF BUY.

## Execution safety

- Route BOS liquidation through `execute_decision(exit_only=True)` and the existing KIS sell-order / delayed fill verification / fresh balance verification path.
- Exit-only execution disables all entry signals and returns before the opposite BUY stage.
- Honor observation mode (AUTO OFF), stop-loss-in-progress protection, preflight hard blocks, and the regular sell-session gate.
- Exclude tickers in `MANUAL_PROTECTED_TICKERS` from automatic direction-switch and BOS exit sells. KIS symbol-level balances do not separate manual and strategy lots, so a protected symbol is skipped in full.
- Queue a fresh BOS exit until the permitted sell session. Keep an unresolved KIS PENDING sell order from being submitted a second time.
- After a confirmed BOS exit, keep the EMA direction unchanged and arm the existing same-direction re-entry lock until a later opposite EMA direction is confirmed.

## Telegram / diagnostics

- Separate the CHoCH warning notice from the opposite-BOS full-liquidation notice.
- Report the BOS exit as an exit-only request; only report completion after KIS fill and balance verification.
- Keep actual verified SELL fills distinct from structural observation notices in Google Sheets history.

## Tests

- Update `resolve_ema_primary_bos_actions()` coverage for CHoCH warning-only behavior, same-direction BOS, fresh opposite confirmed BOS exit-only, stale BOS, newer EMA event precedence, and missing EMA baseline.
- Add source-level regression coverage for the `execute_decision(exit_only=True)` path, forced neutral entry signal, manual-protected ticker exclusion, and version consistency.

## Version

- `server.py`: `VERSION = "11.17.04"`
- README current version: 11.17.04


## Post-validation correction (11.17.04)

- BOS exit eligibility now uses the currently active EMA final direction (falling back to the current EMA direction), so an event-time countertrend snapshot cannot trigger liquidation after EMA has already moved into the BOS direction.
- Updated Telegram wording regression assertions to reflect the explicit CHoCH-warning / opposite-BOS-exit-only policy.
