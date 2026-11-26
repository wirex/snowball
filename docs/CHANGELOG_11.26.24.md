# 11.26.24 — Restrict AUTO orders to regular sessions

## Policy

- Add the temporary code switch `AUTO_TRADE_REGULAR_SESSION_ONLY = True`.
- When `/auto on`, KOR automatic orders are permitted only on Korean trading days from KST 09:00 to 15:30.
- USA automatic orders are permitted only on U.S. trading days during New York 09:30–16:00.
- USA KIS DAY, PREMARKET, AFTER, GAP, and CLOSED periods remain available for market/QUANT monitoring and Telegram observation, but automatic orders are blocked.
- Keep monitoring and strategy calculations active; apply the restriction at the shared final KIS order gate so all non-manual automatic BUY/SELL paths are covered.
- Block automatic risk exits, hard/soft stops, and forced market-close orders outside the permitted regular session as well, matching the order behavior of `/auto off`.
- Preserve manual Telegram order authorization and its existing independent safety checks. The `/b`-registered manual-position hard-stop/take-profit guard remains independent of `/auto` and this automatic-session gate, as before.
- Set `AUTO_TRADE_REGULAR_SESSION_ONLY = False` to restore the previous all-active-session AUTO timing behavior.

## Strategy routing

- KOR VWAP remains the KOR regular-session strategy.
- USA REGULAR continues to use the SOXX opening-range strategy.
- USA DAY/PREMARKET/AFTER continue to calculate the existing QUANT/context signals for monitoring only.

## Version

- `server.py`: `VERSION = "11.26.24"`
