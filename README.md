# SnowBall

## Current production architecture — 12.01.27

**USA ETF-only market inputs — 12.01.27:** USA direction scoring now uses the actual listed ETF candles `QQQ`, `SOXX`, `VIXY`, `USO`, and `IEF`; the KOR U.S.-market context uses `SOXX`, `QQQ`, `IEF`, and `VIXY`. The KOR context also supports `UUP` for dollar exposure in the macro collector. Separate `^SOX` index scoring is removed because it duplicated SOXX; spot `^VIX`, `^TNX`, Nasdaq futures `QQQ`, crude futures `CL=F`, and the dollar index `DX-Y.NYB` are not accepted as Decision Engine inputs. VIXY is a volatility ETF trend factor only, so spot-VIX/VIX3M threshold and emergency Risk-Off overrides are disabled.  code, credentials, and fallback calls have been deleted. ETF prices and completed candles are used directly; no index value is relabeled as an ETF price.\n\n**USA analysis window — 12.01.26:** KOR Decision Engine analysis remains 08:00~16:00 KST. USA Decision Engine analysis runs from 18:00 KST to 17:00 KST on the following day; it is suspended from 17:00 through 17:59:59 KST. Actual USA automatic orders remain restricted to the U.S. REGULAR session and `/auto on`.\n\n**SOXX direct ETF quote and stale-provider rejection — 12.01.25:** The USA Decision Engine uses the KIS SOXX ETF price/candles as its primary input and prefers a fresh KIS snapshot over stale third-party history even when KIS has fewer completed 5-minute bars. SOXX scoring requires a fresh quote (180 seconds for 1-minute data or 300 seconds for 5-minute data, plus reported provider delay); stale SOXX is excluded and the primary-anchor check returns DATA_WAIT. The status log displays the actual SOXX ETF price separately from its trend score and shows each factor's data age.

**TRADING worksheet MARKET column — 12.01.21:** TRADING column F is labeled `MARKET` and stores the event's `USA` or `KOR` market tag. This is a display/logging change only; `SETTING.HARD_STOP_PERCENT`, `SETTING.HARD_STOP_PERCENT_USA`, and all actual Hard Stop monitoring and order behavior remain unchanged. Historical TRADING rows are not rewritten.\n\n**NQ Yahoo primary and USO off-session freshness — 12.01.24:** Nasdaq futures use Yahoo Finance `QQQ` as the primary source; the active Decision Engine no longer calls KIS CME futures endpoints because the account lacks CME SUB permission. No EUREX contract is substituted for CME NQ. SOXX, USO, VIXY and IEF continue to use their existing KIS ETF routes and quality-checked fallbacks. USO accepts up to 24-hour-old prior-session completed candles during off-session monitoring; regular-session freshness remains 180 seconds. KIS non-standard error bodies are normalized so permission failures are reported as business errors rather than JSON parsing failures.

**USA ETF inputs, off-session freshness, and KIS diagnostics — 12.01.23:** USO uses up to 24-hour-old prior-session completed candles for off-session direction monitoring; regular-session freshness remains limited to 180 seconds. KIS non-standard error bodies are normalized so account permission failures such as EGW00550 are shown as business errors rather than JSON parse failures.

**USA ETF inputs and adaptive 5-minute warm-up — 12.01.22:** SOXX is fetched directly from KIS as an ETF. Crude-oil exposure uses the USO ETF rather than CL futures; KIS USO candles are preferred and external fallback providers must use the same USO ticker. Direction scoring begins with 10 contiguous completed 5-minute candles, then widens its trend horizons as more candles accumulate.

**Versioned engine-state ownership — 12.01.20:** `engine_state_runtime.py` now owns the `trading_state.json` version-2 document loader, legacy single-market migration, serialized state saver, and existing market-scoped restore routine. The module is rebound into the same shared server namespace; `state_persistence_runtime.py` remains the generic atomic JSON I/O layer. This is a code-ownership move only: startup invocation order, state schema, direction-preservation policy, locks, JSON formatting, and broker position/order recovery behavior are unchanged.

