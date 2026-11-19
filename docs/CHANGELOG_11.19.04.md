# Version 11.19.04 — Final direction window and observation safety

## Final direction
- The 40 completed 1-minute bar swing structure remains the only final direction and ETF-selection authority.
- A final pivot requires two completed bars to its right; a direction reversal still requires two distinct completed bars.

## 20-bar observation
- The 20-bar early watcher uses the same two-right-bar pivot confirmation as the 40-bar engine, but observes a shorter rolling window.
- It remains a warning only and cannot change final direction, ETF target, reversal counter, or order execution.
- Completed-5m 3-vote disagreement is observation-only and cannot delay or veto the 40-bar final direction.

## Version and tests
- Verified source VERSION and aligned the source banner/README.
- Updated integration assertions to check the 40-bar final authority and independent 20-bar observer.
