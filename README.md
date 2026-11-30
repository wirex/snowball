# SnowBall

## 5-minute Fast Stochastic BUY / 3-minute Bearish BOS SELL — 11.30.02

SnowBall monitors KOR and USA independently. The Stochastic/BOS layer is now connected to the live order path when `/auto on` is active; startup remains observation-only.

- **Telegram inverse-ETF exclusion:** automatic Telegram alerts do not show SOXS or KODEX Inverse (114800), including inverse-only trade alerts. When a bullish SOXL/KODEX 200 message includes paired inverse reference prices, only the bullish ETF remains. Direct manual Telegram command replies are preserved. This is notification-only; market analysis, order routing, and trade execution logic are unchanged.

- **SETTING parameters (default 14 / 3 / 20 / 80):** add the following rows to the `SETTING` worksheet. Column A is the variable name and column B is the value:
  - `FAST_STOCH_K_PERIOD` = `14`
  - `FAST_STOCH_D_PERIOD` = `3`
  - `FAST_STOCH_OVERSOLD` = `20`
  - `FAST_STOCH_OVERBOUGHT` = `80`
- **Synchronization:** `/sync` reads these values immediately and reports the active four values. Server startup also reads the `SETTING` tab before starting the trading/monitoring threads. The existing periodic sheet sync continues to apply later changes.
- **Validation:** K period must be an integer from 2–50; D period an integer from 1–20; thresholds must satisfy `0 ≤ OVERSOLD < OVERBOUGHT ≤ 100`. Invalid entries are ignored and the previous valid values remain active.

- **BUY:** On a newly completed 5-minute candle, Fast %K must cross above Fast %D while %K is at or below the configured oversold threshold (defaults: K=14, D=3, oversold=20). The matching ETF is bought: KOR KODEX 200 (069500) / KODEX Inverse (114800), USA SOXL / SOXS.
- **KOR premarket gate:** A KODEX 200 buy requires same-day NXT BULLISH context; a KODEX Inverse buy requires NXT BEARISH context. Conflicting KOSPI200 futures / indicative auction context or missing NXT evidence blocks the live entry.
- **SELL:** A completed 3-minute bearish BOS on the same ETF currently owned by this Stochastic strategy requests a full-quantity exit. BOS never buys the opposite ETF.
- **Entry windows:** KOR KST 09:10–14:40; USA New York 09:30–15:15. Actual automatic orders still require the selected market's regular session, `/auto on`, fresh KIS balances, available buying power, and all shared risk / order gates.
- **Sizing:** default KOR allocation is 95% of available orderable quantity; default USA allocation is 50% of account equity. Adjust with `FAST_STOCH_KOR_ALLOC_PCT` and `FAST_STOCH_USA_ALLOC_PCT` in `SETTING`.
- **Position ownership:** only positions opened and recorded by the Stochastic executor are auto-managed by its BOS exit. Existing manual or untracked holdings are never adopted. One Stochastic-managed position per market is allowed at a time; pending KIS orders are reconciled against updated balances before another order is sent.
- **Legacy engines:** while `FAST_STOCHASTIC_LIVE_TRADING_ENABLED=TRUE` (default), the KOR VWAP and USA SOXX ORB engines do not open new automatic positions, but continue managing exits for positions they already own. Set the new switch to `FALSE` to restore their prior entry behavior.
- **Exit safeguards:** the common hard-stop monitor remains active. Stochastic-owned positions also request a safety exit at KOR 15:15 KST / USA 15:50 ET and are checked for overnight recovery. Actual automatic exits remain restricted to regular sessions.

- **5-minute data:** KOR uses actual KRX (J) ETF one-minute bars aggregated into contiguous completed 5-minute candles. The first valid K/D crossover needs K period + D period completed candles (17 by default); the observer attempts to restore prior KRX minute bars for warm-up.
- **3-minute BOS data:** completed 3-minute candles only; the latest confirmed swing low uses two completed candles on each side within the recent 30-bar structure.
- **USA context:** Stochastic signals are observed during active KIS DAY, PREMARKET, REGULAR, and AFTER sessions, but automatic orders are restricted to USA REGULAR. Stochastic %K at or above the configured overbought value (80 by default) is informational only and never generates a sell signal.

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Dual-market AUTO monitor — 11.28.06

When `CURRENT_MODE = AUTO` and `DUAL_MARKET_MONITOR_ENABLED = TRUE` (default), SnowBall runs two independent market workers:

- **KOR worker:** starts context-only monitoring from **KST 08:00** (previous KOSPI200 night-session close, 08:45 F-session futures quote, and 08:59 KODEX 200 indicative auction gap), then runs the dedicated KODEX 200 / KODEX Inverse completed-1m/3m opening-range + VWAP strategy from **KST 09:00–15:30**. Pre-open data is confirmation context only; no pre-open synthetic candles, VWAP/BOS calculations, or orders are created.
- **USA main worker:** the existing USA QUANT engine runs whenever the USA session is `DAY`, `PREMARKET`, `REGULAR`, or `AFTER`.
- **Overlap:** during KIS USA DAY trading, KST **10:00–15:30** (DST) or **10:00–15:30** (standard time; DAY ends at 18:00), both workers can run at the same time. KOR VWAP uses its own market-data request, persisted strategy state, and explicit KOR order routing; USA QUANT retains its USA direction/order context.
- **KOR-only window:** KST 08:00–10:00, while USA is in GAP, the KOR worker collects pre-open futures context and then continues regular-session trading; the USA main loop waits.
- **Manual override:** `/mode kor` hands KOR VWAP ownership back to the main KOR loop. `/mode usa` or `/mode none` stops new KOR entries but keeps the independent KOR worker in exit-only mode while a KOR VWAP-owned position or pending order exists; it will not leave a managed KOR position unmonitored.
- **Orders:** this does not turn on live trading. The server still starts in observation mode; `/auto on` is required for live automatic orders, and the existing order, balance, risk, and pending-fill protections remain active.
- **Safety:** a dedicated KOR VWAP execution lock prevents its worker and the main-KOR path from advancing the same persisted KOR state concurrently. Complete `execute_order` transactions are serialized, each worker reads its own thread-local order result, and order-status messages use the actual market/ticker rather than inheriting the other market's global direction.

Add `DUAL_MARKET_MONITOR_ENABLED` to the `SETTING` worksheet to override the default. `FALSE` restores the previous one-market-at-a-time AUTO routing. While dual monitoring is `TRUE`, a sheet `CURRENT_MODE` value of `KOR` or `USA` is normalized to runtime `AUTO` so `/sync` cannot stop the other market's worker; Telegram `/mode kor|usa|none` remains the explicit single-market override.


## Temporary regular-session-only AUTO orders — 11.26.24

`/auto on` is still the master automatic-trading switch, but it no longer enables orders throughout every supported USA session. The temporary policy is controlled by `AUTO_TRADE_REGULAR_SESSION_ONLY = True` in `server.py`.

