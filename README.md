# SnowBall

SnowBall is a Python-based automated trading system for Korean and U.S. markets.

## Overview

Current source version is **11.14.18** (`VERSION` in `server.py`). EMA5/EMA20 on completed KIS 1-minute candles is the sole final-direction and automatic entry authority. Completed 5-minute BOS/CHoCH events are observation-only and never create automatic exit or entry orders.

The current production entry point is `server.py`.

### Time-zone policy
All live clock comparisons use aware **KST timestamps**: market sessions, regular-session start, order windows, opening/closing guards, daily resets, scheduled monitors, forming-bar cutoffs, archive cutoffs, EMA/BOS event ordering, CHoCH confirmation ordering, and whipsaw elapsed-minute windows. For U.S. markets, New York clock labels are converted to KST boundaries with the applicable DST rule before comparison. New York-local dates and raw bar keys remain only as exchange/session identifiers; bar-key comparisons and elapsed-minute calculations convert those keys to KST first. Epoch timestamps remain appropriate for elapsed cooldowns, API backoffs, and latency because they represent absolute instants rather than local wall-clock times.

Manual `/sw` sell routing uses the existing centralized USA Bid1/Last fallback (without forcing a stale Last trade as a limit price). A direction switch proceeds to the opposite BUY only after KIS order-number fill verification and a fresh zero-balance check; failed or pending sells remain blocked without duplicate SELL submission. Post-sell position verification accepts only fresh account-ledger snapshots requested after the confirmed fill; a stale pre-fill positive cache is not treated as a partial sale. The system combines market-data analysis, market-specific Quant signal generation, risk controls, order execution, execution verification, Google Sheets configuration/logging, and Telegram control. News sentiment scoring is disabled; direction and automatic entries remain completed-bar EMA520-driven. External Google AI provider schedulers and the CHoCH exit-only route are removed; manual `/ai` remains local-context diagnostics only. Google Sheets service-account authentication remains enabled.

## Supported Markets

| Market | Bullish / Leveraged | Bearish / Inverse |
|---|---|---|
| KOR | KODEX 200 (`069500`) | KODEX Inverse 2X (`114800`) |
| USA | SOXL | SOXS |

## News sentiment policy — Version 11.10.02

SNOWBALL SLM has been removed from runtime, startup threads, Telegram reporting, `/ai` scoring, and Naver cross-direction gating. Naver publication metadata and raw briefing text may remain for reference, but news sentiment no longer assigns BULLISH/BEARISH or delays Quant signals. The separate price-based PHLX SOX/SOXX and macro monitor remains observation-only.

## Current Trading Engine — Version 11.10.13

### EMA5/EMA20 Primary Direction + 5-minute BOS/CHoCH Management

The production direction authority is EMA5/EMA20 calculated from completed KIS 1-minute candles for both KOR and USA. A confirmed EMA direction controls the final BULLISH/BEARISH direction and the initial entry or direction-change entry. The forming 1-minute candle is not used.

- **Direction authority:** `EMA520_CROSS_1M` owns `TREND_DIRECTION`, `FINAL_SIGNAL_DIRECTION`, and the direction shown in Telegram and Google Sheets.
- **Common KIS data source:** the main loop passes the same KIS 1-minute instrument bars into both EMA calculation and the 5-minute BOS/CHoCH management observer. The 5-minute structure is built from completed bars and cannot independently set final direction.
- **BOS/CHoCH management only:** `SWING_BOS_5M` remains an internal structural observer. It cannot override EMA direction, set final direction, become the Google Sheets `MARKET_TYPE` engine label, or create an independent BOS entry.
- **BOS/CHoCH observation only:** completed 5-minute structure events may be logged and reported, but cannot independently create BUY/SELL orders, liquidate positions, or override EMA direction.
- **No duplicate entry:** repeated EMA direction or a carried BOS state does not create another initial entry. Existing re-entry lock, EMA whipsaw guard, and completed-bar confirmation remain in force.
- **EMA cross confirmation:** USA candidate-alert thresholds (EMA5/EMA10 gap 0.03%, EMA5/EMA20 gap 0.05%, two completed 1-minute bars within the candidate window) remain observation-only and do not replace the production EMA direction logic.
- **Execution safety:** `/auto`, session cutoffs, observation mode, preflight, position checks, macro/NQ guards, rapid-move protection, stop-loss/cooldown, order-fill verification, and market-close liquidation remain in the existing execution path.

