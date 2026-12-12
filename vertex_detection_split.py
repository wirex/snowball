"""Independent USA Vertex direction engines plus an alternation coordinator.

The bullish engine owns only inverse-pivot-high history and can emit BULLISH.
The bearish engine owns only standard-pivot-low history and can emit BEARISH.
The coordinator is the only component allowed to publish a direction event and
enforces strict BULLISH -> BEARISH -> BULLISH alternation after the first event.
"""
from __future__ import annotations

from copy import deepcopy

from vertex_detection import confirmed_inverse_pivot_highs, confirmed_pivot_lows
from trade_signal_contract import make_strategy_signal

STRATEGY_ID = "VERTEX_DETECTION_V3"  # Keep the established trade-event contract.
BULLISH_ENGINE_ID = "VERTEX_BULLISH_ENGINE_V1"
BEARISH_ENGINE_ID = "VERTEX_BEARISH_ENGINE_V1"
COORDINATOR_ID = "VERTEX_DIRECTION_COORDINATOR_V1"

PIVOT_LEFT_BARS = 3   # Candidate plus three candles to its left = four-candle left side.
PIVOT_RIGHT_BARS = 3
MIN_PIVOT_REVERSAL_PCT = 0.30
MIN_DIRECTION_CHANGE_PCT = 0.30
MAX_PIVOT_HISTORY = 2000


def _number(value, default=None):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not (result == result and abs(result) != float("inf")):
        return default
    return result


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
    if not pivot:
        return ""
    return f"{int(pivot['timestamp'])}:{pivot['price']:.8f}"


def _merge_pivots(*collections):
    merged = {}
    for collection in collections:
        for raw in list(collection or []):
            pivot = _pivot_copy(raw)
            if not pivot:
                continue
            merged.setdefault(_pivot_identity(pivot), pivot)
    return sorted(
        merged.values(),
        key=lambda item: (item["timestamp"], item["price"]),
    )[-MAX_PIVOT_HISTORY:]


def _event_key(prefix, previous, latest):
    return f"{prefix}:{_pivot_identity(previous)}>{_pivot_identity(latest)}"


def _engine_state(raw, side):
    state = deepcopy(raw) if isinstance(raw, dict) else {}
    state["engine_id"] = (
        BULLISH_ENGINE_ID if side == "BULLISH" else BEARISH_ENGINE_ID
    )
    state["version"] = 1
    state["pivot_history"] = _merge_pivots(state.get("pivot_history"))
    state["last_pivot"] = _pivot_copy(state.get("last_pivot"))
    state["last_rapid_source_key"] = str(state.get("last_rapid_source_key") or "")
    return state


def _new_pivot_event(side, previous, latest, change_pct, trigger_type):
    if side == "BULLISH":
        engine_id = BULLISH_ENGINE_ID
        reason = (
            f"새 역피봇 고점 {latest['price']:.4f}이 이전 "
            f"{previous['price']:.4f}보다 {change_pct:+.4f}% 상승 "
            f"(최소 {MIN_DIRECTION_CHANGE_PCT:.2f}% 충족) — BULLISH"
        )
        key_prefix = "BULLISH_INVERSE_HIGH"
    else:
        engine_id = BEARISH_ENGINE_ID
        reason = (
            f"새 정피봇 저점 {latest['price']:.4f}이 이전 "
            f"{previous['price']:.4f}보다 {abs(change_pct):.4f}% 하락 "
            f"(최소 {MIN_DIRECTION_CHANGE_PCT:.2f}% 충족) — BEARISH"
        )
        key_prefix = "BEARISH_STANDARD_LOW"
    return {
        "engine_id": engine_id,
        "direction": side,
        "event_type": "CONFIRMED_PIVOT",
        "trigger_type": trigger_type,
        "timestamp": float(latest["timestamp"]),
        "previous_pivot": dict(previous),
        "latest_pivot": dict(latest),
        "change_pct": round(float(change_pct), 6),
        "signal_key": _event_key(key_prefix, previous, latest),
        "reason": reason,
    }