**Shared state persistence and session-state isolation — 12.01.19:** `state_persistence_runtime.py` centralizes JSON reads, atomic `.tmp`/`os.replace` writes, and safe KOR/USA market-bucket updates/removals. State owners retain their own locks, schema defaults, error handling, save throttles, and recovery policies. The `trading_state.json` version-2 schema, legacy single-market migration, last-direction restore, and outer `STATE_SAVE_LOCK` remain unchanged; only its low-level JSON read/write now use the common helper. Broker position/pending-order reconciliation remains unchanged.\n\n**KOR/USA market-data consolidation — 12.01.18:** `market_data_runtime.py` now owns the KOR KIS KOSPI200-futures/Samsung/SK hynix collector, the KOR U.S.-context and USA snapshots, provider-key resolution, and one shared TTL/cache-lock helper. KOR domestic and U.S.-context snapshots retain separate cache slots but share the KOR fetch lock; USA has its own lock. The Decision Engine market-state schema, market-specific sources, exchange routing, completed-bar filters, USA intraday-history file, and order/position safety gates are unchanged.


**KIS account separation — 12.01.17:** `account_runtime.py` now owns the serialized KOR/USA KIS account-balance reader, cached position snapshot accessor, and Decision Engine holdings/quantity adapters. The existing KIS cache, request throttling, empty-response/rate-limit backoff, and integrated-margin behavior remain in the shared server namespace. Broker order sizing/submission and all position-exit guards remain in their existing modules.

**KIS market-data separation — 12.01.16:** `market_data_runtime.py` now owns KIS USA instrument snapshots, macro ETF snapshots, response parsing, DAYMARKET/PREMARKET/REGULAR/AFTER candle retrieval, and market DataFrame adapters. Its functions are rebound to the shared server namespace, preserving existing configuration, cache, request-throttle, archive, and diagnostic state.

SnowBall uses one shared **Decision Engine** as the only automatic market-direction authority. It evaluates completed source bars (typically 1-minute; native KIS USA equity data is 5-minute) and scores **trend structure**, not a simple rise/fall in the latest price.

