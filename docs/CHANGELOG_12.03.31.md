# 12.03.31 — AUTO robot direction light

- `/auto on` and `/at on` show the active direction light immediately after the robot icon.
- BULLISH = green, BEARISH = red, NEUTRAL = yellow, unconfirmed/unknown = white.
- `/auto off` keeps only the current direction light and removes the robot icon.
- The `/auto` status query follows the same ON/OFF display rule: `🤖🔴` when ON, `🔴` when OFF.
- Explicitly disables the generic Telegram header light for these command replies so the marker stays beside `🤖`.
- No scoring, order, position, or risk logic changed.