def _rapid_event(side, rapid_move, state, enabled):
    rapid = rapid_move if isinstance(rapid_move, dict) else {}
    direction = str(rapid.get("direction") or "").upper().strip()
    category = str(rapid.get("category") or "").upper().strip()
    source_key = str(rapid.get("source_key") or "").strip()
    if not (
        enabled
        and rapid.get("ready")
        and rapid.get("confirmed")
        and direction == side
        and category in ({"RAPID_UP"} if side == "BULLISH" else {"RAPID_DOWN"})
        and source_key
        and source_key != state.get("last_rapid_source_key")
    ):
        return None
    state["last_rapid_source_key"] = source_key
    timestamp = _number(rapid.get("timestamp"), 0.0) or 0.0
    horizon = int(_number(rapid.get("horizon_minutes"), 0.0) or 0)
    threshold = _number(rapid.get("threshold_pct"), 0.0) or 0.0
    move = _number(rapid.get("move_pct"), 0.0) or 0.0
    return {
        "engine_id": BULLISH_ENGINE_ID if side == "BULLISH" else BEARISH_ENGINE_ID,
        "direction": side,
        "event_type": "RAPID_MOVE",
        "trigger_type": "RAPID_MOVE_UP" if side == "BULLISH" else "RAPID_MOVE_DOWN",
        "timestamp": timestamp,
        "previous_pivot": None,
        "latest_pivot": None,
        "change_pct": move,
        "signal_key": f"{side}:RAPID:{source_key}",
        "horizon_minutes": horizon,
        "threshold_pct": threshold,
        "reason": (
            f"SOXL {horizon}분 급등 {move:+.2f}% (기준 +{threshold:.2f}%) — BULLISH"
            if side == "BULLISH"
            else f"SOXL {horizon}분 급락 {move:+.2f}% (기준 -{threshold:.2f}%) — BEARISH"
        ),
    }


def analyze_bullish_engine(
    candles, *, state=None, enabled=True, rapid_move=None,
):
    """Independent BULLISH-only engine; it never emits a BEARISH event."""
    next_state = _engine_state(state, "BULLISH")
    detected = confirmed_inverse_pivot_highs(
        candles,
        left_bars=PIVOT_LEFT_BARS,
        right_bars=PIVOT_RIGHT_BARS,
        min_reversal_pct=MIN_PIVOT_REVERSAL_PCT,
    )
    history = _merge_pivots(next_state["pivot_history"], detected)
    baseline = _pivot_copy(next_state.get("last_pivot"))
    candidates = []
    if baseline is None and len(history) >= 2:
        baseline = dict(history[-2])
        candidates = [dict(history[-1])]
    elif baseline is None and history:
        baseline = dict(history[-1])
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
    previous_for_latest = dict(baseline) if baseline else None
    for latest in candidates:
        previous = dict(baseline) if baseline else None
        baseline = dict(latest)
        if previous is None:
            continue
        change_pct = (latest["price"] / previous["price"] - 1.0) * 100.0
        if (
            enabled
            and latest["price"] > previous["price"]
            and change_pct >= MIN_DIRECTION_CHANGE_PCT - 1e-9
        ):
            event = _new_pivot_event(
                "BULLISH", previous, latest, change_pct,
                "HIGHER_INVERSE_PIVOT",
            )
        previous_for_latest = previous

    next_state["pivot_history"] = history
    next_state["last_pivot"] = dict(baseline) if baseline else None
    rapid_event = _rapid_event("BULLISH", rapid_move, next_state, bool(enabled))
    if rapid_event is not None:
        event = rapid_event

    latest = dict(baseline) if baseline else None
    previous = dict(previous_for_latest) if previous_for_latest else None
    return {
        "engine_id": BULLISH_ENGINE_ID,
        "direction": "BULLISH",
        "enabled": bool(enabled),
        "event": event,
        "state": next_state,
        "pivot_history": history,
        "previous_pivot": previous,
        "latest_pivot": latest,
        "observed_pivot_count": len(detected),
        "reason": (
            event["reason"] if event else
            "BULLISH 엔진 비활성 — 기준점만 갱신" if not enabled else
            "역피봇 고점 상승 조건 대기"
        ),
    }


