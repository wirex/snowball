# SnowBall 12.24.12

## USA ETF confirmation WAIT diagnostics

- Separate QQQ/SOXX core-input readiness from directional alignment.
- Report QQQ and SOXX directions individually when their directions disagree.
- Distinguish aligned QQQ/SOXX core direction from an opposing full ETF-universe direction.
- When QQQ and SOXX agree but the full ETF direction remains WAIT, report the full-universe weighted score, directional consensus, and the relevant ±10/60% threshold instead of describing the core ETFs as misaligned.
- Preserve all official USA confirmation requirements: completed 3-minute EMA direction, same-direction full ETF-universe confirmation, score threshold, consensus threshold, and valid input status.
- No order, AUTO, KOR, session, holdings, or risk calculation changes.