- **Engine schedule and USA warm-up (KST):** KOR Decision Engine scoring runs 08:00~16:00. USA Decision Engine scoring runs 18:00~17:00 on the following day, pausing from 17:00~18:00. The USA DAYMARKET/PREMARKET/REGULAR completed 5-minute candle history continues across sessions. The one-hour pause does not reset the trade-cycle history. Actual USA orders remain limited to the REGULAR session and `/auto on`.
- **USA market data providers:** During DAYMARKET, SnowBall requests KIS 5-minute candles using the correct daytime exchange route (BAQ for NASDAQ-listed SOXX/IEF; BAA for AMEX-listed VIXY/USO), then uses each instrument's native NAS/AMS/NYS route during PREMARKET/REGULAR. Completed bars are merged by timestamp and persisted in usa_market_regime_intraday_history.json, then restored after a process restart. The trade-cycle key handles the KST midnight rollover so DAYMARKET → PREMARKET → REGULAR (and the existing AFTER continuation) use the same cycle without combining a prior day's cycle. If KIS history is missing, stale, or incomplete, the configured Alpaca, Yahoo Finance, and Yahoo backup chain may supply the exact same ticker, including IEF for the Treasury ETF proxy, VIXY for the volatility ETF proxy, and USO for crude-oil exposure. A raw Treasury yield or spot-VIX series is never substituted for IEF/VIXY. All alternatives pass the same freshness and completed-candle quality gates. At least 10 completed, contiguous 5-minute candles (about 45 minutes of candle intervals) are required to start scoring. The model expands its lookback from 15/30/45 minutes to 1/2/4 hours as 13/25/49 bars become available; one-minute external candles are aggregated only into fully completed five-minute candles, never synthesized. API credentials are read from config.json (the existing server CONFIG object), with environment variables taking precedence; no API-key value is copied into logs.
- **NQ / crude oil:** QQQ ETF remain KIS-first, with external fallback when the account lacks the required CME subscription permission. Crude oil is represented by the USO ETF, not CL futures. KIS collects USO through the overseas-stock minute endpoint (BAA during DAYMARKET, AMS outside DAYMARKET); external fallback providers are also required to use the same USO ticker.
- **USA candle integrity:** The same KST trade-cycle history carries DAYMARKET, PREMARKET, and REGULAR exchange feeds across the BAQ → NASDAQ and BAA → AMEX handoffs. Only fully completed 5-minute candles are stored. A real missing-data gap still breaks the trend sequence; no synthetic candles bridge it. The scoring minimum is 10 contiguous 5-minute candles; longer 1h/2h/4h structures are added automatically as history reaches 13/25/49 bars.
- **Decision cadence:** KIS equity inputs are native 5-minute bars; their price structure changes only when a new 5-minute candle completes. The one-minute Decision Engine can still re-evaluate when other one-minute context sources update, but it never fabricates one-minute price candles from KIS 5-minute data.
- **USA off-session freshness:** premarket/after-hours intraday ETF and equity observations older than 15 minutes after candle completion are excluded. IEF/VIXY must be completed intraday ETF bars; FRED daily yield/VIX observations are not substituted for these ETF proxies.
- **Constituent breadth:** 70% of the constituent factor measures the weight-adjusted trend strength and 30% measures advancing/declining breadth using only actually observed constituents; missing names are not assumed to be advancing or declining.
- **Early closes:** U.S. regular-session close detection accounts for Black Friday and weekday Christmas Eve early closes, so post-market bars are not selected as the cash-session close.
- **Volatility proxy:** VIXY trend is used as a directional volatility-risk factor only. Spot-VIX thresholds, VIX/VIX3M backwardation, and the automatic Risk-Off override are disabled for VIXY because an ETF price is not the spot index or its term structure.
- **Daily return reference:** intraday day-change is derived from the latest completed regular-session close in the multi-day bars, rather than Yahoo's range-level chartPreviousClose field.
- **Position protection:** stop-loss monitoring, registered-position protection, and the independent position-exit manager continue separately from the scoring windows. The schedule pauses scoring for the inactive market, not protective position management.