def analyze_bearish_engine(
    candles, *, state=None, enabled=True, rapid_move=None,
):
    """Independent BEARISH-only engine; it never emits a BULLISH event."""
    next_state = _engine_state(state, "BEARISH")
    detected = confirmed_pivot_lows(
        candles,
        left_bars=PIVOT_LEFT_BARS,
        right_bars=PIVOT_RIGHT_BARS,
    )
    history = _merge_pivots(next_state["pivot_history"], detected)
    baseline = _pivot_copy(next_state.get("last_pivot"))
    candidates = []
    if baseline is None and len(history) >= 2:
        baseline = dict(history[-2])
        candidates = [dict(history[-1])]
    elif baseline is None and history:
        baseline = dict(history[-1])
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
    previous_for_latest = dict(baseline) if baseline else None
    for latest in candidates:
        previous = dict(baseline) if baseline else None
        baseline = dict(latest)
        if previous is None:
            continue
        change_pct = (latest["price"] / previous["price"] - 1.0) * 100.0
        if (
            enabled
            and latest["price"] < previous["price"]
            and abs(change_pct) >= MIN_DIRECTION_CHANGE_PCT - 1e-9
        ):
            event = _new_pivot_event(
                "BEARISH", previous, latest, change_pct,
                "LOWER_STANDARD_PIVOT_LOW",
            )
        previous_for_latest = previous

    next_state["pivot_history"] = history
    next_state["last_pivot"] = dict(baseline) if baseline else None
    rapid_event = _rapid_event("BEARISH", rapid_move, next_state, bool(enabled))
    if rapid_event is not None:
        event = rapid_event

    latest = dict(baseline) if baseline else None
    previous = dict(previous_for_latest) if previous_for_latest else None
    return {
        "engine_id": BEARISH_ENGINE_ID,
        "direction": "BEARISH",
        "enabled": bool(enabled),
        "event": event,
        "state": next_state,
        "pivot_history": history,
        "previous_pivot": previous,
        "latest_pivot": latest,
        "observed_pivot_count": len(detected),
        "reason": (
            event["reason"] if event else
            "BEARISH 엔진 비활성 — 기준점만 갱신" if not enabled else
            "정피봇 저점 하락 조건 대기"
        ),
    }


def default_coordinator_state(last_emitted_direction=""):
    last = str(last_emitted_direction or "").upper().strip()
    if last not in {"BULLISH", "BEARISH"}:
        last = ""
    return {
        "coordinator_id": COORDINATOR_ID,
        "version": 1,
        "last_emitted_direction": last,
        "next_allowed_direction": (
            "BEARISH" if last == "BULLISH" else
            "BULLISH" if last == "BEARISH" else "ANY"
        ),
        "last_signal_key": "",
        "sequence": 0,
    }


