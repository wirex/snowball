# 12.03.31 — AUTO robot direction light

- `/auto on` and `/at on` show the active direction light immediately after the robot icon.
- BULLISH = green, BEARISH = red, NEUTRAL = yellow, unconfirmed/unknown = white.
- `/auto off` shows the robot icon without a direction light.
- The `/auto` status query follows the same ON/OFF display rule.
- Explicitly disables the generic Telegram header light for these command replies so the marker stays beside `🤖`.
- No scoring, order, position, or risk logic changed.
