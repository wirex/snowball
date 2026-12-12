# SnowBall 12.03.07 — Read order windows from Google SETTING worksheet

## Worksheet settings
The existing SETTING worksheet is the live source for the four KST order-window keys:

| Key | Example | Normalized KST |
|---|---:|---|
| REGULAR_TRADING_HOURS_OPEN_KOR | 1030 | 10:30 |
| REGULAR_TRADING_HOURS_CLOSE_KOR | 1520 | 15:20 |
| REGULAR_TRADING_HOURS_OPEN_USA | 2400 | 00:00 (midnight) |
| REGULAR_TRADING_HOURS_CLOSE_USA | 550.00 | 05:50 |

- Both existing vertical A/B key-value and horizontal SETTING layouts are supported by the existing reader.
- HHMM values are validated. 2400 is the spreadsheet alias for midnight; decimal-formatted numeric cells such as 550.00 normalize to 05:50.
- Blank, missing, or invalid entries do not overwrite the last valid setting.
- Order execution resolves the current windows from LIVE_CONFIG at order time, so a successful sheet sync takes effect without restarting the server.
- The KOR Decision Engine's entry/close boundary uses the same dynamic KOR window. Analysis and Telegram direction reporting remain active 24 hours.

## Current order windows
- KOR: KST 10:30 inclusive to 15:20 exclusive.
- USA: KST 00:00 inclusive to 05:50 exclusive.

## Execution safety
- The same allow-list remains non-bypassable for automatic/manual BUY and SELL, stops, and exits.
- Existing /auto, observation, exchange-session, holiday, risk, and broker verification guards remain unchanged.
- This change does not turn on automatic trading.

## Version
- server.py, decision_engine.py, forecast_engine.py: VERSION = "12.03.07".
