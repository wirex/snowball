# SnowBall 11.21.03 — separate EMA20 trend-persistence entry gate

## Changed

- Keep the published direction exclusively controlled by the existing completed 5-minute EMA20 angle and two-distinct-bar confirmation.
- Add a separate, symmetric trend-persistence classifier for bullish and bearish candidates:
  - EARLY: EMA angle improves across two completed 5-minute bars and at least one aligned close or matching HL/LH structure is present. Observation only; no new entry.
  - CONFIRMED: published direction matches the angle sign, two consecutive completed 5-minute closes remain on the correct side of EMA20, and matching HL/LH or an aligned 5-minute BOS breakout is confirmed. New entries allowed.
  - WHIPSAW_RISK: angle and published direction conflict without early support, or two completed closes are on the wrong side of EMA20 without supporting structure. New entries blocked.
  - WAIT: insufficient evidence. New entries blocked.
- Apply the persistence filter in the main Quant path and again inside execute_decision as a fail-safe.
- The persistence gate only blocks new entries. Existing position sells, verified switch exits, stop-loss, and independent risk exits remain available.
- Add Quant persistence diagnostics and a rate-limited log warning for WHIPSAW_RISK.

## Unchanged

- EMA20 period, five-completed-5-minute-bar slope lookback, angle formula, strict +/-2.5-degree direction band, and two-completed-5-minute-bar direction confirmation.
- BOS/CHoCH do not select or confirm the published direction; the 5-minute BOS observer only supplies HL/LH and aligned-breakout evidence for the separate entry-quality check.
- USA REGULAR same-date PREMARKET warm-up, session isolation, whipsaw daily limits, AUTO/session gates, sell-before-buy verification, manual-position protection, and stop-loss handling.

## Version

- server.py: VERSION = "11.21.03"
