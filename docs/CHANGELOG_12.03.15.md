# SnowBall 12.03.15 — Confirmed NEUTRAL Telegram timing

## NEUTRAL score timing confirmation
- NEUTRAL Telegram timing now requires status READY/PARTIAL, a numeric total score, and at least 60% directional consensus.
- The first eligible NEUTRAL sample stores a baseline total score and emits no timing alert.
- A subsequent score movement creates a BUY candidate when it rises by at least 3.00 points, or a SELL candidate when it falls by at least 3.00 points.
- Confirm only after two consecutive score-to-score movements of at least 3.00 points in the same direction across distinct completed source samples.
- A movement smaller than 3.00 points resets the candidate. An opposite movement starts a new candidate in the opposite direction rather than confirming it.
- A low-confidence (<60%), unscoreable, invalid, duplicate, or non-NEUTRAL sample cannot advance confirmation; interrupted/invalid NEUTRAL samples reset the pending sequence.
- USA additionally requires both QQQ and SOXX core ETF effective scores to align with the candidate action: both positive for BUY and both negative for SELL. Mixed, missing, or opposing core scores reset the neutral candidate. A USA SELL timing alert is therefore blocked while both core ETF factor scores remain bullish.
- Confirmation text identifies both consecutive score movements.

## Unchanged behavior
- BULLISH and BEARISH Telegram timing still requires two distinct completed samples in the same direction.
- Duplicate source samples remain ignored.
- Telegram alerts remain independent of exchange sessions and worksheet order hours.
- Alerts do not place orders; /auto, worksheet time, session, holiday, risk, and broker execution gates are unchanged.
- No change to Decision Engine scoring, neutral position-exit confirmation, or actual order logic.

## Version
- server.py: `# Version: 12.03.15` and runtime `VERSION = "12.03.15"`
- decision_engine.py: `VERSION = "12.03.15"`
- forecast_engine.py: `VERSION = "12.03.15"`

## Regression coverage
- Previous score examples (+4.83 → -0.98 → +6.89 → +0.96) must not emit immediate SELL/BUY/SELL alerts.
- Two consecutive >=3-point movements in one direction confirm exactly one timing alert.
- 59% consensus resets the candidate; 60% is accepted.
- Sub-3-point score noise breaks the candidate run.
- Existing BULLISH/BEARISH two-sample confirmation remains intact.
