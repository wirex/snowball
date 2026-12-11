# 12.11.28 — SOXL 1-minute traffic-light diagnostics

- Add a close-to-close traffic-light indicator to every row in the seven most recent completed SOXL 1-minute candles.
- 🟢 means the close is higher than the preceding completed 1-minute close.
- 🔴 means the close is lower than the preceding completed 1-minute close.
- ⚪ means the close is unchanged.
- ⚫ means a comparison close is unavailable; this is not counted as a flat bar.
- Show aggregate traffic-light counts separately from candle-body counts (양봉/음봉/보합).
- Keep OHLC and percentage-change details unchanged.

Version verified in code: server.py VERSION = "12.11.28".
