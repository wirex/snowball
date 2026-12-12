# SnowBall 11.17.03

- Clarify Telegram's 5-minute structure status when no BOS/CHoCH event is confirmed: it now says that no confirmed structure event exists and that final direction remains based on completed 1-minute EMA.
- Use the same "5-minute structure reference" label for forming structures and confirmed BOS/CHoCH observations.
- Preserve the current behavior: BOS/CHoCH remains observation-only for final direction, order entry, and automatic liquidation.
- No change to EMA520 direction calculation, 3-vote swing confirmation, order execution, risk controls, or market-session rules.

## Validation

- Add tests for the no-event fallback and a forming bullish structure.
- The source version is `VERSION = "11.17.03"` in `server.py`.
