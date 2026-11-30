# 11.30.15 — Decision Engine runtime modularization

## Decision path
- Route both KOR and USA scoring through the shared Decision Engine interface.
- Keep KOR and USA parameter profiles independent; retain the same output contract: direction, weight, score, decision, status, and reason.
- Evaluate only new completed one-minute source samples. Duplicate minute keys do not increment reversal confirmation.
- Keep the KOR flow/FX/Samsung/SK hynix and USA SOXX-constituent/macro score models as separate market-specific scoring inputs.

## Runtime decomposition
- Move the main data loop to runtime_loop.py.
- Move Telegram command handling to telegram_commands_runtime.py.
- Move KOR/USA market-regime state, sampling, and reversal routing to market_regime_runtime.py.
- Move KIS BUY/SELL submission, order decision, and order verification functions to order_execution_runtime.py without changing their safety gates.
- Move held-position completed 3-minute Bearish BOS exit management to position_exit_runtime.py.
- Add server_runtime_binding.py to bind extracted functions to the same server global state namespace so existing runtime state and safety gates stay shared.

## Remove retired code
- Remove unused server helpers verified to have no internal callers.
- Remove the retired SOXX ORB live execution/exit route, its SETTING parser, and active configuration defaults.
- Keep only the legacy ORB state read/reconciliation helpers needed to verify and migrate any existing live holding into the current BOS/EOD manager.
- Remove the unused fixed-time daily-entry helper; the Decision Engine is the only automatic direction/entry authority.

## Size and validation
- server.py decreased from 1,644,018 to 1,050,158 source characters (593,860 fewer, about 36.1%).
- Added regression coverage for the runtime function-global binding and module installers.
- No live KIS order was placed as part of this refactor. Runtime deployment and live-account validation remain separate.
