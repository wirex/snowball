# SnowBall 11.30.44 — KIS-first USA Decision Engine data

## Implemented

- The USA Decision Engine now requests KIS native 5-minute OHLC candles first for SOXX and the dynamic SOXX equity basket. Each overseas-stock request asks for up to 120 five-minute bars.
- The collector attempts KIS overseas-index minute candles for SOX and VIX. Those observations are accepted only when the returned history can form at least 49 consecutive completed five-minute bars. A shorter history is rejected rather than weakening the four-hour structure test.
- Per-symbol fallback remains enabled. A KIS request that fails, returns an unsupported symbol, lacks enough history, or is stale is replaced by the existing Yahoo/StockData/FRED path where configured. KIS errors and source selection are included in Decision Engine diagnostics.
- Optional KIS overseas-futures minute-chart requests are wired for NQ and WTI. The futures endpoint requires a dated contract code and an exchange-local timestamp basis:
  - `KIS_USA_NQ_FUTURE_CODE`
  - `KIS_USA_NQ_FUTURE_EXCHANGE` (default `CME`)
  - `KIS_USA_NQ_FUTURE_TIMEZONE` (default `America/Chicago`)
  - `KIS_USA_WTI_FUTURE_CODE`
  - `KIS_USA_WTI_FUTURE_EXCHANGE` (required)
  - `KIS_USA_WTI_FUTURE_TIMEZONE` (required)
  Leave contract-code fields blank until the active contract is confirmed from the KIS overseas-futures master. The code does not guess or automatically roll a futures month, and it does not use a futures chart until the configured source timezone is explicit.
- KIS five-minute bars are scored as native five-minute OHLC; they are not expanded into synthetic one-minute bars. The source freshness gate includes the natural five-minute completion interval.
- U.S. early-close handling now treats Black Friday and weekday Christmas Eve as 13:00 ET sessions when deriving the regular-session close. This prevents after-hours bars from becoming the previous regular close.
- If VIX is fresh but VIX3M is missing or stale, the VIX state is `PARTIAL`, not `NORMAL`; stale term data cannot confirm a term-structure Risk-Off event.

## Still external or conditional

- US10Y, DXY, and VIX3M remain on the existing external provider path. A KIS intraday source identifier and usable response schema have not been confirmed for these exact instruments.
- VIX daily history used for SMA10 and Bollinger reference levels remains an external daily-history request.
- SOXX constituent weights continue to come from the official iShares holdings file; KIS supplies price bars, not the authoritative fund weights.
- KIS SOX/VIX index-minute support is attempted, but the public sample endpoint does not expose the same interval/count controls as the overseas-stock chart endpoint. If the response lacks four hours of contiguous completed bars, the engine deliberately falls back to the external feed.
- NQ/WTI KIS futures cannot become active until the current dated contract codes and exchange codes are supplied. There is no automatic continuous-contract mapping in this change.

## Runtime caveats

- A full USA KIS collection can request approximately 33 equity/index endpoints (SOXX, the constituent basket, SOX and VIX), plus up to two optional futures endpoints. The existing global KIS request throttle serializes requests; this can take noticeable time and should be monitored against the minute evaluation cadence.
- Real-time permissions, subscription entitlements, KIS API credentials, the actual account's symbol coverage, and the returned live payloads could not be verified from the repository-editing environment. The first runtime logs are the source of truth for which KIS symbols are usable on the user's account.
- Automatic orders remain controlled by the existing regular-session and `/auto on` gates; this data-source change does not change order permissions.

## Validation

- Added regression tests for native KIS five-minute trend scoring, Black Friday close selection, stale VIX3M handling, and KIS-first/per-symbol external fallback behavior.
- Source version is `VERSION = "11.30.44"` in both `server.py` and `decision_engine.py`.
- Live KIS integration and the GitHub Actions result must be checked after deployment; a repository edit alone does not prove that KIS account permissions or live market responses work.
