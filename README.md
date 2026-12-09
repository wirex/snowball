**SOXX/VIXY structure-based USA trade timing — 12.09.06:** Route USA automatic BUY/SELL timing through only SOXX and VIXY confirmed 1-minute HH/HL and LH/LL structure. A SOXL entry requires SOXX to form HH then HL and break above the HH, with VIXY confirming LH/LL; a SOXS entry requires SOXX LL then LH and a break below the LL, with VIXY confirming HH/HL. Exit a bullish holding early when SOXX loses its latest HL or VIXY breaks above HH; exit a bearish holding when SOXX reclaims its LH or VIXY breaks below LL. The new structure signal still passes the existing distinct-sample confirmation, AUTO, session, one-trade, account reconciliation, manual-position, broker order, and balance-verification gates. The other ETF inputs (QQQ, USO, IEF, UUP) remain collected and displayed/scored as market-context diagnostics but do not time USA entries/exits. Existing 5-minute BOS/CHoCH remains file-log-only; the KOR strategy and all risk/stop protections remain unchanged.

**USA clock rollover and regression alignment — 12.09.05:** Normalize DST clock offsets with 24-hour modulo arithmetic so a configured 24:00/00:00 opening safely shifts to 23:00 without datetime underflow. Align session-time, data-cycle, timing-confirmation, file-only session logging, and six-ETF display regression coverage with the active runtime policy. Scoring, order routing, and risk controls are unchanged.

**Session notice worksheet retry fix — 12.09.04:** Write ACTIVE/START/END session notices to the dated runtime log only. Do not send operational session messages through the TRADING worksheet logger, which is reserved for trading decisions, order lifecycle events, and fills. Mark each session transition complete after the file-log write and clear obsolete worksheet retry state. Keep Telegram/session routing, exchange-session detection, order windows, and execution rules unchanged.

**TRADING worksheet trade-only policy — 12.09.03:** Keep trade decision rows (`[매매]`), order requests/lifecycle events, and verified fills in the TRADING worksheet. Exclude recurring Decision Engine status snapshots, startup direction summaries, BOS/CHoCH observations, normal/FAST timing alerts, and unrelated system/session messages. Continue writing market-status snapshots to runtime logs; scoring, Telegram delivery, orders, and risk controls are unchanged.

**USA FAST TIMING notifier wiring — 12.09.02:** Invoke the existing USA 1-minute FAST TIMING observer from the Decision Engine notifier. It requires two distinct 1-minute samples and remains alert-only; it does not change the primary Decision Engine direction or issue orders. Preserve the normal USA timing route's separate aligned completed-5-minute and two-sample gates. Update regression fixtures to provide aligned 5-minute bucket keys where normal USA timing is under test.

**USA Decision Engine sheet and timing diagnostics — 12.09.01:** Recognize the current colored `[USA/KOR] [DIRECTION] [DECISION ENGINE]` heading as a valid TRADING worksheet direction row. Keep USA Telegram's READY, 60% consensus, ±15 score, aligned core 5m, and two-consecutive-completed-5m confirmation gates unchanged; add explicit file diagnostics for alignment waits, qualification waits, 1/2 confirmation progress, fast-alert suppression, and Telegram delivery failure.

**USA market-timing alert alignment — 12.08.14:** USA timing alerts still require READY, 60%+ direction consensus, ±15 total score, and two consecutive completed 5-minute samples. QQQ/SOXX define the synchronized primary 5m sample; VIXY remains part of the score and must have valid 5m context but may lag the primary sample by one completed 5m bucket (and no more than the existing 10-minute completed-bar freshness window). Diagnostic logs now show each core ETF's source frequency, bucket, completion age, and the exact reason when the 5m timing sample is unavailable. This affects only timing-alert publication; the independent order-entry, two-sample position confirmation, session, and risk policies are unchanged.

**USA session notice syntax fix — 12.08.16:** Correct the USA session snapshot's display-range fallback to use the existing session range label, with "정규 거래시간 외" as the fallback only when a label is unavailable. Add a regression test for the GAP notice range. No trading/session policy changes.

**Confirmed swing BOS/CHoCH alerts — 12.08.15:** QQQ and SOXX retain the existing confirmed 5-minute HH/HL and LH/LL pivots. A completed close crossing the latest swing level in the current structure direction is reported as BOS; a close crossing the opposing swing level is reported as CHoCH. Wick-only and forming-bar breaks are ignored, and delivered events are de-duplicated across restarts. These are observation-only Telegram alerts and do not change Decision Engine direction, scores, ETF selection, orders, exits, AUTO, or risk gates.

**USA 23-hour trading schedule and 05:50~06:00 KST liquidation — 12.08.14:**

The U.S. session cycle follows New York exchange time. DAY/overnight begins at NY 21:00 (KST 11:00 standard time / 10:00 daylight time); PREMARKET is NY 04:00~09:30; REGULAR is NY 09:30~16:00; AFTER is NY 16:00~20:00; and the NY 20:00~21:00 GAP is maintenance-only.

In KST during standard time the schedule is DAY 11:00~18:00, PREMARKET 18:00~23:30, REGULAR 23:30~06:00, AFTER 06:00~10:00, GAP 10:00~11:00. During U.S. DST it shifts to DAY 10:00~17:00, PREMARKET 17:00~22:30, REGULAR 22:30~05:00, AFTER 05:00~09:00, GAP 09:00~10:00.

The fixed 05:50~06:00 KST interval remains SELL-only. The common verified close supervisor now runs for tracked USA strategy/manual positions as well as KOR. Strategy-owned actual liquidation requires AUTO ON; AUTO OFF and observation mode remain hard blocks. Fresh-balance verification, working-order query/cancel/reconciliation, duplicate-sell prevention, deadline enforcement, and residual-position reporting remain in force. AFTER orders resume at 06:00 KST after the fixed liquidation window.


**USA direction scoring restored to 12.07.01 behavior — 12.08.12:** QQQ/SOXX scores are calculated from completed-bar trend (60%) and confirmed 1m/5m/15m momentum (40%) at their fixed ETF weights even when swing structure is MIXED. Swing structure no longer hard-zeros their market-direction contributions; separate timing confirmation and order/risk controls remain unchanged.

**Reliable restart direction notices — 12.08.11:** On process restart, send one read-only direction-checking notice for each selected market immediately, without waiting for fresh market data. Keep the actual-direction notice pending until a fresh evaluated BULLISH/BEARISH result is available. Display directional PARTIAL results even when their consensus is below 60%; this changes status delivery only and does not relax the separate two-sample confirmation, order authorization, session, or risk gates.

**Timing worksheet runtime binding fix — 12.07.10:** Export the confirmed-timing worksheet writer through the market-regime runtime installer so both normal timing and USA FAST TIMING rebound handlers can resolve it in the server namespace. This fixes the 12.07.09 NameError without changing notification confirmation, scoring, order routing, or risk gates.

**Confirmed timing worksheet audit — 12.07.09:** Successfully delivered normal Decision Engine BUY/SELL timing alerts and USA FAST TIMING lead alerts are appended to the TRADING worksheet. Rows store BULLISH/BEARISH, DECISION_ENGINE, market, BUY/SELL, the full Telegram message, and the long-ETF reference quote (KODEX 200 for KOR; SOXL for USA) independent of direction. The price embedded in the alert is preferred as the event-time PRICE. Unconfirmed signals, failed Telegram sends, and observation-only reports are not added through this path. Scoring, order submission, and authorization gates remain unchanged.

**USA 23/5 daytime exchange routing — 12.07.06:** Keep the existing KIS public session label `DAY`, daytime-order endpoint, 10:00~18:00 standard-time / 10:00~17:00 daylight-time session classification, and configured worksheet order window. During the new 21:00~03:55 New York overnight-exchange segment (KST 11:00~17:55 in standard time / 10:00~16:55 during DST), also request the symbol's standard exchange quote route (NAS/NYS/AMS) alongside its existing KIS daytime route (BAQ/BAY/BAA). Outside that segment, DAY uses only the existing daytime route. Both sources remain venue-tagged in SQLite and duplicate completed-minute timestamps are de-duplicated before scoring. The USA regular session (09:30~16:00 ET), strategy signals, order authorization, holdings, and risk controls are unchanged. If the standard exchange route is unavailable from the KIS API, its empty/error result remains diagnostic and the established daytime route remains available.

**Strategy interface and shared trade delivery — 12.09.10:** Trading algorithms return the versioned, platform-neutral contract in trade_signal_contract.py: market, strategy ID, source key, entry candidate, direction-specific exit conditions, and evidence. The platform adapter owns confirmation, holdings, execution authorization, and broker actions. One shared event formatter sends the same confirmed BUY/SELL event to Telegram and the TRADING worksheet; the worksheet algorithm column records the strategy ID for these signal rows, while broker request/fill rows remain ORDER_EXECUTION. Future strategy changes can be isolated to the strategy module as long as it returns this contract. No worksheet columns, message templates, KOR algorithm, broker controls, trading windows, or risk settings need to be reworked for a strategy-only change.