- **Trend model:** EMA20/EMA50 alignment, completed-bar EMA slopes, and a fast-EMA bend that can flag a sharp trend reversal before the slower EMA relationship crosses.
- **V18 relative weighting:** Preserve the existing USA 50/30/20 SOXX/constituent/macro budgets and KOR 40/20/20/20 flow/blue-chip/U.S.-context budgets. Apply V18 tilts only inside those groups: USA NVDA ×2.0, MU ×1.5, VIXY ×2.0, IEF ×1.0 and WTI/USO ×0.3; KOR Samsung ×1.5, SK hynix ×2.0, SOXX ×2.5, NQ ×1.2, IEF ×1.0, VIXY ×2.0 and USD/KRW trend votes ×1.5. Tilted weights are normalized back to the original group totals. Minimum data-coverage gates continue to use original issuer/sector weights, so V18 tilts cannot make incomplete data appear more complete. Completed-bar, freshness and DATA_WAIT gates remain unchanged. Factors not currently collected as distinct SnowBall inputs (QQQ, SPY, BTC and USD/JPY) are not fabricated or double-counted.
- **KOR profile:** Korean futures/spot investor flow, Samsung Electronics and SK hynix trend scores, USD/KRW trend, and U.S. semiconductor / Nasdaq / rates / volatility trend context.
- **USA profile:** dynamically weighted SOXX constituents' trend scores plus Treasury-yield, VIX, UUP ETF and WTI (USO ETF) trend context.
- **Decision contract:** `direction`, `weight`, `score`, `decision`, `status`, and `reason`. Missing/stale trend inputs return `WAIT`.
- **Orders and direction transitions:** `/auto on` enables automatic orders. `NEUTRAL → BULLISH` opens the leveraged ETF; `BULLISH → NEUTRAL` means WAIT and keeps the leveraged ETF. `NEUTRAL → BEARISH` sells the leveraged ETF first, verifies the account is flat, then buys the inverse ETF. The reverse sequence is symmetric. A flip requires two distinct completed one-minute samples; no separate ±35 strong-regime threshold is used beyond the Decision Engine's BULLISH/BEARISH classification. `NEUTRAL` and `DATA_WAIT` never trigger liquidation.
- **Retired strategy paths:** BOS, Stochastic, KOR VWAP entry/exit, the independent SOXL accumulation/INVEST watcher, and the EMA-whipsaw/resistance-breakout side paths do not create orders or user alerts. The retired `runtime_loop.py`, standalone `kor_session_vwap_strategy.py`, and unused strategy modules have been deleted; only the KOR/USA Decision Engine workers evaluate automatic direction.
- **Source pruning — 12.01.15:** Removed eight unreferenced legacy strategy modules and their module-only tests. Also removed uncalled server-side strategy/order helpers and stale EMA/session observers. KOR investor-flow and USD/KRW data collectors, KIS balance adapters used by Decision Engine, broker execution, pending-order reconciliation, and independent position-exit protection remain active.
- **Exit:** Decision Engine trend reversal is the strategy exit. KOR 15:15 KST and USA 15:50 New York end-of-day liquidation remain as safeguards.
- **Output:** the TRADING worksheet and automatic Telegram trade notifications contain verified BUY/SELL fill history only. Telegram command replies remain command responses.

## Automatic order safety gates — 11.26.24

`/auto on` is still the master automatic-trading switch, but it no longer enables orders throughout every supported USA session. The temporary policy is controlled by `AUTO_TRADE_REGULAR_SESSION_ONLY = True` in `server.py`.

- **KOR automatic orders:** KST 09:00–15:30 on Korean trading days only.
- **USA automatic orders:** New York 09:30–16:00 on U.S. trading days only. The KIS DAY market, PREMARKET, and AFTER are monitoring-only.
- Within a market's assigned Decision Engine window, its direction analysis may continue outside the exchange's regular auto-order session; outside that engine window, that market's scoring worker is suspended. All non-manual automatic BUY/SELL orders remain blocked at the final broker-order gate outside the regular session. This includes automatic risk exits, hard/soft stops, and forced market-close orders outside the regular session, matching `/auto off` order behavior.
- The former KOR VWAP, Fast Stochastic BUY, USA SOXX ORB, and continuous EMA/BOS direction-switch order paths are retired. KOR flow/futures/FX analysis remains active only as the 10:30 direction source.
- Manual Telegram orders keep their separate existing authorization and safety checks. The `/b`-registered manual-position hard-stop/take-profit guard also remains independent of `/auto` and this automatic-session gate, as before.
- To temporarily restore the previous all-active-session AUTO timing policy, change `AUTO_TRADE_REGULAR_SESSION_ONLY` to `False`.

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

## Fixed-time daily entry and BOS exit — 11.30.11

