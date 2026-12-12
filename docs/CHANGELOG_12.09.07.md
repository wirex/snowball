# SnowBall 12.09.07 — KOR crash-risk early warning

## Purpose
- Add a KOR-only early-warning layer that can identify elevated downside risk while the standard Decision Engine remains BULLISH or NEUTRAL.
- Keep the warning informational only. It does not modify the baseline direction score, two-sample trade confirmation, AUTO state, KIS order routing, holdings, position exits, sizing, or risk controls.
- Use existing KIS futures, Samsung, SK hynix, U.S. ETF context, investor-flow history, and USD/KRW inputs. No additional market-data provider request or Gemini call is added to the minute-by-minute KOR path.

## Risk signals and initial thresholds
- Fragile domestic advance: one domestic factor supplies at least 70% of positive domestic contribution, KOSPI200 futures or SK hynix does not confirm, and the U.S. market score is at or below -8.
- U.S. confirmation: fresh QQQ and SOXX context with a U.S. market score at or below -8.
- Foreign spot-flow deterioration: at least the larger of 200 units or 4% of prior net quantity over a valid 2–10 minute lookback.
- KOSPI200 futures downside: 1m <= -0.25%, 5m <= -0.45%, 15m <= -0.80%, or component score <= -15.
- Domestic large-cap breakdown: KOSPI200 component <= -10 with SK hynix <= -30, or Samsung and SK hynix both fall at least 0.30% over 1 minute.
- FX stress: USD/KRW rises at least 0.25% over 15 minutes while fresh.

## Alerts and safety
- WATCH >= 40, HIGH >= 65, CRITICAL >= 85; risk score capped at 100.
- Alert once per episode, with escalation alerts only. Clear an episode after three distinct fresh evaluations at risk score <= 25.
- Off-session, duplicate, stale-futures, or missing-required-input samples do not create alerts or count as recovery.
- The feature is a heuristic early warning, not a prediction guarantee. Thresholds require paper/shadow observation and later calibration.
- Source versions in `server.py`, `decision_engine.py`, and `forecast_engine.py` are aligned to `VERSION = "12.09.07"`; the isolated warning module uses the same version.
