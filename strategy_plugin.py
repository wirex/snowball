"""Single plug-in contract for SnowBall market-direction strategies.

The execution runtime owns brokers, positions, sessions, AUTO, order validation,
exits, and risk limits. A strategy module is pure analysis code and may only
return a normalized direction result.

To install a strategy later, add trading_strategy.py beside this module and
implement evaluate_strategy(market, bars_1m, bars_5m, context). No execution
or account code should be added to that module.
"""
from __future__ import annotations

import importlib
import math
from copy import deepcopy

VERSION = "1.01.03"
# 1.01.03: Remove disconnected legacy score and strategy modules; preserve BOS direction and execution safeguards.
ENGINE_ID = "STRATEGY_PLUGIN_V1"
STRATEGY_MODULE = "trading_strategy"
_ALLOWED_DIRECTIONS = {"BULLISH", "BEARISH", "WAIT"}
_ALLOWED_STATUSES = {"READY", "WAIT", "DATA_WAIT", "ERROR"}

_MODULE_CACHE = None
_MODULE_CACHE_LOADED = False
_MODULE_LOAD_ERROR = ""


def _load_strategy_module():
    global _MODULE_CACHE, _MODULE_CACHE_LOADED, _MODULE_LOAD_ERROR
    if _MODULE_CACHE_LOADED:
        return _MODULE_CACHE
    _MODULE_CACHE_LOADED = True
    try:
        _MODULE_CACHE = importlib.import_module(STRATEGY_MODULE)
    except ModuleNotFoundError as exc:
        if exc.name != STRATEGY_MODULE:
            _MODULE_LOAD_ERROR = f"STRATEGY_IMPORT_DEPENDENCY_MISSING:{exc.name}"
        else:
            _MODULE_LOAD_ERROR = "NO_STRATEGY_REGISTERED"
        _MODULE_CACHE = None
    except Exception as exc:
        _MODULE_LOAD_ERROR = f"STRATEGY_IMPORT_ERROR:{type(exc).__name__}"
        _MODULE_CACHE = None
    return _MODULE_CACHE


def strategy_is_registered() -> bool:
    module = _load_strategy_module()
    return bool(module is not None and callable(getattr(module, "evaluate_strategy", None)))


def _latest_timestamp(rows) -> float:
    if not isinstance(rows, list):
        return 0.0
    for row in reversed(rows):
        if not isinstance(row, dict):
            continue
        try:
            stamp = float(row.get("timestamp") or 0.0)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(stamp) and stamp > 0:
            return stamp
    return 0.0


def _base_result(market, bars_1m, bars_5m, state, reason, status="WAIT"):
    mode = str(market or "").upper().strip()
    latest_ts = _latest_timestamp(bars_1m)
    source_key = f"{mode}:{ENGINE_ID}:1m:{int(latest_ts)}" if latest_ts > 0 else ""
    return {
        "engine_id": ENGINE_ID,
        "version": VERSION,
        "strategy_id": ENGINE_ID,
        "market": mode,
        "symbol": "069500" if mode == "KOR" else "SOXL" if mode == "USA" else "",
        "status": status,
        "direction": "WAIT",
        "candidate_direction": "WAIT",
        "previous_direction": "WAIT",
        "event": False,
        "signal_event": False,
        "entry_allowed": False,
        "trade_cycle_event": False,
        "selected_pattern": "NO_STRATEGY_REGISTERED",
        "reason": str(reason or "NO_STRATEGY_REGISTERED")[:320],
        "source_key": source_key,
        "latest_1m_timestamp": latest_ts,
        "fresh_1m_bar_count": len(bars_1m) if isinstance(bars_1m, list) else 0,
        "fresh_5m_bar_count": len(bars_5m) if isinstance(bars_5m, list) else 0,
        "patterns": [],
        "state": deepcopy(state) if isinstance(state, dict) else {},
        "observer_only": False,
        "orders_allowed": False,
        "broker_order_submitted": False,
    }


