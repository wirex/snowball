# 11.24.21 — Name the ETF in risk-exit alerts

## Changes
- Replace the ambiguous “전략 보유분만 전량 매도” wording in the 1-minute countertrend and 5-minute opposite-BOS risk-exit Telegram alert with the configured strategy ETF ticker.
- For USA, a maintained BULLISH primary direction names SOXL as the strategy holding and SOXS as the opposite ETF; a maintained BEARISH direction names SOXS and SOXL respectively.
- Apply the matching configured KOR leveraged/inverse tickers for KOR alerts.
- Preserve the statement that the opposite ETF is not purchased and that manually protected positions are excluded from automatic liquidation.
- No changes to exit triggers, trend direction, sell order selection, retries, manual-protection rules, or order execution.

## Validation
- Verified source version 11.24.20 before editing.
- Source-level review confirms the symbol mapping follows EMA_PRIMARY_BOS_EXIT_DIRECTION and the existing configured USA/KOR strategy tickers.
- Runtime test execution was not available through the connected repository interface in this session.

## Version
- server.py: VERSION = 11.24.21