def coordinate_direction_signals(
    bullish_event, bearish_event, *, state=None,
    bullish_enabled=True, bearish_enabled=True,
):
    """Accept only the next alternating side; the engines never call each other."""
    current = (
        deepcopy(state) if isinstance(state, dict)
        else default_coordinator_state()
    )
    last = str(current.get("last_emitted_direction") or "").upper().strip()
    if last not in {"BULLISH", "BEARISH"}:
        last = ""
    expected = str(current.get("next_allowed_direction") or "").upper().strip()
    if expected not in {"ANY", "BULLISH", "BEARISH"}:
        expected = (
            "BEARISH" if last == "BULLISH" else
            "BULLISH" if last == "BEARISH" else "ANY"
        )

    candidates = []
    for side, event, enabled in (
        ("BULLISH", bullish_event, bool(bullish_enabled)),
        ("BEARISH", bearish_event, bool(bearish_enabled)),
    ):
        if (
            enabled and isinstance(event, dict)
            and str(event.get("direction") or "").upper().strip() == side
            and str(event.get("signal_key") or "").strip()
        ):
            candidates.append(dict(event))

    accepted = [
        event for event in candidates
        if expected == "ANY" or event["direction"] == expected
    ]
    accepted.sort(
        key=lambda item: (
            _number(item.get("timestamp"), 0.0) or 0.0,
            str(item.get("signal_key") or ""),
        )
    )
    chosen = None
    conflict = False
    if len(accepted) == 1:
        chosen = accepted[0]
    elif len(accepted) > 1:
        newest_ts = _number(accepted[-1].get("timestamp"), 0.0) or 0.0
        previous_ts = _number(accepted[-2].get("timestamp"), 0.0) or 0.0
        if newest_ts == previous_ts and accepted[-1]["direction"] != accepted[-2]["direction"]:
            conflict = True
        else:
            chosen = accepted[-1]

    previous_direction = last or "WAIT"
    if chosen is not None:
        direction = chosen["direction"]
        current.update({
            "coordinator_id": COORDINATOR_ID,
            "version": 1,
            "last_emitted_direction": direction,
            "next_allowed_direction": (
                "BEARISH" if direction == "BULLISH" else "BULLISH"
            ),
            "last_signal_key": str(chosen.get("signal_key") or ""),
            "sequence": int(_number(current.get("sequence"), 0) or 0) + 1,
        })
        reason = chosen["reason"]
        status = "SIGNAL_ACCEPTED"
    else:
        direction = last or "WAIT"
        if conflict:
            reason = "BULLISH·BEARISH 동시 확정 — 중간 제어 장치가 충돌 신호 보류"
            status = "CONFLICT_WAIT"
        elif candidates:
            received = ",".join(sorted({item["direction"] for item in candidates}))
            reason = (
                f"중간 제어 장치 대기 — 다음 허용 방향={expected}, "
                f"수신={received}, 불허 방향 신호는 전달하지 않음"
            )
            status = "ALTERNATION_WAIT"
        elif not bullish_enabled and not bearish_enabled:
            reason = "BULLISH·BEARISH 엔진 모두 비활성"
            status = "ENGINES_DISABLED"
        elif expected in {"BULLISH", "BEARISH"} and (
            (expected == "BULLISH" and not bullish_enabled)
            or (expected == "BEARISH" and not bearish_enabled)
        ):
            reason = f"다음 허용 방향={expected} 엔진이 비활성 — 해당 엔진 재활성 대기"
            status = "EXPECTED_ENGINE_DISABLED"
        else:
            reason = "새 피봇·급변 신호 대기"
            status = "WAIT"

    current["coordinator_id"] = COORDINATOR_ID
    current["version"] = 1
    current["last_emitted_direction"] = direction if direction in {"BULLISH", "BEARISH"} else last
    current["next_allowed_direction"] = (
        "BEARISH" if current["last_emitted_direction"] == "BULLISH" else
        "BULLISH" if current["last_emitted_direction"] == "BEARISH" else "ANY"
    )
    return {
        "state": current,
        "event": chosen,
        "direction": direction,
        "previous_direction": previous_direction,
        "direction_changed": bool(
            chosen is not None
            and previous_direction in {"BULLISH", "BEARISH"}
            and previous_direction != direction
        ),
        "status": status,
        "expected_direction": expected,
        "reason": reason,
        "conflict": conflict,
        "suppressed_directions": sorted({
            item["direction"] for item in candidates
            if expected != "ANY" and item["direction"] != expected
        }),
    }


