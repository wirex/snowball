# SnowBall 12.05.09 — hourly AI USA adaptive weights (Shadow Mode)
- To avoid a baseline-only warm-up deadlock, tied baseline/adaptive statistics are treated as inconclusive rather than proof against adaptation. After the evidence gate passes, the prompt may propose only a very small first exploratory shadow adjustment (max 1 percentage point per ETF and 2 points for blend/horizon weights).
- Gemini analysis instructions now compare baseline/adaptive results on matched forward-return samples, account for directional coverage and signed return, require a minimum evidence gate (5 market days, 100 resolved samples, 30 directional samples per method), retain the exact baseline when evidence is weak, and explain inverse/slow-context factor semantics without unsupported causal attribution.

## Purpose
Introduce a separate daily AI proposal process for USA factor weights without changing the production market-direction or order path.

## Hourly proposal
- Run ten hourly USA evaluations per U.S. trading date from KST 21:00 through 06:00 the following day: 21:00, 22:00, 23:00, 00:00, 01:00, 02:00, 03:00, 04:00, 05:00, and 06:00. Each time slot has a separate persistent SQLite record; the USA shadow scorer uses the latest valid hourly profile for that New York trading date. During warm-up, save the exact baseline in each slot without calling Gemini until there are at least 5 market days, 100 resolved samples, and 30 directional samples per method.
- Read recent completed KIS 1m and 5m bars for QQQ, SOXX, VIXY, USO, IEF, and UUP from the existing per-symbol SQLite stores.
- Ask Gemini for three related allocations: six ETF factor weights, completed-trend versus momentum weights, and 1m/5m/15m momentum horizon weights.
- Require each allocation section to total 100%.
- Limit each hourly ETF candidate to ±3 percentage points versus the fixed baseline. Limit each hourly trend/momentum and horizon candidate to ±5 percentage points; hourly candidates do not compound against the prior hour.
- Keep ETF, trend/momentum, and horizon bounds enforced locally. Invalid, incomplete, or non-finite AI output is rejected.

## Local persistence and shadow comparison
- Save each hourly proposal, model name, quantitative input context (including New York market date and KST slot number), validation status, and rationale in a separate adaptive_weights.sqlite3 slot record under SYS_DIR; existing pre-hourly daily records remain readable as a fallback.
- In parallel with the production USA result, compute a second score using that day's validated AI profile.
- Save paired baseline/adaptive scores and directions once per distinct completed SOXX 1m candle, avoiding duplicates when other ETF feeds refresh independently.
- Apply the same Decision Engine direction/confidence normalization to adaptive shadow scores. Label each sample using the first available completed SOXX 1m close at least 15 minutes after the sample time.
- Include baseline versus adaptive directional accuracy, directional coverage/NEUTRAL rate, and mean signed 15-minute SOXX return from the latest 20 market days in every eligible hourly AI request.

## Safety and rollout
- This release is Shadow Mode only. The AI profile is not passed to the production DecisionEngine, Telegram direction notifier, order router, or risk controls.
- The production baseline remains QQQ 25%, SOXX 35%, VIXY 15%, USO 5%, IEF 10%, UUP 10%; trend/momentum remains 60/40; momentum horizons remain 20/50/30.
- Missing API credentials, missing KIS history, AI errors, or validation errors leave the baseline scoring path unchanged.
- Gemini API keys are read from `config.json` in the order `GEMINI_API_KEY`, `GEMINI_API_KEY2`, and `GEMINI_API_KEY3`. The starting key rotates by hourly slot and U.S. market date; HTTP 401/403/429 errors fail over to the next key. Gemini quotas are project-scoped, not key-scoped, so multiple keys from one project share limits; rotation only provides separate quota when keys belong to different projects. `GOOGLE_API_KEY` and environment variables remain fallbacks. No key value is stored in SQLite or application logs.
- Review at least 10–20 U.S. market days of shadow results before considering any live activation in a later release.

## Version
- server.py: VERSION = "12.05.09"
- decision_engine.py: VERSION = "12.05.09"
- forecast_engine.py: VERSION = "12.05.09"
- adaptive_weight_runtime.py: VERSION = "12.05.09"
