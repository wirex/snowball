# SnowBall 12.22.04

## Remove retired USA Vertex SETTING aliases

- Remove `USA_VERTEX_REVERSAL_PERCENT` and the deprecated `VERTEX_REVERSAL_PERCENT` alias from runtime defaults and SETTING worksheet parsing.
- Remove the legacy migration path that previously copied the old alias into the USA Vertex configuration.
- Remove the obsolete USA Vertex minimum-direction-change SETTING entry from the runtime default/parser. The retired USA Vertex path is not the official direction authority.
- Keep KOR Vertex settings untouched.
- Keep the file-only KOR/USA session lifecycle notices and the KOR trading-day session check.
- Keep the official USA `PIVOT_BREAKOUT_V1` strategy thresholds unchanged: LL rebound +0.7%, pivot-high breakout +0.4%, pivot-high drawdown -0.7%, and pivot confirmation reversal 0.5%.
- Align runtime modules and release tests to `12.22.04`.

## Safety

No broker order, AUTO mode, session window, open position, pending order, or risk limit behavior is changed by this cleanup.
