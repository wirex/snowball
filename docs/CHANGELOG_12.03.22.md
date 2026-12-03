# SnowBall 12.03.22

## Confirmed directional-only Telegram timing

- NEUTRAL remains NEUTRAL and does not emit BUY/SELL timing alerts from changes in its total score.
- Remove the previous NEUTRAL score-slope rule (two consecutive score changes of at least 3 points with 60% directional agreement).
- BULLISH and BEARISH timing alerts remain unchanged: two distinct completed samples must confirm the same direction.
- Preserve the existing Decision Engine score boundaries (+10 / -10), direction classification, scoring weights, and confidence handling.
- A NEUTRAL sample clears any pending Telegram directional confirmation sequence; a later BULLISH/BEARISH direction must establish a fresh two-sample confirmation.
- This is Telegram timing behavior only. It does not alter order submission, worksheet time windows, exchange sessions, risk controls, or broker safeguards.

## Validation

- Regression test updated to verify that repeated NEUTRAL score increases/decreases never emit BUY/SELL and that NEUTRAL breaks a pending directional notification sequence.
- BULLISH and BEARISH two-completed-sample notification tests remain in place.
- Test execution status must be confirmed from an actual local or GitHub Actions run; source edits alone are not a passing test result.
