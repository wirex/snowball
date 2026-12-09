# SnowBall 12.09.13 — USA swing basis logger export

## Runtime fix
- Export `_market_regime_usa_swing_trade_basis_line` through `install_market_regime_runtime` into the shared `server.py` namespace.
- The rebound `_market_regime_usa_tick` calls this helper while composing the USA SOXX/VIXY status line. Without the export, runtime evaluation raises `NameError`.
- Add a regression test that verifies the installed shared namespace contains a callable helper and that it can format a BULLISH SOXX/VIXY line.
- No market direction, entry, exit, VIXY cache, order, session, or risk policy changes.