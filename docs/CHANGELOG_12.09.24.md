# SnowBall 12.09.24 — Export restart direction persistence helper

## Problem
The 12.09.23 restart restore added \`_market_regime_record_confirmed_direction()\`, but the runtime installer did not include it in the exported/rebound function list. Since \`_market_regime_publish_status()\` executes with the shared \`server.py\` namespace, it raised \`NameError\` before the USA direction flow could complete.

## Fix
- Add \`_market_regime_record_confirmed_direction\` to the function names rebound by \`install_market_regime_runtime()\`.
- Add an installer regression test verifying the helper is exported and its function globals point to the shared server namespace.
- Preserve the 12.09.23 saved-direction restore, one-shot startup delivery, worksheet logging, market selection, and duplicate-status ordering.

## Version
- \`server.py\`: \`VERSION = "12.09.24"\`
- \`decision_engine.py\`: \`VERSION = "12.09.24"\`
- \`forecast_engine.py\`: \`VERSION = "12.09.24"\`
- \`kor_crash_warning_runtime.py\`: \`VERSION = "12.09.24"\`