**Current production architecture — 12.09.10:** Live KOR regular-session weights remain KOSPI200 futures 35%, Samsung 15%, SK hynix 15%, U.S. market 20%, foreign futures/spot flow 5%, and USD/KRW 10%. During U.S. PREMARKET/DAY/AFTER while KOR is off-session, weights are 30/10/10/35/5/10; during U.S. REGULAR they are 25/10/10/40/5/10. Each KOR profile totals 100%. USA automatic entries and exits are now timed only by confirmed SOXX/VIXY 1-minute swing structures: SOXX HH→HL then HH breakout with VIXY LH/LL confirmation for SOXL; SOXX LL→LH then LL breakdown with VIXY HH/HL confirmation for SOXS. Existing long positions exit when SOXX loses HL support or VIXY breaks above HH; short positions exit when SOXX reclaims LH or VIXY breaks below LL. The six-ETF USA score rows (QQQ, SOXX, VIXY, USO, IEF, UUP) remain collected and displayed as context diagnostics, but they no longer time USA orders. BOS/CHoCH is file-log-only. USA direction status logs also show a separate one-line SOXX/VIXY HH/HL, LH/LL, and BOS trade basis; this does not change the six-ETF direction score or the existing two-completed-minute and order/risk gates. Existing AUTO, order-window, daily-trade, pending-order, manual-position, KIS balance verification, flash-risk, stop-loss, and broker execution protections remain active. KOR trading is unchanged. A separate KOR crash-risk early warning scores fragile single-stock-led advances, fresh U.S. risk context, deteriorating foreign spot flow, fast KOSPI200 futures weakness, Samsung/Hynix breakdown, and USD/KRW stress. It sends WATCH/HIGH/CRITICAL Telegram warnings only after risk thresholds are met; it does not alter Decision Engine direction, AUTO state, orders, or exits.

**KOR bidirectional one-minute rapid-move protection — 12.06.03:** During KOR regular hours, SnowBall monitors completed KODEX 200 (069500) 1-minute OHLCV candles. A confirmed DOWN move performs a sell-flat-buy rotation: sell any held KODEX 200 long first, verify its actual KIS balance is zero, then buy KODEX Inverse (114800). A confirmed UP move performs the mirror rotation: sell any held KODEX Inverse first, verify its actual KIS balance is zero, then buy KODEX 200 (069500). If the target ETF is already held, do not add to it; if the adverse ETF remains in the account or a sell order is pending, wait without buying. Both directions block new KOR Decision Engine entries while the directional risk latch is active. Orders are limit SELLs one KRX ETF tick (5 won) below the live best bid; if the bid is unavailable, the latest KIS price minus 5 won is used, and if both references are unavailable the exit waits rather than submitting an unpriced order. A reversal from DOWN to UP (or UP to DOWN) can trigger a new opposite-side warning and target the other ETF even while the first latch is active. The latch is released only after three completed closes reclaim EMA5 in the opposite direction with matching 3-minute momentum, the KIS balance verifies the targeted ETF is flat, and a further three-minute cooldown expires.

**USA bidirectional one-minute semiconductor rapid-move protection — 12.06.03:** During KIS DAY, PREMARKET, REGULAR, and AFTER sessions, SnowBall reads actual completed 1-minute KIS SOXX and QQQ candles from the per-symbol SQLite market-data database. SOXX is the primary semiconductor-risk trigger; QQQ is a secondary cross-check and can confirm only when SOXX is already warning in the same direction. A confirmed DOWN move performs a sell-flat-buy rotation: sell any held SOXL first, verify its actual KIS balance is zero, then buy SOXS. A confirmed UP move does the mirror rotation: sell any held SOXS first, verify its actual KIS balance is zero, then buy SOXL. If the target ETF is already held, do not add to it; if the adverse ETF remains in the account or a sell order is pending, wait without buying. The USA profile uses symmetric warning thresholds (3m ±0.20%, 5m ±0.35%, or 15m drawdown/run-up ±0.55% below/above EMA5), structural confirmation (3m ±0.45% with lower-low/higher-high and EMA5 break), extended confirmation (5m ±0.70%, 15m drawdown/run-up ±0.90%, EMA5 break), volume-backed 1m break (±0.30%, at least 1.7x relative volume), and emergency 3m ±0.90% / 5m ±1.30% shocks (or 1m ±0.55% with a new extreme). A confirmed event blocks new USA Decision Engine entries. SOXL and SOXS are not sold together: only the ETF whose direction is adversely exposed to the confirmed move is targeted. Both use a limit SELL one U.S. ETF tick ($0.01 for SOXL/SOXS prices at/above $1) below the live best bid; if the bid is unavailable, the latest KIS price minus $0.01 is used. The two-decimal KIS order bridge fails closed below USD 1 rather than sending a false tick. Separate UP/DOWN latches persist across KST/NY date rollover, can switch direction when an opposite move is confirmed, and are released only after three completed SOXX closes reclaim EMA5 in the opposite direction with matching 3m momentum, KIS verifies the targeted ETF balance is zero, and an additional three-minute cooldown expires.

Both markets retain existing AUTO/session routing, pending-order reconciliation, manual-position protections, and post-order balance verification. The USA six-ETF market score and factor weights remain unchanged for display/diagnostics only; actual USA entry/exit timing is controlled by SOXX/VIXY HH/HL and LH/LL. AUTO with dual monitoring evaluates both markets; explicit KOR or USA market selection keeps the other engine inactive.

**Hourly AI USA weight proposals — 12.08.01:** From KST 19:00 through 04:00 the following day, the USA process runs 10 hourly evaluations (19:00, 20:00, 21:00, 22:00, 23:00, 00:00, 01:00, 02:00, 03:00, 04:00) for QQQ, SOXX, VIXY, USO, IEF, and UUP. It proposes ETF weights, trend/momentum weights, and the 1m/5m/15m momentum blend. Proposals must total 100%, remain inside fixed bounds, and each hourly candidate is independently limited to ±3 percentage points per ETF or ±5 points per blend/horizon versus the fixed baseline (not compounded from the prior hour). Valid proposals are saved with their input context, model, and rationale in adaptive_weights.sqlite3 under SYS_DIR. They are used only by a parallel shadow scorer; live Decision Engine scores, Telegram timing, orders, and risk controls continue to use the fixed baseline. Shadow samples are compared with the SOXX return 15 minutes later and summarized over the latest 20 market days. The code first enforces a warm-up gate of at least 5 market days, 100 resolved samples, and 30 directional samples per method. Until then it saves the exact baseline as a Shadow profile without calling Gemini; only after the gate passes does it request an AI proposal. It compares accuracy, directional coverage, and signed return together, accounts for inverse-scored VIXY/USO/UUP and trend-only IEF/UUP, and forbids unsupported per-ETF causal claims. When the evidence gate passes but the initial baseline-only shadow results are tied, it permits only a small exploratory first adjustment (up to 1 percentage point per ETF and 2 points for blend/horizon weights), without claiming proven improvement. Each hourly candidate is saved independently in adaptive_weights.sqlite3 and the shadow scorer uses the latest valid hourly profile for that U.S. trading date. Only U.S. weekdays and dates not listed in USA_HOLIDAYS are evaluated. Gemini API keys are rotated by hour and read from the existing config.json loaded into CONFIG (`GEMINI_API_KEY`, `GEMINI_API_KEY2`, and `GEMINI_API_KEY3`); the starting key rotates by hourly slot and U.S. market date, and HTTP 401/403/429 failures fall through to the next configured key. Google applies quotas per project, not per API key, so keys from one project share the same free-tier limits; rotation only separates quota when keys belong to different projects. `GOOGLE_API_KEY` and process environment variables are fallback sources. `GEMINI_MODEL` can override the default model. Missing credentials or insufficient KIS bars leave the baseline untouched.

**Faster KOR/USA direction scoring — 12.05.08:** Both markets blend completed-bar trend 60% with confirmed 1m/5m/15m momentum 40%. The USA status report now displays the same 60/40 blend used by the scorer and shows each ETF's last completed price inline against the previous NY regular-session close when available. USA factor weights prioritize SOXX (QQQ 25%, SOXX 35%, VIXY 15%, USO 5%, IEF 10%, UUP 10%). KOR scores existing foreign futures/spot flow (5%) and inverse USD/KRW trend (10%) from the current context collector, with session-aware factor weights kept at 100%. Foreign-flow samples older than 10 minutes and FX samples older than 5 minutes are excluded; unavailable optional context contributes zero. No verified live KOSPI advance/decline breadth collector exists in the current code, so breadth is not fabricated or scored. Existing two-sample direction confirmation, order windows, AUTO/manual gates, and independent order/risk controls remain unchanged.

**KOR session-aware factor weighting — 12.04.19:** Keep KOR at KOSPI200 40%, Samsung 20%, SK hynix 20%, and U.S. ETF context 20% during KOR regular hours. Outside KOR regular hours, use 35/15/15/35 during USA DAY/PREMARKET/AFTER and 30/10/10/50 during USA REGULAR. During active U.S. sessions, domestic factor weights fade linearly after 180 seconds of data age to zero at 24 hours; the released weight is reassigned to the U.S. ETF group so total factor weights remain 100%. Outside active U.S. sessions, retain the 40/20/20/20 baseline. Session changes are included in the KOR completed-sample key so a new profile is applied at session boundaries. KOR/USA ETF scoring internals, order logic, and risk controls are unchanged.

