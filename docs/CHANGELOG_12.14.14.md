# 12.14.14 — Manual and automatic users receive the same ABCD signal transitions

## Official signal delivery
- Treat the canonical Market Regime ABCD `BULLISH`, `BEARISH`, and `WAIT` values as the trading signal for manual as well as automatic users. `/auto` controls order execution only; it does not gate signal calculation, Telegram delivery, or worksheet publication.
- Send Telegram notices whenever the canonical signal changes, including `BULLISH → WAIT`, `BEARISH → WAIT`, and `WAIT → BULLISH/BEARISH`. Send an initial WAIT notice when startup did not already send one. Deduplicate repeated WAIT states.
- Include a clear manual decision in WAIT notices: wait for a new directional entry; existing-position exit decisions remain independently managed. Directional notices show the market's mapped ETF.
- Explicitly allow Market Regime ABCD direction messages through the Telegram trade-only and inverse-ETF filters, including BEARISH and WAIT messages.
- A missing KIS bar/source key produces a minute-scoped DATA_WAIT key, so a data-loss transition can notify once instead of being silently discarded.

## Worksheet / signal parity
- Require a ready ABCD result and a real source bar before allowing a directional signal. The KOR worksheet row and outer Decision Engine therefore both fail closed to WAIT when the source key is absent.
- Keep TRADING column B as the canonical `final_trade_signal`, matching Telegram's signal state. Diagnostic candidate/regime details remain in SUMMARY.
- Startup WAIT sets the Telegram notification baseline, preventing a duplicate WAIT alert on the first evaluation.

## Validation
- Added regressions for manual signal flow with AUTO unset/OFF, BULLISH → WAIT → BEARISH notifications, repeated WAIT deduplication, initial WAIT, missing-feed WAIT, Telegram filter acceptance, and worksheet/canonical WAIT parity when source key is missing.