#### KIS Balance / Equity Baseline — Version 10.29.02

- Forced balance refreshes are still subject to the account-ledger backoff and per-market minimum request interval. An EGW00215 rate-limit response blocks further balance requests for 60 seconds, even when called with force=True.
- Empty all-zero balance replies are negatively cached for 30 seconds and do not create a zero-valued daily-equity baseline. Baseline retries are rate-limited to avoid repeated per-loop warnings.
- If KIS omits the domestic balance total while cash or holdings are available, KOR total equity is reconstructed from cash and holding market value when possible.
- The Samsung pre-open gap observer falls back to KIS daily-price history (FHKST01010400) to get the most recent prior trading day's close if the quote endpoint omits stck_prdy_clpr.

## Code cleanup — Version 11.10.12

Removed unreachable legacy price-pattern/Major Swing direction engines, obsolete KOR timing/early-reversal paths, unused automatic Vertex/Gemini approval helpers, and the unused PHLX SOX minute-BOS fetch adapter. The live EMA520 direction path, KIS minute-bar source, BOS/CHoCH position manager, macro observation monitor, manual `/ai` reporting, order execution, balance checks, stop-loss, liquidation retries, and strategy-position-only liquidation remain in place. Version 11.10.13 also corrects the startup log to describe this active EMA/KIS architecture accurately.

## Entry & Position Management

- **KOR and USA:** EMA5/EMA20 direction from completed KIS 1-minute candles is the primary direction and initial-entry authority, subject to existing session, warmup, and risk controls.
- **BOS/CHoCH:** 5-minute structure is observation-only. It does not create an independent entry, exit, liquidation, or final-direction change.
- **Exit priority:** existing hard/soft stops, failed-order protection, position checks, and strategy-position-only liquidation remain active independently of the EMA direction.
- After a full sell, **REENTRY_WAIT** continues to prevent immediate same-direction re-entry until the existing release rule is satisfied.
- Buy execution continues to use existing order sizing, balance checks, split-buy/fill verification, and risk controls.

## Automatic Trading Time Policy

`/auto on` enables automatic trading, but it **does not bypass market-session, risk, or order-validation gates**. All times below are Korea Standard Time (KST) unless marked New York (ET).

### KOR

- **09:00~15:20**: automatic BUY/SELL may run during the domestic regular session.
- Outside this window: automatic orders are blocked; separate close/liquidation handling may apply.

### USA

- **DAY**: KST 10:00~17:00 during U.S. daylight-saving time / 10:00~18:00 during standard time. With `/auto on`, BUY/SELL are allowed from 10:00 until 10 minutes before close; all SOXL/SOXS holdings are liquidated in the final 10-minute window (KST 16:50 during daylight time / 17:50 during standard time).
- **PREMARKET**: NY 04:00~09:30; KST 17:00~22:30 during daylight-saving time / 18:00~23:30 during standard time. `/auto on` allows BUY/SELL throughout the session from its start.
- **REGULAR**: NY 09:30~16:00; KST 22:30~05:00 next day during daylight-saving time / 23:30~06:00 next day during standard time. `/auto on` allows BUY/SELL throughout the session, subject to the configured earliest start and existing signal/risk controls. The configured KST start is anchored to the NY session-open date, so the gate remains valid after KST midnight.
- **AFTER**: KST 05:00~07:00 next day during daylight-saving time / 06:00~07:00 next day during standard time. `/auto on` allows BUY/SELL until 10 minutes before close; automatic strategy-position liquidation starts at 06:50 KST and is completed before the 07:00 KST close.
- **GAP**: KST 07:00~10:00, between AFTER close and DAY open. No automatic orders are sent; USA mode and direction state remain active without a session reset.
- **CLOSED**: automatic orders are blocked.

Manual Telegram commands use a separate path; market-session rules and execution checks still apply to actual orders.

## Risk & Execution