**Compact USA ETF factor rows — 12.04.10:** Show each ETF's raw signal → market contribution, the base weight applied to the total score, and the resulting point contribution. Keep price context in a shorter form. Direction-consensus effective weights are identified separately when reduced. Display-only; scoring, market direction, orders, and risk controls are unchanged.

**Selected-market startup notice initialization — 12.04.09:** Build the restart-notice pending set from every market selected by the existing runtime selection helper, rather than deriving it from the single daily-risk restore market. In `CURRENT_MODE=AUTO` with dual monitoring enabled, both KOR and USA receive independent one-time startup notices. Explicit `CURRENT_MODE=KOR` or `USA`, Telegram `/mode` overrides, and `DUAL_MARKET_MONITOR_ENABLED=FALSE` retain their existing single-market behavior. No scoring, trading, order, or risk behavior changes.

**Regression test alignment — 12.04.06:** Update four stale assertions to match the completed-bar price label, worksheet order-window label, and NEUTRAL notifier function boundary. No production scoring, Telegram timing, order authorization, or risk behavior changes.

**Explicit Telegram order authorization — 12.03.32:** Direct `/b`, `/bu`, and `/buy` commands are user-authorized actions and do not depend on either `/auto` or the legacy `/manual` toggle. `/auto` controls only strategy-originated automatic orders. Direct commands still pass the configured order-time/session gate, fresh KIS balance checks, duplicate-position protection, order verification, and captured stop/profit management.

**Worksheet CLOSE sell-only liquidation — 12.03.25:** CLOSE+10 completion now requires a fresh, verified KIS balance; stale or unavailable balance data is reported as UNVERIFIED and cannot produce a false flat-position result.

**Worksheet CLOSE sell-only liquidation — 12.03.24:** KOR/USA use `REGULAR_TRADING_HOURS_CLOSE_KOR` and `REGULAR_TRADING_HOURS_CLOSE_USA` from the SETTING worksheet as the start of a ten-minute liquidation interval. At CLOSE, every new BUY (automatic and manual) is blocked; SELL-only liquidation runs until CLOSE+10 minutes. The monitor checks real broker balances, tracks order numbers, cancels unfilled remainders before retrying, and reports any residual quantity at the deadline. The existing /auto, exchange-session, holiday, risk, and broker safeguards remain in force. KOR/USA analysis remains available 24 hours.

**Confirmed directional Telegram timing — 12.03.22:** NEUTRAL remains a non-action state and never emits BUY/SELL timing alerts from score changes. Only BULLISH/BEARISH directions confirmed on two distinct completed samples can emit timing alerts. The existing +10/-10 direction boundaries, scoring, confidence rules for directional samples, order/session gates, and risk safeguards are unchanged.

**Restart-safe daily risk state — 12.03.21:** Persist daily trade/loss counters, cumulative realized loss, daily Equity baseline/current/loss, account-loss shutdown, stop-loss cooldowns, re-entry locks, and EMA520 whipsaw guard state to an atomic market-scoped snapshot. Restore only a snapshot matching the current market session before any trading worker starts. A same-session restart advances the engine session marker without resetting the existing daily risk state. A corrupt/unreadable snapshot fails closed and blocks new automatic entries.

**Decision Engine trend-only weighting, USA session metadata, and order-session gate — 12.03.20:** When a valid completed trend is available but current 1m momentum is unavailable, only the trend's fixed 70% allocation contributes; the missing 30% is not silently reweighted. USA instrument snapshots retain the active session label on current and persisted-history fallback paths. Automatic orders require a valid KOR/USA trading day, a supported exchange session (USA DAY/PREMARKET/REGULAR/AFTER; never GAP/CLOSED), and the live SETTING worksheet time window. Manual broker orders still pass the unconditional worksheet time gate.

**Shared KOR/USA Telegram timing — 12.03.19 (NEUTRAL score-slope alerts retired in 12.03.22):** KOR and USA use the same confirmed directional timing rules. BULLISH/BEARISH alerts require two distinct completed samples in the same direction. NEUTRAL never emits BUY/SELL timing alerts. The USA-only QQQ/SOXX extra alignment gate was removed; data inputs and order/session gates remain market-specific.

**Retired settings and USA order preflight cleanup — 12.03.16:** Remove the unused `MAX_CONSECUTIVE_LOSS`, `USA_SOXX_ORB_MAX_DAILY_STOPS`, `USA_SOXX_ORB_STOP_COOLDOWN_MINUTES`, `USA_SOXX_ORB_EVENT_BLACKOUT_ENABLED`, `USA_SOXX_ORB_EVENT_BLACKOUTS`, and `FAST_STOCH_*` settings from active runtime configuration. The active Decision Engine does not consume these values. Remove the orphaned USA SOXX ORB event-blackout calls, which referenced a missing helper and could interrupt USA BUY preflight/order execution. Keep the legacy SOXX ORB state reader only for safe reconciliation/migration of a pre-existing holding or pending order. Daily Equity loss, daily trade limits, EMA whipsaw protection, rapid-move protection, stop-loss cooldowns, Hard Stop, session/time-window, and broker/order-fill safeguards remain active. The consecutive-loss counter remains a statistic; its unused limit setting is removed.

**Confirmed NEUTRAL Telegram timing — 12.03.15:** NEUTRAL score-based BUY/SELL alerts require at least 60% directional consensus and two consecutive score-to-score movements of at least 3.00 points in the same direction, using distinct completed samples. The first eligible NEUTRAL sample establishes the baseline. A smaller move, an opposite move, a duplicate sample, or a low-confidence/unscoreable sample breaks the candidate sequence. For USA, the QQQ and SOXX core ETF effective scores must also both agree with the candidate direction: both positive for BUY, both negative for SELL. If the core scores are mixed, missing, or opposite, the neutral candidate is reset; in particular, a SELL cannot be sent while both core ETF scores remain bullish. Two-sample BULLISH/BEARISH confirmation is unchanged. Telegram timing remains independent of exchange/order hours and does not submit orders; existing /auto, worksheet time, session, holiday, risk, and broker gates remain unchanged.

**USA DAYMARKET core trend warm-up — 12.03.13:** During DAY only, when QQQ/SOXX have fewer than 10 completed current-cycle 5m bars, temporarily use that symbol's previous completed NY REGULAR 5m trend as the trend baseline and combine it only with current DAY 1m momentum. If no previous REGULAR trend is ready, a real completed DAY 1m momentum signal can contribute its observed 30% share alone, with its consensus weight reduced to 30% of that factor's fixed weight. The current DAY trend takes over automatically when its normal 10-bar gate is ready. Previous REGULAR bars are analyzed separately and never concatenated into DAY candles. No synthetic bars are created; QQQ/SOXX remain required core inputs. PREMARKET/REGULAR/AFTER scoring and all order, session, holiday, risk, and broker gates are unchanged.

**Previous Telegram market timing policy — 12.03.12 (superseded by 12.03.15):** The historical rule sent BUY/SELL from the first rise/fall between consecutive NEUTRAL scores. Since 12.03.15 this one-movement rule is retired in favor of 60% consensus, a 3-point minimum, and two consecutive same-direction score movements. Directional BULLISH/BEARISH two-sample confirmation remains unchanged.

**Session notices show worksheet order windows — 12.03.09:** KOR/USA ACTIVE, START, and END session notices now display the live KST order window read from the existing SETTING worksheet (REGULAR_TRADING_HOURS_OPEN/CLOSE_KOR/USA), plus whether the current clock is inside that worksheet time window. The exchange session (REGULAR, DAY, PREMARKET, AFTER, GAP, CLOSED) remains a separate status; being inside the configured time window does not bypass /auto, exchange-session, holiday, risk, or broker gates.

**Decision Engine Telegram delivery — 12.03.08:** Every KOR and USA status snapshot is sent to Telegram on every analysis tick, including READY, PARTIAL (even below 60% consensus), NEUTRAL, DATA_WAIT, ERROR, and repeated/duplicate completed-bar snapshots. There is no Telegram-side two-sample, confidence, or duplicate-bar filter. Two-distinct-completed-sample confirmation and the existing confidence/session/risk gates still govern automated trading only. The decision-status messages are also exempt from the KOR/USA opening warmup Telegram quiet period.

**Google-Sheets order hours — 12.03.07:** The four REGULAR_TRADING_HOURS_* keys in the existing SETTING worksheet are parsed as KST HHMM values and applied to the single non-bypassable order allow-list. KOR defaults are 1030~1520; USA defaults are 2400~550, where 2400 means 00:00 and a numeric cell such as 550.00 means 05:50. Invalid or blank sheet cells preserve the last valid setting. These values govern order submission only; KOR and USA market analysis and status notifications remain 24-hour processes.

**Direction-aware USA NEUTRAL exits — 12.02.47:** For a held BULLISH ETF, exit only when successive eligible NEUTRAL scores decline; for a held BEARISH ETF, exit only when they rise. Equal or improving scores keep the position and roll the reference forward. A confirmed deterioration stays sticky so blocked exits can retry. Returning to the held direction, becoming non-scoreable, or closing the position resets the comparison. KOR and opposite-direction reversal rules are unchanged.

**Runtime installer regression alignment — 12.02.46:** Update `test_market_data_runtime_installs_kis_adapters` to include the three slow-history / trend-context helpers exported by the market-data runtime. This was a stale expected-set regression, not a production runtime defect. Token-store (7) and market-data (32) test suites passed on 12.02.45; the installer suite is to be rerun after this expectation update.

