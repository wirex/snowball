# SnowBall 12.03.13 — USA DAYMARKET core ETF trend warm-up

## DAYMARKET QQQ/SOXX trend continuity
- When the current DAY cycle has fewer than 10 completed 5-minute bars and its trend is not ready, use the same ETF's last completed NY REGULAR 5-minute trend from its per-symbol SQLite database as a temporary trend baseline.
- The previous REGULAR bars are analyzed independently; they are never concatenated with DAY candles or relabelled as DAY data.
- Current DAY 1-minute candles remain the only source for current DAY momentum.
- If no valid previous REGULAR trend is available, a real completed DAY 1-minute momentum signal may contribute its observed 30% share by itself. Its effective consensus weight is reduced accordingly.
- Once the current DAY trend reaches the normal 10-bar readiness gate, the current DAY trend automatically takes over.

## Integrity and safety
- QQQ and SOXX remain required USA core inputs. If neither a valid trend baseline nor current completed momentum exists, the result remains DATA_WAIT.
- No synthetic candles, external quote providers, exchange-route substitutions, or prior-cycle candle merging are introduced.
- PREMARKET, REGULAR, AFTER scoring, fixed factor weights, Telegram timing rules, and all order/session/holiday/risk/broker gates remain unchanged.

## Version
- server.py: `# Version: 12.03.13`
- decision_engine.py: `VERSION = "12.03.13"`
- forecast_engine.py: `VERSION = "12.03.13"`

## Regression coverage
- Verify previous REGULAR trend is read only from the same symbol's standard KIS exchange route.
- Verify DAY QQQ/SOXX uses the previous REGULAR trend plus current DAY momentum while warming up.
- Verify 1-minute momentum-only fallback has only 30% effective factor weight.
- Verify REGULAR does not use the DAY-only fallback.
