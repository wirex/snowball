# SnowBall 12.06.01 — KOR crash-risk early warning

## Purpose
- Add a KOR-only, information-only crash-risk warning that can alert while the baseline KOR Decision Engine still reports BULLISH or NEUTRAL.
- Keep the warning separate from the production direction score, buy/sell confirmation, order router, position exit handling, AUTO/MANUAL controls, and all sizing/risk gates.
- Use the already-collected KIS completed 1-minute futures and large-cap snapshots, the existing U.S. ETF context, USD/KRW context, and recent KIS investor-flow history. No extra market-data API calls or Gemini request is added to the KOR minute path.

## Warning signals
- Fragile domestic advance: one domestic component accounts for at least 70% of positive domestic contribution, KOSPI200 futures or SK hynix does not confirm the move, and the U.S. market contribution is at or below -8.
- U.S. risk confirmation: the U.S. market contribution is at or below -8 while both QQQ and SOXX snapshots are fresh.
- Foreign spot-flow deterioration: current foreign spot net quantity deteriorates by at least the larger of 200 units or 4% of the prior net quantity versus a valid sample 2–10 minutes earlier.
- Fast KOSPI200 futures stress: 1m <= -0.25%, 5m <= -0.45%, 15m <= -0.80%, or the KOSPI200 component score <= -15.
- Domestic breakdown confirmation: KOSPI200 component <= -10 together with SK hynix <= -30, or both Samsung and SK hynix 1m returns <= -0.30%.
- FX stress: USD/KRW increases at least +0.25% over 15 minutes while the quote is fresh.

## Alert levels and anti-spam
- WATCH at risk score 40; HIGH at 65; CRITICAL at 85. The score is capped at 100.
- Send once when a risk episode begins, then only send again if the level escalates.
- Clear the active episode after three distinct fresh evaluated samples return to a risk score of 25 or lower; closed-session, duplicate, and stale-futures samples do not count as recovery.
- Ignore off-session snapshots, duplicate bars, missing KOSPI200 futures, and stale required inputs.
- The initial thresholds are conservative heuristic starting points and require paper/shadow observation and historical calibration. They are not a guarantee that every crash will be detected before prices fall.

## 2026-12-04 replay target
- The 13:48 KST log pattern (+10.09 BULLISH) is expected to trigger WATCH from concentrated Samsung-led positive domestic contribution, negative U.S. context, and worsening foreign spot net selling.
- The 13:50 KST breakdown pattern (-20.14 BEARISH) is expected to escalate to CRITICAL from KOSPI200 futures stress and domestic large-cap confirmation.

## Safety
- Telegram alert only. It does not place orders, sell holdings, change the baseline Decision Engine score, change two-sample confirmation, or modify any risk/order rule.
- No confirmed live KOSPI advance/decline breadth collector exists in the repository yet. This version does not fabricate breadth; it uses KOSPI200 futures, Samsung, SK hynix, U.S. context, investor flow, and FX as observable proxies.
- Runtime versions aligned: `server.py`, `decision_engine.py`, and `forecast_engine.py` use `VERSION = "12.06.01"`; the isolated warning module also uses `VERSION = "12.06.01"`.