**IEF NASDAQ route isolation and persistent KIS OAuth — 12.02.45:** Correct IEF KIS quote/candle routes to NAS (PREMARKET/REGULAR/AFTER) and BAQ (DAY). Slow IEF history now reads only NAS/BAQ rows; UUP remains AMS/BAA. One-minute aggregation runs per venue so a completed 5m candle cannot combine different exchanges. KIS access tokens are saved atomically under the local `.kis_auth/` directory (0600 files / 0700 directory), scoped by API URL, APP_KEY, and APP_SECRET fingerprints, and restored on restart while valid. HTTP 403 diagnostics now include sanitized response codes/messages, request ID, endpoint path, and Retry-After when supplied. No credentials or tokens are committed.

**SQLite test connection cleanup — 12.02.44:** Explicitly close the SQLite connection used to create the early-preview schema fixture. Python's SQLite connection context manager commits/rolls back but does not close the connection, so the test no longer emits an unclosed-database ResourceWarning. No runtime database behavior changes.

**USA route diagnostic test alignment — 12.02.43:** Align the multi-route collector regression with the active age-independent USA scoring policy. The selected snapshot still exposes its selected quote age and chooses the freshest completed minute bars; per-route diagnostics report fetch/trend readiness and do not label old route data as a scoring failure. This is a test/documentation/version alignment only; no trading, scoring, or runtime behavior changes.

# SnowBall

## Current production architecture — 12.04.06

KOR and USA share one Decision Engine and one forecast scorer; market-specific KIS collectors provide their inputs. Each factor uses completed-bar trend for 70% of its fixed allocation and confirmed 1m/5m/15m momentum for up to 30%. Missing inputs contribute zero rather than increasing the weight of other factors. USA scoring does not decay a valid ETF input solely because its quote is older. Order submission remains separate and is checked against the SETTING worksheet time window and independent session, risk, and broker safeguards. Daily trade/loss counters and Equity risk state are persisted across restarts. Full Decision Engine status is recorded in Sheets; Telegram is reserved for confirmed BUY/SELL timing alerts, while session notices remain Sheets-only. USA ETF factor rows are prefixed with traffic lights from the displayed component score: positive is green, negative is red, and zero or unavailable is yellow. Their display order is VIXY, SOXX, QQQ, USO, IEF, UUP; this presentation order does not change input collection or scoring.

**IEF/UUP runtime binding and KIS route regression — 12.02.42:** Export the persisted slow-trend read/write helpers into the shared server namespace used by rebound market-data functions, preventing runtime NameError while retaining SQLite trend persistence. Align route tests with the corrected IEF/UUP KIS exchange mapping (DAY BAA, standard sessions AMS). No scoring, age policy, order, or risk behavior changes.

**IEF/UUP slow-history recovery — 12.02.41:** Build the 72-hour supporting-ETF trend history from both native KIS 5-minute candles and complete 5-minute buckets aggregated from the same symbol's persisted KIS 1-minute SQLite candles. Native 5-minute bars take precedence on duplicate buckets. Aggregation requires all five real 1-minute observations; missing minutes are not synthesized. Current-cycle IEF/UUP scoring remains trend-only and does not replay cached minute momentum. No USA quote-age gate or order/risk policy is changed.

**USA ETF age-based freshness removed — 12.02.40:** USA scoring no longer blocks, expires, decays, or changes consensus weights based on quote age, trend-history age, session age, or provider-delay estimates. Any available KIS completed-bar snapshot can contribute; missing snapshots and incomplete trend/momentum inputs still remain unavailable. The fixed six-factor weights remain QQQ 30%, SOXX 30%, VIXY 12%, USO 8%, IEF 12%, and UUP 8%; missing optional inputs contribute zero and weights are not redistributed. Sparse-regression R² still scales only the 70% trend leg, independently of age. KOR freshness rules and all order, session, and risk gates are unchanged.

**USA core ETF policy and sparse-trend quality weighting — 12.02.25:** QQQ, SOXX, and VIXY are the three required USA core inputs; if any core signal is unavailable/expired, return DATA_WAIT rather than substituting USO, IEF, or UUP. USO, IEF, and UUP remain optional context factors whose missing weights contribute zero and are not redistributed. Preserve the fixed weights (QQQ 30%, SOXX 30%, VIXY 12%, USO 8%, IEF 12%, UUP 8%) (historical policy, superseded by 12.02.40). Sparse VIXY/support regression now reports the raw slope score separately and applies sqrt(R²) only to the 70% trend leg; confirmed 1m momentum retains its own 30% contribution. Directional-consensus weight is reduced by the quality of the combined trend/momentum signal, while the fixed 100% score denominator remains unchanged. Low-fit regression therefore cannot dominate the decision, but VIXY remains part of the core model. KOR scoring and order/risk gates are unchanged.

**USA supporting-ETF stale-context scoring and compact Telegram status — 12.02.24 (VIXY freshness rule refined in 12.02.25):** Keep QQQ and SOXX on the strict 180-second live freshness gate (native 5-minute-only SOXX retains its existing 120-second completion grace). VIXY, USO, IEF, and UUP may use a last completed KIS candle for up to 15 minutes: 0–3 minutes at 100%, 3–5 minutes at 80%, 5–10 minutes at 50%, 10–15 minutes at 25%, and older than 15 minutes excluded. For USO/IEF/UUP, the older completed-price or trend-history age determines the decay band. For VIXY, the latest completed price age determines price/momentum freshness while the older trend history independently discounts only the trend leg. Telegram direction-change status omits the long per-route trend-quality diagnostic; the complete quality diagnostic remains in the file log and Google Sheets. If the common sparse trend is not ready, a supporting ETF may use a low-density regression only with at least four real completed 5-minute candles spanning at least 15 minutes in a recent bounded window. No synthetic candles are created, and QQQ/SOXX or a one-bar support feed are never rescued by this fallback.

**Historical USA live-data freshness and neutral-exit alert de-duplication — 12.02.23 (support-ETF freshness superseded by 12.02.24):** USA still evaluates 24 hours a day, but every one-minute ETF input (QQQ, SOXX, VIXY, USO, IEF, UUP) now uses a 180-second freshness limit in DAY, PREMARKET, REGULAR, AFTER, GAP, and CLOSED. A native 5-minute-only SOXX fallback receives a 120-second completion grace (300 seconds total). The old 2-hour QQQ / 24-hour macro reuse allowance no longer contributes to live USA direction; when current inputs age out, the score becomes PARTIAL or DATA_WAIT and no stale price is treated as a current signal. When a completed-bar key repeats, the scorer refreshes freshness/status without marking another evaluated sample, so a quote that ages out becomes DATA_WAIT without advancing confirmation counts. A confirmed two-sample NEUTRAL exit is recorded once; subsequent fresh samples continue retrying the preserved exit request without repeating the same confirmation alert. `/auto OFF` continues to preserve the request and block actual orders.

**Sparse trend diagnostics and engine-label correction — 12.02.22:** The shared forecast factor diagnostics now preserve each ETF trend analyzer's exact WAIT reason (time-span, missing horizon reference, or sparse OHLC structure coverage) instead of reporting every not-ready result as a generic completed-bar shortage. TRADING direction, startup direction, final direction, and trade-signal rows are labelled `DECISION_ENGINE`; the retired `SESSION_EMA` label is no longer used as a direction-engine fallback. The sparse completed-bar score, no-synthetic-candle safeguards, freshness checks, weighted consensus, and order/risk gates are unchanged.

**Sparse completed-ETF trend recovery — 12.02.21:** When fewer than 10 consecutive completed 5-minute bars are available, the shared KOR/USA forecast engine retains all real completed candles and evaluates sparse history with elapsed-time return horizons and three time-based OHLC structure windows. Sparse scoring requires at least 10 real candles spanning at least 45 minutes, both short and wider reference horizons, and at least two real candles in each structure window. Missing time buckets remain gaps; no candles are synthesized. If the references or structure windows are insufficient, the result remains WAIT/DATA_WAIT. Dense consecutive data keeps the existing scoring formula. This does not relax quote freshness, momentum availability, required anchors, weighted consensus, two-sample confirmation, or order/risk gates.

**KOR/USA partial forecast recovery — 12.02.20:** KOR and USA keep one shared completed-bar forecast engine, but no longer discard the entire score when a supporting input is missing. KOR requires a valid KOSPI200 futures trend; Samsung, SK hynix, and the six U.S. ETF context factors are supporting inputs. USA requires fresh QQQ and SOXX anchors plus at least one valid supporting ETF among VIXY/USO/IEF/UUP. Missing supporting weights contribute zero and are never redistributed. Available 1m/5m/15m momentum horizons are normalized over the observed horizons; if no valid momentum exists, a valid completed trend is used without fabricating candles. PARTIAL scores remain visible; a directional decision or trade still requires at least 60% weighted directional consensus and the existing two-sample/order/risk gates. The 12.02.20 release temporarily allowed QQQ bars up to 2 hours old and macro ETF bars up to 24 hours old outside REGULAR; this historical allowance was retired by the 12.02.23 all-session 180-second freshness policy described above. KOR's U.S. context selects the newest quality-complete DAY or REGULAR symbol-DB cycle (at least 10 completed 5m trend bars), preferring a valid DAY cycle and falling back to the prior REGULAR cycle when DAY history is thin. All prices remain KIS ETF data from each symbol's own SQLite database; no synthetic candles or external-provider substitution is introduced.

