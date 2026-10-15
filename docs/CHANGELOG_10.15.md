# SnowBall Change Log — 10.15

## 10.15.05 — Manual AI price timestamp and direction clarity

- Added the KST timestamp when the SOXL/SOXS KIS current-price lookups finish.
- Labeled the Vertex BULLISH/BEARISH judgment explicitly as a forecast based on the analysis inputs around that price-lookup time.
- Clarified that the recorded timestamp is the API lookup time, not a guaranteed exchange execution/quote-generation timestamp.
- Avoided displaying a bare Naver hour such as `14` as if it were a complete publish timestamp; when an exact date/time is unavailable, the message says so.
- Trading direction and order logic are unchanged.

## 10.15.04 — Manual AI result summary with Naver briefing

- Simplified the manual `/ai` result to show only the current Quant direction when available, the Vertex AI judgment, key prices/targets, and the core reason.
- Appended the latest available Naver AI market briefing (title, publish time, and a shortened body) to the same Telegram result.
- Naver briefing retrieval is performed only during a manual `/ai` request; no periodic lookup or separate Telegram alert is added.
- Removed the separate `/ai` command-start notification so the command returns the analysis result only.
- The Quant direction and automatic order logic are unchanged. Naver and Vertex outputs are informational only.
- If the Naver API is unavailable, the result shows a short retrieval status rather than affecting trading.

## 10.15.03 — Stronger 1-minute pivot filtering

- Raised the default minimum amplitude for confirmed 1-minute pivots to **0.30% for KOR** and **0.40% for USA**, so smaller alternating pivots are filtered out.
- Raised same-type high/low structure-label change thresholds to **0.30% for KOR** and **0.40% for USA**.
- Kept the USA opposite-direction reversal threshold at **0.30%** and retained the existing left/right bar confirmation settings.
- This is a direct parameter change; it has **not** been validated by a new backtest. Results and signal delay should be monitored before relying on it for live automated trading.

## 10.15.01 — Opening warmup alert removal and USA whipsaw reduction

- Removed the forced BULLISH/BEARISH baseline alert that was emitted solely because the KOR/USA 10-minute opening warmup had ended.
- Kept opening-warmup internal market calculations running and preserved the order/session gates.
- After warmup, the unified Telegram trading alert is allowed only for a genuine direction change; same-direction baseline alerts are not emitted.
- Split the USA 1-minute opposite-direction reversal threshold from the same-type pivot-label threshold.
- Set the USA opposite-direction reversal threshold to **0.30%** for initial testing while retaining the **0.20%** same-type pivot-change threshold.
- Kept the existing USA regular-session confirmation of two completed 1-minute bars and the existing deep-reversal fast path unchanged.
- KOR structure and reversal thresholds remain unchanged.
- This parameter change is a test candidate, not a claimed optimal value; compare reversal count, signal delay, return, and drawdown against the previous setting before further tuning.
