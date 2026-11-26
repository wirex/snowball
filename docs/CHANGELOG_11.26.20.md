# 11.26.20 — USA event blackout final-order gate

## Additional protection
- Recheck the built-in FOMC/CPI schedule plus Google Sheet custom event windows at the final KIS order boundary.
- Block every non-manual USA automatic BUY during a blackout, including BUY requests that may originate from non-ORB USA paths or when global PRE-FLIGHT is disabled.
- Preserve all SELL/exit orders and manual orders during blackout windows.
- Preflight also reports the USA event blackout as an explicit failed safety check.

## Version
- `server.py`: `VERSION = "11.26.20"`