**KOR U.S.-market history fallback — 12.02.20:** The previous 12.02.19 policy of REGULAR-only KOR context is superseded. KOR now selects the newest quality-complete DAY or REGULAR cycle from each ETF's own SQLite DB. Thin DAY data is skipped until a valid 10-bar 5m trend is available; the previous U.S. REGULAR cycle remains the fallback. Historical REGULAR backfill still uses the official KIS `NEXT` / `PINC=1` / `KEYB` continuation contract.

**KIS history pagination and readiness — 12.02.19:** Every continuation request sends the official `tr_cont` request header as well as `NEXT/PINC/KEYB`. When KIS returns a full 120-row page without a continuation header, the collector still requests the previous page using `NEXT=1`, `PINC=1`, and `KEYB`. KOR history is not marked successful until the latest regular-session cycle contains at least 10 consecutive completed 5-minute bars and 21 consecutive completed 1-minute bars; incomplete symbol feeds retry after the cooldown.

**Per-symbol market database — 12.02.19:** QQQ, SOXX, VIXY, USO, IEF, and UUP each have an individual SQLite database under `SYS_DIR/symbol_market_db/`. Each database stores that symbol's completed 1-minute/5-minute OHLC bars, source exchange/session, cycle key, both KIS exchange-local (`xymd/xhms`) and Korea (`kymd/khms`) time fields, latest snapshot, and per-route fetch state/errors. The KIS collector is the only writer. Every KOR and USA Decision Engine evaluation reads the same six symbol databases; both trend structure and 1m/5m/15m momentum are recalculated from the completed bars read back from SQLite, not separate market-specific snapshots or in-memory bar caches. One shared 55-second collector gate prevents duplicate KIS requests; database records are re-read at each evaluation and freshness is recalculated from the stored completed-bar timestamps. Empty responses preserve the last good bars but record raw row counts, response messages, and field names, so stale data remains visibly stale and cannot be relabeled as fresh. Existing USA JSON 5-minute history is imported once when a symbol database has no matching cycle; new scoring reads SQLite only.

**KIS candle collection and timeout recovery — 12.02.14:** Active USA sessions now request native 5-minute candles with the same session-aware PINC=0 as 1-minute requests. KIS empty-candle responses retain broker message details in route diagnostics. Korean domestic minute-chart GETs retry once after a network timeout with a longer read timeout; non-timeout failures and final timeouts still fail closed. Unit tests cover candle PINC and diagnostics, plus retry behavior. Existing ETF exchange-route choices are preserved until confirmed against live KIS responses. Live account verification remains required.

**USA history runtime binding fix — 12.02.13:** The USA completed-5m history merge now imports usa_market_cycle_key and merge_usa_market_session_bars inside the function. Market-data functions are rebound into server.py's shared namespace, so module-level globals from market_data_runtime.py are not retained. This fixes the NameError that prevented DAY/PREMARKET/REGULAR/AFTER 5m history from being merged. A regression test invokes the actual rebound helper and verifies multi-poll candle accumulation.

**Historical unified KOR/USA forecast engine — 12.02.12 (input policy superseded by 12.02.20):** KOR and USA use one common completed-bar trend algorithm in `forecast_engine.py`: both data modules normalize KIS completed 1m OHLC bars, aggregate only complete 5m buckets, and apply the same multi-horizon return + HH/HL/LH/LL structure analysis. The common scorer then blends that trend signal 70% with completed 1m/5m/15m momentum 30%, using the same ±10 score boundary and a 60% weighted directional-consensus gate. KOR no longer uses its separate EMA20/50 scoring algorithm. The data modules retain market-specific KIS instruments, session handling and source timestamps. Momentum is accepted only from an actual 1m snapshot; a 5m-only fallback cannot stand in for it. Every configured input is mandatory and must be fresh KIS data; missing, stale, non-KIS, or incomplete trend/momentum inputs return `DATA_WAIT` with no score. `PARTIAL` is diagnostic-only and is normalized to `DATA_WAIT`; notification and automatic direction application accept `READY` only. The displayed consensus is a weighted agreement ratio, not a calibrated probability or proven forecast accuracy. Historical out-of-sample validation remains required. Existing order submission, fill verification, account/position recovery, and manual position protection modules remain separate and unchanged.

**KIS USA ETF timezone regression fix — 12.02.05:** Restored `timezone` in the `server.py` shared namespace. `market_data_runtime` functions are rebound to that namespace, so the missing import caused every USA ETF snapshot collector to fail before the KIS request with `NameError: timezone is not defined`. Added a regression test that exercises the rebound collector preflight for QQQ, SOXX, VIXY, USO, IEF, and UUP without issuing live KIS requests.

**KIS-only test alignment — 12.02.04:** Replaced an obsolete startup test that expected the retired `_market_regime_provider_keys` loader. The active market-data installer continues to expose KIS snapshot adapters only; the old external-provider credential helper is not restored.

**Decision Engine scorer restoration — 12.02.03 / provider test alignment — 12.02.04:** Restored the active `score_kor_decision` / `score_usa_decision` functions and their freshness/weight helpers. PR #110 had removed these required functions even though `decision_engine.py` still imports them. KOR/USA KIS snapshot contracts and the six USA ETF weights remain unchanged. Startup regression tests now validate the current simple-scoring contract instead of retired legacy score fields.

## Current production architecture — 12.02.24

**Session-specific KIS ETF quote and candle routing — 12.02.12:** DAY requests use only the ETF's daytime ATS route (NASDAQ `BAQ`, NYSE `BAY`, AMEX `BAA`); PREMARKET/REGULAR/AFTER use the corresponding standard exchange route (`NAS/NYS/AMS`). Current-price quotes and completed 1m/5m candle collectors share the same symbol/session routing table. Active-session 1m and native 5m requests both use `PINC=0`; only GAP/CLOSED requests use `PINC=1`. Expired API/cache data is rejected as a current quote; prior completed bars may be retained only as EMA historical context.

**DATA_WAIT factor wording — 12.02.12:** KOR/USA wait explanations list the actual missing/stale factor(s), distinguish trend-bar and momentum gaps, and do not describe already-ready inputs (such as a fresh QQQ snapshot) as stale.


**USA KIS ETF route selection and session-aware freshness — 12.02.11 (freshness allowance superseded by 12.02.23):** The collector queries the configured DAYMARKET/native exchange route for each ETF and selects the freshest completed 1-minute snapshot. The quality log retains route timestamps, ages, bar counts, and fetch errors. The current 12.02.23 scorer applies a 180-second freshness gate to all six ETF inputs in every session (300 seconds only for native 5-minute-only SOXX); GAP/CLOSED analysis continues but stale bars are excluded and lead to PARTIAL/DATA_WAIT.

**KIS authentication diagnostics and KOR program-flow query — 12.02.10:** Token failures now retain the sanitized KIS HTTP/message code and distinguish missing local settings from the active 60-second token retry cooldown. Market-data diagnostics report the actual authentication state instead of the generic token/APP KEY message. The KOR `investor-program-trade-today` request now sends both required query fields: `EXCH_DIV_CLS_CODE=J` (KRX) and `MRKT_DIV_CLS_CODE=1` (KOSPI). No API keys, secrets, or access tokens are written to logs.

**KOR USD/KRW completed-bar adapter — 12.02.09:** Corrected the server import after the legacy `analyze_trend` symbol was removed during forecast-engine unification. Timestamped close-only KRW=X samples are converted to flat OHLC source candles using their observed closes; forming minute bars are excluded, and the shared scorer still rejects incomplete five-minute buckets. This keeps KOR FX context on the same completed-bar trend engine without recreating the retired trend implementation.

**KOR Decision Engine naming cleanup — 12.02.08:** Renamed the old VWAP-labelled KOR worker and its helpers to describe their actual role: collecting KOSPI200 futures/spot investor flow and USD/KRW trend context, then invoking the shared KOR Decision Engine. The active entry/exit logic remains the shared Decision Engine; this is a naming and maintainability change only. Legacy Google Sheet keys and the historical `kor_vwap_strategy_state.json` filename remain readable for compatibility and old-position migration.

**Trading hours — 12.03.04:** One KST allow-list is the source of truth for all orders: KOR 10:30~15:20 and USA 12:00~05:50 the following day. Start is inclusive and end is exclusive. The same gate applies to automatic/manual BUY and SELL, stops, and exits. Analysis and market monitoring continue outside these hours.

**Trade-window direction alerts — 12.03.05:** At each configured KOR/USA order-window start, Telegram reports the last valid confirmed Decision Engine direction saved before the new start-time sample is evaluated. BULLISH, BEARISH, and NEUTRAL use the same direction lights. The alert is independent of `/auto`; later direction changes keep the existing two-distinct-completed-sample confirmation. The displayed alert and the final order gate both read the single `TRADE_ALLOWED_WINDOWS` table.