- **KOR:** One decision at **10:30 KST**, 90 minutes after the 09:00 open. Use the current completed market context, KOSPI200 futures/spot flow, and USD/KRW assessment. BULLISH selects KODEX 200 (069500); BEARISH selects KODEX Inverse (114800); otherwise WAIT.
- **USA:** One decision at **10:00 New York time**, 30 minutes after the 09:30 open. Use the current completed-bar QUANT direction. BULLISH selects SOXL; BEARISH selects SOXS; otherwise WAIT.
- **Daily lock:** Save the decision and market date before any broker order. WAIT, a missed window, a failed order, a completed exit, or a server restart never allows a second entry or an opposite-ETF switch that day.
- **Execution:** One automatic broker BUY submission is made for the selected ETF. Existing order-status and fresh-balance verification remains active.
- **Exit:** Monitor the ETF actually held, including inverse ETFs, for its completed 3-minute Bearish BOS. KOR forced close is 15:15 KST; USA forced close is 15:50 New York time.
- **Safety:** /auto on, regular-session checks, fresh KIS balances, pending-order protection, manual-position protection, and emergency risk safeguards remain active.

## Current production direction engine — 11.26.08

SnowBall gives the **completed 5-minute BOS/CHoCH structure algorithm the highest directional priority**. Once a confirmed structural direction is latched, EMA20 cannot reverse it; only a later, distinct, completed 5-minute BOS/CHoCH event can change it. EMA remains an entry-timing and risk-management tool: a new or switched position requires the 1-minute EMA direction and two completed closes to align with the BOS direction. An opposite 1-minute EMA reversal watch blocks new entries, and a confirmed countertrend risk signal can request an exit-only sell without selecting the opposite ETF.

The 5-minute BOS break-quality gate uses the prior 10 completed 5-minute candles for ATR and relative-volume context. Normal breaks require at least 0.15 ATR and 1.20x relative volume, then must hold the broken level on the next completed 5-minute close. Strong breaks of at least 0.40 ATR with at least 2.00x relative volume can confirm immediately. When volume data is unavailable, a stricter 0.35 ATR break plus the next-close hold is required. Rejected or failed candidates do not change the latched direction.

The 5-minute and 1-minute EMA angle thresholds adapt to current ATR% relative to a trailing ATR% median. The default 2.5° threshold scales with the square root of that volatility ratio and is bounded between 1.5° and 4.5°. If ATR context is not ready, the base 2.5° threshold is used. Existing order verification, AUTO/session windows, whipsaw shutdown, daily risk limits, manual-position protection, and Hard Stop controls remain in force.

| Market | Session | Trend reference | Entry timing |
|---|---|---|---|
| KOR | Regular | KOSPI200 futures/spot flow + USD/KRW + completed market context | KST 10:30 once |
| USA | Regular | Completed-bar QUANT direction | New York 10:00 once |
| USA | DAY / PREMARKET / AFTER | Monitoring and data collection only | No automatic entry |

The 5-minute EMA20 is calculated from exact completed 5-minute candles aggregated from the KIS 1-minute source and is used as the fallback direction only until a confirmed 5-minute BOS/CHoCH latch is established. A bucket is accepted only when all five consecutive minute observations are present; a forming 5-minute candle is never included. USA REGULAR samples this completed-bar QUANT direction once at New York 10:00; the SOXX opening-range order strategy is inactive. USA DAY 5-minute EMA warm-up also reuses archived completed 1-minute bars from earlier DAY sessions of the same ticker; PREMARKET, REGULAR, and AFTER bars are never mixed into this DAY history. USA REGULAR continues from same-date PREMARKET 5-minute history as EMA warm-up. Only newly completed 5-minute bars from the current DAY session can advance the two-bar direction confirmation. The independent 1-minute entry EMA remains based on current-session completed KIS 1-minute observations (including the same-date PREMARKET warm-up in USA REGULAR). Its five-bar slope is used only for entry timing. The latest six 1-minute timestamps must be consecutive before its angle is trusted. Other USA sessions retain their existing session-history isolation. For USA DAY, KST is used for session filtering and timestamps are restored to New York exchange time for event and whipsaw comparisons.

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

## Direction and execution — 11.30.11

Published market states remain **BULLISH**, **BEARISH**, and **NEUTRAL**. They are sampled for automatic entry only at the market's fixed decision time: KOR 10:30 KST or USA New York 10:00.

