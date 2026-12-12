# Version 11.20.17 — Daily whipsaw limit and unified reset

## Daily whipsaw protection

- Change the source default for `MAX_DAILY_TRADES` from 10 to 6. An explicit Google Sheets setting still overrides the code default.
- Count a whipsaw only after a confirmed EMA direction completes an A→B→A round-trip within the configured recovery window (10 minutes by default).
- Keep the daily completed-whipsaw count separate from the consecutive-cycle cooldown stage. A stable interval clears only the consecutive stage; it does not reduce the daily count.
- Continue the existing exponential BUY cooldown for consecutive whipsaws. Each completed whipsaw sends a Telegram notice with the daily count, remaining allowance, and cooldown.
- When the daily count reaches `MAX_DAILY_TRADES`, block new automatic entries for the rest of that market trading date. Do not force-liquidate positions because of this daily limit; existing SELL, stop-loss, and risk-exit handling remains available.
- Persist the state across process restarts. The next market trading date automatically starts with a fresh counter and no whipsaw shutdown.

## Unified reset

- Use `/reset` alone to reset daily risk, signal, and whipsaw state for both KOR and USA.
- Remove the market-scoped `/reset KOR` and `/reset USA` command forms. Supplying a market argument now returns instructions to use `/reset` alone.
- `/auto on` no longer clears the day's whipsaw count or daily shutdown. Use `/reset` to unlock the same day, then `/auto on` to resume.
- Preserve the BUY lock when an earlier emergency liquidation still has unverified remaining shares.

## Diagnostics and validation

- Send one Telegram notification for every completed whipsaw; the limit-reaching event uses a distinct daily-stop notification.
- Update tests for daily count persistence, six-event shutdown, session rollover, cooldown-stage normalization, and unified reset.