**Dead-code cleanup — 12.02.02:** Removed the disconnected GainzAlgo signal calculator and its context module, unused direction/liquidation compatibility helpers, the unused secondary KOR worker selector, an always-false market-open guard, and obsolete helper/test code. The KOR collector is now named `kor_decision_engine_thread` and only supplies investor futures/spot flow plus USD/KRW trend context to the shared Decision Engine; it does not calculate VWAP or run a separate entry/exit strategy. Its historical state-file name is retained only to migrate any pre-existing strategy-owned position safely. Obsolete provider-fallback, provider-key loading, and constituent scoring paths were removed from the runtime. Broker fill verification, managed-position recovery, manual/range protection, and live KOR/USA workers remain unchanged.

**Direction thresholds and first-entry confirmation — 12.02.01:** Both KOR and USA use one shared score boundary: `score >= +10` is BULLISH, `score <= -10` is BEARISH, and values strictly between -10 and +10 are NEUTRAL. A first entry now requires two consecutive distinct completed 1-minute samples in the same direction before the signal or order path proceeds. The existing two-sample reversal and NEUTRAL-exit confirmations, KIS-only USA ETF inputs, position carry, and broker/session safety gates are unchanged.

**U.S. ETF source policy — 12.01.34:** QQQ, SOXX, VIXY, USO, IEF, and UUP are KIS OpenAPI-only inputs. Yahoo Finance, Alpaca, StockData, and any other external market-data vendor cannot replace an ETF snapshot, even when KIS candles are incomplete. Incomplete KIS data remains PARTIAL/WAIT with a diagnostic instead of creating a mixed-provider direction score. UUP routing tries NYSE (NYS/BAY) before the AMEX compatibility route (AMS/BAA); complete 5-minute structure may also be formed from five real completed KIS 1-minute candles, with no synthetic bars.

**Runtime namespace fix — 12.01.32:** The market-regime installer now exports the shared USA ETF input-key tuple together with its rebound functions. This prevents the USA status/evaluation path from raising `NameError` when it reads the six ETF keys after module installation. A regression test verifies the exported constant is present in the exact namespace used by the rebound functions.

**USA one-minute Decision Engine — 12.01.31:** During the 18:00~17:00 KST analysis window, each distinct completed KIS 1-minute ETF candle can trigger a fresh USA score. The live score blends 70% native completed 5-minute trend structure with 30% completed 1-minute/5-minute/15-minute momentum. Native 5-minute history is refreshed on each five-minute bucket and remains the longer-horizon HH/HL and LH/LL filter; forming candles are never scored. The USA snapshot cache is shortened so a prior minute cannot suppress the next evaluation. The existing two-distinct-sample reversal/NEUTRAL confirmation, six ETF weights, KIS freshness gates, session/order checks, and position safety paths remain in place.
**USA AUTO overnight holding — 12.01.30:** With `/auto on`, automatic BUY/SELL is allowed across the supported KIS USA DAY, PREMARKET, REGULAR, and AFTER sessions while the Decision Engine is active (18:00 KST~17:00 KST). The bot no longer forces a sale at the DAY/AFTER boundary, NY 15:50, or a New York calendar-date change; SOXL/SOXS may remain in the account overnight and across dates. The KIS GAP (07:00~10:00 KST), engine pause (17:00~18:00 KST), weekends, and market holidays remain non-tradable. Strategy exits (confirmed direction reversal / two consecutive NEUTRAL samples) and genuine risk exits remain active. KOR trading policy is unchanged.
**USA NEUTRAL exit — 12.01.29:** For a held SOXL/SOXS position, the first distinct completed READY/PARTIAL NEUTRAL sample keeps the existing ETF. A second consecutive distinct NEUTRAL sample requests liquidation to cash. A renewed BULLISH/BEARISH sample or a DATA_WAIT sample breaks the neutral sequence. If an opposite ETF flip is already pending after the held ETF is flat, one NEUTRAL sample preserves the pending target; two consecutive distinct NEUTRAL samples cancel the new-side entry and leave the account in cash. Actual sells remain subject to `/auto on`, supported KIS session eligibility, balance verification, and manual-position protection gates. KOR transition rules are unchanged.

**ETF-only market data — 12.01.28:** Active U.S. market collectors use listed ETFs only: QQQ, SOXX, VIXY, USO, IEF, and UUP. The USA Decision Engine weights are QQQ 30%, SOXX 30%, VIXY 12%, USO 8%, IEF 12%, and UUP 8%. QQQ/SOXX/IEF use direct trend scores; VIXY/USO/UUP are inverse risk factors. Missing or stale inputs are excluded under the existing freshness rules; QQQ and SOXX must be available or the result is DATA_WAIT.

**USA analysis window — 12.01.26:** KOR Decision Engine analysis remains 08:00~16:00 KST. USA Decision Engine analysis runs from 18:00 KST to 17:00 KST on the following day; it is suspended from 17:00 through 17:59:59 KST. With `/auto on`, orders are allowed in supported KIS USA DAY/PREMARKET/REGULAR/AFTER sessions during this engine window; GAP and CLOSED remain blocked. USA positions are not flattened at session close or NY date rollover.\n\n**SOXX direct ETF quote and stale-provider rejection — 12.01.25:** The USA Decision Engine uses the KIS SOXX ETF price/candles as its primary input and prefers a fresh KIS snapshot over stale third-party history even when KIS has fewer completed 5-minute bars. SOXX scoring requires a fresh quote (180 seconds for 1-minute data or 300 seconds for 5-minute data, plus reported provider delay); stale SOXX is excluded and the primary-anchor check returns DATA_WAIT. The status log displays the actual SOXX ETF price separately from its trend score and shows each factor's data age.

**TRADING worksheet MARKET column — 12.01.21:** TRADING column F is labeled `MARKET` and stores the event's `USA` or `KOR` market tag. This is a display/logging change only; `SETTING.HARD_STOP_PERCENT`, `SETTING.HARD_STOP_PERCENT_USA`, and all actual Hard Stop monitoring and order behavior remain unchanged. Historical TRADING rows are not rewritten.\n\n**Legacy futures feed retirement — 12.01.24 / 12.01.27:** The former Yahoo Nasdaq-futures feed and KIS CME futures path are retired. Nasdaq exposure now uses QQQ, while SOXX, VIXY, USO, IEF and UUP provide the remaining ETF market context. USO accepts up to 24-hour-old prior-session completed candles during off-session monitoring; regular-session freshness remains 180 seconds. KIS non-standard error bodies are normalized so permission failures are reported as business errors rather than JSON parsing failures.

**USA ETF inputs, off-session freshness, and KIS diagnostics — 12.01.23:** USO uses up to 24-hour-old prior-session completed candles for off-session direction monitoring; regular-session freshness remains limited to 180 seconds. KIS non-standard error bodies are normalized so account permission failures such as EGW00550 are shown as business errors rather than JSON parse failures.

**USA ETF inputs and adaptive 5-minute warm-up — 12.01.22:** SOXX is fetched directly from KIS as an ETF. Crude-oil exposure uses the USO ETF rather than CL futures; KIS USO candles are preferred and external fallback providers must use the same USO ticker. Direction scoring begins with 10 contiguous completed 5-minute candles, then widens its trend horizons as more candles accumulate.

**Versioned engine-state ownership — 12.01.20:** `engine_state_runtime.py` now owns the `trading_state.json` version-2 document loader, legacy single-market migration, serialized state saver, and existing market-scoped restore routine. The module is rebound into the same shared server namespace; `state_persistence_runtime.py` remains the generic atomic JSON I/O layer. This is a code-ownership move only: startup invocation order, state schema, direction-preservation policy, locks, JSON formatting, and broker position/order recovery behavior are unchanged.

**Shared state persistence and session-state isolation — 12.01.19:** `state_persistence_runtime.py` centralizes JSON reads, atomic `.tmp`/`os.replace` writes, and safe KOR/USA market-bucket updates/removals. State owners retain their own locks, schema defaults, error handling, save throttles, and recovery policies. The `trading_state.json` version-2 schema, legacy single-market migration, last-direction restore, and outer `STATE_SAVE_LOCK` remain unchanged; only its low-level JSON read/write now use the common helper. Broker position/pending-order reconciliation remains unchanged.\n\n**KOR/USA market-data consolidation — 12.01.18:** `market_data_runtime.py` now owns the KOR KIS KOSPI200-futures/Samsung/SK hynix collector, the KOR U.S.-context and USA snapshots, provider-key resolution, and one shared TTL/cache-lock helper. KOR domestic and U.S.-context snapshots retain separate cache slots but share the KOR fetch lock; USA has its own lock. The Decision Engine market-state schema, market-specific sources, exchange routing, completed-bar filters, USA intraday-history file, and order/position safety gates are unchanged.


**KIS account separation — 12.01.17:** `account_runtime.py` now owns the serialized KOR/USA KIS account-balance reader, cached position snapshot accessor, and Decision Engine holdings/quantity adapters. The existing KIS cache, request throttling, empty-response/rate-limit backoff, and integrated-margin behavior remain in the shared server namespace. Broker order sizing/submission and all position-exit guards remain in their existing modules.

**KIS market-data separation — 12.01.16:** `market_data_runtime.py` now owns KIS USA instrument snapshots, macro ETF snapshots, response parsing, DAYMARKET/PREMARKET/REGULAR/AFTER candle retrieval, and market DataFrame adapters. Its functions are rebound to the shared server namespace, preserving existing configuration, cache, request-throttle, archive, and diagnostic state.

