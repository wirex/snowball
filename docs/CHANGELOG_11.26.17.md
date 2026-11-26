# 11.26.17 — USA SOXX ORB 30M hardening

## Strategy
- NY regular-session SOXX is the sole direction and price-structure reference; only SOXL or SOXS are execution instruments.
- The first 30 regular-session minutes (09:30–10:00 ET) require all 30 completed one-minute bars. No new entries are permitted before the opening range is complete.
- The 15-minute SOXX EMA20/EMA50 regime, completed 5-minute opening-range breakout/retest/continuation, RVOL, ATR risk and session VWAP are used for entry and management. Existing-position exits continue to be evaluated even when a new-entry filter blocks entries.
- Three staged entries remain 30% / 40% / 30%; adds require a new 5-minute structure break, aligned regime, RVOL and VWAP.
- At +1.5R, 50% of the ETF holding is sold; the remainder is managed by an ATR trailing stop. A confirmed opposite 5-minute structure break, opposite 15-minute regime, or initial risk stop triggers full exit.
- Mandatory same-day flatten is 15:55 ET. New entries close at 15:15 ET. A 10-minute cooldown follows a full exit.
- Two initial risk-stop exits lock out new entries for the rest of that NY trading date. Existing exit protection remains active.

## Controls and operation
- USA_SOXX_ORB_ENABLED=TRUE
- USA_SOXX_ORB_MAX_ALLOC_PCT=50
- USA_SOXX_ORB_FORCE_EXIT_TIME=15:55
- USA_SOXX_ORB_STOP_LIMIT_PER_DAY=2
- USA_SOXX_ORB_EVENT_BLACKOUT_DATES: comma- or semicolon-separated NY exchange dates in YYYY-MM-DD or YYYYMMDD form; blocks new entries only.
- USA_SOXX_ORB_USE_SOX_CONFIRMATION=FALSE by default. Optional PHLX SOX confirmation uses a fresh cached SOX direction snapshot as a veto only; SOXX remains the direction source.
- USA_SOXX_ORB_ENTRY_COOLDOWN_MINUTES=10

## Safety and validation
- General automatic orders remain OFF at startup; live execution still requires /auto on. Existing KIS balance reconciliation, pending-order suppression, /b manual-position protection, daily account loss guard, and KOR strategy remain in place.
- Event blackout dates are explicitly configured in SETTING. This release does not autonomously discover future FOMC/CPI/NVDA earnings dates.
- Synthetic unit tests were added for event blackout, two-stop lockout, optional SOX confirmation, session reset, opening-range completeness, breakout/retest, stale data and exits.
- No live KIS fills or historical performance backtest are claimed by this source change.
- server.py: VERSION = 11.26.17