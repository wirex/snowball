# SnowBall 12.24.09

## USA EMA/ETF disagreement traffic light

- Keep the completed SOXL 3-minute EMA12/EMA26 as the primary direction proposer.
- Keep the validated ETF Universe as same-direction confirmation. An EMA/ETF disagreement remains official `WAIT`.
- Retain the existing yellow `WAIT` indicator when the previous confirmed direction agrees with EMA and ETF confirmation points the other way.
- Add a blue `WAIT` indicator when the previous confirmed direction agrees with ETF confirmation while the EMA candidate points the other way.
- Preserve the explicit blue marker through Telegram and file-log direction formatting.
- This is a display-only diagnostic. It does not alter `direction`, `final_trade_signal`, strategy state, trade eligibility, orders, AUTO, sessions, positions, or risk controls.
- KOR behavior is unchanged.