- Hard / soft stop controls
- Daily loss protection
- Stop-loss cooldown
- Re-entry protection
- Final pre-flight / risk gate before automatic orders
- Order-fill verification and reconciliation
- Split-buy execution
- KIS API request protection
- Access-token cooldown protection
- Market-close liquidation safety

## Local AI Context Engine — Version 11.09.11

SnowBall no longer calls Google Gemini API or Vertex AI. Production direction and initial-entry decisions are driven by completed KIS 1-minute EMA5/EMA20 bars. The 5-minute BOS/CHoCH observer is reserved for structural exit management and cannot override EMA direction. No news sentiment engine is loaded.

- **Manual `/ai` (USA/KOR):** runs the local scoring engine immediately; no Gemini/Vertex request, API key, quota, or retry is involved.
- **USA context:** SOXL/SOXX/Nasdaq futures completed-bar momentum, VWAP, semiconductor breadth and leaders, VIX, U.S. 10-year yield, WTI, current Quant snapshot, and available news context.
- **KOR context:** fresh KOSPI 200 futures 5/15/30/60-minute momentum, KODEX 200 completed-bar context, Nasdaq futures, U.S. 10-year yield, and current Quant snapshot.
- **Korean text context:** the existing Naver market-briefing phrase scorer is retained. Only a briefing explicitly marked as published today contributes to the combined local direction.
- **English text context:** Reuters/CNBC RSS headlines and summaries are scored using contextual English phrase patterns, negation handling, recency weighting, and per-article score caps.
- **Output:** BULLISH / BEARISH / NEUTRAL, positive/negative evidence points, score-derived confidence, and the main evidence. Confidence is a rule-score indicator, not a language-model probability.
- **Trading safety:** local `/ai` output is informational and does not override QUANT, create/approve an entry, or submit an order. USA entry confirmation no longer waits for Vertex; existing Quant, session, risk, position, stop-loss, and order checks remain authoritative.
- **Global news monitor:** the local English-context thread runs directly. The old Gemini monitor is disabled.
- **Post-close AI narrative review:** disabled because the former Gemini-written narrative has not been replaced with a separate local narrative generator. Existing realized P&L and trade statistics remain available through their normal reporting paths.

Google Sheets continues to use Google service-account authentication for spreadsheet read/write. This is not Google Gemini or Vertex AI and remains enabled.
## Integrations

- Korea Investment Securities (KIS) Open API
- Google Sheets
  - `SETTING` for live configuration
  - `TRADING` for trading logs
- Telegram Bot

## Repository Structure

```text
snowball/
├── server.py                    # Production runtime entry point
├── *_*.py                       # Runtime modules imported directly by server.py
├── usa_buffer.json              # USA minute-bar runtime buffer
├── README.md
├── .gitignore
├── .github/workflows/           # CI validation
├── deploy/                      # launchd service definition
├── scripts/
│   ├── log_uploader.py          # Redacted runtime-log uploader
│   ├── run_log_uploader.sh
│   ├── backtests/               # Standalone backtest tools and dependencies
│   ├── data_collectors/          # Historical market-data collectors
│   └── dev/                     # Local Git helper scripts
├── tests/                       # Unit and regression tests
├── docs/                        # Guides and version notes
├── kis_csv_data/                # Historical market data
├── logs/                        # Redacted runtime-log archives
└── old/                         # Retired or uncertain-use files
```

The small Python modules beside `server.py` remain at the repository root because the production entry point imports them directly. Research utilities, collectors, and developer helpers are kept under `scripts/`; files that are retired or have unclear production use belong under `old/`.

## Current Version

**11.14.18**

### Recent Version History

- **11.14.18** — Restore the missing CHoCH observation-row predicate used by the Google Sheets allow-list and MARKET_TYPE classifier. Add regression coverage ensuring every `is_*_row` reference in `log_to_sheet_col()` is defined.

- **11.14.17** — Restore the local-analysis serialization decorator backed by the existing re-entrant lock; fix startup `NameError` without changing Quant, orders, or external-AI removal.

