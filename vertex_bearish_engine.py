"""BEARISH-only USA Vertex engine.

This module owns standard-pivot-low detection and its own persisted history.
It does not import, inspect, or emit anything from the BULLISH engine.
"""
from __future__ import annotations

from copy import deepcopy

from vertex_detection import confirmed_pivot_lows
from vertex_detection import MIN_VERTEX_INTERVAL_SEC

ENGINE_ID = "VERTEX_BEARISH_ENGINE_V3"
MIN_DIRECTION_CHANGE_PCT = 0.20
MIN_PIVOT_REVERSAL_PCT = 0.25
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
    state["standard_pivot_low_history"] = _merge_pivots(
        state.get("standard_pivot_low_history")
    )
    state["last_standard_pivot_low"] = _pivot_copy(
        state.get("last_standard_pivot_low")
    )
    state["previous_standard_pivot_low"] = _pivot_copy(
        state.get("previous_standard_pivot_low")
    )
    state["last_rapid_source_key"] = str(state.get("last_rapid_source_key") or "")
    return state


def _bearish_pivot_event(previous, latest, change_pct, min_direction_change_pct=MIN_DIRECTION_CHANGE_PCT):
    return {
        "engine_id": ENGINE_ID,
        "direction": "BEARISH",
        "event_type": "CONFIRMED_PIVOT",
        "trigger_type": "LOWER_STANDARD_PIVOT_LOW",
        "timestamp": float(latest["timestamp"]),
        "previous_pivot": dict(previous),
        "latest_pivot": dict(latest),
        "change_pct": round(float(change_pct), 6),
        "signal_key": (
            f"BEARISH_STANDARD_LOW:{_pivot_identity(previous)}>"
            f"{_pivot_identity(latest)}"
        ),
        "reason": (
            f"새 정피봇 저점 {latest['price']:.4f}이 이전 "
            f"{previous['price']:.4f}보다 {abs(change_pct):.4f}% 하락 "
            f"(최소 {min_direction_change_pct:.2f}% 충족) — BEARISH"
        ),
    }


def _bearish_rapid_event(rapid_move, state, enabled):
    rapid = rapid_move if isinstance(rapid_move, dict) else {}
    source_key = str(rapid.get("source_key") or "").strip()
    if not (
        rapid.get("ready") and rapid.get("confirmed")
        and str(rapid.get("direction") or "").upper().strip() == "BEARISH"
        and str(rapid.get("category") or "").upper().strip() == "RAPID_DOWN"
        and source_key and source_key != state.get("last_rapid_source_key")
    ):
        return None
    if not enabled:
        return None
    state["last_rapid_source_key"] = source_key
    timestamp = _number(rapid.get("timestamp"), 0.0) or 0.0
    horizon = int(_number(rapid.get("horizon_minutes"), 0.0) or 0)
    threshold = _number(rapid.get("threshold_pct"), 0.0) or 0.0
    move = _number(rapid.get("move_pct"), 0.0) or 0.0
    return {
        "engine_id": ENGINE_ID,
        "direction": "BEARISH",
        "event_type": "RAPID_MOVE",
        "trigger_type": "RAPID_MOVE_DOWN",
        "timestamp": timestamp,
        "previous_pivot": None,
        "latest_pivot": None,
        "change_pct": move,
        "signal_key": f"BEARISH:RAPID:{source_key}",
        "horizon_minutes": horizon,
        "threshold_pct": threshold,
        "reason": (
            f"SOXL {horizon}분 급락 {move:+.2f}% "
            f"(기준 -{threshold:.2f}%) — BEARISH"
        ),
    }


