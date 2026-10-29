# GainzAlgo → Snowball Main Signal Integration (10.29.14)

## Main behavior

- Default signal source is **GAINZALGO** (environment setting SNOWBALL_MAIN_SIGNAL_SOURCE=GAINZALGO).
- Snowball does not fall back to MA5/MA20 when a fresh GainzAlgo webhook signal is missing. New entries wait for a fresh, confirmed webhook.
- BUY maps to BULLISH; SELL maps to BEARISH.
- USA signal source chart: **SOXX**. Snowball chooses SOXL/SOXS.
- KOR signal source chart: **KRX:069500 (KODEX 200)**. Snowball chooses KODEX 200 / KODEX Inverse.
- The signal receiver does not place trades. The existing Snowball order flow handles signals, retaining /auto, session/time guards, risk/preflight checks, position confirmation, anti-duplicate behavior, stop-loss/exit monitoring, and order verification.
- **SNOWBALL_MAIN_SIGNAL_SOURCE=EMA520** is an explicit emergency rollback option; it is not the default.

## 1. Configure the Snowball process

Set these in the same service/shell environment that starts server.py:

~~~bash
SNOWBALL_MAIN_SIGNAL_SOURCE=GAINZALGO
SNOWBALL_GAINZALGO_WEBHOOK_ENABLED=1
SNOWBALL_GAINZALGO_WEBHOOK_SECRET=<same-random-secret-as-the-Pine-input>
SNOWBALL_GAINZALGO_WEBHOOK_HOST=127.0.0.1
SNOWBALL_GAINZALGO_WEBHOOK_PORT=8765
SNOWBALL_GAINZALGO_MAX_AGE_SECONDS=900
SNOWBALL_GAINZALGO_ALLOWED_SYMBOLS=SOXX,069500
SNOWBALL_GAINZALGO_ALLOWED_INTERVALS=1,3,5
~~~

Generate a long random secret locally:

~~~bash
python3 -c 'import secrets; print(secrets.token_hex(32))'
~~~

Enter the same value into the environment and the Pine indicator's **Snowball Webhook Secret** setting. Do not put the secret in GitHub, a public code paste, or a public URL.

Restart Snowball and verify the log shows [MAIN SIGNAL SOURCE] GAINZALGO and [GAINZALGO WEBHOOK] listening. The listener is disabled unless SNOWBALL_GAINZALGO_WEBHOOK_ENABLED=1 is explicitly set. When GainzAlgo is the main source and no fresh webhook arrives, Snowball intentionally blocks new signal-driven trades instead of reverting to EMA5/EMA20; existing positions and stop/exit monitoring remain active.

## 2. Public HTTPS is required

The listener binds to 127.0.0.1:8765. TradingView cannot reach a local-only address on your computer. Configure an HTTPS reverse proxy/tunnel with a valid public domain on port 443, forwarding:

- /webhook/gainzalgo → http://127.0.0.1:8765/webhook/gainzalgo
- /health → http://127.0.0.1:8765/health

Do not expose this plain-HTTP listener directly to the public internet. TradingView requires webhook alerts to use port 80 or 443 and the account must have two-factor authentication enabled. See [TradingView webhook requirements](https://www.tradingview.com/support/solutions/43000529348-how-to-configure-webhook-alerts/).

## 3. TradingView setup

1. Open GainzAlgo_Snowball_Webhook.pine in TradingView's Pine Editor and save/add the indicator.
2. For USA, use the **SOXX** chart. For KOR, use **KRX:069500 (KODEX 200)**. Do not use SOXL/SOXS as the direction chart; they are execution targets.
3. Use a 1-, 3-, or 5-minute chart. Only confirmed chart-bar BUY/SELL conditions are sent.
4. Set the indicator's **Snowball Webhook Secret** to the same random secret.
5. Create an alert with **Condition → this indicator → Any alert() function call**.
6. Enable **Webhook URL** and enter https://<your-public-domain>/webhook/gainzalgo.

The Pine script sends the JSON message itself. The webhook module accepts only SOXX/069500 sources, 1/3/5-minute intervals, confirmed bars, valid prices, fresh timestamps and an authenticated token. Duplicate events are ignored. The queue keeps the newest pending event per market to avoid executing delayed reversals in sequence.

## 4. First test and go-live checklist

- Ensure the TradingView alert log shows successful webhook delivery.
- Ensure Snowball logs [GAINZALGO WEBHOOK] and then [GAINZALGO MAIN].
- Confirm the normal Snowball [매매] alert shows the signal direction and selected target ETF.
- Confirm repeated delivery of the same bar event is ignored.
- First run with /auto off to confirm the signal and logging path. Then enable /auto only after checking order/position behavior.
- TradingView alerts and internet connectivity are external dependencies. If they stop, there is deliberately no MA5/MA20 fallback; monitor the webhook health/logs.

The receiver's BUY/SELL are interpreted as direction of the **source chart** (SOXX or KODEX 200), not as instructions to buy/sell that chart instrument. A SELL from SOXX means BEARISH and becomes a candidate to buy SOXS only through Snowball's existing guards; it does not immediately submit a broker order from the webhook thread.
