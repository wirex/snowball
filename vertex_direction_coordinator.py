"""Shared middle controller for independent KOR/USA BULLISH and BEARISH engines.

The controller receives two one-sided events and enforces strict alternation:
the first confirmed event may be either side; every following event must be
from the opposite engine. It alone creates the platform trade-signal contract.
"""
from __future__ import annotations

from copy import deepcopy

from trade_signal_contract import make_strategy_signal
from vertex_bullish_engine import (
    ENGINE_ID as BULLISH_ENGINE_ID,
    analyze_bullish_engine,
)
from vertex_bearish_engine import (
    ENGINE_ID as BEARISH_ENGINE_ID,
    analyze_bearish_engine,
)
from vertex_detection import MIN_VERTEX_INTERVAL_SEC

STRATEGY_ID = "VERTEX_DETECTION_V3"  # Keep the existing platform event contract.
COORDINATOR_ID = "VERTEX_DIRECTION_COORDINATOR_V1"
MIN_DIRECTION_CHANGE_PCT = 0.30


def _number(value, default=None):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if result == result and abs(result) != float("inf") else default


def default_coordinator_state(last_emitted_direction=""):
    last = str(last_emitted_direction or "").upper().strip()
    if last not in {"BULLISH", "BEARISH"}:
        last = ""
    return {
        "coordinator_id": COORDINATOR_ID,
        "version": 2,
        "last_emitted_direction": last,
        "next_allowed_direction": (
            "BEARISH" if last == "BULLISH" else
            "BULLISH" if last == "BEARISH" else "ANY"
        ),
        "last_signal_key": "",
        "last_confirmed_vertex_timestamp": None,
        "sequence": 0,
    }


def coordinate_direction_signals(
    bullish_event, bearish_event, *, state=None,
    bullish_enabled=True, bearish_enabled=True,
):
    """Accept only the next alternating side; engines do not call each other."""
    current = (
        deepcopy(state) if isinstance(state, dict)
        else default_coordinator_state()
    )
    last = str(current.get("last_emitted_direction") or "").upper().strip()
    if last not in {"BULLISH", "BEARISH"}:
        last = ""
    # Derive the turn from the last accepted direction every time. This
    # prevents a stale or malformed saved next_allowed_direction from ever
    # permitting the same side twice in succession.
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

    interval_suppressed = False
    interval_reason = ""
    if chosen is not None and str(chosen.get("event_type") or "").upper() == "CONFIRMED_PIVOT":
        event_timestamp = _number(chosen.get("timestamp"))
        previous_vertex_timestamp = _number(
            current.get("last_confirmed_vertex_timestamp")
        )
        if event_timestamp is not None and previous_vertex_timestamp is not None:
            elapsed = event_timestamp - previous_vertex_timestamp
            if elapsed < MIN_VERTEX_INTERVAL_SEC:
                interval_suppressed = True
                interval_reason = (
                    "주요 버텍스 최소 간격 미충족 — "
                    f"이전 꼭지점 이후 {max(0.0, elapsed) / 60.0:.1f}분 경과, "
                    f"최소 {MIN_VERTEX_INTERVAL_SEC / 60.0:.0f}분 필요; "
                    "이번 후보는 매매 신호에서 제외"
                )
                chosen = None

    previous_direction = last or "WAIT"
    if chosen is not None:
        direction = chosen["direction"]
        current.update({
            "coordinator_id": COORDINATOR_ID,
            "version": 2,
            "last_emitted_direction": direction,
            "next_allowed_direction": (
                "BEARISH" if direction == "BULLISH" else "BULLISH"
            ),
            "last_signal_key": str(chosen.get("signal_key") or ""),
            "sequence": int(_number(current.get("sequence"), 0) or 0) + 1,
        })
        if (
            str(chosen.get("event_type") or "").upper() == "CONFIRMED_PIVOT"
            and event_timestamp is not None
        ):
            current["last_confirmed_vertex_timestamp"] = event_timestamp
        reason = chosen["reason"]
        status = "SIGNAL_ACCEPTED"
    else:
        direction = last or "WAIT"
        if conflict:
            reason = "BULLISH·BEARISH 동시 확정 — 중간 제어 장치가 충돌 신호 보류"
            status = "CONFLICT_WAIT"
        elif interval_suppressed:
            reason = interval_reason
            status = "VERTEX_INTERVAL_WAIT"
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
    current["version"] = 2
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
        "interval_suppressed": interval_suppressed,
        "minimum_vertex_interval_sec": MIN_VERTEX_INTERVAL_SEC,
        "suppressed_directions": sorted({
            item["direction"] for item in candidates
            if expected != "ANY" and item["direction"] != expected
        }),
    }


