# SnowBall 12.05.13 — SETTING-controlled automatic buy allocation

## Changes
- Read `DECISION_ENGINE_KOR_ALLOC_PCT` and `DECISION_ENGINE_USA_ALLOC_PCT` from the Google Sheets `SETTING` worksheet.
- Keep the existing defaults at KOR 95% and USA 50% when the worksheet entries are blank or absent.
- Accept percentages from 0% through 100%; invalid or out-of-range values are rejected and the last valid runtime value is retained.
- A 0% allocation disables new automatic entries for that market by producing zero eligible order quantity.
- Use the configured percentages in the existing KOR/USA Decision Engine daily-entry sizing path; do not change market signals, session gates, risk checks, reserve-cash behavior, or position exits.
- Align runtime versions to `12.05.13`.

## SETTING keys
Add the following keys to the Google Sheets `SETTING` worksheet and set their values as percentages:
- `DECISION_ENGINE_KOR_ALLOC_PCT` — default `95`
- `DECISION_ENGINE_USA_ALLOC_PCT` — default `50`
