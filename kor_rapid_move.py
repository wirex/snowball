"""KOR rapid-move priority detector with one completed-bar follow-through."""
from __future__ import annotations

from copy import deepcopy

VERSION = "12.14.02"
ENGINE_ID = "KOR_RAPID_MOVE_V1"
FOLLOW_THROUGH_PCT = 0.10
MAX_CONFIRM_GAP_SEC = 90.0


def _number(value, default=None):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return number


def _clean(candles):
    selected = {}
    for row in list(candles or []):
        if not isinstance(row, dict):
            continue
        stamp = _number(row.get("timestamp"))
        close = _number(row.get("close"))
        if stamp is None or stamp <= 0 or close is None or close <= 0:
            continue
        selected[int(stamp)] = {"timestamp": float(int(stamp)), "close": close}
    return [selected[key] for key in sorted(selected)]


def evaluate_kor_rapid_move(candles, *, state=None, now_ts=None):
    """Detect 1m/2m/3m shocks and confirm on the next contiguous completed bar.

    The first shock is a priority/exit observation, never an entry authorization.
    Only a next completed 1m close moving at least 0.10% further in the same
    direction creates a confirmed entry candidate.
    """
    from usa_rapid_move import evaluate_usa_rapid_move

    next_state = deepcopy(state) if isinstance(state, dict) else {}
    rows = _clean(candles)
    if not rows:
        return {
            "engine": ENGINE_ID, "version": VERSION, "status": "DATA_WAIT",
            "category": "DATA_WAIT", "direction": "WAIT", "priority_hold": False,
            "entry_confirmed": False, "event": None, "state": next_state,
            "reason": "KODEX 200 완료 1분봉 대기",
        }

    latest = rows[-1]
    latest_ts = latest["timestamp"]
    rapid = dict(evaluate_usa_rapid_move(candles, now_ts=now_ts) or {})
    rapid["reason"] = str(rapid.get("reason") or "").replace(
        "SOXL", "KODEX 200"
    ).replace("SOXS", "KODEX 인버스")
    category = str(rapid.get("category") or "DATA_WAIT").upper()
    candidate = next_state.get("candidate")
    if isinstance(candidate, dict):
        candidate_ts = _number(candidate.get("timestamp"), 0.0) or 0.0
        candidate_direction = str(candidate.get("direction") or "").upper()
        if latest_ts <= candidate_ts:
            return {
                "engine": ENGINE_ID, "version": VERSION, "status": "CANDIDATE",
                "category": category, "direction": candidate_direction,
                "priority_hold": True, "entry_confirmed": False,
                "event": None, "candidate": dict(candidate), "state": next_state,
                "source_key": f"KODEX200:1m:{int(candidate_ts)}",
                "reason": "급변 최초 감지 — 기존 포지션 보호 우선, 다음 완료 1분봉 확인 대기",
                "rapid": rapid,
            }

        gap = latest_ts - candidate_ts
        start_price = _number(candidate.get("price"), 0.0) or 0.0
        move_pct = (
            (latest["close"] / start_price - 1.0) * 100.0
            if start_price > 0 else 0.0
        )
        follows = (
            gap > 0 and gap <= MAX_CONFIRM_GAP_SEC
            and (
                (candidate_direction == "BULLISH" and move_pct >= FOLLOW_THROUGH_PCT)
                or (candidate_direction == "BEARISH" and move_pct <= -FOLLOW_THROUGH_PCT)
            )
        )
        next_state.pop("candidate", None)
        next_state["last_resolved_timestamp"] = latest_ts
        if follows:
            signal_key = f"{ENGINE_ID}:{candidate_direction}:{int(latest_ts)}"
            event = {
                "engine_id": ENGINE_ID,
                "event_type": "RAPID_FOLLOW_THROUGH",
                "direction": candidate_direction,
                "previous_direction": str(candidate.get("previous_direction") or "WAIT"),
                "timestamp": latest_ts,
                "signal_key": signal_key,
                "entry_ticker": "069500" if candidate_direction == "BULLISH" else "114800",
                "exit_ticker": "114800" if candidate_direction == "BULLISH" else "069500",
                "shock_timestamp": candidate_ts,
                "shock_move_pct": _number(candidate.get("move_pct"), 0.0),
                "follow_through_pct": round(move_pct, 4),
                "reason": (
                    f"KODEX 200 급변 이후 다음 완료 1분봉 후속 움직임 "
                    f"{move_pct:+.2f}% 확인"
                ),
            }
            next_state["active_direction"] = candidate_direction
            return {
                "engine": ENGINE_ID, "version": VERSION, "status": "CONFIRMED",
                "category": str(candidate.get("category") or "RAPID"),
                "direction": candidate_direction, "priority_hold": True,
                "entry_confirmed": True, "event": event, "candidate": None,
                "state": next_state, "source_key": f"KODEX200:1m:{int(latest_ts)}",
                "reason": event["reason"], "rapid": rapid,
            }
        return {
            "engine": ENGINE_ID, "version": VERSION, "status": "CANCELLED",
            "category": "RAPID_CANCELLED", "direction": "WAIT",
            "priority_hold": False, "entry_confirmed": False,
            "event": None, "candidate": None, "state": next_state,
            "source_key": f"KODEX200:1m:{int(latest_ts)}",
            "reason": (
                f"급변 후속 확인 실패 — gap={gap:.0f}s, "
                f"후속 변화={move_pct:+.2f}%"
            ),
            "rapid": rapid,
        }

    if category in {"RAPID_UP", "RAPID_DOWN"} and bool(rapid.get("confirmed")):
        direction = str(rapid.get("direction") or "").upper()
        candidate = {
            "direction": direction,
            "timestamp": latest_ts,
            "price": latest["close"],
            "category": category,
            "move_pct": _number(rapid.get("move_pct"), 0.0),
            "horizon_minutes": rapid.get("horizon_minutes"),
            "threshold_pct": rapid.get("threshold_pct"),
            "previous_direction": str(next_state.get("active_direction") or "WAIT"),
        }
        next_state["candidate"] = candidate
        return {
            "engine": ENGINE_ID, "version": VERSION, "status": "CANDIDATE",
            "category": category, "direction": direction, "priority_hold": True,
            "entry_confirmed": False, "event": None, "candidate": dict(candidate),
            "state": next_state, "source_key": f"KODEX200:1m:{int(latest_ts)}",
            "reason": (
                f"KODEX 200 {rapid.get('horizon_minutes')}분 "
                f"{_number(rapid.get('move_pct'), 0.0):+.2f}% 급변 최초 감지 — "
                "반대 매수는 다음 완료 1분봉 확인 전까지 보류"
            ),
            "rapid": rapid,
        }

    if category == "MIXED":
        return {
            "engine": ENGINE_ID, "version": VERSION, "status": "WAIT",
            "category": category, "direction": "WAIT", "priority_hold": True,
            "entry_confirmed": False, "event": None, "candidate": None,
            "state": next_state, "source_key": f"KODEX200:1m:{int(latest_ts)}",
            "reason": str(rapid.get("reason") or "상·하방 급변 동시 충족 — 판정 보류"),
            "rapid": rapid,
        }

    return {
        "engine": ENGINE_ID, "version": VERSION, "status": "NORMAL",
        "category": category, "direction": "WAIT", "priority_hold": False,
        "entry_confirmed": False, "event": None, "candidate": None,
        "state": next_state, "source_key": f"KODEX200:1m:{int(latest_ts)}",
        "reason": str(rapid.get("reason") or "급변 기준 미도달 — STR 분석 진행"),
        "rapid": rapid,
    }
