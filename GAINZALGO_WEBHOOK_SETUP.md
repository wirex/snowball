# GainzAlgo → Snowball Webhook (10.29.13)

## What this integration does

- Receives GainzAlgo BUY/SELL alerts sent by TradingView.
- Accepts only GAINZALGO, confirmed-bar signals for the configured SOXL / SOXS symbols and 1 / 3 / 5 minute intervals by default.
- Checks a shared secret, signal timestamp, price, allowlist, and duplicate key.
- Logs each accepted signal and sends a Telegram notification.
- **Does not submit broker orders or change Snowball Quant direction.** Keep this observation-only until real signals have been reviewed.

## 1. Configure the Snowball process

Set these environment variables in the same environment/service that starts `server.py`:

```bash
SNOWBALL_GAINZALGO_WEBHOOK_ENABLED=1
SNOWBALL_GAINZALGO_WEBHOOK_SECRET=<same-random-secret-as-the-Pine-input>
SNOWBALL_GAINZALGO_WEBHOOK_HOST=127.0.0.1
SNOWBALL_GAINZALGO_WEBHOOK_PORT=8765
SNOWBALL_GAINZALGO_MAX_AGE_SECONDS=900
SNOWBALL_GAINZALGO_ALLOWED_SYMBOLS=SOXL,SOXS
SNOWBALL_GAINZALGO_ALLOWED_INTERVALS=1,3,5
```

Generate a random secret locally (example command; copy its output into both the environment and the Pine input):

```bash
python3 -c 'import secrets; print(secrets.token_hex(32))'
```

The secret must be at least 24 characters. Do not commit it to GitHub or put it in a public script.

The receiver is disabled by default. Restart Snowball after setting the environment variables. Its startup log should show `[GAINZALGO WEBHOOK] listening`.

## 2. Expose the receiver over HTTPS

The Python receiver listens on localhost at port 8765 by default. **Do not expose this plain-HTTP listener directly to the public internet.** Configure an existing HTTPS reverse proxy on port 443 to forward the path `/webhook/gainzalgo` to `http://127.0.0.1:8765/webhook/gainzalgo`.

TradingView accepts webhook URLs on ports 80 and 443, requires two-factor authentication, and can cancel a request if the receiver takes more than three seconds to respond. The endpoint acknowledges a valid signal before sending Telegram asynchronously. See TradingView's official [webhook setup requirements](https://www.tradingview.com/support/solutions/43000529348-how-to-configure-webhook-alerts/).

After the proxy is configured, check `https://<your-domain>/health`. It should return JSON containing `"status":"ok"`. Do not use an unencrypted public HTTP URL.

## 3. Install the Pine Script and create one alert

1. Open the supplied `GainzAlgo_Snowball_Webhook.pine` in TradingView's Pine Editor, or copy its webhook additions into the exact GainzAlgo source you use.
2. Save and add the indicator to the chart. In its settings, set **Snowball Webhook Secret** to the same secret configured above.
3. Use a chart for `SOXL` or `SOXS` and a 1-, 3-, or 5-minute timeframe.
4. Create an alert. In **Condition**, select this indicator and **Any alert() function call**.
5. Enable **Webhook URL** and enter `https://<your-domain>/webhook/gainzalgo`.
6. The Pine code sends JSON only when the signal bar is confirmed and includes the ticker, signal, price, interval, bar time and shared secret.

You do not need to type a second message into TradingView's alert message box when using **Any alert() function call**; the Pine script generates it.

## 4. Validate before connecting orders

- Confirm the TradingView alert log shows a successful webhook delivery.
- Confirm the Snowball log records `[GAINZALGO WEBHOOK]`.
- Confirm Telegram labels it `GAINZALGO 외부신호 · 관찰 전용`.
- Send the same payload twice in a test to confirm the second event is reported as a duplicate.
- Leave `/auto` and the existing broker-order logic unchanged during this signal-validation phase.

A GainzAlgo SELL on the SOXS chart is not automatically equivalent to a BUY on SOXL: SELL can also mean closing the current chart instrument. This integration therefore preserves the literal signal and deliberately does not convert it into a reverse-ETF order. Automatic order mapping must be designed and tested separately against the strategy's position/exit rules.