def analyze_bearish_engine(
    candles, *, state=None, enabled=True, rapid_move=None,
    min_pivot_reversal_pct=MIN_PIVOT_REVERSAL_PCT,
    min_direction_change_pct=MIN_DIRECTION_CHANGE_PCT,
    minimum_pivot_timestamp=None,
):
    """Only lower confirmed standard-pivot lows can produce BEARISH."""
    enabled = bool(enabled)
    next_state = _engine_state(state)
    if not enabled:
        previous = _pivot_copy(next_state.get("previous_standard_pivot_low"))
        latest = _pivot_copy(next_state.get("last_standard_pivot_low"))
        return {
            "engine_id": ENGINE_ID,
            "direction": "BEARISH",
            "enabled": False,
            "active": False,
            "event": None,
            "state": next_state,
            "pivot_history": list(next_state["standard_pivot_low_history"]),
            "previous_pivot": previous,
            "latest_pivot": latest,
            "observed_pivot_count": 0,
            "reason": "BEARISH 엔진 설정 비활성 — 피봇 관측 및 신호 생성 중지",
        }
    configured_reversal = _number(
        min_pivot_reversal_pct, MIN_PIVOT_REVERSAL_PCT
    )
    if configured_reversal is None or not 0.05 <= configured_reversal <= 5.0:
        configured_reversal = MIN_PIVOT_REVERSAL_PCT
    configured_direction_change = _number(
        min_direction_change_pct, MIN_DIRECTION_CHANGE_PCT
    )
    if configured_direction_change is None or not 0.05 <= configured_direction_change <= 5.0:
        configured_direction_change = MIN_DIRECTION_CHANGE_PCT
    detected = confirmed_pivot_lows(
        candles, left_bars=3, right_bars=2,
        min_reversal_pct=configured_reversal,
    )
    history = _merge_pivots(
        next_state["standard_pivot_low_history"], detected
    )
    baseline = _pivot_copy(next_state.get("last_standard_pivot_low"))
    previous_baseline = _pivot_copy(
        next_state.get("previous_standard_pivot_low")
    )
    candidates = []
    initial_eligible_pivot_timestamp = None
    if baseline is None and history:
        initial_gap_timestamp = _number(minimum_pivot_timestamp)
        eligible_history = [
            dict(item) for item in history
            if initial_gap_timestamp is None
            or float(item["timestamp"]) >= initial_gap_timestamp
        ]
        if eligible_history:
            latest_pivot = eligible_history[-1]
            prior_pivots = [
                item for item in eligible_history[:-1]
                if latest_pivot["timestamp"] - item["timestamp"] >= MIN_VERTEX_INTERVAL_SEC
            ]
            if prior_pivots:
                baseline = dict(prior_pivots[-1])
                candidates = [dict(latest_pivot)]
            else:
                baseline = dict(latest_pivot)
                previous_baseline = None
            initial_eligible_pivot_timestamp = float(baseline["timestamp"])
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

    minimum_timestamp = _number(minimum_pivot_timestamp)
    if minimum_timestamp is None and baseline is not None:
        minimum_timestamp = baseline["timestamp"] + MIN_VERTEX_INTERVAL_SEC
    interval_filtered_count = 0
    last_eligible_pivot_timestamp = initial_eligible_pivot_timestamp
    event = None
    for latest in candidates:
        previous = dict(baseline) if baseline else None
        interval_eligible = (
            minimum_timestamp is None
            or latest["timestamp"] >= minimum_timestamp
        )
        if not interval_eligible:
            interval_filtered_count += 1
            continue
        baseline = dict(latest)
        previous_baseline = dict(previous) if previous else None
        last_eligible_pivot_timestamp = float(latest["timestamp"])
        if previous is None:
            continue
        change_pct = (latest["price"] / previous["price"] - 1.0) * 100.0
        direction_qualifies = (
            latest["price"] < previous["price"]
            and abs(change_pct) >= configured_direction_change - 1e-9
        )
        if enabled and direction_qualifies:
            event = _bearish_pivot_event(previous, latest, change_pct, configured_direction_change)

    next_state["standard_pivot_low_history"] = history
    next_state["previous_standard_pivot_low"] = previous_baseline
    next_state["last_standard_pivot_low"] = dict(baseline) if baseline else None
    rapid_event = _bearish_rapid_event(rapid_move, next_state, enabled)
    if rapid_event is not None:
        event = rapid_event

    return {
        "engine_id": ENGINE_ID,
        "direction": "BEARISH",
        "enabled": enabled,
        "event": event,
        "state": next_state,
        "pivot_history": history,
        "previous_pivot": dict(previous_baseline) if previous_baseline else None,
        "latest_pivot": dict(baseline) if baseline else None,
        "observed_pivot_count": len(detected),
        "minimum_interval_filtered_count": interval_filtered_count,
        "last_eligible_pivot_timestamp": (
            last_eligible_pivot_timestamp
            if last_eligible_pivot_timestamp is not None else None
        ),
        "min_pivot_reversal_pct": configured_reversal,
        "min_direction_change_pct": configured_direction_change,
        "reason": (
            event["reason"] if event else
            "BEARISH 엔진 비활성 — 기준점만 갱신" if not enabled else
            f"주요 버텍스 최소 3분 간격 미충족 — {interval_filtered_count}개 후보 제외"
            if interval_filtered_count else
            "정피봇 저점 하락 조건 대기"
        ),
    }
