# Version 11.20.06 — Rule-normalized EMA angle display

## Behavior

- Replace the misleading physical-looking decimal angle with a rule-normalized display angle.
- Map each active EMA20 percentage-slope threshold exactly to +/-3.00 degrees.
- Show 🟢 at or above +3 degrees, 🔴 at or below -3 degrees, and 🟡 between them.
- Apply the conversion separately to the existing 3-bar short EMA20 slope rule and the market-specific longer trend rule.
- Keep existing rule inputs unchanged: `EMA520_SLOPE_MIN_PCT`; KOR 0.02% over 15 bars; USA 0.05% over 20 bars.
- Log the original percentage threshold and bar window beside each normalized angle.
- This is display-only; trading decisions and order execution are unchanged.

## Validation

- Add tests proving each existing slope threshold maps exactly to +/-3 degrees.
- Test stronger/weaker slope scaling and the +/-3-degree traffic-light boundaries.

## Version

- `server.py`: `VERSION = "11.20.06"`
- `README.md`: 11.20.06
