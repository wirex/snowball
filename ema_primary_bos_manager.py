"""EMA-first direction policy and a rolling completed-bar whipsaw circuit breaker."""
from __future__ import annotations

from datetime import datetime

_DIRECTIONS = {"BULLISH", "BEARISH"}
_CHOCH_TYPES = {"CHOCH", "BULLISH_CHOCH", "BEARISH_CHOCH"}


def _direction(value: object) -> str:
    value = str(value or "").upper().strip()
    return value if value in _DIRECTIONS else "NEUTRAL"


def resolve_ema_primary_bos_actions(
    ema_direction: object,
    bos_direction: object,
    bos_event_type: object,
    bos_new_event: bool,
    ema_direction_changed: bool,
    bos_prior_direction: object = "NEUTRAL",
    bos_status: object = "WATCH",
    bos_structure_bias: object = "MIXED",
) -> dict:
    """Use EMA as an entry-timing candidate under the confirmed 5m BOS direction.

    A countertrend EMA cross never creates an entry. A fresh opposite CHoCH exits
    the old position only; it does not reverse into the new direction.
    """
    ema = _direction(ema_direction)
    bos = _direction(bos_direction)
    prior_bos = _direction(bos_prior_direction)
    structure = _direction(bos_structure_bias)
    status = str(bos_status or "WATCH").upper().strip()
    event_type = str(bos_event_type or "").upper().strip()

    bos_ready = bool(bos in _DIRECTIONS and status in {"CONFIRMED", "ACTIVE"})
    structure_opposes_ema = bool(
        ema in _DIRECTIONS and structure in _DIRECTIONS and structure != ema
    )
    ema_entry = bool(
        ema in _DIRECTIONS
        and ema_direction_changed
        and bos_ready
        and bos == ema
        and not structure_opposes_ema
        and event_type not in _CHOCH_TYPES
    )
    # Use the direction before the fresh CHoCH, not the faster EMA candidate:
    # EMA may already have crossed before the 5m structural reversal is confirmed.
    choch_exit = bool(
        bos_new_event
        and event_type in _CHOCH_TYPES
        and prior_bos in _DIRECTIONS
        and bos in _DIRECTIONS
        and prior_bos != bos
    )
    return {
        "ema_direction": ema,
        "bos_direction": bos,
        "bos_prior_direction": prior_bos,
        "bos_status": status,
        "bos_structure_bias": structure,
        "ema_entry": ema_entry,
        "ema_entry_blocked_by_bos": bool(
            ema in _DIRECTIONS and ema_direction_changed and not ema_entry
        ),
        "bos_add_entry": False,
        "choch_exit": choch_exit,
    }

def _minute_datetime(value: object):
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())[:12]
    if len(digits) != 12:
        return None
    try:
        return datetime.strptime(digits, "%Y%m%d%H%M")
    except ValueError:
        return None