- **KOR automatic orders:** KST 09:00–15:30 on Korean trading days only.
- **USA automatic orders:** New York 09:30–16:00 on U.S. trading days only. The KIS DAY market, PREMARKET, and AFTER are monitoring-only.
- Outside those windows, QUANT/VWAP/session analysis, market context, and Telegram observation alerts continue, but all non-manual automatic BUY/SELL orders are blocked at the final broker-order gate. This includes automatic risk exits, hard/soft stops, and forced market-close orders outside the regular session, matching `/auto off` order behavior.
- The KOR VWAP and USA SOXX opening-range strategies remain unchanged and can place automatic orders only during their own regular sessions.
- Manual Telegram orders keep their separate existing authorization and safety checks. The `/b`-registered manual-position hard-stop/take-profit guard also remains independent of `/auto` and this automatic-session gate, as before.
- To temporarily restore the previous all-active-session AUTO timing policy, change `AUTO_TRADE_REGULAR_SESSION_ONLY` to `False`.

## Dedicated KOR 3-minute BOS / structure strategy

When KOR_SESSION_VWAP_ENABLED = True (default), the independent KOR VWAP worker uses this strategy instead of the previous KOR EMA/BOS direction-and-order path. In AUTO dual-market mode, this worker runs alongside the USA QUANT main loop. Only these two ETFs are owned by this strategy:

- KODEX 200 (069500) for the morning long setup.
- KODEX Inverse (114800) for the afternoon bearish setup.

### Signal timeframe and candle construction

- KIS minute bars remain the raw broker feed, but all KOR structure, BOS and afternoon retest triggers use completed 3-minute candles.
- A 3-minute candle is accepted only when all three constituent completed 1-minute candles are present. A partial bucket or a bucket containing a missing source minute is discarded.
- The 3-minute candle timestamp records its closing minute (for example, the 09:57–09:59 candle is stamped 09:59). The forming 3-minute candle is never used.
- Structure classification checks the latest 30 completed 3-minute candles. Swing highs/lows require two completed candles on the left and two on the right; HH+HL is BULLISH, LH+LL is BEARISH, otherwise NEUTRAL.
- BOS is confirmed only when a completed 3-minute close crosses the latest confirmed swing high/low. That pivot also requires two completed 3-minute candles on either side. No 1-minute BOS or 5-minute structure filter remains in KOR entry decisions.
- Session VWAP continues to use the underlying 1-minute source data for accuracy. Morning VWAP comparison is aligned to the close time of the latest completed 3-minute signal candle.

### Session plan (KST)

- **09:00–10:00 — First-hour observation:** Collect completed 1-minute source data and aggregate completed 3-minute candles. No entry is allowed during this first hour.
- **09:00–09:10 — Opening-range reference:** Keep recording the 09:00–09:09 OR high/low for diagnostics and the investor/FX report. It is not the morning entry trigger.
- **10:00–11:00 — Morning long:** Repeatedly evaluate new 3-minute setups. Buy KODEX 200 whenever the 3-minute structure is BULLISH (HH+HL), a fresh completed 3-minute Bullish BOS closes above the latest confirmed swing high, the signal-candle close is above its corresponding session VWAP, fresh investor flow confirms foreign KOSPI200 futures net buying plus KOSPI spot foreign or an explicitly identified total program-net-buy row, and the five-session average daily range is at least 0.60%. A filled trade blocks stacking while it is open; after it is closed, another distinct 3-minute BOS may start a new trade in the same morning window. NEUTRAL or BEARISH structure blocks the long entry.
- **10:30 — Investor / FX report:** Send one Telegram recommendation: KODEX 200, KODEX Inverse, or WAIT. It compares the current KOSPI200 futures investor snapshot with the last pre-10:30 sample, shows foreign / institution / individual futures and KOSPI spot net flow, optional explicit total program flow, USD/KRW 15-minute direction and five-minute stability, and the KODEX 200 VWAP / opening-range state. This report is advisory only; it never places an order. Missing, stale, or incomplete comparison data forces WAIT.
- **11:15 — Morning position review:** Check the morning KODEX 200 position. Sell only when an existing stop-loss, take-profit, or VWAP-loss condition is met; otherwise keep holding. All remaining strategy-owned positions are still liquidated at 15:15.
- **11:30–14:40 — Afternoon inverse:** Repeat the 3-minute VWAP breakdown → retest from below → renewed downside-close sequence whenever a new setup forms. Each sequence can emit only one entry signal; it is consumed after signalling, and the next trade requires a new VWAP breakdown. The cumulative session VWAP is sampled from the underlying 1-minute bars at each 3-minute close. A VWAP reclaim invalidates the current setup. A filled position blocks stacking until it has been closed.
- **15:15 — Flat by close:** Strategy-owned positions receive a full exit instruction. If an order is still unfilled, the existing position reconciliation and safety handling remain responsible for its status.

### Existing protections retained

The first-hour observation, 10:00 morning start, 11:15 conditional position review, 11:30 afternoon start, investor-flow freshness checks, 0.60% five-session average-range filter, VWAP safeguards, single-active-position protection, same-signal de-duplication, and 15:15 close-out are retained; a fresh setup may re-enter after the previous position has closed. Existing order routing, /auto authorization, execution locking, and persisted-position safety are not bypassed by the timeframe change.

## Independent manual trading mode and /b risk exits — 11.26.12

- /manual and /man are identical commands. Both support status, on, and off. The default is OFF.
- /manual on permits new /b, /bu, and /buy entries even when /auto is OFF; /manual off blocks only new manual entries. Existing positions continue to be monitored.
- Bare `/b` selects the side from the current confirmed final direction: BULLISH → leveraged ETF (USA: SOXL), BEARISH → inverse ETF (USA: SOXS). NEUTRAL/unknown blocks automatic selection. `/b lev` and `/b inv` remain explicit overrides.
- /b uses KIS orderable buying power with reserve cash set to zero and the existing multi-attempt top-up routine to buy the maximum available whole-share quantity.
- /b requires PROFIT_PCT (0.1–100%) from the unified SETTING worksheet. The value is captured with the entry.
- USA stop-loss uses HARD_STOP_PERCENT_USA, whose code default and empty-sheet fallback are 3.0%. KOR uses HARD_STOP_PERCENT. Both stop and profit percentages are captured at entry.
- A dedicated persisted monitor compares KIS average cost with the live best bid and submits a full-quantity limit SELL when either the stop-loss or profit target is reached.
- The manual monitor is independent of /auto and /manual switches. It only manages positions registered by /b; pre-existing untracked holdings are never adopted.
- The global stop monitor skips /b-owned positions to avoid duplicate exits. Market-close bulk liquidation also skips /b-managed positions.
- Existing /buy and /bu remain unchanged aliases. They are not enrolled in the new /b position guard.

