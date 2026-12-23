# SnowBall 12.23.14

## USA direction: ETF Universe primary, 3-minute EMA supplementary

- Promote the weighted USA ETF Universe and directional consensus to the only official USA direction source.
- Confirm BULLISH when the reference is READY, fresh QQQ/SOXX core inputs are aligned, weighted score is at least +10, and bullish consensus is at least 60%.
- Confirm BEARISH when the reference is READY, fresh QQQ/SOXX core inputs are aligned, weighted score is at most -10, and bearish consensus is at least 60%.
- Keep VIXY/USO/IEF/UUP support freshness exclusions and proportional reweighting unchanged.
- Remove EMA agreement and ETF score-change direction as signal gates. A valid ETF primary direction is not held back by an opposing/flat/missing 3-minute EMA or score-delta sample.
- Add completed SOXL 3-minute EMA12/EMA26 diagnostics using only three consecutive real completed 1-minute candles from one exchange/session/cycle. The EMA status is ALIGNED, OPPOSED, NEUTRAL, or UNAVAILABLE and never changes the official ETF direction.
- Retain 3-minute ETF score-change history for logs/diagnostics only.
- Preserve KOR decision logic, AUTO defaults, sessions, order execution, positions, exits, and existing risk controls.

## Safety and data handling

- Incomplete or mixed-source 3-minute buckets are never synthesized.
- Missing/stale core ETF inputs or QQQ/SOXX disagreement continue to fail closed to WAIT.
- The score threshold ±10 and directional consensus threshold 60% are unchanged.
