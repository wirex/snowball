# 11.30.04 — BOS entries restored; Stochastic monitor-only

- Keep the KOR independent strategy's completed-3m BOS / HH-HL structure with VWAP entry confirmation active, including AUTO dual-market overlap.
- Use the USA shared completed-5m BOS/CHoCH direction and completed-1m EMA20 alignment/persistence as the live entry authority, including USA REGULAR.
- Block USA EMA-only fallback entries until a confirmed 5m BOS/CHoCH direction is available; route same-direction new BOS events into the common execution path.
- Prevent USA SOXX ORB from opening new positions while BOS is primary; keep legacy ORB positions under exit/reconciliation-only management without overwriting BOS direction authority.
- Make Fast Stochastic 10m K/D and 3m bearish BOS monitor-only. Neither path submits live BUY or SELL orders, regardless of /auto on.
- Restrict the Stochastic monitor to KODEX 200 and SOXL; inverse ETF monitoring remains excluded.
- Preserve regular-session, KIS balance, order, risk safeguards, Telegram inverse-ETF filtering, and direct manual command replies.