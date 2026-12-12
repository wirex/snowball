# SnowBall 12.03.16 — Retired settings and USA order preflight cleanup

## Removed inactive configuration
- Remove `MAX_CONSECUTIVE_LOSS` from LIVE_CONFIG defaults, SETTING worksheet parsing, and TRADING worksheet log output. Its limit was never enforced by the active order path. Keep `CONSECUTIVE_LOSS_COUNT` as a statistic and show it without a retired limit denominator in Telegram /status and /reset replies.
- Remove the unused USA SOXX ORB settings: `USA_SOXX_ORB_MAX_DAILY_STOPS`, `USA_SOXX_ORB_STOP_COOLDOWN_MINUTES`, `USA_SOXX_ORB_EVENT_BLACKOUT_ENABLED`, and `USA_SOXX_ORB_EVENT_BLACKOUTS`. The current Decision Engine does not load or apply these settings.
- Remove the four unused `FAST_STOCH_*` parameters. The active Decision Engine does not calculate or consume Stochastic settings; the historical trade-state JSON filename is retained to preserve existing position/pending-order state.

## USA order preflight correction
- Remove the obsolete USA SOXX ORB event-blackout calls from the central Risk Gate and final KIS order path. The current source had call sites to `_usa_soxx_orb_current_event_blackout()` but no implementation or setting parser for that helper.
- This removes an orphaned NameError risk from USA automatic BUY preflight and order submission.
- Keep the minimal legacy SOXX ORB state reader/reconciler for safely migrating an existing strategy-owned holding or pending order. Do not remove the persisted position/pending-order recovery path.
- Keep the separate active order-session/time blackout policy and all unrelated safety controls.

## Preserved safeguards
- Daily KIS account Equity loss limit (`MAX_DAILY_LOSS_PERCENT`).
- Daily new-entry limit (`MAX_DAILY_TRADES`).
- EMA whipsaw cooldown and daily lock.
- Rapid-move stabilization guard.
- Stop-loss in-progress, global/ticker cooldowns, and market Hard Stop.
- AUTO state, supported-session and worksheet order-time checks, order lock, KIS preflight, order-fill verification, and pending-order reconciliation.

## Version
- `server.py`: `# Version: 12.03.16` and runtime `VERSION = "12.03.16"`.
- `decision_engine.py`: `VERSION = "12.03.16"`.
- `forecast_engine.py`: `VERSION = "12.03.16"`.

## Validation
- Added regression tests for retired setting references and the orphaned event-blackout callback.
- GitHub Actions validation is required; previous workflow runs had runner-allocation failures before executing any steps.
