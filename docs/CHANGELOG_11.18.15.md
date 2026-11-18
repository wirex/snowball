# SnowBall 11.18.15 — Same-direction signal deduplication

## Changed

- Added a persistent, per-market signal latch to the 240-bar primary-trend state.
- The first eligible EMA5/EMA20 return to the active primary direction may produce one same-side re-entry signal.
- Further EMA realignments in the same primary-trend phase are observation-only: they do not create repeated Telegram \`[매매]\` alerts, Google Sheets decision rows, or duplicate re-entry actions.
- A newly initialized primary direction or a confirmed 240-bar primary-direction switch resets the latch and allows one signal for the new regime.
- Existing saved primary-trend states without the latch are treated as already notified, preventing a code upgrade from replaying the current direction.

## Preserved

- 240-bar primary trend remains the sole ETF-side selector.
- Countertrend EMA movement remains pullback context and cannot switch SOXL/SOXS.
- 5-minute CHoCH remains warning-only; confirmed opposite BOS remains exit-only.
- Order routing, fill/balance verification, AUTO/session guards, stop-loss and risk controls are unchanged.

## Validation

- Added regression tests for first re-entry, repeated same-direction suppression, migration of existing state, and latch reset after a confirmed primary-direction change.
- Source version and README current version aligned to \`11.18.15\`.

## Version

- \`server.py\`: \`VERSION = "11.18.15"\`
