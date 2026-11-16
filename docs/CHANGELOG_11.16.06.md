# Changelog — 11.16.06

## Telegram two-light semantics

- First light is the current confirmed EMA final direction.
- Second light is the next-state indicator:
  - EMA5/EMA20 golden-cross or bullish candidate: green.
  - EMA5/EMA20 dead-cross or bearish candidate: red.
  - Candidate strengthened/weakened/waiting: retain the candidate's bullish/bearish color.
  - Candidate expired/invalidated: return to the current active direction color.
  - CHoCH structure observation: yellow (observation only, not a direction switch).
- Telegram prefixing always keeps two lights for candidate lifecycle messages, including when both lights match.
- CHoCH structure observation adds a yellow second light while preserving the current EMA direction as the first light.
- Added regression coverage for opposite/same-direction candidates, cancelled candidates, and CHoCH observation.

## Version
- `server.py`: `VERSION = "11.16.06"`
- README current source version aligned to 11.16.06.