def update_ema_whipsaw_state(
    state: object,
    session_date: object,
    previous_direction: object,
    direction: object,
    direction_changed: bool,
    bar_key: object,
    window_minutes: int = 10,
) -> dict:
    """Track completed EMA5/EMA20 direction flips in a rolling time window.

    One quick round trip is tolerated. Three distinct direction changes inside
    the same rolling window represent two rapid reversals and latch shutdown.
    Only distinct completed KIS minute bars are counted.
    """
    current = dict(state) if isinstance(state, dict) else {}
    session = str(session_date or "").strip()
    if current.get("session_date") != session:
        current = {
            "session_date": session,
            "recent_flip_events": [],
            "flip_count_10m": 0,
            "whipsaw_count_10m": 0,
            "first_flip_from": "",
            "first_flip_to": "",
            "first_flip_bar_key": "",
            "quick_recovery_seen": False,
            "recovery_direction": "",
            "recovery_bar_key": "",
            "recovery_elapsed_minutes": None,
            "last_processed_flip_bar_key": "",
            "shutdown": False,
            "shutdown_bar_key": "",
            "shutdown_reason": "",
            "shutdown_alerted": False,
            "shutdown_action_done": False,
        }

    if current.get("shutdown") or not direction_changed:
        return current

    previous = _direction(previous_direction)
    target = _direction(direction)
    key = str(bar_key or "").strip()
    current_dt = _minute_datetime(key)
    if previous not in _DIRECTIONS or target not in _DIRECTIONS or previous == target or current_dt is None:
        return current
    if key == str(current.get("last_processed_flip_bar_key") or ""):
        return current

    window = max(1, min(60, int(window_minutes or 10)))
    recent = current.get("recent_flip_events")
    if not isinstance(recent, list):
        recent = []

    # Migrate the previous two-field state once, preserving an in-progress
    # quick recovery if this module is updated without restarting the process.
    if not recent and current.get("first_flip_bar_key"):
        first = {
            "bar_key": str(current.get("first_flip_bar_key") or ""),
            "from": _direction(current.get("first_flip_from")),
            "to": _direction(current.get("first_flip_to")),
        }
        if first["from"] in _DIRECTIONS and first["to"] in _DIRECTIONS:
            recent.append(first)
        if current.get("quick_recovery_seen") and current.get("recovery_bar_key"):
            recent.append({
                "bar_key": str(current.get("recovery_bar_key") or ""),
                "from": first["to"],
                "to": _direction(current.get("recovery_direction")),
            })

    kept = []
    for event in recent:
        if not isinstance(event, dict):
            continue
        event_dt = _minute_datetime(event.get("bar_key"))
        if event_dt is None:
            continue
        elapsed = (current_dt - event_dt).total_seconds() / 60.0
        if 0 <= elapsed <= window:
            kept.append({
                "bar_key": str(event.get("bar_key") or ""),
                "from": _direction(event.get("from")),
                "to": _direction(event.get("to")),
            })

    kept.append({"bar_key": key, "from": previous, "to": target})
    current["recent_flip_events"] = kept
    current["last_processed_flip_bar_key"] = key
    current["flip_count_10m"] = len(kept)
    # First crossover establishes the new direction; each additional crossover
    # is one rapid reversal/whipsaw event.
    current["whipsaw_count_10m"] = max(0, len(kept) - 1)
    first = kept[0]
    current["first_flip_from"] = first["from"]
    current["first_flip_to"] = first["to"]
    current["first_flip_bar_key"] = first["bar_key"]

    current["quick_recovery_seen"] = len(kept) >= 2
    if len(kept) >= 2:
        second_dt = _minute_datetime(kept[1]["bar_key"])
        first_dt = _minute_datetime(kept[0]["bar_key"])
        current["recovery_direction"] = kept[1]["to"]
        current["recovery_bar_key"] = kept[1]["bar_key"]
        current["recovery_elapsed_minutes"] = (
            int((second_dt - first_dt).total_seconds() // 60)
            if first_dt is not None and second_dt is not None else None
        )
    else:
        current["recovery_direction"] = ""
        current["recovery_bar_key"] = ""
        current["recovery_elapsed_minutes"] = None

    if len(kept) >= 3:
        current.update({
            "shutdown": True,
            "shutdown_bar_key": key,
            "shutdown_reason": (
                f"최근 {window}분 내 EMA 방향 전환 {len(kept)}회 "
                f"(급반전/휩소 {len(kept) - 1}회)"
            ),
            "shutdown_alerted": False,
            "shutdown_action_done": False,
        })

    return current


def is_ema520_gap_actionable(gap_pct: object, minimum_gap_pct: object = 0.05) -> bool:
    """True when EMA5/EMA20 gap is finite and meets the supplied threshold (0.05% by default)."""
    try:
        gap = abs(float(gap_pct))
        minimum = max(0.0, float(minimum_gap_pct))
    except (TypeError, ValueError, OverflowError):
        return False
    return gap == gap and gap != float("inf") and gap >= minimum