- **11.14.16** — Remove dormant external Google AI scheduling/approval paths and Sheet-D AI-direction recovery; remove the unused CHoCH exit-only order route and `BOS_CHOCH_EXIT_5M` label; classify 5-minute CHoCH as observation-only `BOS_CHOCH_WATCH_5M`. Preserve EMA520 direction, KIS execution, stops, risk gates, balance verification, sessions and Google Sheets logging.
- **11.14.02** — Reset USA daily counters at KST 07:00, after the AFTER-market liquidation window ends; keep 06:50~07:00 liquidation and all trading/entry logic unchanged.
- **11.12.20** — Make the order-audit price read from the prepared KIS request payload, including KOR market-sell orders, so logging cannot interrupt a broker order.
- **11.12.19** — Restore Google Sheets `DECISION` history for BUY SIGNAL, buy attempts, broker-bound KIS order requests, and manual Telegram trading/control commands. Verified fills remain separately recorded; blocked signals are not labeled as submitted orders.
- **11.12.18** — Escape literal comparison/special characters in Telegram message text before HTML parsing while preserving intentional `<i>` and `<code>` tags; prevents EMA5 `<` / `>` alignment text from causing HTML 400 errors.
- **11.12.17** — Restore actual Telegram delivery of the main `[매매]` direction/trade-opinion alert. Candidate lifecycle stories remain supplemental; the delivery flag is now based on the actual send result, not a forced success value.
- **11.12.16** — Keep the BUY/WAIT opinion block only on confirmed candidate stories; restore the established observation-only footer wording on STARTED/WAITING/other non-confirmed stories.
- **11.12.15** — Add an observation-only BUY/WAIT opinion to confirmed EMA candidate stories. The advice checks EMA alignment and slopes, 60-bar structure, the existing Quant entry filter, USA NQ/SOXX direction and current cached risk blocks. It never creates an order or changes the live direction/entry/exit gates.
- **11.12.08** — Apply the same adaptive EMA5/EMA20 FAST-vs-3-completed-bar reversal scoring to KOR and USA. One-bar FAST now requires score/RVOL/ATR-impulse/5-bar-breakout evidence, a matching EMA5/EMA10 candidate, no recent chop and no rapid-opposite guard; otherwise the candidate uses completed-bar confirmation. Remove KOR-only one-bar FAST and two-bar bearish shortcuts; retain the KOR entry filter, structure diagnostics, BOS/CHoCH management and order/stop protections.
- **11.12.07** — Suppress the USA DAY session-boundary Telegram notice while the GAP recovery snapshot is pending, combining the transition into one current-direction update.
- **11.12.06** — Preserve manual Telegram command replies through the quiet-window background filter. For active USA mode, send the one-time GAP recovery status only after the current completed KIS bar and direction have been processed; in another active mode, use the latest saved USA-specific direction.
- **11.12.05** — After USA KST 07:00~10:00 GAP, send one latest confirmed USA direction status; never replay suppressed messages.
- **11.12.04** — Preserve actual `전량체결`/`부분체결` fill messages, pending-order status, and failed sell-fill verification as Telegram exceptions during USA GAP.
- **11.12.03** — Keep KIS minute-bar/EMA/BOS/CHoCH processing running during USA GAP (KST 07:00~10:00) while suppressing routine Telegram notices. Preserve manual command replies, actual fills, stop-loss, and failed-order/liquidation alerts; no calculation or risk/order path is paused.

- **11.11.01** — Show the correct traffic-light marker before BULLISH/BEARISH/NEUTRAL in log files and Telegram; use the market's EMA final direction, not BOS/CHoCH context, for the Telegram header light. Trading and order logic are unchanged.

- **11.10.29** — Organize standalone backtest, market-data collector, log-uploader and developer scripts under `scripts/`; keep only production runtime modules and required runtime state files at the root. Trading logic is unchanged.

- **11.10.11** — Fix USA heartbeat log string formatting introduced while changing its display label to EMA-primary/BOS-context. No trading decision or order logic changes.

- **11.10.10** — Make EMA5/EMA20 the only final direction authority in runtime displays and Google Sheets. Remove `SWING_BOS_5M` from final-direction engine labels while retaining BOS/CHoCH as management-only structure, including opposite-CHoCH exits. No same-direction BOS add-on or reverse entry.

