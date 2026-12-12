# SnowBall 12.01.03 — avoid stock API calls for indices, futures and FX

## Changes
- Restrict Alpaca and Twelve Data stock endpoints to stock/ETF ticker syntax.
- Index symbols (for example ^SOX), futures symbols (NQ=F, CL=F), and FX symbols (DX-Y.NYB) skip stock-only provider calls and continue through the existing Yahoo path.
- Add regression tests to ensure these non-equity symbols do not consume Alpaca/Twelve Data requests.

## Preserved
- Databento remains first for IEF/VIXY only; Alpaca and Twelve Data remain fallbacks for equity/ETF symbols.
- Credentials continue to load from config.json via server CONFIG; environment variables take precedence.
- 49 contiguous completed 5-minute bars, 80% constituent coverage, 15 actual constituents, score weights and order guards are unchanged.

## Version
- server.py: VERSION = "12.01.03".
- decision_engine.py: VERSION = "12.01.03".
