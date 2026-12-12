"""BULLISH-only USA Vertex engine.

This module owns inverse-pivot-high detection and its own persisted history.
It does not import, inspect, or emit anything from the BEARISH engine.
"""
from __future__ import annotations

from copy import deepcopy

from vertex_detection import confirmed_inverse_pivot_highs

ENGINE_ID = "VERTEX_BULLISH_ENGINE_V1"
MIN_PIVOT_REVERSAL_PCT = 0.30
MIN_DIRECTION_CHANGE_PCT = 0.30
MAX_PIVOT_HISTORY = 2000


def _number(value, default=None):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if result == result and abs(result) != float("inf") else default


def _pivot_copy(value):
    if not isinstance(value, dict):
        return None
    timestamp = _number(value.get("timestamp"))
    price = _number(value.get("price"))
    index = _number(value.get("index"), -1)
    if timestamp is None or price is None or price <= 0:
        return None
    return {
        "timestamp": float(timestamp),
        "price": float(price),
        "index": int(index if index is not None else -1),
    }


def _pivot_identity(value):
    pivot = _pivot_copy(value)
    return f"{int(pivot['timestamp'])}:{pivot['price']:.8f}" if pivot else ""


def _merge_pivots(*collections):
    merged = {}
    for collection in collections:
        for raw in list(collection or []):
            pivot = _pivot_copy(raw)
            if pivot:
                merged.setdefault(_pivot_identity(pivot), pivot)
    return sorted(
        merged.values(),
        key=lambda item: (item["timestamp"], item["price"]),
    )[-MAX_PIVOT_HISTORY:]


def _engine_state(raw):
    state = deepcopy(raw) if isinstance(raw, dict) else {}
    state["engine_id"] = ENGINE_ID
    state["version"] = 1
    state["inverse_pivot_history"] = _merge_pivots(
        state.get("inverse_pivot_history")
    )
    state["last_inverse_pivot_high"] = _pivot_copy(
        state.get("last_inverse_pivot_high")
    )
    state["previous_inverse_pivot_high"] = _pivot_copy(
        state.get("previous_inverse_pivot_high")
    )
    state["last_rapid_source_key"] = str(state.get("last_rapid_source_key") or "")
    return state


def _bullish_pivot_event(previous, latest, change_pct):
    return {
        "engine_id": ENGINE_ID,
        "direction": "BULLISH",
        "event_type": "CONFIRMED_PIVOT",
        "trigger_type": "HIGHER_INVERSE_PIVOT",
        "timestamp": float(latest["timestamp"]),
        "previous_pivot": dict(previous),
        "latest_pivot": dict(latest),
        "change_pct": round(float(change_pct), 6),
        "signal_key": (
            f"BULLISH_INVERSE_HIGH:{_pivot_identity(previous)}>"
            f"{_pivot_identity(latest)}"
        ),
        "reason": (
            f"새 역피봇 고점 {latest['price']:.4f}이 이전 "
            f"{previous['price']:.4f}보다 {change_pct:+.4f}% 상승 "
            f"(최소 {MIN_DIRECTION_CHANGE_PCT:.2f}% 충족) — BULLISH"
        ),
    }


def _bullish_rapid_event(rapid_move, state, enabled):
    rapid = rapid_move if isinstance(rapid_move, dict) else {}
    source_key = str(rapid.get("source_key") or "").strip()
    if not (
        rapid.get("ready") and rapid.get("confirmed")
        and str(rapid.get("direction") or "").upper().strip() == "BULLISH"
        and str(rapid.get("category") or "").upper().strip() == "RAPID_UP"
        and source_key and source_key != state.get("last_rapid_source_key")
    ):
        return None
    # Mark the rapid episode as observed even when this engine is disabled;
    # enabling it later must not replay an old price shock.
    state["last_rapid_source_key"] = source_key
    if not enabled:
        return None
    timestamp = _number(rapid.get("timestamp"), 0.0) or 0.0
    horizon = int(_number(rapid.get("horizon_minutes"), 0.0) or 0)
    threshold = _number(rapid.get("threshold_pct"), 0.0) or 0.0
    move = _number(rapid.get("move_pct"), 0.0) or 0.0
    return {
        "engine_id": ENGINE_ID,
        "direction": "BULLISH",
        "event_type": "RAPID_MOVE",
        "trigger_type": "RAPID_MOVE_UP",
        "timestamp": timestamp,
        "previous_pivot": None,
        "latest_pivot": None,
        "change_pct": move,
        "signal_key": f"BULLISH:RAPID:{source_key}",
        "horizon_minutes": horizon,
        "threshold_pct": threshold,
        "reason": (
            f"SOXL {horizon}분 급등 {move:+.2f}% "
            f"(기준 +{threshold:.2f}%) — BULLISH"
        ),
    }


