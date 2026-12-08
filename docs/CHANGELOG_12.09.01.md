# SnowBall 12.09.01 — Decision Engine worksheet rows and USA timing diagnostics

## Changes
- Recognize the current colored `[KOR/USA] [DIRECTION] [DECISION ENGINE]` status heading in the TRADING worksheet allowlist. This restores recording of the detailed status rows already submitted by the Decision Engine publisher.
- Preserve the legacy `🧭 [DIRECTION]` row format.
- Add explicit file diagnostics when USA timing waits for aligned 5-minute data, fails its READY/consensus/score qualification, is at 1/2 completed-5m confirmation, is suppressed by an opposite FAST alert, or cannot deliver a Telegram message.
- Keep USA timing eligibility unchanged: READY, at least 60% directional consensus, score at or beyond ±15, aligned QQQ/SOXX/VIXY completed-5m context, and two consecutive distinct completed 5-minute bars.
- No order, risk, session, /auto, or scoring policy changes.

## Tests
- Add regression coverage for the current colored USA/KOR Decision Engine worksheet heading.
- Add a USA BEARISH timing test proving the first completed 5-minute sample remains silent, reports 1/2 progress, and sends/logs the alert only after the second consecutive completed sample.