SnowBall uses one shared **Decision Engine** as the only automatic market-direction authority. It evaluates completed source bars and scores **trend structure plus short-term momentum**, not a simple rise/fall in the latest price. The USA engine evaluates each completed KIS 1-minute ETF candle while retaining native 5-minute trend structure.

- **24-hour analysis / independent execution policy (KST):** KOR and USA Decision Engines both evaluate available completed data 00:00~24:00, independent of /auto and order-allowed hours. Every KOR/USA evaluation status (READY, PARTIAL at any consensus, NEUTRAL, DATA_WAIT, ERROR) and repeated/duplicate-bar snapshot is sent to Telegram on each analysis tick; confidence, two-sample, and duplicate-bar filters do not suppress status delivery. Those confirmation and risk gates remain applicable to automated trading only. Analysis and signal notices continue when /auto OFF; automatic orders require /auto ON plus the existing exchange-session, holiday, risk, and final order-time gates. KOR/USA order windows are read from the SETTING worksheet (REGULAR_TRADING_HOURS_OPEN/CLOSE_*); KOR is 10:30~15:20 KST. USA uses 11:00 KST as the standard-time DAY opening (10:00 during U.S. DST), with the 05:50~06:00 KST sell-only liquidation and AFTER trading resuming at 06:00. Missing data remains DATA_WAIT; the engine never fabricates bars.
- **USA market data providers:** The live Decision Engine uses KIS OpenAPI-only 1-minute/5-minute candles for QQQ, SOXX, VIXY, USO, IEF, and UUP. During DAYMARKET it uses each ETF's daytime exchange route, then its native exchange route during PREMARKET/REGULAR. Candles are persisted in the per-symbol SQLite database and shared by both market engines. Completed 1-minute candles provide the latest completed-candle price and short-term momentum. DAYMARKET → PREMARKET → REGULAR → AFTER history shares one trade-cycle key without joining a prior cycle. No Yahoo, Alpaca, StockData, index, futures, yield, spot-VIX, or FX-pair substitute is used. QQQ/SOXX/VIXY are required core signals; USO/IEF/UUP are optional context. The common trend model retains its 10-bar quality gate; VIXY and other supporting-context factors may use the restricted 4-real-bar/15-minute sparse regression fallback when the common model is not ready. Sparse regression trend influence is scaled by sqrt(R²), without discounting separately confirmed 1m momentum. Forming candles are never scored.
- **Nasdaq / crude oil / dollar:** Nasdaq exposure uses QQQ, crude-oil exposure uses USO, and dollar-strength context uses UUP. All are KIS ETF inputs; missing or stale data remains PARTIAL/WAIT. No futures, index, FX pair, or external quote provider is substituted.
- **USA candle integrity:** The same KST trade-cycle history carries DAYMARKET, PREMARKET, REGULAR, and AFTER exchange feeds across the exchange handoffs. Only fully completed 5-minute candles are stored. The common trend model still requires 10 contiguous candles (with longer 1h/2h/4h structures added at 13/25/49 bars). The supporting-ETF-only sparse regression fallback uses at least four real completed 5-minute candles spanning at least 15 minutes in the latest 90-minute window, with no gap over 45 minutes. Missing time buckets are never filled with synthetic candles.
- **Decision cadence:** USA score evaluation runs on each distinct completed KIS 1-minute ETF candle. The factor score uses 70% native 5-minute trend structure and 30% 1m/5m/15m momentum; the native 5-minute trend history refreshes on each five-minute bucket and preserves its 10/13/25/49-bar warm-up behavior. The current 1-minute candle is excluded until the full minute has elapsed.
- **USA freshness and stale context:** QQQ/SOXX use a strict 180-second freshness limit (300 seconds only for native 5-minute-only SOXX). VIXY/USO/IEF/UUP use 100% through 3 minutes, 80% from 3–5 minutes, 50% from 5–10 minutes, and 25% from 10–15 minutes; older inputs are excluded. For VIXY, the latest completed price age alone controls its quote/momentum freshness band; older 5m trend history separately attenuates only the trend leg (together with sqrt(R²)), never the current momentum leg. A valid VIXY momentum signal can contribute its original 30% share while the trend is waiting; the missing 70% is not redistributed. Directional-consensus weight reflects these separate quality factors, and missing optional USO/IEF/UUP weights remain zero. IEF/VIXY remain completed intraday ETF inputs; daily yield/VIX substitutes are not used.
- **Constituent breadth:** 70% of the constituent factor measures the weight-adjusted trend strength and 30% measures advancing/declining breadth using only actually observed constituents; missing names are not assumed to be advancing or declining.
- **Early closes:** U.S. regular-session close detection accounts for Black Friday and weekday Christmas Eve early closes, so post-market bars are not selected as the cash-session close.
- **Volatility core input:** VIXY is a required core ETF together with QQQ and SOXX. Its latest completed ETF price and observed 1m/5m/15m momentum are prioritized; older 5m history only qualifies its trend contribution. No separate volatility index, VIX3M term structure, spot-volatility threshold, or emergency direction override is used.
- **Daily return reference:** intraday day-change is derived from the latest completed regular-session close in the multi-day bars, rather than Yahoo's range-level chartPreviousClose field.
- **Position protection:** stop-loss monitoring, registered-position protection, range guards, and the independent position-exit manager continue monitoring independently of scoring windows. During a USA blackout, monitoring continues but the centralized final order gate blocks all USA BUY/SELL requests, including protective/risk exits, until the blackout ends.

- **Trend model:** EMA20/EMA50 alignment, completed-bar EMA slopes, and a fast-EMA bend that can flag a sharp trend reversal before the slower EMA relationship crosses.
- **V18 relative weighting:** Preserve the existing USA 50/30/20 SOXX/constituent/macro budgets and KOR 40/20/20/20 flow/blue-chip/U.S.-context budgets. Apply V18 tilts only inside those groups: USA NVDA ×2.0, MU ×1.5, VIXY ×2.0, IEF ×1.0 and USO ×0.3; KOR Samsung ×1.5, SK hynix ×2.0, SOXX ×2.5, QQQ ×1.2, IEF ×1.0, VIXY ×2.0, USO ×0.3 and UUP ×1.0. Tilted weights are normalized back to the original group totals. Minimum data-coverage gates continue to use original issuer/sector weights, so V18 tilts cannot make incomplete data appear more complete. Completed-bar, freshness and DATA_WAIT gates remain unchanged. Factors not currently collected as distinct SnowBall inputs (SPY, BTC and USD/JPY) are not fabricated or double-counted.
- **KOR profile:** Korean futures/spot investor flow, Samsung Electronics and SK hynix trend scores, USD/KRW trend, and U.S. SOXX/QQQ/VIXY/USO/IEF/UUP ETF context.
- **USA profile:** dynamically weighted SOXX constituents' trend scores plus IEF (Treasury-price proxy), VIXY (volatility), UUP (dollar strength), and USO (crude oil) ETF trends.
- **Decision contract:** `direction`, `weight`, `score`, `decision`, `status`, and `reason`. Missing/stale trend inputs return `WAIT`.
- **Orders and direction transitions:** `/auto on` enables automatic orders. When holding SOXL/SOXS, the first distinct completed `NEUTRAL` sample keeps the ETF; the second consecutive distinct `NEUTRAL` sample requests a sale and waits in cash. A renewed BULLISH/BEARISH sample or DATA_WAIT breaks the neutral sequence. `NEUTRAL → BULLISH` and `NEUTRAL → BEARISH` open the mapped ETF only after two distinct consecutive completed 1-minute samples and the existing session/order gates. An opposite BULLISH/BEARISH flip sells the held ETF, verifies the account is flat, then buys the opposite ETF; a single temporary NEUTRAL preserves a pending flip, while two consecutive NEUTRAL samples cancel the new-side entry. USA positions otherwise carry overnight; only strategy/risk exits cause automatic sells. A flip requires two distinct completed samples; no separate ±35 strong-regime threshold is used.
- **Retired strategy paths:** BOS, Stochastic, legacy KOR opening-range/VWAP entry/exit, the independent SOXL accumulation/INVEST watcher, and the EMA-whipsaw/resistance-breakout side paths do not create orders or user alerts. The retired `runtime_loop.py`, standalone `kor_session_vwap_strategy.py`, and unused strategy modules have been deleted; only the KOR/USA Decision Engine workers evaluate automatic direction.
- **Source pruning — 12.01.15:** Removed eight unreferenced legacy strategy modules and their module-only tests. Also removed uncalled server-side strategy/order helpers and stale EMA/session observers. KOR investor-flow and USD/KRW data collectors, KIS balance adapters used by Decision Engine, broker execution, pending-order reconciliation, and independent position-exit protection remain active.
- **Exit:** Confirmed Decision Engine trend reversal, two-sample NEUTRAL, and genuine risk exits remain active. Separately, the worksheet CLOSE time starts a ten-minute SELL-only liquidation interval for both KOR and USA. New BUY orders are blocked at CLOSE; the close supervisor retries only after the previous order's fill/cancel state and fresh balance are reconciled. Remaining holdings at CLOSE+10 are reported and are not silently marked sold.
- **Output:** the TRADING worksheet and automatic Telegram trade notifications contain verified BUY/SELL fill history only. Telegram command replies remain command responses.

