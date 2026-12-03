# SnowBall 12.03.26 — Explicit market selection

## Changes

- Preserve `SETTING.CURRENT_MODE=USA` and `SETTING.CURRENT_MODE=KOR` as explicit single-market selections, regardless of `DUAL_MARKET_MONITOR_ENABLED`.
- Run, publish, and route automatic Decision Engine direction only for the selected market. The unselected KOR/USA worker skips its scorer, market-data collection, direction notifications, and new direction-based order decisions.
- Keep `CURRENT_MODE=AUTO` as the only mode that enables dual-market monitoring. With dual monitoring disabled, AUTO continues to use the session-resolved active market.
- Preserve Telegram `/mode kor|usa|none` as the highest-priority explicit override.
- Keep the common scoring formula, market inputs, two-sample confirmations, trade windows, session rules, risk controls, order execution, and position-exit monitor unchanged.

## Regression coverage

- Explicit USA selection enables USA and disables KOR even when dual monitoring is enabled.
- Explicit KOR selection enables KOR and disables USA even when dual monitoring is enabled.
- AUTO enables both markets only when `DUAL_MARKET_MONITOR_ENABLED=TRUE`; otherwise it uses the resolved runtime market.
- Telegram manual mode overrides the worksheet selection.
- Decision Engine source versions are aligned at `12.03.26`.

## Validation

- Regression tests were updated for routing and selected-market worker gates.
- GitHub Actions results will be checked on the pull request before merge.
