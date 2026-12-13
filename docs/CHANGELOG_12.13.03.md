# 12.13.03 — RAPID reversal confirmation before opposite-side entry

## RAPID reversal safety
- Keep the existing completed-SOXL-bar rapid thresholds unchanged: 1m ±1.00%, 2m ±1.25%, 3m ±1.50%.
- Both first-entry and opposite-direction RAPID signals become candidates, not immediate chase BUYs. A reversal candidate requests the existing-side SELL first.
- If an opposite ETF is already held, the candidate requests the existing-side SELL first. The candidate itself has no entry ticker and cannot submit an opposite BUY.
- Confirm every candidate only when the next completed 1-minute bar is contiguous (within 90 seconds) and its close continues by at least 0.10% in the candidate direction relative to the shock bar close.
- Only after confirmation does RAPID produce the normal directional BUY contract. If confirmation fails or the next bar is late/missing, cancel the candidate and do not buy the opposite ETF.
- RAPID retains first priority and holds STR out of the shock/candidate/confirmation sequence. After the candidate resolves, STR resumes as the normal trend-entry engine.
- AUTO1 OFF, switching AUTO1 OFF during a candidate, process restart, or market-cycle rollover prevents a candidate from becoming a delayed actionable order. Observation-only candidates are never promoted after AUTO1 is enabled.
- Existing KIS account reconciliation, pending-order, verified-flat-before-opposite-BUY, session, broker and risk protections remain in force.

## Version
- server.py: VERSION = "12.13.03"
- decision_engine.py: VERSION = "12.13.03"
- forecast_engine.py: VERSION = "12.13.03"