## Automatic mode and stop/profit behavior — 11.26.12

- Server startup defaults to `OBSERVATION_MODE = True` (general `/auto OFF`). General strategy LIVE BUY/SELL and automatic hard/soft-stop SELL orders are blocked in this mode; market-close handling for strategy-owned positions is observation/virtual only.
- `/auto on` enables general automatic execution only inside the KOR/USA regular-session windows above, including strategy-owned stops and direction-change exits during those windows. Outside regular sessions, all automatic orders are blocked while monitoring continues. The existing three-minute stop/auto-switch arming delay remains in effect after enabling.
- The general KOR/USA strategy does not use the manual `PROFIT_PCT` as a fixed take-profit target. Its exits remain the strategy's direction/risk/stop rules.
- `/man on` only permits new manual `/b`, `/bu`, and `/buy` entries; it does not turn on the general automatic strategy.
- Positions registered by `/b` have a separate five-second guard with their entry-captured hard-stop and `PROFIT_PCT` take-profit levels. This guard continues independently of both `/auto` and `/manual`; `/man off` blocks new /b entries but does not disable protection on an existing tracked position.
- The dedicated /b guard only manages positions it registered; pre-existing/untracked holdings are not automatically adopted.

## USA regular-session SOXX opening-range strategy — 11.27.17

The U.S. regular session (NY 09:30–16:00) uses SOXX as its sole signal/structure reference and sends orders only to SOXL or SOXS. The existing SOXL/SOXS QUANT, BOS/CHoCH, and EMA order path is bypassed during this session when USA_SOXX_ORB_ENABLED=TRUE. USA DAY, PREMARKET, and AFTER retain their existing QUANT path for signal/context monitoring only; the regular-session-only AUTO policy blocks their automatic orders. KOR VWAP runs independently.

- **09:30–10:00 ET — opening range:** Collect exactly 30 completed SOXX one-minute candles and latch the session high/low. Missing minutes, a forming candle, stale data, or an incomplete range means WAIT. No entries are allowed during this first 30 minutes.
- **Signal regime and entry:** Use SOXX regular-session EMA20/EMA50 alignment and EMA20 slope. From 10:00 ET until the 15:15 ET entry cutoff, a flat strategy may repeatedly build a fresh opening-range breakout → 5-minute retest → continuation sequence. Require 5-minute relative volume of at least 1.20x on breakout and 1.10x on continuation. SOXX BULLISH selects SOXL; SOXX BEARISH selects SOXS.
- **Morning and afternoon cycles:** The first entry of each flat cycle targets 50% of USA account equity by default. Before 11:30 ET this is the morning entry; from 11:30 ET onward a new flat cycle may start as an independent afternoon entry. A fresh afternoon entry is not dependent on having an unclosed morning position. If a first-stage position remains open at/after 11:30 ET, a separate completed 5-minute structure break with at least 1.20x relative volume and an aligned 15-minute SOXX regime may add the remaining 50%. If the active trade is fully closed, the strategy can wait for and take another fresh breakout/retest/continuation cycle in either permitted window.
- **Position sizing:** USA_SOXX_ORB_MAX_ALLOC_PCT is the allocation percentage for EACH stage, not a daily limit. Default 50 means 50% for the first-stage entry plus up to another 50% for the qualified add in that same trade cycle. Each new flat cycle creates a new 50% first-stage target based on current USA account equity. Actual quantities remain capped by KIS orderable buying power, reserve cash, and existing order checks.
- **Risk and exits:** Initial SOXX risk distance is 1.5 × 5-minute ATR(14), with a 0.20% minimum. At +1.5R, no shares are sold; the strategy arms a 1.5 × ATR trailing exit for the entire remaining position. A hard stop, completed 5-minute opposite structure break (CHoCH), or opposite 15-minute regime requests a full exit. NY 15:50 remains the mandatory full-liquidation deadline. The configured daily hard-stop count and cooldown remain active and can still halt further entries for the session.
- **Order safety:** Live orders still require /auto on. Startup remains observation-only. KIS holdings are checked before/after orders; unresolved orders are persisted and are not resent until balance changes are reconciled. Existing untracked SOXL/SOXS holdings are not adopted. Positions protected by /b are excluded from this strategy. Old three-tranche positions are migrated to exit-only management and are not topped up by the new plan.
- **Controls:** USA_SOXX_ORB_ENABLED defaults to TRUE. USA_SOXX_ORB_MAX_ALLOC_PCT defaults to 50 per stage. The daily SOXL/SOXS accumulation watcher remains an independent observation-only process.
- **Validation status:** Unit tests use synthetic SOXX minute data. This release has not been validated with live KIS fills or a historical performance backtest; commissions, spreads, slippage, and execution latency still need paper/live-simulation evaluation.


## Current production direction engine — 11.26.08

SnowBall gives the **completed 5-minute BOS/CHoCH structure algorithm the highest directional priority**. Once a confirmed structural direction is latched, EMA20 cannot reverse it; only a later, distinct, completed 5-minute BOS/CHoCH event can change it. EMA remains an entry-timing and risk-management tool: a new or switched position requires the 1-minute EMA direction and two completed closes to align with the BOS direction. An opposite 1-minute EMA reversal watch blocks new entries, and a confirmed countertrend risk signal can request an exit-only sell without selecting the opposite ETF.

The 5-minute BOS break-quality gate uses the prior 10 completed 5-minute candles for ATR and relative-volume context. Normal breaks require at least 0.15 ATR and 1.20x relative volume, then must hold the broken level on the next completed 5-minute close. Strong breaks of at least 0.40 ATR with at least 2.00x relative volume can confirm immediately. When volume data is unavailable, a stricter 0.35 ATR break plus the next-close hold is required. Rejected or failed candidates do not change the latched direction.

The 5-minute and 1-minute EMA angle thresholds adapt to current ATR% relative to a trailing ATR% median. The default 2.5° threshold scales with the square root of that volatility ratio and is bounded between 1.5° and 4.5°. If ATR context is not ready, the base 2.5° threshold is used. Existing order verification, AUTO/session windows, whipsaw shutdown, daily risk limits, manual-position protection, and Hard Stop controls remain in force.

| Market | Session | Trend reference | Entry timing |
|---|---|---|---|
| KOR | Regular | BOS/CHoCH · 5 minutes (EMA20 fallback) | EMA20 · 1 minute |
| USA | Regular | SOXX 15m EMA20/50 regime + 30m opening range | SOXX 5m breakout / retest / continuation |
| USA | After-market | BOS/CHoCH · 5 minutes (EMA20 fallback) | EMA20 · 1 minute |
| USA | DAY market | BOS/CHoCH · 5 minutes (EMA20 fallback) | EMA20 · 1 minute |
| USA | Premarket | BOS/CHoCH · 5 minutes (EMA20 fallback) | EMA20 · 1 minute |

