# SnowBall 12.25.02

## Complete WAIT traffic-light labels

- Add a yellow `🟡` marker before every standalone `WAIT` token in the shared official direction status message.
- Apply the same rendered message to Telegram and the TRADING worksheet.
- Preserve the specially classified blue `🔵WAIT` indicator when the prior confirmed direction and ETF direction agree against a contrary EMA candidate.
- Do not color machine identifiers such as `WAIT_FOR_CONFIRMATION` or `DATA_WAIT`.
- Display-only change: canonical direction, WAIT state, candidate direction, order eligibility, and all trading/risk logic remain unchanged.

## Regression coverage

- Check that the official direction, trade decision, status, EMA/ETF direction fields, and event candidate display yellow WAIT markers.
- Check that the explicit blue WAIT indicator remains blue.
- Check that underscore-delimited identifiers remain unchanged.
- Align all runtime release versions to 12.25.02.
