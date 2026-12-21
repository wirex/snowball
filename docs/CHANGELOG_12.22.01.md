# SnowBall 12.22.01 — Single strategy plug-in only

## Direction and entry algorithms

- Disable the legacy KOR and USA direction/entry calculations from the active trading path: common pattern evaluation, USA PATTERN_DETECT, VERTEX, STR/PROB, RAPID direction override, six-ETF score/consensus direction, and ABCD strategy selection.
- Stop the USA 30-minute pattern observer and adaptive-weight scoring worker.
- Add strategy_plugin.py as the single normalized strategy interface. A future strategy is supplied as one module, trading_strategy.py, implementing evaluate_strategy(market, bars_1m, bars_5m, context).
- With no strategy module registered, KOR and USA official direction return WAIT; no strategy entry event is authorized. Invalid plug-in output, import failures, and evaluation errors fail closed.
- Previous legacy direction snapshots are not restored as current startup directions when no strategy is registered.

## Preserved infrastructure and safety

- Preserve market-data collection and completed-bar freshness handling.
- Preserve manual Telegram trading commands and the existing AUTO state behavior.
- Preserve account and broker-position reconciliation, pending-order verification, SELL-to-verified-flat-before-BUY sequencing, and order execution infrastructure.
- Preserve session/order windows, stop-loss, position exits, flash-crash protections, daily risk controls, and all existing execution safeguards without changing their values.
- Preserve logs, Telegram delivery, Google Sheets publication, SQLite databases, credentials, and state files.
- Legacy strategy source modules remain present but disconnected from active direction/entry evaluation for compatibility. They are dormant and are not a second signal path.

## Deployment

- This change is prepared on a feature branch only.
- Minion-2 production process is not restarted or modified.
- Deploy only after a separate safe-maintenance verification of sessions, pending orders, broker balances, and positions.