The 5-minute EMA20 is calculated from exact completed 5-minute candles aggregated from the KIS 1-minute source and is used as the fallback direction only until a confirmed 5-minute BOS/CHoCH latch is established. A bucket is accepted only when all five consecutive minute observations are present; a forming 5-minute candle is never included. USA REGULAR uses the separate SOXX opening-range strategy documented below and does not use this SOXL/SOXS QUANT path. USA DAY 5-minute EMA warm-up also reuses archived completed 1-minute bars from earlier DAY sessions of the same ticker; PREMARKET, REGULAR, and AFTER bars are never mixed into this DAY history. USA REGULAR continues from same-date PREMARKET 5-minute history as EMA warm-up. Only newly completed 5-minute bars from the current DAY session can advance the two-bar direction confirmation. The independent 1-minute entry EMA remains based on current-session completed KIS 1-minute observations (including the same-date PREMARKET warm-up in USA REGULAR). Its five-bar slope is used only for entry timing. The latest six 1-minute timestamps must be consecutive before its angle is trusted. Other USA sessions retain their existing session-history isolation. For USA DAY, KST is used for session filtering and timestamps are restored to New York exchange time for event and whipsaw comparisons.

## 5m trend / 1m entry alignment — 11.24.02

| 5-minute primary trend | 1-minute EMA20 direction | New-entry treatment |
|---|---|---|
| BEARISH | BEARISH | Direction aligned; SOXS entry may proceed only after the existing price/structure persistence checks pass |
| BEARISH | NEUTRAL | Keep BEARISH as the 5m trend, observe a possible rebound, and block new SOXS entries |
| BEARISH | BULLISH | Countertrend warning; keep BEARISH as the 5m trend and block new SOXS entries while watching for a genuine trend change |
| BULLISH | BULLISH | Direction aligned; SOXL entry may proceed only after the existing price/structure persistence checks pass |
| BULLISH | NEUTRAL | Keep BULLISH as the 5m trend, observe a possible pullback, and block new SOXL entries |
| BULLISH | BEARISH | Countertrend warning; keep BULLISH as the 5m trend and block new SOXL entries while watching for a genuine trend change |

A latched `REVERSAL_WATCH` is activated when the opposite 1m EMA20 angle is beyond +/-2.5 degrees, the latest two completed 1m closes are on that candidate's side of EMA20, and the angle is improving or structure supports the move. The watch never changes the published 5m direction. While active, it blocks all new entries until either the 5m primary confirms the watch direction on two distinct completed 5m candles, or the 1m EMA20 and two completed closes realign with the original 5m direction. Watch activation/clearance is sent as a separate Telegram notice. Cached completed-1m results suppress one-shot watch activation/clearance and countertrend-exit pulses, preventing repeated Telegram alerts while keeping the latched watch state active. The execute_decision path repeats the watch and alignment requirements as defensive order gates. Existing sell/stop/risk-only paths, manual-protection exclusions, and the opposite-ETF no-buy rule remain independent.
## Runtime polling

- USA live price and risk monitoring continues on the existing 2-second loop.
- The SESSION_EMA engine reads the existing 1-minute source as it advances, but recalculates its direction only when a new exact completed 5-minute candle is available. One-shot direction/BOS event flags are cleared when the cached result is reused.
- The `[QUANT]` diagnostic is written once for each newly processed completed 1-minute candle.

## Smart Money Flow observation — 11.20.23

- USA DAY only: observes SOXL/SOXS when the existing KIS quote path receives a fresh snapshot.
- Samples SOXL once every 5 seconds during USA DAY using the existing KIS current-price endpoint, then reuses cumulative volume (`tvol`) and last price. No 2-second extra poll is added.
- Compares the latest 30-second volume increase with the preceding 180-second observed baseline. A two-check confirmation and 90-second same-event cooldown reduce repeated alerts.
- Estimates buy/sell pressure only from price upticks/downticks. Unchanged-price volume is kept unclassified.
- Alerts are observation-only. They do not modify EMA20, QUANT direction, entry filters, or orders.
- Important limitation: this first pass is based on REST quote snapshots, not every individual trade or Level-2 book updates. It is a rough early-warning signal, not proof of institutional buying or hidden orders. The initial baseline warms up for up to 2 minutes.

## Accumulation engine observation — 11.21.05

- Added `accumulation_engine.py` as a separate, observation-only detector for SOXL/SOXS.
- Reuses existing KIS current-price snapshots and cumulative volume (`tvol`) in USA DAY, PREMARKET, REGULAR, and AFTER sessions. It makes no additional market-data request and is disabled during GAP/CLOSED.
- Compares the latest 3-minute volume with the preceding available baseline (up to 12 minutes) after a 6-minute warm-up. A candidate requires at least 1.8× relative volume and $150,000 of recent notional.
- Scores accumulation, direction-unknown absorption, and distribution candidates using tick-rule volume, price stability/range, and directional coverage. Requires three consecutive checks and applies a five-minute same-event cooldown.
- Price upticks/downticks are only a snapshot-based estimate. Unchanged-price volume remains unclassified; this is not proof of institutional activity, aggressor-side trades, or Level-2 order-book imbalance.
- Alerts are observation-only; they do not change EMA20/QUANT direction, entry gating, positions, or orders. The 0–100 score is a heuristic score, not a probability.

## SOXL downside scenario and sell-pressure watch — 11.25.10

- The separate daily SOXL accumulation observer stores the SOXL close on the first WATCH bar as its scenario reference price.
- Downside stress boundaries are calculated from that reference: 90% (second-stage drawdown), 75% (severe drawdown), 34% and 24% (extreme-tail stress band). For a $29.50 reference these are approximately $26.55, $22.13, and $10.03–$7.08.
- These boundaries describe hypothetical downside paths. They are not price forecasts, statistically estimated probabilities, technical support levels, or buy signals. The reference is reset when the watcher returns to WAIT and a new WATCH cycle begins.
- Capitulation candidates require volume at least 2.0× the prior 20-session median, a daily decline of at least 3%, and a close in the bottom 40% of that session's range.
- After a capitulation candidate, selling-pressure easing is scored from four observations: no lower low versus the capitulation low, volume cooling to 80% or less of the capitulation volume, a positive close, and rising RSI14. Three of four conditions on two consecutive completed daily bars are required for a confirmed easing alert.
- Telegram daily reports display the current downside scenario, the next boundary, volume context, and pressure-easing status. All outputs are observation-only; no order is submitted and the main intraday BOS/CHoCH/EMA engine is unchanged.
- Missing/zero volume data cannot create a capitulation signal. A lack of a detected signal does not mean downside risk is absent.

## SOXL Telegram presentation — 11.25.10

- The SOXL bottom/accumulation observer is not a market-direction signal. Its daily Telegram report skips the global BULLISH/BEARISH traffic-light prefix.
- All other market-direction, trade, risk, fill, and manual-command Telegram messages retain the normal direction-light behavior.
- The SOX BULLISH/BEARISH label inside the SOXL report remains because it is an explicit semiconductor-index input, not the main trading engine's global direction.

