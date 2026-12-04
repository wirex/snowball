# SnowBall 12.05.01

## Safety behavior
- Every server restart initializes general AUTO trading to OFF, regardless of a previously persisted `auto_mode_state.json` value. Live AUTO trading requires an explicit Telegram `/auto on` after startup.
- U.S. positions are no longer force-liquidated at worksheet CLOSE or CLOSE+10. They may carry overnight and are managed by the existing confirmed Decision Engine trend/reversal and risk exits.
- KOR worksheet CLOSE+10 liquidation remains unchanged.
- Manual `/b` position stop/take-profit monitoring remains independent of AUTO and MANUAL toggles.

## Validation
- Added regression checks for always-OFF startup and the USA market-close liquidation guard.
- Runtime version aligned to `12.05.01`.