## Historical automatic order safety gates — 11.26.24 (superseded by 12.02.07)

`/auto on` is the master automatic-trading switch. USA automatic orders are allowed during every supported KIS session inside the Decision Engine's 18:00~17:00 KST operating window; KOR order times remain unchanged.

- **KOR automatic orders:** KST 09:00–15:30 on Korean trading days only.
- **USA automatic orders:** KIS DAY, PREMARKET, REGULAR, and AFTER sessions are eligible for BUY/SELL while `/auto on` and the exchange session/calendar are valid. The NY 20:00~21:00 GAP is maintenance-only (KST 10:00~11:00 standard / 09:00~10:00 DST). The fixed 05:50~06:00 KST CLOSE window blocks BUY and liquidates tracked USA holdings.
- **KOR close policy:** `REGULAR_TRADING_HOURS_CLOSE_KOR` is the sell-only liquidation start. With the current default of 15:20 KST, BUY is blocked from 15:20 and KOR holdings are submitted for liquidation through 15:30. The actual configured SETTING value takes precedence.
- **USA close policy:** `REGULAR_TRADING_HOURS_CLOSE_USA` is the sell-only liquidation start. With the current default of 05:50 KST, BUY is blocked from 05:50 and USA holdings are submitted for liquidation through 06:00. The actual configured SETTING value takes precedence.
- The USA order gate is enforced again at the final broker-order layer. Fresh-balance verification, pending-order reconciliation, duplicate-order protection, manual-position protection, Hard Stop, stop-loss, and observation-mode blocks remain active.
- The former KOR VWAP, Fast Stochastic BUY, USA SOXX ORB, and continuous EMA/BOS direction-switch order paths are retired. KOR flow/futures/FX analysis remains active only as the 10:30 direction source.
- Manual Telegram orders keep their separate existing authorization and safety checks. The `/b`-registered manual-position hard-stop/take-profit guard also remains independent of `/auto` and this automatic-session gate, as before.

## Historical independent manual trading mode and /b risk exits — 11.26.12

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

## Historical automatic mode and stop/profit behavior — 11.26.12 (superseded by 12.02.07)

- Server startup defaults to `OBSERVATION_MODE = True` (general `/auto OFF`). Strategy-owned automatic orders, including scheduled close liquidation, remain blocked in observation mode; `/auto on` enables those automatic orders after the existing risk, session, and worksheet gates. `/b` manual-position protection remains independent of `/auto`.
- `/auto on` enables KOR automatic execution during its existing regular session. For USA, it enables BUY/SELL during DAY/PREMARKET/REGULAR/AFTER except the fixed 05:50~06:00 KST sell-only liquidation window and the NY 20:00~21:00 maintenance GAP. USA tracked positions are liquidated during that ten-minute window; the existing three-minute stop/auto-switch arming delay remains in effect after enabling.
- The general KOR/USA strategy does not use the manual `PROFIT_PCT` as a fixed take-profit target. Its exits remain the strategy's direction/risk/stop rules.
- `/man on` only permits new manual `/b`, `/bu`, and `/buy` entries; it does not turn on the general automatic strategy.
- Positions registered by `/b` have a separate five-second guard with their entry-captured hard-stop and `PROFIT_PCT` take-profit levels. This guard continues independently of both `/auto` and `/manual`; `/man off` blocks new /b entries but does not disable protection on an existing tracked position.
- The dedicated /b guard only manages positions it registered; pre-existing/untracked holdings are not automatically adopted.

## Historical fixed-time entry and BOS exit policy — 11.30.11 (superseded)

This section documents an earlier fixed-time strategy and is retained only as history. It does not describe current runtime behavior. Current runtime behavior is documented in **Current production architecture — 12.03.23**: KOR and USA market analysis remain 24-hour processes, order permissions are gated separately, and neither market has scheduled end-of-day or calendar-date-rollover forced liquidation.

## Historical production direction engine — 11.26.08 (superseded by the shared Decision Engine)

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

## Historical direction and execution policy — 11.30.11 (superseded)

This paragraph records an earlier execution policy and is not authoritative for current trading. Current direction, entries, reversals, execution-time gates, and overnight holding are defined by **Current production architecture — 12.03.23**. The old fixed KOR 15:15 and legacy USA close handling are superseded by the worksheet-driven CLOSE+10-minute liquidation policy in 12.03.24.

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
- The TRADING column C header remains `DIRECTION_ALGORITHM`; `SETTING.CURRENT_MODE` selects the active market (`KOR`/`USA`/ `AUTO`).
- Explicit `CURRENT_MODE=USA` or `KOR` runs and publishes only that market's Decision Engine; an explicit sheet selection is never normalized to `AUTO`.
- `CURRENT_MODE=AUTO` is the only mode that enables dual-market monitoring. When `DUAL_MARKET_MONITOR_ENABLED=TRUE`, both market engines may evaluate; when FALSE, the resolved active market is the only engine enabled. Telegram `/mode` remains the highest-priority explicit override.
- After process restart, the selected market sends one compact Telegram current-direction summary after its first fresh completed-bar result is `READY` or confidence-qualified `PARTIAL`; `DATA_WAIT`, duplicate bars, and unconfirmed samples are not sent. The notice is informational and never triggers an order.
- USA ETF inputs fall back per symbol to the newest persisted valid completed-candle cycle when the current session has insufficient data; current-session prices are retained when available.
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

## Legacy SOXL daily accumulation watcher — retired from current runtime

The historical 11.25.x staged-accumulation observer is not part of the current active Decision Engine. Its former PHLX SOX index feed and associated raw-index confirmation are retired. The current U.S. semiconductor market input is the SOXX ETF's own completed-bar trend; no separate `^SOX` series is fetched or scored.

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

12.07.04 — verified in server.py as VERSION = "12.07.04".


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


## Historical general KOR/USA automatic execution — 11.26.16 (superseded by 12.02.07)

- KOR uses the 10:30 KST futures/spot-flow/USD-KRW report for its single daily direction decision.
- USA uses the current Decision Engine direction and supports automatic BUY/SELL in KIS DAY, PREMARKET, REGULAR, and AFTER sessions inside the 18:00~17:00 KST engine window. USA positions can carry across sessions and NY dates; KIS GAP and the engine pause remain blocked.
- The separate SOXL LOOP trade engine, staged-buy/TP manager, LOOP worksheet writer, settings, and background thread have been removed.
- SOXL/SOXS daily accumulation alerts remain a separate read-only observer. Its trend/watch state is persisted in `soxl_accumulation_state.json`.
- The server starts with `/auto OFF` unless the user has explicitly saved `/auto on` or `/auto off`. The explicit state is stored in `auto_mode_state.json` and restored after restart; missing, unreadable, or malformed state defaults to OFF. A restored ON state reapplies the existing 180-second arming delay and still requires fresh KIS account verification plus all normal session, worksheet, risk, pending-order, and manual-protection gates. `/auto off` is persisted and immediately blocks strategy-originated automatic orders.
- Existing market-session windows, order verification, whipsaw protection, daily risk limits, manual-position protections, and Hard Stop rules remain active in the applicable QUANT sessions.
- Old `SOXL_LOOP_*` rows in the vertical `SETTING` worksheet are no longer read and may be deleted. On first startup, only `watch_states` are migrated from `soxl_loop_state.json` into `soxl_accumulation_state.json`; trade-cycle/order state is ignored and the old file is left untouched.


## Historical Decision Engine scoring profiles — 12.01.28 (superseded by 12.02.06)

> The following is retained as historical context only. Current KOR/USA scoring uses the shared `forecast_engine.py` and strict complete-input `DATA_WAIT` policy documented at the top of this README.


### USA

- The six active market inputs are listed ETFs only. The fixed weights are QQQ 30%, SOXX 30%, VIXY 12%, USO 8%, IEF 12%, and UUP 8%.
- QQQ and SOXX are the two required primary anchors. At least one of VIXY, USO, IEF, or UUP must also be fresh; if either anchor or that minimum risk-factor coverage is missing, the result is DATA_WAIT.
- QQQ/SOXX/IEF rising trends contribute positively. VIXY/USO/UUP rising trends contribute negatively. Every source must be that ETF's own completed bars; no index, future, spot-volatility, yield series, or FX pair is substituted.
- KIS is the primary quote source. The external fallback chain requests the same ticker only. Trend scoring uses complete five-minute candles; forming candles are excluded. Freshness and minimum history gates remain enforced.
- The completed-bar fingerprint includes all six ETF timestamps so any new ETF sample can trigger one new evaluation without rescoring duplicate samples.

### KOR

- KOSPI200 futures: **40 points**; Samsung Electronics: **20 points**; SK hynix: **20 points**; U.S. ETF context: **20 points**.
- The 20-point U.S. context group uses the same six-ETF trend mix as the USA scorer: QQQ 30%, SOXX 30%, VIXY 12%, USO 8%, IEF 12%, and UUP 8% within that group. Raw U.S. semiconductor indexes, Nasdaq futures, spot VIX, yield series, and dollar index symbols are not inputs.
- Domestic KOSPI200 futures, Korean stock trends, investor flow, and USD/KRW remain domestic inputs. This ETF-only change applies to U.S. market context; it does not replace domestic futures with U.S. ETFs.