## SOXL macro confirmation — 11.25.10

- Fetch daily observations from public FRED CSV for `DGS10` (10-year nominal Treasury yield), `DFII10` (10-year TIPS real yield), and `BAMLH0A0HYM2` (ICE BofA US High Yield Option-Adjusted Spread). No FRED API key is required for the graph CSV endpoint.
- A 10-year rate-peak candidate requires both nominal and real yields to be at least 10 basis points below their recent 20-observation highs and each to have declined at least 5 basis points over five observations. It is confirmed when each five-observation decline reaches 10 basis points.
- Each series needs at least 21 valid daily observations before the 20-observation peak comparison is ready. Insufficient history does not create a rate-peak signal.
- Macro scoring: nominal-yield easing +2 / rise -2; real-yield easing +2 / rise -2; high-yield spread tightening +2, moderate widening -2, or sharp widening -4. This is a directional context score, not a probability.
- Credit stress takes priority over falling yields. New BUY1/BUY2/BUY3 stage advances are blocked when the high-yield OAS widens at least 35 basis points over five observations, widens at least 60 basis points over 20 observations, or reaches 5.00%.
- Missing FRED series are reported as unavailable and contribute no macro score. The existing SOXL technical stages remain in observation mode; macro data never selects a trading direction or sends an order.
- Telegram displays each series' latest observation date, current value, five-observation change, rate-peak status, macro score, and credit-risk gate.

- FRED series are fetched concurrently (4-second connect / 18-second read timeout). Successful observations are persisted in `soxl_dca_fred_cache.json`; a failed series may use its last successful data only when the newest observation is no more than 10 calendar days old. Older cache is ignored and contributes no score.

## Direction authority and entry confirmation

- **Final direction:** Once a completed 5-minute BOS/CHoCH passes the break-quality checks and is latched, that structural direction alone selects the target ETF. A later EMA angle, EMA cross, or 1-minute reversal watch cannot flip it.
- **Fallback direction:** Before the first BOS/CHoCH latch exists, the completed 5-minute EMA20 session direction remains the fallback. Its adaptive angle threshold starts at 2.5° and is bounded between 1.5° and 4.5° while ATR context is available.
- **New-entry confirmation:** With BOS authority active, the completed 1-minute EMA20 must point in the same direction, clear its adaptive angle threshold, and pass the completed-close/structure-persistence checks. A reversal watch blocks new entries but does not change the latched BOS direction.
- **Order meaning:** A 5-minute BOS/CHoCH event is a structure/direction event, not an order or fill. The [BOS EMA ENTRY CHECK] log reports whether the 1-minute gate is ready; order submission and verified fills are reported separately.

A confirmed 5-minute BOS/CHoCH direction is written to TREND_DIRECTION, FINAL_SIGNAL_DIRECTION, and SIGNAL, and chooses SOXL/SOXS (or the corresponding KOR ETF). EMA20 is only the fallback until the structural latch is first established; after that it cannot override the BOS/CHoCH direction.

When the 5-minute EMA20 is used as the fallback, its angle is calculated from the EMA percentage slope between the latest EMA20 and the EMA20 five completed 5-minute candles earlier:

slope_pct = (latest_EMA / EMA_5_completed_5m_candles_ago - 1) × 100

angle_degrees = atan(slope_pct / 5) × 180 / pi

This is a normalized indicator angle, not the pixel angle seen on a chart. Screen zoom, chart height, and price-axis scaling therefore do not change the calculated value. The five-bar lookback is fixed at five completed 5-minute candles in every session. The engine needs at least 25 completed 5-minute candles (20 EMA periods + 5 slope-lookback candles) before it can classify the fallback direction. For USA REGULAR, same-date PREMARKET candles count toward this history and continue into the live REGULAR calculation.

## Retained display state

- The ETF selected by the latest confirmed BULLISH/BEARISH direction is remembered separately from the live direction. A NEUTRAL reading keeps the previous target visible but does not authorize a new entry or change the trading direction.
- Current-session direction is calculated from the active session's completed EMA20 candles, with the explicit USA PREMARKET→REGULAR continuation described above. A separately restored prior-session angle may still be shown as display-only fallback when no eligible candle history exists; that cached angle is never used to classify or execute the current direction.
- The remembered target and display angle survive DAY/PREMARKET transitions, daily risk resets, and process restarts inside the two-day engine-memory window. `/reset` and the full two-day engine reset clear both values.

## Direction and execution

The only published direction states are **BULLISH**, **BEARISH**, and **NEUTRAL**.

When the EMA fallback is NEUTRAL and no BOS/CHoCH direction has been latched, the result is not BEARISH: it does not select the inverse ETF or force-close an existing position, and it blocks a new directional entry until the fallback EMA leaves the neutral band.

The verified single-position executor remains in place. On a confirmed direction change, it sells the previous strategy-managed ETF first, verifies the KIS fill and refreshed zero balance, and only then buys the new target ETF. Manual-position protection, AUTO/session controls, daily risk limits, whipsaw cooldowns, emergency Hard Stop, order retries, and market-close liquidation remain independent protections.

A confirmed 5-minute BOS/CHoCH event is the highest-priority direction event. A bullish BOS keeps BULLISH even while EMA is BEARISH, and a bearish BOS/CHoCH keeps BEARISH even while EMA is BULLISH. The structural direction remains latched until a new, opposite completed 5-minute BOS/CHoCH event is confirmed. One-minute price-shock events remain observation-only; they do not release or reverse the 5-minute structural latch.

## Confirmed-direction switching — 11.21.08

- A confirmed 5-minute EMA20 direction change drives the normal single-position switch: sell the previous strategy-managed ETF, verify the sell fill and fresh zero balance, then buy the newly selected ETF.
- Removed the legacy USA-only 12-minute anti-reflip lock and the 120-minute / -2% loss / relative-momentum switch blocker. Those conditions could delay a valid confirmed direction switch.
- Existing safeguards remain: completed-bar direction confirmation, EMA entry timing, whipsaw cooldown and `MAX_DAILY_TRADES`, daily loss entry gate, AUTO/session controls, order verification, manual-position protection, and emergency Hard Stop.
- A 5-minute BOS risk-only exit still sells the strategy position without buying the opposite ETF; this is distinct from a confirmed 5-minute EMA direction switch.

## Emergency Hard Stop protection