- BULLISH selects KODEX 200 / SOXL; BEARISH selects KODEX Inverse / SOXS; NEUTRAL or incomplete data records WAIT for the entire market date.
- After the decision is saved, later EMA/BOS direction changes cannot switch the held ETF or create a second entry, including after a BOS exit.
- The structure-based strategy exit is the held ETF's completed 3-minute Bearish BOS. KOR 15:15 KST and USA 15:50 New York time remain forced-close safeguards.
- Continuous EMA direction-switch execution, the 1-minute countertrend exit queue, and the separate 5-minute BOS risk-only queue are disabled. Emergency Hard Stop and manual-position protections remain separate safety overrides.

## Emergency Hard Stop protection

- The separate 15-second risk monitor retains only the fixed-percentage Hard Stop as the final emergency guard.
- USA uses `HARD_STOP_PERCENT_USA` (source default 5.00%); KOR uses `HARD_STOP_PERCENT` (source default 0.40%). These Google Sheets settings remain active.
- Before a USA emergency sale, the monitor rechecks a fresh live quote. `STOP_LOSS_COOLDOWN_SEC` is applied only after a fully filled Hard Stop sale.
- The fixed-percentage secondary stop and its holding timer have been removed. A small adverse price fluctuation or a percentage drawdown alone no longer causes an automatic exit.
- Strategy exits are governed by the held ETF's completed 3-minute Bearish BOS and scheduled market-close liquidation. Emergency Hard Stop and explicitly configured manual/range protections remain separate safety overrides. `MAX_DAILY_LOSS_PERCENT` remains a daily new-entry risk gate.

## 1-minute EMA20 entry-timing gate

The 1-minute EMA20 does not change the published direction. It only determines whether a new entry in the 5-minute direction is sufficiently well timed. It uses the same percentage-slope angle formula, five-completed-bar lookback, and strict +/-2.5° band as the former 1-minute setup.

- **EARLY:** the 1-minute angle improves over two consecutive completed 1-minute bars and at least one completed close or matching 5-minute HL/LH structure supports the candidate. This is observation-only; no new entry is allowed.
- **CONFIRMED:** the published 5-minute direction agrees with the 1-minute EMA angle, the angle is beyond the matching +/-2.5° threshold, two consecutive completed 1-minute closes are on the correct side of the 1-minute EMA20, and matching 5-minute Higher Low / Lower High or an aligned 5-minute BOS breakout supports the move. New entries are allowed.
- **WHIPSAW_RISK:** 1-minute price action contradicts the 5-minute direction without adequate supporting structure, or two completed 1-minute closes are on the wrong side of the 1-minute EMA20. New entries are blocked.
- **WAIT:** required 1-minute bars or supporting evidence are unavailable. New entries are blocked.

The gate is symmetric for bullish and bearish directions. The 5-minute EMA remains the only target-selection and direction authority; an opposite 1-minute candidate cannot trigger an ETF switch. The 1-minute/5-minute indicators remain part of completed-bar market context; they do not create independent intraday entries or direction switches. Existing-position strategy exits are assigned to the held-ETF 3-minute BOS manager, with emergency Hard Stop retained as a separate override.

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
| `MONITOR` | `추세·급반전 경고` | Reversal, CHoCH/BOS observations, rapid moves and structure warnings |
| `MONITOR` | `계좌·보유종목 보호` | /rg range guard, /b position guard, hard stops and risk-only exits |
| `MONITOR` | `시장 브리핑` | Session state, investor/FX reports, market context and direction summaries |

Examples:
- `[KOR] [TRADE] [당일매매] ...`
- `[USA] [INVEST] [장기 분할매수 감시] ...`
- `[USA] [MONITOR] [단기 수급 감시] ...`
- `[USA] [MONITOR] [추세·급반전 경고] ...`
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