- **11.09.11** — Add targeted Reuters/CNBC NVIDIA governance-risk RSS collection; score CEO, national-security, regulatory and legal investigations as direct SOX downside evidence. A fresh material constituent risk prevents a clean BULLISH news conclusion when positive semiconductor headlines conflict. Telegram SLM reports now show article title, publisher, publication time and per-article SOX contribution. Observation-only; QUANT and order execution are unchanged.

- **11.09.08** — Separate the 1m price-action direction override from the 5m BOS baseline. Ignore older 5m candles after a shock confirmation; only a later completed 5m candle with a fresh close crossing may release the override. Preserve the no-chase-entry rule and persist/restore both states.

- **11.09.07** — Disable Telegram delivery of the combined EMA5/EMA20 cross + Naver AI briefing alert only. Preserve the independent SNOWBALL SLM SOX direction report and its `[NAVER AI 브리핑 — SOX 관점]` section, as well as Naver freshness checks and the internal reversal-confirmation gate.

- **11.09.06** — Prefix every outgoing Telegram message with the current market's confirmed BOS direction light (BULLISH=green, BEARISH=red, NEUTRAL=yellow, unknown=white). The light is resolved per market from the BOS direction state; candidate labels remain unchanged. Display-only, no trading or order logic changes.

- **11.09.10** — Clarify the delayed alert's cross-direction wording so it does not misidentify the EMA pair after the original crossover bar. Display text only; confirmation and order behavior are unchanged.\n\n- **11.09.09** — Reduce USA EMA candidate-alert whipsaws: a fresh EMA cross is required, then EMA5/EMA10 gap ≥0.03% and EMA5/EMA20 gap ≥0.05% must align in the cross direction for two consecutive completed 1-minute bars within the 10-bar candidate window. Each qualifying cross event sends one observation-only Telegram alert; BOS direction, trading entries, positions and order behavior are unchanged.

- **11.09.05** — Fix the trade-direction message f-string so the new price-shock label compiles; permit exceptional price-shock evaluation from the first six completed 1-minute bars rather than waiting for twelve 5-minute candles.

- **11.09.04** — Add a price-first 1-minute shock CHoCH so CPI/news-driven moves can change final direction before slower 5-minute swing pivots catch up. Normal impulses require aligned 1m/3m momentum, a close beyond the prior 5-minute range with relative volume, and a hold on the next completed 1m candle; exceptional high-volume impulses confirm immediately. Shock events update direction and alerts but are not fresh 5m entry triggers, preventing chase-buys; exits, hard/soft stops, the rapid-move guard and USA DAY SOX pullback gate remain.

- **11.09.03** — Add a bullish CHoCH when a completed 5-minute candle closes above the latest confirmed Lower High during a bearish regime. This releases stale BEARISH direction during fast V-shaped recoveries even when no intermediate pivot-high forms between the post-drop lows. Wick-only moves do not qualify; the existing close buffer, fresh-event entry gate and order/stop controls remain.

- **11.09.02** — Fix `data_thread()` using `real_flip` before assignment in the backtest signal audit. Calculate the confirmed direction-flip flag before its first use; preserve BOS direction, signal notification, entry filters, order and stop behavior.

- **11.09.01** — Add a green/red/yellow rapid-move direction light to Telegram and runtime alerts. The signed triggering 1/3/5-minute move determines direction; a range-only trigger uses the latest meaningful signed move. Display-only: rapid-move thresholds, the 180-second buy pause, completed-bar recovery, BOS direction, exits and stops are unchanged.

- **11.04.15** — Accept Naver AI briefings only when the verified KST publication date/time is within 60 minutes; an hour-only publication label is treated as HH:00, missing timestamps and expired briefings are suppressed, and no Telegram fallback is sent when Naver has no fresh briefing.

- **11.04.14** — Enable USA automatic BUY/SELL across DAY, PREMARKET, REGULAR and AFTER; block only the KST 08:00~10:00 AFTER-to-DAY gap; remove the DAY-specific AFTER-context entry block; liquidate SOXL/SOXS holdings 10 minutes before KIS DAY market close (16:50 KST during DST / 17:50 KST during standard time). Keep the regular signal, Quant, rapid-move, stop-loss and macro risk controls.