- The separate 15-second risk monitor retains only the fixed-percentage Hard Stop as the final emergency guard.
- USA uses `HARD_STOP_PERCENT_USA` (source default 5.00%); KOR uses `HARD_STOP_PERCENT` (source default 0.40%). These Google Sheets settings remain active.
- Before a USA emergency sale, the monitor rechecks a fresh live quote. `STOP_LOSS_COOLDOWN_SEC` is applied only after a fully filled Hard Stop sale.
- The fixed-percentage secondary stop and its holding timer have been removed. A small adverse price fluctuation or a percentage drawdown alone no longer causes an automatic exit.
- Normal exits remain governed by the confirmed 5-minute EMA20 direction/switch logic, the existing BOS exit-only path, an explicitly configured `/range` exit, and scheduled market-close liquidation. `MAX_DAILY_LOSS_PERCENT` remains a daily new-entry risk gate.

## 1-minute EMA20 entry-timing gate

The 1-minute EMA20 does not change the published direction. It only determines whether a new entry in the 5-minute direction is sufficiently well timed. It uses the same percentage-slope angle formula, five-completed-bar lookback, and strict +/-2.5° band as the former 1-minute setup.

- **EARLY:** the 1-minute angle improves over two consecutive completed 1-minute bars and at least one completed close or matching 5-minute HL/LH structure supports the candidate. This is observation-only; no new entry is allowed.
- **CONFIRMED:** the published 5-minute direction agrees with the 1-minute EMA angle, the angle is beyond the matching +/-2.5° threshold, two consecutive completed 1-minute closes are on the correct side of the 1-minute EMA20, and matching 5-minute Higher Low / Lower High or an aligned 5-minute BOS breakout supports the move. New entries are allowed.
- **WHIPSAW_RISK:** 1-minute price action contradicts the 5-minute direction without adequate supporting structure, or two completed 1-minute closes are on the wrong side of the 1-minute EMA20. New entries are blocked.
- **WAIT:** required 1-minute bars or supporting evidence are unavailable. New entries are blocked.

The gate is symmetric for bullish and bearish directions. The 5-minute EMA remains the only target-selection and direction authority; an opposite 1-minute candidate cannot trigger an ETF switch. The gate only changes the new-entry filter. Existing-position sells, verified switching, emergency Hard Stop, BOS risk exits, and other risk-management paths remain available.

## Whipsaw protection and reset

A whipsaw is counted when the confirmed EMA direction completes a BULLISH → BEARISH → BULLISH or BEARISH → BULLISH → BEARISH round-trip within the 10-minute recovery window.

- Every completed whipsaw sends a Telegram alert with the daily count, remaining allowance, and current cooldown.
- Consecutive completed whipsaws retain the exponential BUY cooldown. A stable interval longer than the recovery window resets only the consecutive cooldown stage; it does not erase the day's accumulated whipsaw count.
- The daily whipsaw limit uses `MAX_DAILY_TRADES`, whose source default is **6**. A value explicitly set in Google Sheets overrides the source default.
- When the daily count reaches the configured limit, new automatic entries are stopped for the rest of that market trading date. Existing-position SELL, emergency Hard Stop, and risk exits remain available. `/auto on` alone does not clear this daily lock.
- Use only `/reset` to reset both KOR and USA daily risk, signal, and whipsaw states. Market-specific `/reset KOR` and `/reset USA` options are no longer supported. After resetting, use `/auto on` when ready to resume automatic trading.
- If emergency liquidation has an unverified remaining position, `/reset` preserves the protective BUY lock until that balance is verified.

## Telegram trend-strength titles — 11.24.02

The standard `[매매]` Telegram title may add a display-only strength label from the aligned completed 5-minute EMA20 angle (context only; BOS/CHoCH retains final direction): 4° to under 6° = trend strengthening, 6° to under 8° = strong trend, and 8° or more = very strong trend. Bullish and bearish labels are symmetric and include the measured angle. If the 5-minute angle is unavailable, below 4°, or opposite in sign to the published direction, the original title remains. The 1-minute entry angle does not control title strength. These labels do not change direction confirmation, entry permission, risk exits, or order execution; the original `📌 [매매]` prefix is preserved for Google Sheets classification.

## FLOW WATCH Telegram signal lights — 11.24.02

FLOW WATCH headings always use two direction lights: the first light is the current confirmed USA market trend (BULLISH green, BEARISH red, NEUTRAL yellow, unknown white); the second light is the detected flow event (buy pressure green, sell pressure red, neutral/unclear yellow). For example, an existing bullish market with detected sell pressure is `🟢 🔴 [FLOW WATCH]`; bullish market with buy pressure is `🟢 🟢 [FLOW WATCH]`. The global Telegram direction-light normalizer may refresh the first light immediately before sending while preserving the second event light. FLOW WATCH remains observation-only.

## Telegram market-first title convention — 11.27.15

Every market-aware Telegram title starts with the market tag before any light or alert icon: `[USA] 🟢 ⚠️ [REVERSAL WATCH]` or `[KOR] 🟢 📌 [매매]`. The shared sender normalizes market labels embedded in headings, trailing `— USA/KOR` suffixes, and legacy standalone market lines. A duplicate standalone market line is removed; session labels such as `DAY` remain visible. Body rows and ordinary USA/KOR text are not rewritten.


## Trade-decision history in Google Sheets — 11.27.19

- Every Telegram `[매매]` decision message is recorded in the `TRADING` worksheet, including `WAIT`, `BLOCKED`, and observation mode (`/auto off`).
- The trade-decision row is an audit of the strategy's direction/entry judgment, not evidence of an order or fill. Actual order requests, order status, and verified fills remain separate event rows.
- The title classifier recognizes both legacy `📌 [매매] USA` headings and market-first headings such as `[USA] 🔴 📌 [매매]`.

## Telegram purpose and category headers — 11.27.21

Every market-aware Telegram alert now receives one consistent purpose tag and one detailed category tag immediately after the market label. The three purpose groups and six detailed categories are:

| Purpose group | Detailed category | Scope |
|---|---|---|
| `TRADE` | `당일매매` | KOR/USA intraday signals, entry decisions, orders, fills and execution status |
| `INVEST` | `장기 분할매수 감시` | SOXL/SOXS completed-daily-bar accumulation review, BUY1/BUY2/BUY3 readiness and SPLIT reports |
| `MONITOR` | `단기 수급 감시` | FLOW WATCH and intraday ACCUMULATION WATCH |
| `MONITOR` | `추세·급변동 경고` | Reversal, CHoCH/BOS observations, rapid moves and structure warnings |
| `MONITOR` | `계좌·보유종목 보호` | /rg range guard, /b position guard, hard stops and risk-only exits |
| `MONITOR` | `시장 브리핑` | Session state, investor/FX reports, market context and direction summaries |

Examples:
- `[KOR] [TRADE] [당일매매] ...`
- `[USA] [INVEST] [장기 분할매수 감시] ...`
- `[USA] [MONITOR] [단기 수급 감시] ...`
- `[USA] [MONITOR] [추세·급변동 경고] ...`
- `[USA] [MONITOR] [계좌·보유종목 보호] ...`
- `[KOR] [MONITOR] [시장 브리핑] ...`

