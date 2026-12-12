# SnowBall 12.02.19

## Fixed
- KOR U.S. context collection no longer stops after a full 120-row KIS minute-chart page solely because the response omits the `tr_cont` header.
- Pagination now continues through the documented `NEXT=1`, `PINC=1`, and `KEYB` cursor contract when either KIS signals continuation or the page is full.
- The collector checks whether the required contiguous REGULAR-session run is already present before requesting another page.
- DAYMARKET rows remain tagged as DAY and are never relabeled as REGULAR.

## Regression coverage
- Added a test where the first 1-minute response contains 120 DAY rows, has no `tr_cont` response header, and the next page contains the prior U.S. REGULAR-session minute bars.
- Confirms successful fetch readiness requires the regular-session 1-minute and 5-minute runs in the same cycle.

## Version
- `server.py`: `VERSION = "12.02.19"`
- `decision_engine.py`: `VERSION = "12.02.19"`
- `forecast_engine.py`: `VERSION = "12.02.19"`

## Validation
- Source-level changes and regression test added.
- Live KIS response and the full test suite still need to be verified on the running environment; no live API result is claimed by this change.