- **Data:** KIS split-adjusted daily history for SOXL and SOXX, Yahoo Finance daily OHLC history for the actual SOXX ETF, and KIS SOXL monthly bars for seasonality. The report runs after the U.S. regular and extended sessions have ended (KST 10:30 or later), at most once for each New York calendar date.
- **Warm-up:** At least 220 completed SOXL daily bars and 25 daily bars each for SOXX and SOXX ETF are required for a complete score. Missing SOX data does not suppress the daily report; its 12-point component is shown as unavailable and BUY3 remains blocked until the index confirms.
- **100-point accumulation score:** Drawdown 20, RSI oversold 15, RSI recovery/low stabilization 10, price structure 10, EMA20 slope 8, EMA20 reclaim 8, SMA50 reclaim 8, SOXX ETF trend -6 to +12, SOXX ETF trend 0 to +6, and monthly seasonality -3 to +3. The final score is clipped to 0–100; it is a weighted reference score, not a purchase probability.
- **SOXX ETF score:** +4 each when the index is above EMA20, EMA20 is rising versus five sessions earlier, and three-session momentum is positive. Each opposite condition contributes -2. All three bullish conditions are required for SOX confirmation.
- **SOXX confirmation:** +2 each for trading above EMA20, a rising EMA20, and positive three-session momentum. It remains a separate ETF cross-check, not a substitute for the SOX index.
- **WATCH / no buy:** Enter the watch state when the 252-session high drawdown reaches 25% or more, or when RSI14 is deeply oversold while the drawdown is at least 15%. This state is an observation alert, not a buy signal.
- **BUY1 / 25% of the planned SOXL accumulation budget:** Requires at least a 25% drawdown, RSI14 recovering for two sessions, no fresh low over the recent two-session checks, two higher closes, and a close above the previous three-session high. A volatility shock blocks this tranche.
- **BUY2 / 35%:** Requires three completed daily closes above EMA20 and a rising EMA20 slope. A volatility shock blocks the tranche.
- **BUY3 / 40%:** Requires a close above a rising SMA50 and simultaneous bullish confirmation from both SOXX ETF and SOXX. A volatility shock blocks the tranche.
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

## Direction authority and fixed-time sampling — 11.30.11

- KOR's only automatic direction choice is made at 10:30 KST from the KOSPI200 futures/spot-flow/USD-KRW assessment and current completed market context.
- USA's only automatic direction choice is made at New York 10:00 from the completed-bar QUANT direction. Earlier premarket data can warm up indicators, but cannot trigger an automatic entry.
- BULLISH selects the leveraged ETF; BEARISH selects the inverse ETF. NEUTRAL, stale, or incomplete data is saved as WAIT for the full market date.
- The saved market-date lock prevents later entries and opposite-ETF switching, even after a BOS exit.
- The held ETF's completed 3-minute Bearish BOS is the structural sell trigger. The alternate 1-minute EMA and 5-minute BOS exit queues are disabled.
- Market-direction and QUANT state remain useful for reporting and context; they do not create additional execution routes.

## Signal notifications separated from execution — 11.30.11

- The KOR 10:30 report and USA 10:00 QUANT snapshot announce the single daily direction decision separately from broker submission and verified fills.
- Stochastic BUY alerts and repeated KOR VWAP / USA SOXX ORB alerts no longer drive automatic execution.
- Completed 3-minute Bearish BOS monitoring follows the ETF actually held; pending orders, partial fills, and verified exits remain separate status events.
- A failed Telegram delivery does not reset the persisted market-date decision or authorize a second trade.

## Current version

12.01.07 — verified in decision_engine.py as VERSION = "12.01.07".


## Legacy market-tag compatibility — 11.30.01

- The former Stochastic/BOS alert family used the canonical [KOR] and [USA] market tags.
- Fast Stochastic BUY monitoring is inactive. The held-ETF completed 3-minute Bearish BOS exit manager remains active.
- Market-tag compatibility does not re-enable any retired entry or direction-switch order path.