def analyze_vertex_detection_split(
    candles, *, market, symbol, reference_price, long_ticker, inverse_ticker,
    currency, source_key="",
    bullish_state=None, bearish_state=None, coordinator_state=None,
    bullish_enabled=True, bearish_enabled=True,
    min_pivot_reversal_pct=0.30,
):
    """Run only the side whose turn the coordinator expects; the other engine is paused."""
    saved_coordinator = (
        deepcopy(coordinator_state) if isinstance(coordinator_state, dict)
        else default_coordinator_state()
    )
    # Migrate legacy coordinator snapshots from the newest persisted high/low
    # pivot. This preserves the global five-minute spacing clock across restarts.
    if _number(saved_coordinator.get("last_confirmed_vertex_timestamp")) is None:
        persisted_pivot_timestamps = []
        for side_state, pivot_key in (
            (bullish_state, "last_inverse_pivot_high"),
            (bearish_state, "last_standard_pivot_low"),
        ):
            pivot_value = (
                side_state.get(pivot_key)
                if isinstance(side_state, dict) else None
            )
            pivot_timestamp = (
                _number(pivot_value.get("timestamp"))
                if isinstance(pivot_value, dict) else None
            )
            if pivot_timestamp is not None:
                persisted_pivot_timestamps.append(pivot_timestamp)
        if persisted_pivot_timestamps:
            saved_coordinator["last_confirmed_vertex_timestamp"] = max(
                persisted_pivot_timestamps
            )

    last_confirmed_vertex_timestamp = _number(
        saved_coordinator.get("last_confirmed_vertex_timestamp")
    )
    minimum_pivot_timestamp = (
        last_confirmed_vertex_timestamp + MIN_VERTEX_INTERVAL_SEC
        if last_confirmed_vertex_timestamp is not None else None
    )
    last_emitted = str(
        saved_coordinator.get("last_emitted_direction") or ""
    ).upper().strip()
    expected = (
        "BEARISH" if last_emitted == "BULLISH" else
        "BULLISH" if last_emitted == "BEARISH" else "ANY"
    )

    # First signal: either configured side may establish the starting direction.
    # Thereafter, only the next side runs; the previous side is fully paused,
    # including its pivot calculations and state/baseline updates.
    bullish_active = bool(bullish_enabled) and expected in {"ANY", "BULLISH"}
    bearish_active = bool(bearish_enabled) and expected in {"ANY", "BEARISH"}

    bullish = analyze_bullish_engine(
        candles, state=bullish_state,
        enabled=bullish_active,
        min_pivot_reversal_pct=min_pivot_reversal_pct,
        minimum_pivot_timestamp=minimum_pivot_timestamp,
    )
    bearish = analyze_bearish_engine(
        candles, state=bearish_state,
        enabled=bearish_active,
        min_pivot_reversal_pct=min_pivot_reversal_pct,
        minimum_pivot_timestamp=minimum_pivot_timestamp,
    )
    bullish["configured_enabled"] = bool(bullish_enabled)
    bullish["active"] = bullish_active
    bearish["configured_enabled"] = bool(bearish_enabled)
    bearish["active"] = bearish_active

    coordinated = coordinate_direction_signals(
        bullish.get("event"), bearish.get("event"),
        state=saved_coordinator,
        bullish_enabled=bullish_active,
        bearish_enabled=bearish_active,
    )
    coordinated_state = coordinated.get("state")
    if isinstance(coordinated_state, dict):
        eligible_vertex_timestamps = [
            _number(bullish.get("last_eligible_pivot_timestamp")),
            _number(bearish.get("last_eligible_pivot_timestamp")),
        ]
        eligible_vertex_timestamps = [
            stamp for stamp in eligible_vertex_timestamps if stamp is not None
        ]
        if eligible_vertex_timestamps:
            latest_eligible_vertex = max(eligible_vertex_timestamps)
            existing_vertex_timestamp = _number(
                coordinated_state.get("last_confirmed_vertex_timestamp")
            )
            if (
                existing_vertex_timestamp is None
                or latest_eligible_vertex > existing_vertex_timestamp
            ):
                coordinated_state["last_confirmed_vertex_timestamp"] = (
                    latest_eligible_vertex
                )

    direction = coordinated["direction"]
    previous_direction = coordinated["previous_direction"]
    chosen = coordinated["event"]
    entry_direction = str(chosen.get("direction") or "") if chosen else ""
    direction_changed = bool(coordinated["direction_changed"])
    if chosen:
        pivot_label = "역피봇 고점" if entry_direction == "BULLISH" else "정피봇 저점"
        trigger_type = str(chosen.get("trigger_type") or "CONFIRMED_PIVOT")
        reason = chosen["reason"]
    else:
        pivot_label = ""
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
    signal_key = str(chosen.get("signal_key") or "") if chosen else ""
    if not signal_key:
        signal_key = f"{str(symbol).upper().strip()}:1m:{source_key}:WAIT" if source_key else ""
    ticker = long_ticker if entry_direction == "BULLISH" else inverse_ticker if entry_direction == "BEARISH" else ""
    reason_code = (
        "VERTEX_BULLISH_HIGHER_INVERSE_PIVOT" if entry_direction == "BULLISH"
        else "VERTEX_BEARISH_LOWER_STANDARD_PIVOT_LOW" if entry_direction == "BEARISH"
        else ""
    )
    entry_reason = (
        (f"새 역피봇 고점 상승 확인 — {symbol} 기준 {long_ticker} 매수" if entry_direction == "BULLISH" else f"새 정피봇 저점 하락 확인 — {symbol} 기준 {inverse_ticker} 매수")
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
        "structure_pattern": chosen.get("trigger_type") if chosen else coordinated["status"],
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
        "minimum_vertex_interval_sec": MIN_VERTEX_INTERVAL_SEC,
        "coordinator_status": coordinated["status"],
        "next_allowed_direction": coordinated["state"]["next_allowed_direction"],
        "source_engine": chosen.get("engine_id") if chosen else "",
        "event_type": chosen.get("event_type") if chosen else "",
        "event_pivot_label": pivot_label,
        "reason": reason,
        "diagnostic": (
            f"{COORDINATOR_ID} | next={coordinated['state']['next_allowed_direction']} "
            f"| accepted={entry_direction or '-'} | {BULLISH_ENGINE_ID}="
            f"{'CONFIG_ON' if bullish_enabled else 'CONFIG_OFF'}/"
            f"{'ACTIVE' if bullish_active else 'PAUSED'} "
            f"| {BEARISH_ENGINE_ID}="
            f"{'CONFIG_ON' if bearish_enabled else 'CONFIG_OFF'}/"
            f"{'ACTIVE' if bearish_active else 'PAUSED'} "
            f"| pivot=4L/3R | min_reversal={MIN_DIRECTION_CHANGE_PCT:.2f}% "
            f"| min_vertex_gap={MIN_VERTEX_INTERVAL_SEC / 60.0:.0f}m "
            f"| rapid=disabled"
        ),
    }
    trade_signal = make_strategy_signal(
        market=str(market or "USA").upper().strip(),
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
            "summary": f"{symbol} independent BULLISH/BEARISH engines | {reason}",
            "observations": [{
                "symbol": str(symbol).upper().strip(),
                "structure": vertex["structure_pattern"],
                "price": _number(reference_price),
                "currency": str(currency or "").strip(),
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
            "enabled": bullish["configured_enabled"],
            "active": bullish["active"],
            "event": bullish["event"],
            "state": bullish["state"],
            "reason": bullish["reason"],
        },
        "bearish_engine": {
            "engine_id": bearish["engine_id"],
            "enabled": bearish["configured_enabled"],
            "active": bearish["active"],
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
        "reference": {
            "symbol": str(symbol).upper().strip(),
            "ready": direction in {"BULLISH", "BEARISH"},
            "structure_pattern": vertex["structure_pattern"],
            "reason": reason,
            "diagnostic": vertex["diagnostic"],
        },
        "soxl": {
            "ready": direction in {"BULLISH", "BEARISH"},
            "structure_pattern": vertex["structure_pattern"],
            "reason": reason,
            "diagnostic": vertex["diagnostic"],
        } if str(market or "").upper().strip() == "USA" else None,
        "reason": reason,
        "trade_signal": trade_signal,
    }


def analyze_usa_vertex_detection_split(
    candles, *, soxl_price, source_key="",
    bullish_state=None, bearish_state=None, coordinator_state=None,
    bullish_enabled=True, bearish_enabled=True,
    min_pivot_reversal_pct=0.30,
):
    """Backward-compatible USA wrapper for the shared V3 split engines."""
    return analyze_vertex_detection_split(
        candles, market="USA", symbol="SOXL", reference_price=soxl_price,
        long_ticker="SOXL", inverse_ticker="SOXS", currency="$",
        source_key=source_key, bullish_state=bullish_state,
        bearish_state=bearish_state, coordinator_state=coordinator_state,
        bullish_enabled=bullish_enabled, bearish_enabled=bearish_enabled,
        min_pivot_reversal_pct=min_pivot_reversal_pct,
    )


def analyze_kor_vertex_detection_split(
    candles, *, kodex200_price, source_key="",
    bullish_state=None, bearish_state=None, coordinator_state=None,
    bullish_enabled=True, bearish_enabled=True,
    min_pivot_reversal_pct=0.30,
):
    """KOR wrapper: use KODEX 200 candles and route signals to 069500/114800."""
    return analyze_vertex_detection_split(
        candles, market="KOR", symbol="069500", reference_price=kodex200_price,
        long_ticker="069500", inverse_ticker="114800", currency="KRW",
        source_key=source_key, bullish_state=bullish_state,
        bearish_state=bearish_state, coordinator_state=coordinator_state,
        bullish_enabled=bullish_enabled, bearish_enabled=bearish_enabled,
        min_pivot_reversal_pct=min_pivot_reversal_pct,
    )