The category prefix is applied at the final Telegram presentation layer after market-title normalization. Existing alert labels and body text are retained. Standalone repeated traffic-light-only banner lines are removed because the purpose/category header now carries the message identity. Unrelated generic command replies and unclassified internal/system messages are not forced into a market category. Header classification does not change signals, entry filters, observation mode, order authorization, execution, or fills.

## Google Sheets and Telegram

- New direction rows use the canonical hybrid algorithm `EMA20_5M_1M_HYBRID` in every session. Historical rows are not silently rewritten.
- TRADING columns D/E are `SYMBOL` and `PRICE`. Direction/startup/trade-signal rows record the target ETF and its KIS current quote at the event: BULLISH → SOXL (USA) / 069500 (KOR); BEARISH → SOXS (USA) / 114800 (KOR). NEUTRAL rows leave both cells blank. If a live quote is unavailable (for example, USA GAP), the symbol is kept and PRICE remains blank. D1/E1 are filled only when their headers are empty; existing headers and historical rows are preserved.
- Normal direction messages publish only the final direction state.
- USA/KOR session lifecycle changes deliver END and START as separate Telegram messages. Each message includes its own detection time; if one send fails, only that message is retried, without repeating the message already delivered.
- Verified order requests, fills, and order lifecycle rows remain `ORDER_EXECUTION`.
- The TRADING column C header remains `DIRECTION_ALGORITHM`; `SETTING.MARKET_TYPE` remains the market selector.
- Historical rows are not silently rewritten.

## Supported markets

| Market | BULLISH | BEARISH |
|---|---|---|
| KOR | KODEX 200 (`069500`) | KODEX Inverse 2X (`114800`) |
| USA | SOXL | SOXS |

## USA entry-ready Telegram alert — 11.24.13

When the USA 5-minute primary direction is already active and the 1-minute/persistence entry filter later changes from WAIT to CONFIRMED, SnowBall sends one `[매매]` Telegram alert for that session even though the published direction did not flip again. The alert explicitly shows the entry status and, when observation mode is ON, states that it is signal-only and no live order was submitted. The one-shot latch is recorded only after Telegram delivery succeeds. Actual order permission remains controlled by observation mode and the existing order/session/risk gates.

## Telegram delivery retry — 11.24.16

- Transient connection errors, timeouts, Telegram HTTP 429, and HTTP 5xx responses are retried up to three total attempts (initial attempt, then 1-second and 2-second delays).
- Telegram 429 uses the returned `retry_after` value when available, capped at 10 seconds.
- HTML parse-error 400 still falls back to plain-text delivery; the fallback also receives transient-error retries.
- Delivery is marked successful only after an HTTP success response. A connection reset can be ambiguous: Telegram may have accepted the message before the response was lost, so a retry can rarely produce a duplicate alert.
- No trend, signal, entry, risk, or order rules are changed.

## USA PREMARKET 5-minute EMA warm-up — 11.24.17

- The USA PREMARKET 5-minute EMA20 trend calculation is seeded with archived, completed 1-minute bars from earlier PREMARKET sessions of the same ticker.
- PREMARKET history is isolated from REGULAR, DAY, and AFTER history. Live PREMARKET rows are restricted to the current New York calendar date, and archived prior-date rows are tagged separately from current-session bars.
- Archived bars contribute to the EMA20 and its five-completed-5-minute-bar slope only. Direction-flip confirmation remains restricted to two distinct, fully completed 5-minute bars from the current session.
- The QUANT diagnostic reports the 5-minute warm-up progress percentage and estimated remaining time. The ETA is shown only when the current 1-minute data is contiguous and fresh; otherwise it says that ETA calculation is waiting for continuous minute data.
- The old `현재 세션 데이터 준비 중` label is replaced by progress and ETA wording.
- No 1-minute entry rules, 5-minute trend authority, reversal-watch conditions, order execution rules, or risk limits are changed.

## Independent SOXL daily accumulation watcher — 11.25.10

The SOXL staged-accumulation watcher is a separate observation-only process. It does not read or modify the intraday BOS/CHoCH final direction, the EMA20 trading gate, AUTO, holdings, or KIS order execution.

- **Data:** KIS split-adjusted daily history for SOXL and SOXX, Yahoo Finance daily OHLC history for the actual PHLX Semiconductor Index (`^SOX`), and KIS SOXL monthly bars for seasonality. The report runs after the U.S. regular and extended sessions have ended (KST 10:30 or later), at most once for each New York calendar date.
- **Warm-up:** At least 220 completed SOXL daily bars and 25 daily bars each for SOXX and PHLX SOX are required for a complete score. Missing SOX data does not suppress the daily report; its 12-point component is shown as unavailable and BUY3 remains blocked until the index confirms.
- **100-point accumulation score:** Drawdown 20, RSI oversold 15, RSI recovery/low stabilization 10, price structure 10, EMA20 slope 8, EMA20 reclaim 8, SMA50 reclaim 8, PHLX SOX index trend -6 to +12, SOXX ETF trend 0 to +6, and monthly seasonality -3 to +3. The final score is clipped to 0–100; it is a weighted reference score, not a purchase probability.
- **PHLX SOX index score:** +4 each when the index is above EMA20, EMA20 is rising versus five sessions earlier, and three-session momentum is positive. Each opposite condition contributes -2. All three bullish conditions are required for SOX confirmation.
- **SOXX confirmation:** +2 each for trading above EMA20, a rising EMA20, and positive three-session momentum. It remains a separate ETF cross-check, not a substitute for the SOX index.
- **WATCH / no buy:** Enter the watch state when the 252-session high drawdown reaches 25% or more, or when RSI14 is deeply oversold while the drawdown is at least 15%. This state is an observation alert, not a buy signal.
- **BUY1 / 25% of the planned SOXL accumulation budget:** Requires at least a 25% drawdown, RSI14 recovering for two sessions, no fresh low over the recent two-session checks, two higher closes, and a close above the previous three-session high. A volatility shock blocks this tranche.
- **BUY2 / 35%:** Requires three completed daily closes above EMA20 and a rising EMA20 slope. A volatility shock blocks the tranche.
- **BUY3 / 40%:** Requires a close above a rising SMA50 and simultaneous bullish confirmation from both PHLX SOX and SOXX. A volatility shock blocks the tranche.
- **Volatility guard:** A daily ATR% ratio of 1.85 or higher versus its recent median, or a single-session SOXL loss of 15% or more, blocks new stage confirmations until conditions cool.
- **Displayed prices:** The alert shows a dynamic watch band around the recent 20-session low, the prior three-session high for BUY1, EMA20 for BUY2, and SMA50 for BUY3. These are condition levels, not guaranteed fills or fixed price predictions.
- **Seasonality:** Monthly returns are calculated from KIS SOXL monthly bars. Median return and positive-month frequency are ranked over the next 12 calendar months; the current month receives only a small informational score. Seasonal ranking never triggers a buy by itself.
- **Notifications only:** 25% / 35% / 40% are percentages of a separately planned SOXL accumulation budget, not of the total account. The watcher never submits orders. Its stage and alert-date latch are persisted to prevent repeated notifications after restart.

