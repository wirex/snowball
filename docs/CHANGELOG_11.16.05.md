# Changelog — 11.16.05

## EMA candidate traffic-light semantics

- First traffic light represents the currently active final direction (`final_direction`).
- Second traffic light represents the provisional next-direction candidate (`candidate_direction`).
- The candidate may still be invalidated or cancelled; it does not replace the active direction until the final direction engine confirms it.
- Examples:
  - Active bullish, bearish candidate: `🟢 🔴 [USA 하락 후보 강화]`
  - Active bearish, bullish candidate: `🔴 🟢 [USA 상승 후보 강화]`
  - Active and candidate bearish: `🔴 🔴 [USA 하락 후보 강화]`
- Added regression tests for same-direction, opposing-direction, and neutral-current cases.

## Version
- `server.py`: `VERSION = "11.16.05"`
- README current source version aligned to 11.16.05.
