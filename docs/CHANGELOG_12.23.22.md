# SnowBall 12.23.22

## Require ETF-universe confirmation of the USA EMA direction

- Keep the completed SOXL 3-minute EMA12/EMA26 as the primary direction proposer.
- Confirm BULLISH only when the validated ETF-universe direction is also BULLISH.
- Confirm BEARISH only when the validated ETF-universe direction is also BEARISH.
- Publish WAIT when the EMA and ETF directions disagree or the ETF-universe score/consensus does not produce a directional result.
- Publish DATA_WAIT when the required ETF-universe inputs are unavailable or stale.
- Keep the existing ETF weighted-score, consensus, QQQ/SOXX core alignment, and ±10 score / 60% consensus requirements as the source of ETF direction.
- Record the EMA proposal, ETF confirmation direction, agreement flag, and final signal in diagnostics/logs.
- Do not change KOR strategy, broker execution, AUTO, sessions, position handling, entry-risk checks, or loss/risk protections.
