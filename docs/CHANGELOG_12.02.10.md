# SnowBall 12.02.10 — KIS authentication and KOR program-flow fixes

## Fixed
- KIS token diagnostics distinguish missing `URL_BASE` / `APP_KEY` / `APP_SECRET` configuration from an active 60-second token retry cooldown.
- Token issuance failures retain the sanitized KIS HTTP status, `msg_cd`, and `msg1` for actionable diagnostics. Configured APP KEY and APP SECRET values are redacted before logging.
- USA ETF collection errors now explain whether authentication settings are missing, AccessToken reissue is cooling down, or token acquisition remains unavailable; the six ETF inputs no longer receive an ambiguous generic credential message.
- The KOR `investor-program-trade-today` API request now sends both required query parameters: `EXCH_DIV_CLS_CODE=J` (KRX) and `MRKT_DIV_CLS_CODE=1` (KOSPI).

## Regression coverage
- Test missing-auth-configuration and active-token-cooldown diagnostics.
- Assert that the KOR program-flow request includes both mandatory exchange and market division fields.
- Assert that `server.py`, `decision_engine.py`, and `forecast_engine.py` declare the same source version.

## Version alignment
- `server.py`: `VERSION = "12.02.10"`
- `decision_engine.py`: `VERSION = "12.02.10"`
- `forecast_engine.py`: `VERSION = "12.02.10"`

## Validation
- Pending GitHub Actions.
- The KIS token service and live investor-program API are not called from automated tests; live behavior must be confirmed from the next runtime logs.