## SOXL daily accumulation score alerts — 11.25.07

- Send one Telegram report for every newly completed US trading-day SOXL bar, including `WAIT`; the report always displays the 0–100 accumulation-attractiveness score.
- The score is a weighted reference indicator built from drawdown, RSI recovery, price structure, moving averages, SOXX confirmation, and seasonality. It is not a probability and never triggers an order by itself.
- Suppress duplicate reports for the same daily bar. Stage changes and invalidations remain independently notifiable.
- Retry the daily report after a Telegram delivery failure without losing the daily notification latch.
- SOXL accumulation alerts remain observation-only; no order is submitted.


## General KOR/USA automatic execution — 11.26.16

- KOR uses the 10:30 KST futures/spot-flow/USD-KRW report for its single daily direction decision.
- USA REGULAR uses the completed-bar QUANT direction at New York 10:00 for its single daily decision. USA DAY, PREMARKET, and AFTER remain monitoring/data sessions only.
- The separate SOXL LOOP trade engine, staged-buy/TP manager, LOOP worksheet writer, settings, and background thread have been removed.
- SOXL/SOXS daily accumulation alerts remain a separate read-only observer. Its trend/watch state is persisted in `soxl_accumulation_state.json`.
- The server still starts in observation mode (`OBSERVATION_MODE = True`). Use `/auto on` to enable general automatic orders; `/auto off` returns to observation mode.
- Existing market-session windows, order verification, whipsaw protection, daily risk limits, manual-position protections, and Hard Stop rules remain active in the applicable QUANT sessions.
- Old `SOXL_LOOP_*` rows in the vertical `SETTING` worksheet are no longer read and may be deleted. On first startup, only `watch_states` are migrated from `soxl_loop_state.json` into `soxl_accumulation_state.json`; trade-cycle/order state is ignored and the old file is left untouched.


## Decision Engine scoring profiles — 11.30.16

### USA

- SOXX live constituents: **80 points**. Each constituent is evaluated from completed one-minute data using its daily move and latest 15-minute move (5-minute fallback), then aggregated by current issuer holding weight and market breadth.
- Macro risk context: **20 points** — IEF Treasury ETF trend as the IEF ETF proxy 10, VIXY short-term volatility-futures ETF trend as the VIX proxy 5, UUP ETF 3, WTI (USO ETF) 2.
- QQQ ETF remains fetched and shown as a reference, but is not added again to the score because the constituent basket already reflects much of the broad technology-market move.
- Minimum constituent coverage remains 80%. The macro group requires at least 15 of 20 points, including IEF ETF and VIX. Missing macro inputs remain neutral; the remaining sources do not inherit their points.
- Dynamic holding tickers are classified using the freshly fetched holdings dictionary, not the fallback hard-coded holdings list.

### KOR

- Domestic futures/spot flow, VWAP, opening-range and USD/KRW context: **40 points**.
- Samsung Electronics: **20 points**.
- SK hynix: **20 points**.
- US market context: **20 points** — PHLX Semiconductor Index (SOX) 8, SOXX ETF 4, QQQ ETF 4, IEF Treasury ETF proxy 2, VIXY volatility ETF proxy 2.
- SOX/SOXX/IEF ETF/VIX use a five-day one-minute window so the last completed US cash session remains available during Korean daytime. Their snapshots may be up to 72 hours old (covering ordinary weekends and US-market holidays). QQQ ETF use a one-day one-minute window and a 180-second freshness limit.
- KOR requires at least one valid US semiconductor source (SOX or SOXX) and at least 6 points of US-context coverage. If neither sector source is available or fresh, the result is DATA_WAIT rather than a domestic-only directional decision.
- Every new US-context source timestamp is included in the completed-bar key so a changed US input can trigger one new evaluation without rescoring a duplicate source sample.
