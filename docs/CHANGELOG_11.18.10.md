# SnowBall 11.18.10 — Market-state isolation and EMA mid-term stability

## Fixed

- KOR and USA session reset functions now execute in the target market runtime and restore the active market's shared direction/state fields afterward.
- Daily risk/re-entry resets now accept a market scope; an inactive market's session boundary cannot clear the active market's loss count, shutdown state, cooldowns, or re-entry latch.
- The 5-minute 3-vote swing result is observation-only and cannot veto or delay EMA520 final direction changes.
- Ordinary opposite EMA reversals require a 30-minute minimum hold from the last confirmed EMA direction. A qualified adaptive FAST reversal bypasses this hold.
- The actionable whipsaw circuit-breaker window is 60 minutes; it pauses new entries after the configured repeated-switch threshold while existing exit/stop protection remains separate.
- USA KST 07:00–10:00 GAP no longer makes an old KIS AMS quote look live. The runtime displays the last available KIS bar/quote timestamp and age as stale context and returns no live price during GAP.
- Telegram trade-direction notices now state explicitly that a direction signal is separate from an actual order or fill. The event log label is now EMA_PRIMARY_DIRECTION.

## Preserved

- KIS order routing, fill and balance verification, hard/soft stop logic, manual-protected holdings, AUTO OFF behavior, market-close liquidation, and 5-minute BOS/CHoCH observation/exit-only handling.
- The 07:00–10:00 KST USA automatic-trading pause.

## Version

- `server.py`: `VERSION = "11.18.10"`
- README current source version: 11.18.10

## Regression coverage

- Market runtime scalar restoration after a non-active market reset.
- Market-scoped daily risk reset behavior.
- 3-vote observation-only direction policy.
- 30-minute ordinary reversal hold and qualified FAST bypass.
- USA GAP stale quote handling and Telegram signal-versus-fill wording.