## Startup trend restoration notice — 11.24.19

- After process restart, send one initial trend-light notification for the selected startup market.
- If the current 5-minute EMA primary direction is ready, show that 5-minute direction even when the published final direction is NEUTRAL because the 1-minute entry direction conflicts; clearly show the final state and entry hold.
- If the 5-minute EMA is still warming up, show the last saved directional state only when it belongs to the same current market session date and is no older than 24 hours. The notification explicitly labels it as the last saved confirmed trend, shows the current warm-up progress/ETA, and says new entries remain WAIT.
- The restored direction is display-only. It is never copied into current Quant direction, 5-minute confirmation state, order execution, or position management.
- Display-only restoration notices do not overwrite the saved trading direction. Delivery failure remains eligible for retry; the per-process notice is considered sent only after Telegram confirms success.

## BOS/CHoCH current-date isolation — 11.27.24

- The 5-minute BOS/CHoCH observer evaluates only completed 1-minute source rows whose market-local date matches the active trading date. Archived rows remain available to the separate EMA warm-up path only.
- A new market date clears the prior BOS/price-action latch unless its stored session date and last confirmed bar both belong to the current date.
- The final-direction latch rejects a BOS/CHoCH event whose source or confirmation bar key belongs to a different market date. A prior-session event cannot seed a new session's direction.
- A new, confirmed opposite 5-minute BOS/CHoCH event on the current market date can still change the latched direction. The 1-minute EMA remains an entry-alignment/persistence check.

## Direction authority and ORB warmup fixes — 11.28.03

- KOR uses only completed 3-minute candles for structure. The latest 30 completed 3-minute bars define HH+HL (BULLISH) or LH+LL (BEARISH); a separately latched completed 3-minute BOS must agree with that structure before either side is eligible for entry.
- KOR morning KODEX 200 entry still requires its original opening-range, VWAP, foreign-flow and fresh Bullish BOS conditions. KOR afternoon KODEX Inverse entry additionally requires the latched Bearish 3-minute BOS and confirmed LH+LL structure before the VWAP breakdown/retest/failure setup can trigger.
- On the USA QUANT sessions, the active structural authority determines the main direction. The 1-minute EMA is an entry-alignment/persistence and risk signal only; it cannot silently rewrite the main direction or authorize the opposite ETF.
- When structure and entry direction conflict, are warming up, or are under reversal watch, the published trade decision is WAIT. The structural direction is retained separately for context and risk management.
- During USA REGULAR, SOXX ORB remains the sole direction/entry strategy. After 20 completed 15-minute bars it publishes direction from EMA20 and its slope. EMA50 becomes an additional alignment confirmation only after 50 completed 15-minute bars; missing EMA50 history does not block the EMA20 direction or an otherwise valid ORB setup. There is no 53-bar ORB warm-up gate. The 30-minute opening-range breakout, 5-minute retest/continuation, RVOL and risk gates remain mandatory.
- Existing unregistered SOXL/SOXS holdings do not stop SOXX analysis or suppress a valid entry-signal alert. Such a signal is reported as **ENTRY SIGNAL — ORDER BLOCKED**; ORB does not adopt, add to or sell the unregistered holding.
- KOR and USA direction decisions are stored separately in `_DIRECTION_DECISION_BY_MODE`. Trading-status logs show the market's structural direction, entry permission and target separately rather than borrowing a stale global direction.

## Signal notifications separated from execution — 11.28.04

- KOR VWAP sends each completed 3-minute entry signal once, regardless of `/auto`; order checks, order acceptance, and verified fills are reported separately.
- KOR VWAP exit conditions are notified before the AUTO/order path. Actual sell attempts, pending orders, failures, and verified exits have distinct messages.
- USA SOXX ORB preserves a completed `ENTRY_1`/`ADD_2` candidate separately from its order action. Daily-stop cooldown and event-blackout gates can block an order without erasing the technical signal.
- A failed KIS holdings snapshot no longer prevents USA SOXX ORB from calculating and publishing a signal. New orders remain blocked until holdings can be verified.
- Failed Telegram signal deliveries do not mark an event as notified; the relevant worker retries on its next polling cycle. Existing session restrictions, AUTO control, manual-position protections, balance checks, event blackouts, and stop controls remain in force.

## Current version

11.30.01 — verified in server.py as VERSION = "11.30.01".

## Telegram market tag fix — 11.30.01

- Korean-market Fast Stochastic/BOS alerts now use the canonical `[KOR]` tag instead of `[국장]`.
- U.S.-market alerts use `[USA]` instead of the legacy `[미장]` label in the same alert family.
- Applies to completed 3-minute Bearish BOS sell alerts and completed 10-minute Stochastic buy alerts, including the monitor label.
- Signal calculations, trigger conditions, order sizing, AUTO/session gates, and execution behavior are unchanged.


## SOXL daily accumulation score alerts — 11.25.07

- Send one Telegram report for every newly completed US trading-day SOXL bar, including `WAIT`; the report always displays the 0–100 accumulation-attractiveness score.
- The score is a weighted reference indicator built from drawdown, RSI recovery, price structure, moving averages, SOXX confirmation, and seasonality. It is not a probability and never triggers an order by itself.
- Suppress duplicate reports for the same daily bar. Stage changes and invalidations remain independently notifiable.
- Retry the daily report after a Telegram delivery failure without losing the daily notification latch.
- SOXL accumulation alerts remain observation-only; no order is submitted.


## General KOR/USA automatic execution — 11.26.16

- KOR uses the independent KODEX 200 / KODEX Inverse VWAP strategy.
- USA REGULAR uses the SOXX 30-minute opening-range strategy above; USA DAY, PREMARKET, and AFTER continue through the existing QUANT/BOS/EMA monitoring path only and cannot place automatic orders.
- The separate SOXL LOOP trade engine, staged-buy/TP manager, LOOP worksheet writer, settings, and background thread have been removed.
- SOXL/SOXS daily accumulation alerts remain a separate read-only observer. Its trend/watch state is persisted in `soxl_accumulation_state.json`.
- The server still starts in observation mode (`OBSERVATION_MODE = True`). Use `/auto on` to enable general automatic orders; `/auto off` returns to observation mode.
- Existing market-session windows, order verification, whipsaw protection, daily risk limits, manual-position protections, and Hard Stop rules remain active in the applicable QUANT sessions.
- Old `SOXL_LOOP_*` rows in the vertical `SETTING` worksheet are no longer read and may be deleted. On first startup, only `watch_states` are migrated from `soxl_loop_state.json` into `soxl_accumulation_state.json`; trade-cycle/order state is ignored and the old file is left untouched.
