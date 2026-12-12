# 11.30.03 — BOS primary entries; Stochastic monitor-only

- Use shared completed-5m BOS/CHoCH direction and completed-1m EMA20 alignment/persistence as the live entry authority in KOR and USA, including USA REGULAR.
- Block EMA-only fallback entries until 5m BOS/CHoCH direction is confirmed.
- Route a fresh same-direction BOS event to the common execution path even when the overall direction has not flipped.
- Keep KOR VWAP and USA SOXX ORB from creating new entries; preserve exit/reconciliation management for legacy strategy-owned positions.
- Change Fast Stochastic 10m K/D and 3m bearish BOS to monitor-only. Neither path can submit live BUY or SELL orders, regardless of /auto on.
- Restrict Stochastic monitoring to KODEX 200 and SOXL; inverse ETF monitoring remains excluded.
- Preserve existing market-session, KIS balance, order, risk safeguards, Telegram inverse-ETF filtering, and direct manual command replies.