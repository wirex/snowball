# SnowBall 12.04.04 — AUTO recovery and USA account verification

## Changes
- Persist explicit Telegram `/auto on` and `/auto off` choices in `auto_mode_state.json`.
- Restore AUTO only when the saved state is a valid, explicit boolean. Missing, unreadable, or malformed state defaults to observation mode.
- On startup restore of AUTO ON, reapply the existing 180-second stop/switch arming delay. Session, risk, pending-order, manual-protection, and account-verification gates remain authoritative.
- Fix the cold-start USA balance guard so a complete first snapshot containing actual holdings (including SOXL/SOXS) is accepted.
- Require a recent, successfully accepted USA KIS balance snapshot before the Decision Engine adopts or exits account holdings; unknown or stale balance state returns WAIT rather than an empty holdings list.

## Regression coverage
- Test AUTO state round-trip, missing/corrupt-state fail-closed behavior, and atomic state writes.
- Test cold-start USA holdings are not rejected while suspicious empty holdings remain blocked.
- Test stale/missing USA balance cache blocks Decision Engine holding access.