- **11.03.08** — Display the Naver AI briefing publication date and publication time separately using Naver's `briefingDate` and `briefingHour` metadata; hour-only values explicitly indicate that minutes were not provided.

- **10.30.10** — Add observation-only USA macro mood monitor for NQ=F, ^VIX, ^TNX and CL=F using completed 5-minute bars and 5/15-minute momentum; notify only on initial state and confirmed two-poll regime transitions. No QUANT or order changes.

- **10.30.09** — Route all Gemini requests through the paid API key only; remove free-key routing and session limits.

- **10.29.12** — Add directional circles to standard Telegram trade-alert title tags: 🟢 [BULLISH], 🔴 [BEARISH], ⚪ [NEUTRAL]. Presentation-only change; trading logic and order behavior unchanged.
- **10.29.11** — Fix forming-bar removal using exchange-local time: America/New_York for USA buffers and Asia/Seoul for KOR. Pass the market explicitly into each consumer so incomplete USA candles do not create EMA cross events.
- **10.29.10** — Show the actual EMA calculation ticker (SOXL for USA, KODEX 200 for KOR) and state that EMA cross values are calculated from completed-bar closes in crossover Telegram briefings.
- **10.29.09** — Clarify the difference between a raw EMA5/EMA20 mathematical cross and a valid Quant cross after the EMA20 trend filter. Crossover briefings now explicitly label a raw cross blocked by the trend filter instead of presenting it as an accepted Quant crossover.
- **10.29.08** — Add colored direction circles to EMA5/EMA20 crossover Telegram briefings: 🟢 BULLISH, 🔴 BEARISH, ⚪ NEUTRAL, and ❔ UNAVAILABLE. This is a display-only change; signal logic and order behavior are unchanged.
- **10.29.07** — Classify the fresh Naver AI briefing locally, show its BULLISH/BEARISH/NEUTRAL result and rationale at EMA5/EMA20 crosses, and use fresh same-day disagreement as a cautious reversal confirmation gate. Automatic Gemini calls remain disabled on crosses; manual `/ai` remains unchanged.
- **10.29.06** — Disable automatic Gemini/API calls on completed EMA5/EMA20 cross events; send a Naver AI briefing instead. Manual `/ai` remains unchanged.
- **10.29.05** — After a USA resistance breakout fails, release only the bullish hold override; block stale BEARISH direction until a confirmed bearish EMA reversal, sustained bearish trend, or three distinct completed bearish-aligned bars. Log the original active resistance and invalidation price.

- **10.29.04** — Use fresh KIS session-correct quotes for every USA stop evaluation and immediately revalidate before a stop order; prefer actual-fill journal basis only when journal quantity matches KIS holdings; route USA DAY entries/exits and passive-order cancellations through the dedicated KIS daytime endpoints.

- **10.28.09** — Keep NQ risk-transition extra observations scoped to USA sessions, while preserving separate reference-only output and no Quant/order state changes.
- **10.28.08** — Add periodic Google Gemini reference-only Telegram reports (10-minute regular / 15-minute extended sessions), with a throttled extra query on USA risk-off/session transitions; isolate observer output from active Quant/trading state.
- **10.28.07** — Make manual `/ai` session-aware for SOXL (USA) and KODEX 200 (KOR); include fresh VIX/VXN/WTI/NVDA features and display the session-appropriate direction forecast window.

