# 11.30.06 — Unified trend-reversal warning language

## Telegram monitor category

- Rename the shared monitor category from `추세·급변동 경고` to `추세·급반전 경고`.
- Apply the category consistently to reversal-watch, rapid-move, CHoCH/BOS structure-observation, EMA-cross, and related trend-warning notifications.
- Preserve the detailed event names in each alert body (for example, `RAPID MOVE GUARD`, `CHoCH`, and `BOS`); only the shared category taxonomy changes.
- Normalize already-tagged legacy messages that still contain the former category label.

## USA early-warning wording

- Put the confirmed completed-bar trend first in the title and interpretation.
- Describe an opposing 60-second move as a short-term pullback during a bullish trend or a short-term rebound during a bearish trend.
- When the completed-bar trend is not confirmed, explicitly label the trend as pending rather than implying a reversal.
- State that 60-second movement alone does not change trend direction or submit BUY/SELL orders.

## Safety and validation scope

- Preserve existing alert thresholds, deduplication, observation-only status, Stochastic monitor-only behavior, BOS/CHoCH rules, EMA entry checks, session gates, and order execution logic.
- `telegram_direction_light.py` and `tests/test_telegram_direction_light.py` updated for the revised category, both early-warning directions, and legacy-label normalization.
- `server.py`: `VERSION = "11.30.06"`.
- Static source checks confirm the revised version string and all four trend-state message branches. Runtime unit tests were not executed in this repository session.
