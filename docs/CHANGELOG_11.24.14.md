# 11.24.14 — Remove ACCUMULATION WATCH icon explanation row

## Changes
- Removed only the redundant second Telegram line that explained the meaning of the two direction icons in ACCUMULATION WATCH.
- Kept both direction icons in the message title: current QUANT direction first, accumulation/distribution candidate direction second.
- Preserved all detection, interpretation, scoring, thresholds, confirmation counts, and observation-only behavior.

## Validation
- Added a regression test to verify the title direction icons remain and the explanatory line is absent.
- Verified `server.py` source version: `VERSION = "11.24.14"`.