- **10.21.16** — Require AI adjudication before directional reversals in KOR and all active USA sessions. Use Vertex only during USA regular hours; use market-specific free Gemini APIs for KOR and non-regular USA sessions. AI request/provider/parse errors fall back to the Quant reversal candidate.
- **10.21.15** — Enable Hard/Soft Stop monitoring in USA AFTER as well as DAY/PREMARKET/REGULAR. The AUTO monitor route now recognises all tradable USA sessions; AFTER stop decisions require a fresh price quote rather than a stale balance-cache quote.
- **10.21.14** — /auto ON now permits USA DAY, PREMARKET, REGULAR and AFTER sessions with separate buy/sell cutoffs; Korea remains within KRX regular hours. Regular-close liquidation is deferred until the final AFTER-session close when auto trading remains enabled.
- **10.21.13** — Prevent repeated USA resistance-breakout overrides: reject stale levels more than 0.75% above the resistance by default, consume each applied resistance level once per session, and allow reuse only after a confirmed breakout failure. EMA5/EMA10 crosses remain candidate-only; EMA5/EMA20 direction confirmation is unchanged.
- **10.21.12** — Enriched Vertex context with QQQ/SPY/^VXN, explicit USA session timestamps/state, the cached NQ/SOXL entry-risk gate, and an allowed `entry_risk` response field. This adds context only; execution and order safeguards remain separate.
- **10.21.11** — Exposed VIX/semiconductor-breadth freshness and clarified nested QUANT/NQ context paths.
- **10.20.19** — Removed EMA60 context and its countertrend confirmation rule; retained EMA5/EMA10 early candidates with EMA5/EMA20 final direction confirmation.
- **10.20.18** — Added EMA5/EMA10 early candidates (10 completed-bar validity window), retained EMA5/EMA20 as the final direction trigger, and added EMA60 trend context.
- **10.20.17** — Prevented NEUTRAL from becoming directional from EMA alignment alone; startup recovery now requires a real EMA5/EMA20 crossover found in completed-bar history.
- **10.20.16** — Added guarded reconciliation for an EMA5/EMA20 crossover missed during restart/data gaps.

- **10.15.05** — Added the KST time when SOXL/SOXS reference prices were queried and explicitly tied the Vertex BULLISH/BEARISH forecast to the analysis inputs around that time. The API lookup time is not represented as an exchange execution timestamp; ambiguous Naver hour-only labels are no longer shown as full publish times.
- **10.15.04** — Simplified manual `/ai` Telegram output to show only core Quant/Vertex results and appended the latest Naver AI briefing to the same response. Removed the separate command-start message; Naver lookup runs only when a user manually invokes `/ai`. AI results remain informational and do not change Quant direction or orders.
- **10.15.03** — Added a separate periodic log uploader that redacts common credentials and account/contact data before uploading bounded log chunks directly to `logs/YYYY/MM/DD/` on `main`. The uploader runs independently of the trading server and writes to the existing `logs/` folder on `main`.
- **10.15.02** — USA DAY direction changes require two consecutive completed 1-minute-bar confirmations to reduce whipsaw; other sessions and KOR behavior remain unchanged.
- **10.15.01** — Removed the forced first direction alert at the end of the 10-minute opening warmup; alerts now require a genuine direction change. Split the USA 1-minute opposite-direction reversal threshold from pivot labeling and set the reversal test to 0.30%, while retaining the 0.20% pivot-change threshold and two-completed-bar confirmation.
- **10.03.21** — KOR Entry Filter introduced as a new-entry confirmation layer.
- **10.03.22** — KOR Major Swing parameters updated to 0.80% minimum width / 7-bar minimum gap; exit-before-entry behavior separated.
- **10.03.23** — Added REENTRY_WAIT to prevent same-direction automatic re-entry immediately after a full sell.
- **10.03.24** — Added a separate USA entry strategy using EMA20/50 alignment, EMA20 slope, and RSI2.
- **10.03.25** — Restricted USA automatic trading to the U.S. regular market only. DAY / PREMARKET / AFTER sessions are manual-only for trading.
- **10.04.01** — Added a two-step Higher Low V reversal condition to MAJOR_SWING_5M. In a BEARISH trend, a newly confirmed V-shaped Swing Low that is higher than the previous Swing Low becomes a reversal candidate. It does not immediately switch to BULLISH: the rebound must meet the market-specific minimum (KOR 0.30%, USA 0.50%) and a completed 5-minute close must break the previous Swing High. Only then is BULLISH confirmed; the existing entry filters remain in force.
- **10.04.02** — Switched the entire MAJOR SWING intraday core from 5-minute bars to completed 3-minute bars for both KOR and USA. Higher Low V uses the same 3-minute Major Swing stream; L/R, amplitude, gap-bar, Entry Filter, REENTRY_WAIT, and session trading rules otherwise remain unchanged.
- **10.04.03** — Added the symmetric Lower High V reversal to the 3-minute MAJOR SWING core. In a BULLISH trend, a newly confirmed Swing High lower than the previous Swing High becomes a reversal candidate; a completed 3-minute close below the previous Swing Low confirms BEARISH. Candidate states temporarily block new BULLISH entries, and the Lower High V can be invalidated by reclaiming the candidate high.
- **10.04.04** — Replaced the separate Higher/Lower High V reversal logic with a symmetric **HH / HL / LH / LL market-structure model** on the 3-minute MAJOR SWING core. HH+HL maintains BULLISH, LH+LL maintains BEARISH; opposite structures become candidates and are confirmed by breaking the prior structural level on a completed 3-minute close. The existing Entry Filters and session rules remain unchanged.