def evaluate_strategy_plugin(
    mode,
    bars_1m,
    bars_5m=None,
    *,
    now_ts=None,
    state=None,
    session_date=None,
    **context,
):
    """Evaluate the optional strategy; default to WAIT when none is registered."""
    market = str(mode or "").upper().strip()
    safe_1m = [dict(row) for row in bars_1m if isinstance(row, dict)] if isinstance(bars_1m, list) else []
    safe_5m = [dict(row) for row in bars_5m if isinstance(row, dict)] if isinstance(bars_5m, list) else []
    current_state = deepcopy(state) if isinstance(state, dict) else {}
    module = _load_strategy_module()
    evaluator = getattr(module, "evaluate_strategy", None) if module is not None else None
    if not callable(evaluator):
        reason = _MODULE_LOAD_ERROR or "NO_STRATEGY_REGISTERED"
        status = "DATA_WAIT" if not safe_1m else "WAIT"
        return _base_result(market, safe_1m, safe_5m, current_state, reason, status)

    strategy_context = {
        "now_ts": now_ts,
        "session_date": session_date,
        **deepcopy(context),
        "state": current_state,
    }
    try:
        raw = evaluator(market, safe_1m, safe_5m, strategy_context)
    except Exception as exc:
        return _base_result(
            market, safe_1m, safe_5m, current_state,
            f"STRATEGY_EVALUATION_ERROR:{type(exc).__name__}",
            "ERROR",
        )
    if not isinstance(raw, dict):
        return _base_result(
            market, safe_1m, safe_5m, current_state,
            "STRATEGY_RESULT_INVALID:EXPECTED_DICT",
            "ERROR",
        )

    status = str(raw.get("status") or "WAIT").upper().strip()
    if status not in _ALLOWED_STATUSES:
        status = "ERROR"
    candidate = str(raw.get("candidate_direction") or raw.get("direction") or "WAIT").upper().strip()
    direction = str(raw.get("direction") or "WAIT").upper().strip()
    if candidate not in _ALLOWED_DIRECTIONS:
        candidate = "WAIT"
    if direction not in _ALLOWED_DIRECTIONS:
        direction = "WAIT"
        status = "ERROR"
    if status != "READY" or direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
    if candidate not in {"BULLISH", "BEARISH"}:
        candidate = "WAIT"

    event = bool(
        raw.get("signal_event", raw.get("event", False))
        and direction in {"BULLISH", "BEARISH"}
        and candidate == direction
        and status == "READY"
    )
    base = _base_result(market, safe_1m, safe_5m, current_state, raw.get("reason") or "전략 결과", status)
    result = {
        **base,
        "version": str(getattr(module, "VERSION", VERSION)),
        "direction": direction,
        "candidate_direction": candidate,
        "previous_direction": str(raw.get("previous_direction") or "WAIT").upper(),
        "event": event,
        "signal_event": event,
        "entry_allowed": bool(event and raw.get("entry_allowed", False)),
        "trade_cycle_event": bool(event and raw.get("trade_cycle_event", False)),
        "trade_cycle_kind": str(raw.get("trade_cycle_kind") or "")[:32],
        "trade_cycle_slot": (
            int(raw.get("trade_cycle_slot"))
            if raw.get("trade_cycle_slot") in (1, 2, 3) else None
        ),
        "selected_pattern": str(raw.get("selected_pattern") or ENGINE_ID)[:80],
        "symbol": str(raw.get("symbol") or base.get("symbol") or "")[:16],
        "rapid_move": (
            deepcopy(raw.get("rapid_move"))
            if isinstance(raw.get("rapid_move"), dict) else {}
        ),
        "reason": str(raw.get("reason") or "전략 결과")[:320],
        "source_key": str(raw.get("source_key") or base["source_key"]),
        "latest_1m_timestamp": (
            raw.get("latest_1m_timestamp")
            if isinstance(raw.get("latest_1m_timestamp"), (int, float))
            else base["latest_1m_timestamp"]
        ),
        "latest_3m_timestamp": (
            raw.get("latest_3m_timestamp")
            if isinstance(raw.get("latest_3m_timestamp"), (int, float))
            else None
        ),
        "score": raw.get("score") if isinstance(raw.get("score"), (int, float)) else None,
        "confidence": raw.get("confidence") if isinstance(raw.get("confidence"), (int, float)) else 0.0,
        "current_price": raw.get("current_price") if isinstance(raw.get("current_price"), (int, float)) else None,
        "patterns": raw.get("patterns") if isinstance(raw.get("patterns"), list) else [],
        "state": deepcopy(raw.get("state")) if isinstance(raw.get("state"), dict) else current_state,
        "diagnostics": deepcopy(raw.get("diagnostics")) if isinstance(raw.get("diagnostics"), dict) else {},
        "observer_only": False,
        "orders_allowed": False,
        "broker_order_submitted": False,
    }
    return result


def _reset_strategy_plugin_for_tests():
    global _MODULE_CACHE, _MODULE_CACHE_LOADED, _MODULE_LOAD_ERROR
    _MODULE_CACHE = None
    _MODULE_CACHE_LOADED = False
    _MODULE_LOAD_ERROR = ""
