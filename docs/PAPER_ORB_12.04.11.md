# SnowBall paper.py — 12.04.11

## Source strategy

Based on Carlo Zarattini and Andrew Aziz, **“Can Day Trading Really Be Profitable?”**, first version April 2023, revised September 22, 2025.

- SSRN: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4416622
- PDF: https://concretumgroup.com/wp-content/uploads/2026/02/Can-Day-Trading-Really-Be-Profitable.pdf

This title studies the 5-minute ORB on QQQ and its TQQQ implementation. It is not the separate “Stocks in Play” top-20 relative-volume strategy discussed in some summaries.

## Implemented rules

| Item | Rule |
|---|---|
| Instruments | QQQ and TQQQ; each has its own independent virtual USD 25,000 account |
| Opening range | First five regular-session minutes, 09:30–09:34 ET |
| Direction | First 5-minute candle close above open = long; below open = short; equal = no trade |
| Entry | Open of the 09:35 ET second 5-minute candle |
| Stop | First candle low for long; first candle high for short |
| Target | 10R, or regular-session close at 16:00 ET, whichever comes first |
| Partial exits | None |
| Risk budget | 1% of current virtual account equity |
| Exposure cap | 4x account equity |
| Share sizing | floor(min(account equity × 1% / R, account equity × 4 / entry price)) |
| Commission | USD 0.0005 per share per side |
| Slippage | Zero, matching the paper's backtest assumption |

## Runtime behavior and safety

- Run with `python3 -u paper.py`.
- `paper.py` is a full copy of the SnowBall `server.py` source, with a separate ORB paper runner.
- Only KIS USA one-minute price data is used. No Yahoo or other fallback feed is substituted.
- QQQ and TQQQ are simulated independently, with separate virtual balances and daily one-trade limits.
- No live trading, order execution, stop-loss threads, market-regime workers, or Telegram command listener is started. Known broker order entry points are blocked in the paper copy.
- Telegram notifications, when credentials are configured, are tagged `[PAPER ORB]`; they are simulation events, not broker fills.
- The state ledger is `paper_orb_state.json`; the dedicated log is `logs/paper_orb.log`.
- If the 09:35 entry bar is not received by the entry cutoff, the symbol skips that day rather than entering later from stale information.
- If one 1-minute OHLC candle touches both stop and target, stop is assumed first (conservative intrabar ordering). This intrabar ordering is an implementation safeguard, not a separately reported rule in the paper.
- The starting capital can be changed with `PAPER_ORB_INITIAL_CAPITAL_USD`; default is USD 25,000 for each independent symbol simulation.

## Deliberate scope

This is a paper simulator for comparing the paper's QQQ and TQQQ implementations. It does not replace or modify the live SnowBall strategy in `server.py`. Historical paper results are not a promise of future returns, and the original study's no-slippage assumption can materially overstate real-world fills.