See the full version history in `docs/CHANGELOG_*.md`.

## Runtime

The production server is designed to run in the user's local trading environment and uses local configuration/state files such as:

- `config.json`
- `service_account.json`
- `trading_state.json`
- `trading_history.db`
- `trade_journal.json`
- `ai_trade_review.json`

Credentials and local runtime state should not be committed to the repository. See `docs/LOG_UPLOADER.md` for the opt-in redacted runtime-log uploader; it stores data on the separate private `runtime-logs` branch.

## Important

This project is an automated trading system. Trading involves the risk of loss. Configuration changes should be tested before being used with live orders.

## Development

Before starting the server locally:

```bash
cd /Users/wirex/src/trading
git pull --ff-only origin main
python3 -m py_compile server.py
python3 -u server.py
```

## After-hours → KIS US Day Market Backtest

A separate research utility is included at `daymarket_afterhours_backtest.py`. It does not change live trading logic.

```bash
git pull --ff-only origin main
source .venv/bin/activate
python -m pip install -r requirements-daymarket.txt
python -m py_compile daymarket_afterhours_backtest.py
python daymarket_afterhours_backtest.py --verify-data
```

Run the 100-trading-day research collection and backtest:

```bash
python daymarket_afterhours_backtest.py --collect-afterhours --days 100
```

The script collects:
1. SOXL/SOXS SIP 1-minute bars from the final regular-session minutes through the 20:00 ET after-hours close. SIP requests end 20 minutes before the current time so free-plan historical queries are outside Alpaca's 15-minute recent-data restriction.
2. SOXL/SOXS historical BOATS bars, filtered to the Korea-time US Day Market window (10:00-17:00 in US daylight time; 10:00-18:00 in US standard time).

Credentials are read from `ALPACA_API_KEY` and `ALPACA_API_SECRET` environment variables, or the equivalent keys in `config.json`.

If `kis_csv_data/DAYMARKET_1MIN.csv` exists, the script uses that actual KIS CSV. Otherwise, it uses the collected `ALPACA_BOATS_DAYMARKET_1MIN.csv` as a Blue Ocean ATS proxy. The proxy is not a full reproduction of KIS fills because KIS may route orders through Blue Ocean, Bruce, and Moon; treat its results as an initial estimate, not exact KIS execution P&L.

The strategy uses the completed SOXL after-hours move relative to the regular-session close: positive selects SOXL, negative selects SOXS. Entry is the first executable Day Market bar after the signal is known. During US standard time, the 20:00 ET after-hours close coincides with the 10:00 KST Day Market open, so entry is delayed to the 10:01 KST bar to avoid look-ahead; during US daylight time, entry can use 10:00 KST. Exit is the final Day Market bar close. Partial sessions and incomplete after-hours closes are excluded. Output includes per-trade results, win rate, average return, compounded return, maximum drawdown, and 0/10/20/30 bps round-trip cost scenarios.

Output files are saved under `kis_csv_data/afterhours_daymarket/`:
- `ALPACA_AFTERHOURS_1MIN.csv`
- `ALPACA_BOATS_DAYMARKET_1MIN.csv`
- `AFTERHOURS_TO_DAYMARKET_TRADES.csv`
- `AFTERHOURS_TO_DAYMARKET_SUMMARY.csv`