def analyze_bullish_engine(
    candles, *, state=None, enabled=True, rapid_move=None,
    min_pivot_reversal_pct=MIN_PIVOT_REVERSAL_PCT,
):
    """Only higher confirmed inverse-pivot highs can produce BULLISH."""
    enabled = bool(enabled)
    next_state = _engine_state(state)
    if not enabled:
        previous = _pivot_copy(next_state.get("previous_inverse_pivot_high"))
        latest = _pivot_copy(next_state.get("last_inverse_pivot_high"))
        return {
            "engine_id": ENGINE_ID,
            "direction": "BULLISH",
            "enabled": False,
            "active": False,
            "event": None,
            "state": next_state,
            "pivot_history": list(next_state["inverse_pivot_history"]),
            "previous_pivot": previous,
            "latest_pivot": latest,
            "observed_pivot_count": 0,
            "reason": "BULLISH 엔진 비활성/대기 — BEARISH 차례에는 계산과 기준점 갱신을 중지",
        }
    configured_reversal = _number(
        min_pivot_reversal_pct, MIN_PIVOT_REVERSAL_PCT
    )
    if configured_reversal is None or not 0.05 <= configured_reversal <= 5.0:
        configured_reversal = MIN_PIVOT_REVERSAL_PCT
    detected = confirmed_inverse_pivot_highs(
        candles, left_bars=3, right_bars=3,
        min_reversal_pct=configured_reversal,
    )
    history = _merge_pivots(
        next_state["inverse_pivot_history"], detected
    )
    baseline = _pivot_copy(next_state.get("last_inverse_pivot_high"))
    previous_baseline = _pivot_copy(
        next_state.get("previous_inverse_pivot_high")
    )
    candidates = []
    if baseline is None and len(history) >= 2:
        baseline = dict(history[-2])
        candidates = [dict(history[-1])]
    elif baseline is None and history:
        baseline = dict(history[-1])
        previous_baseline = None
    elif baseline is not None:
        baseline_key = _pivot_identity(baseline)
        baseline_seen = False
        for pivot in history:
            if _pivot_identity(pivot) == baseline_key:
                baseline_seen = True
                continue
            if baseline_seen and pivot["timestamp"] > baseline["timestamp"]:
                candidates.append(dict(pivot))
        if not baseline_seen:
            candidates = [
                dict(pivot) for pivot in history
                if pivot["timestamp"] > baseline["timestamp"]
            ]

    event = None
    for latest in candidates:
        previous = dict(baseline) if baseline else None
        baseline = dict(latest)
        previous_baseline = dict(previous) if previous else None
        if previous is None:
            continue
        change_pct = (latest["price"] / previous["price"] - 1.0) * 100.0
        if (
            enabled and latest["price"] > previous["price"]
            and change_pct >= MIN_DIRECTION_CHANGE_PCT - 1e-9
        ):
            event = _bullish_pivot_event(previous, latest, change_pct)

    next_state["inverse_pivot_history"] = history
    next_state["previous_inverse_pivot_high"] = previous_baseline
    next_state["last_inverse_pivot_high"] = dict(baseline) if baseline else None
    rapid_event = _bullish_rapid_event(rapid_move, next_state, enabled)
    if rapid_event is not None:
        event = rapid_event

    return {
        "engine_id": ENGINE_ID,
        "direction": "BULLISH",
        "enabled": enabled,
        "event": event,
        "state": next_state,
        "pivot_history": history,
        "previous_pivot": dict(previous_baseline) if previous_baseline else None,
        "latest_pivot": dict(baseline) if baseline else None,
        "observed_pivot_count": len(detected),
        "min_pivot_reversal_pct": configured_reversal,
        "reason": (
            event["reason"] if event else
            "BULLISH 엔진 비활성 — 기준점만 갱신" if not enabled else
            "역피봇 고점 상승 조건 대기"
        ),
    }
