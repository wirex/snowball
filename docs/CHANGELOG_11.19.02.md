# Version 11.19.02 — Symmetric 3–5 bar EMA cross trend verification

## Change

- Added a symmetric KOR/USA observation-only validator for raw EMA5/EMA20 golden and dead crosses.
- After a raw cross, the validator monitors the next 3–5 distinct completed KIS 1-minute bars.
- A bullish cross is marked confirmed only when the close-to-close trend is rising, the net move is positive, at least 60% of observed one-minute moves are up, and the EMA5 short slope is positive. The bearish rule is symmetrical.
- A clear price trend against the raw cross rejects that candidate. Mixed or weak evidence continues to be watched through the fifth completed bar; if evidence remains inconclusive, the candidate expires as unconfirmed.
- Duplicate polling of a completed bar cannot advance the counter. A new opposite raw cross replaces the pending candidate.
- Diagnostics now distinguish `raw_cross20` from the separately verified result, so a mathematical EMA crossover is not mislabeled as a trend-confirmed golden/dead cross.

## Unchanged trading authority and safeguards

- Version 11.19.01's confirmed 20-bar swing high/low structure remains the only final direction and ETF-selection authority.
- The new EMA cross validator is observation-only. It does not modify `TREND_DIRECTION`, `FINAL_SIGNAL_DIRECTION`, ETF selection, order eligibility, trade sizing, AUTO/session rules, stops, or execution.
- Five-minute CHoCH/BOS management, verified single-position switching, manual-position protection, and daily risk controls are unchanged.

## Regression coverage

- Bullish and bearish cross confirmation is symmetric.
- Clear countertrend price action rejects the raw cross.
- Mixed early evidence can continue until the fifth bar.
- Inconclusive evidence expires without confirmation.
- Opposite-cross replacement and duplicate-bar idempotency are covered.