def analyze_usa_vertex_detection_split(
    candles, *, soxl_price, source_key="",
    bullish_state=None, bearish_state=None, coordinator_state=None,
    bullish_enabled=True, bearish_enabled=True, rapid_move=None,
):
    """Run both isolated side engines, then let the coordinator publish one side."""
    bullish = analyze_bullish_engine(
        candles, state=bullish_state,
        enabled=bool(bullish_enabled), rapid_move=rapid_move,
    )
    bearish = analyze_bearish_engine(
        candles, state=bearish_state,
        enabled=bool(bearish_enabled), rapid_move=rapid_move,
    )
    coordinated = coordinate_direction_signals(
        bullish.get("event"), bearish.get("event"),
        state=coordinator_state,
        bullish_enabled=bool(bullish_enabled),
        bearish_enabled=bool(bearish_enabled),
    )

    direction = coordinated["direction"]
    previous_direction = coordinated["previous_direction"]
    chosen = coordinated["event"]
    entry_direction = str(chosen.get("direction") or "") if chosen else ""
    direction_changed = bool(coordinated["direction_changed"])
    if chosen:
        if chosen.get("event_type") == "CONFIRMED_PIVOT":
            pivot_label = "역피봇 고점" if entry_direction == "BULLISH" else "정피봇 저점"
            previous_pivot = chosen.get("previous_pivot")
            latest_pivot = chosen.get("latest_pivot")
            trigger_type = str(chosen.get("trigger_type") or "")
            reason = chosen["reason"]
        else:
            pivot_label = "급등" if entry_direction == "BULLISH" else "급락"
            previous_pivot = None
            latest_pivot = None
            trigger_type = str(chosen.get("trigger_type") or "RAPID_MOVE")
            reason = chosen["reason"]
    else:
        pivot_label = ""
        previous_pivot = None
        latest_pivot = None
        trigger_type = coordinated["status"]
        reason = coordinated["reason"]

    bullish_previous = bullish.get("previous_pivot")
    bullish_latest = bullish.get("latest_pivot")
    bearish_previous = bearish.get("previous_pivot")
    bearish_latest = bearish.get("latest_pivot")
    high_change_pct = (
        chosen.get("change_pct")
        if chosen and entry_direction == "BULLISH" else None
    )
    low_change_pct = (
        chosen.get("change_pct")
        if chosen and entry_direction == "BEARISH" else None
    )
    if direction == "BULLISH":
        display_previous, display_latest = bullish_previous, bullish_latest
    elif direction == "BEARISH":
        display_previous, display_latest = bearish_previous, bearish_latest
    else:
        display_previous, display_latest = None, None

    signal_key = str(chosen.get("signal_key") or "") if chosen else ""
    if not signal_key:
        signal_key = f"SOXL:1m:{source_key}:WAIT" if source_key else ""
    ticker = "SOXL" if entry_direction == "BULLISH" else "SOXS" if entry_direction == "BEARISH" else ""
    reason_code = (
        "VERTEX_BULLISH_RAPID_MOVE" if chosen and entry_direction == "BULLISH" and chosen.get("event_type") == "RAPID_MOVE"
        else "VERTEX_BEARISH_RAPID_MOVE" if chosen and entry_direction == "BEARISH" and chosen.get("event_type") == "RAPID_MOVE"
        else "VERTEX_BULLISH_HIGHER_INVERSE_PIVOT" if entry_direction == "BULLISH"
        else "VERTEX_BEARISH_LOWER_STANDARD_PIVOT_LOW" if entry_direction == "BEARISH"
        else ""
    )
    entry_reason = (
        ("새 역피봇 고점 상승 확인 — SOXL 매수" if entry_direction == "BULLISH" else "새 정피봇 저점 하락 확인 — SOXS 매수")
        if chosen and chosen.get("event_type") == "CONFIRMED_PIVOT"
        else reason + (" — SOXL 매수" if entry_direction == "BULLISH" else " — SOXS 매수")
        if chosen else ""
    )
    previous_pivot_high = (
        chosen.get("previous_pivot") if entry_direction == "BULLISH"
        else bullish_previous
    )
    latest_pivot_high = (
        chosen.get("latest_pivot") if entry_direction == "BULLISH"
        else bullish_latest
    )
    previous_pivot_low = (
        chosen.get("previous_pivot") if entry_direction == "BEARISH"
        else bearish_previous
    )
    latest_pivot_low = (
        chosen.get("latest_pivot") if entry_direction == "BEARISH"
        else bearish_latest
    )
    vertex = {
        "algorithm": "VERTEX_DIRECTION_SPLIT_V1",
        "timeframe": "1M_4L_3R",
        "ready": direction in {"BULLISH", "BEARISH"},
        "direction": direction,
        "previous_direction": previous_direction,
        "structure_pattern": (
            chosen.get("trigger_type") if chosen else coordinated["status"]
        ),
        "new_vertex": bool(chosen),
        "direction_changed": direction_changed,
        "bootstrap": False,
        "entry_direction": entry_direction,
        "trigger_type": trigger_type,
        "pivot_key": signal_key,
        "previous_pivot_high": dict(previous_pivot_high) if isinstance(previous_pivot_high, dict) else None,
        "latest_pivot_high": dict(latest_pivot_high) if isinstance(latest_pivot_high, dict) else None,
        "previous_pivot_low": dict(previous_pivot_low) if isinstance(previous_pivot_low, dict) else None,
        "latest_pivot_low": dict(latest_pivot_low) if isinstance(latest_pivot_low, dict) else None,
        "pivot_highs": [dict(item) for item in bullish.get("pivot_history", [])],
        "pivot_lows": [dict(item) for item in bearish.get("pivot_history", [])],
        "pivot_high_count": len(bullish.get("pivot_history", [])),
        "pivot_low_count": len(bearish.get("pivot_history", [])),
        "high_change_pct": high_change_pct,
        "low_change_pct": low_change_pct,
        "minimum_direction_change_pct": MIN_DIRECTION_CHANGE_PCT,
        "coordinator_status": coordinated["status"],
        "next_allowed_direction": coordinated["state"]["next_allowed_direction"],
        "source_engine": chosen.get("engine_id") if chosen else "",
        "event_type": chosen.get("event_type") if chosen else "",
        "event_pivot_label": pivot_label,
        "reason": reason,
        "diagnostic": (
            f"{COORDINATOR_ID} | next={coordinated['state']['next_allowed_direction']} "
            f"| accepted={entry_direction or '-'} | {BULLISH_ENGINE_ID}="
            f"{'ON' if bullish_enabled else 'OFF'} "
            f"| {BEARISH_ENGINE_ID}={'ON' if bearish_enabled else 'OFF'} "
            f"| pivot=4L/3R | min_change={MIN_DIRECTION_CHANGE_PCT:.2f}% "
            f"| rapid=1/2/3m"
        ),
    }
    trade_signal = make_strategy_signal(
        market="USA",
        strategy_id=STRATEGY_ID,
        source_key=source_key,
        status="READY" if direction in {"BULLISH", "BEARISH"} else "WAIT",
        entry={
            "direction": entry_direction,
            "ticker": ticker,
            "signal_key": signal_key if entry_direction else "",
            "reason_code": reason_code,
            "reason": entry_reason,
        },
        exit_by_direction={
            "BULLISH": {
                "triggered": bool(direction_changed and previous_direction == "BULLISH" and direction == "BEARISH"),
                "signal_direction": direction if direction_changed else "",
                "signal_key": signal_key,
                "reason_code": reason_code if direction_changed and direction == "BEARISH" else "",
                "reason": reason if direction_changed and direction == "BEARISH" else "",
            },
            "BEARISH": {
                "triggered": bool(direction_changed and previous_direction == "BEARISH" and direction == "BULLISH"),
                "signal_direction": direction if direction_changed else "",
                "signal_key": signal_key,
                "reason_code": reason_code if direction_changed and direction == "BULLISH" else "",
                "reason": reason if direction_changed and direction == "BULLISH" else "",
            },
        },
        evidence={
            "summary": f"SOXL independent BULLISH/BEARISH engines | {reason}",
            "observations": [{
                "symbol": "SOXL",
                "structure": vertex["structure_pattern"],
                "price": _number(soxl_price),
                "currency": "$",
                "previous_inverse_pivot": _number((previous_pivot_high or {}).get("price")),
                "latest_inverse_pivot": _number((latest_pivot_high or {}).get("price")),
                "previous_standard_pivot_low": _number((previous_pivot_low or {}).get("price")),
                "latest_standard_pivot_low": _number((latest_pivot_low or {}).get("price")),
            }],
            "confirmation": vertex["diagnostic"],
        },
        reason=reason,
    )
    return {
        "ready": direction in {"BULLISH", "BEARISH"},
        "market_direction": direction,
        "market_direction_reason": reason,
        "last_confirmed_direction": direction,
        "entry_direction": entry_direction,
        "exit_bullish_position": bool(direction_changed and previous_direction == "BULLISH" and direction == "BEARISH"),
        "exit_bearish_position": bool(direction_changed and previous_direction == "BEARISH" and direction == "BULLISH"),
        "setup_key": signal_key,
        "source_key": source_key,
        "vertex": vertex,
        "bullish_engine": {
            "engine_id": bullish["engine_id"],
            "enabled": bullish["enabled"],
            "event": bullish["event"],
            "state": bullish["state"],
            "reason": bullish["reason"],
        },
        "bearish_engine": {
            "engine_id": bearish["engine_id"],
            "enabled": bearish["enabled"],
            "event": bearish["event"],
            "state": bearish["state"],
            "reason": bearish["reason"],
        },
        "coordinator": {
            "state": coordinated["state"],
            "status": coordinated["status"],
            "expected_direction": coordinated["expected_direction"],
            "suppressed_directions": coordinated["suppressed_directions"],
            "reason": coordinated["reason"],
            "accepted_event": chosen,
        },
        "soxl": {
            "ready": direction in {"BULLISH", "BEARISH"},
            "structure_pattern": vertex["structure_pattern"],
            "reason": reason,
            "diagnostic": vertex["diagnostic"],
        },
        "reason": reason,
        "trade_signal": trade_signal,
    }
