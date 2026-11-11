"""EMA-first direction policy and a rolling completed-bar whipsaw circuit breaker."""
from __future__ import annotations

from datetime import datetime, timedelta

_DIRECTIONS = {"BULLISH", "BEARISH"}
_CHOCH_TYPES = {"CHOCH", "BULLISH_CHOCH", "BEARISH_CHOCH"}


def _direction(value: object) -> str:
    value = str(value or "").upper().strip()
    return value if value in _DIRECTIONS else "NEUTRAL"


def fast_reversal_confirmation_bars(
    mode: object,
    previous_direction: object,
    target_direction: object,
    is_fast: object,
    configured_reversal_bars: object = 3,
) -> int:
    """Return required bars for a FAST opposite-direction flip.

    USA FAST reversals must confirm across at least three completed 1m bars,
    even when the last confirmed direction is older than the normal rapid-flip
    guard window. Other directions and markets retain their existing policy.
    """
    market = str(mode or "").upper().strip()
    previous = _direction(previous_direction)
    target = _direction(target_direction)
    if not (
        market == "USA"
        and bool(is_fast)
        and previous in _DIRECTIONS
        and target in _DIRECTIONS
        and previous != target
    ):
        return 0
    try:
        configured = int(configured_reversal_bars or 3)
    except (TypeError, ValueError, OverflowError):
        configured = 3
    return max(3, configured)


def resolve_ema_primary_bos_actions(
    ema_direction: object,
    bos_direction: object,
    bos_event_type: object,
    bos_new_event: bool,
    ema_direction_changed: bool,
    bos_prior_direction: object = "NEUTRAL",
    bos_status: object = "WATCH",
    bos_structure_bias: object = "MIXED",
    current_final_direction: object = "NEUTRAL",
    ema_event_is_latest: object = None,
    bos_event_is_latest: object = None,
) -> dict:
    """Use a confirmed completed-bar EMA flip as the primary entry direction.

    5m BOS does not veto an EMA direction change. A fresh opposite CHoCH remains
    an independent exit-only risk event; same-direction BOS does not add size here.
    """
    ema = _direction(ema_direction)
    bos = _direction(bos_direction)
    prior_bos = _direction(bos_prior_direction)
    structure = _direction(bos_structure_bias)
    status = str(bos_status or "WATCH").upper().strip()
    event_type = str(bos_event_type or "").upper().strip()

    current_final = _direction(current_final_direction)
    direction_reference = current_final if current_final in _DIRECTIONS else prior_bos
    ema_latest = (
        bool(ema_event_is_latest)
        if ema_event_is_latest is not None
        else event_type not in _CHOCH_TYPES
    )
    bos_latest = (
        bool(bos_event_is_latest)
        if bos_event_is_latest is not None
        else True
    )

    # A fresh EMA cross may create an entry only when it is the newest confirmed
    # direction event in this polling cycle. A later CHoCH must not be overridden.
    ema_entry = bool(
        ema in _DIRECTIONS
        and ema_direction_changed
        and ema_latest
    )
    structural_event = event_type in (_CHOCH_TYPES | {"BOS", "IMPULSE"})
    # Do not let BOS/CHoCH create an action without a valid EMA baseline.
    # Once a valid final direction exists, a fresh opposite structure event may
    # still reverse it even if the current EMA candidate is temporarily unavailable.
    choch_exit = bool(
        ema in _DIRECTIONS
        and bos_new_event
        and bos_latest
        and structural_event
        and direction_reference in _DIRECTIONS
        and bos in _DIRECTIONS
        and direction_reference != bos
    )
    return {
        "ema_direction": ema,
        "bos_direction": bos,
        "bos_prior_direction": prior_bos,
        "bos_status": status,
        "bos_structure_bias": structure,
        "ema_entry": ema_entry,
        "ema_entry_blocked_by_bos": False,
        "bos_add_entry": False,
        "choch_exit": choch_exit,
    }


def _event_time_key(value: object, offset_minutes: int = 0) -> str:
    """Normalize a KIS bar key to a sortable minute key."""
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())[:12]
    if len(digits) != 12:
        return ""
    try:
        stamp = datetime.strptime(digits, "%Y%m%d%H%M")
        if offset_minutes:
            stamp += timedelta(minutes=int(offset_minutes))
        return stamp.strftime("%Y%m%d%H%M")
    except (TypeError, ValueError, OverflowError):
        return ""


def update_final_direction_event_state(
    state: object,
    *,
    session_date: object,
    initial_direction: object,
    ema_direction: object,
    ema_direction_changed: bool,
    ema_bar_key: object,
    bos_direction: object,
    bos_event_type: object,
    bos_new_event: bool,
    bos_event_key: object,
    bos_bar_key: object,
    bos_confirm_bar_key: object = "",
) -> dict:
    """Resolve final direction from the newest confirmed EMA-cross or structure event.

    EMA supplies the initial direction and each fresh EMA5/EMA20 cross is a new
    directional event. A fresh completed-bar BOS/CHoCH can update that direction;
    a same-direction BOS only confirms it. A structural event opposite the current
    final direction is treated as a reversal even when the BOS observer's internal
    label is still BOS because its own saved direction has not caught up.

    Five-minute BOS timestamps are normalized to the fifth-minute close. A price-
    action CHoCH may instead provide its exact completed one-minute confirmation key.
    The event keys and last direction are returned for persistence across restarts.
    """
    current = dict(state) if isinstance(state, dict) else {}
    session = str(session_date or "").strip()
    initial = _direction(initial_direction)
    ema = _direction(ema_direction)
    bos = _direction(bos_direction)
    event_type = str(bos_event_type or "").upper().strip()
    bos_key = str(bos_event_key or "").strip()
    ema_key = str(ema_bar_key or "").strip()

    if current.get("session_date") != session:
        current = {
            "session_date": session,
            "direction": initial,
            "direction_source": "EMA_BASELINE" if initial in _DIRECTIONS else "NONE",
            "last_event_source": "",
            "last_event_type": "",
            "last_event_key": "",
            "last_event_time_key": "",
            "last_event_priority": 0,
            "last_event_direction": "NEUTRAL",
            "last_ema_event_key": "",
            "last_bos_event_key": "",
        }

    # A session/mode reset may leave the direction neutral while retaining event
    # keys. Re-seed from EMA alignment, but never replace a valid CHoCH-derived state.
    previous_direction = _direction(current.get("direction"))
    if previous_direction not in _DIRECTIONS and initial in _DIRECTIONS:
        current["direction"] = initial
        current["direction_source"] = "EMA_BASELINE"
        previous_direction = initial

    # These fields describe only events accepted during this call; clear them on
    # every poll so a prior event is never mistaken for a fresh event.
    current.update({
        "applied_event_source": "",
        "applied_event_type": "",
        "applied_event_key": "",
        "applied_event_time_key": "",
        "applied_event_direction": "NEUTRAL",
        "ema_event_applied": False,
        "bos_event_applied": False,
        "direction_changed": False,
        "previous_direction": previous_direction,
    })

    candidates = []

    if bool(ema_direction_changed) and ema in _DIRECTIONS and ema_key:
        event_key = f"EMA520_CROSS:{ema_key}:{ema}"
        event_time = _event_time_key(ema_key)
        if event_time and event_key != str(current.get("last_ema_event_key") or ""):
            current["last_ema_event_key"] = event_key
            candidates.append({
                "source": "EMA520_CROSS",
                "type": "EMA_CROSS",
                "key": event_key,
                "time_key": event_time,
                "direction": ema,
                "priority": 1,
            })

    structural_types = _CHOCH_TYPES | {"BOS", "IMPULSE"}
    if bool(bos_new_event) and bos in _DIRECTIONS and event_type in structural_types:
        if not bos_key:
            bos_key = f"BOS_EVENT:{_event_time_key(bos_confirm_bar_key) or _event_time_key(bos_bar_key, 4)}:{event_type}:{bos}"
        bos_time = _event_time_key(bos_confirm_bar_key) or _event_time_key(bos_bar_key, 4)
        if bos_time and bos_key != str(current.get("last_bos_event_key") or ""):
            current["last_bos_event_key"] = bos_key
            # CHoCH/impulse events have structural-reversal priority on an equal
            # timestamp. A BOS opposite to the active final direction is also a
            # reversal relative to that direction; same-direction BOS is confirm-only.
            structural_reversal = (
                event_type in _CHOCH_TYPES | {"IMPULSE"}
                or (
                    previous_direction in _DIRECTIONS
                    and bos != previous_direction
                )
            )
            candidates.append({
                "source": "BOS_CHOCH",
                "type": event_type,
                "key": bos_key,
                "time_key": bos_time,
                "direction": bos,
                "priority": 2 if structural_reversal else 0,
            })

    last_time = str(current.get("last_event_time_key") or "")
    try:
        last_priority = int(current.get("last_event_priority", 0) or 0)
    except (TypeError, ValueError, OverflowError):
        last_priority = 0

    eligible = [
        item for item in candidates
        if not last_time or (item["time_key"], item["priority"]) >= (last_time, last_priority)
    ]
    if eligible:
        winner = max(
            eligible,
            key=lambda item: (item["time_key"], item["priority"]),
        )
        before = _direction(current.get("direction"))
        target = winner["direction"]
        current.update({
            "direction": target,
            "direction_source": winner["source"],
            "last_event_source": winner["source"],
            "last_event_type": winner["type"],
            "last_event_key": winner["key"],
            "last_event_time_key": winner["time_key"],
            "last_event_priority": winner["priority"],
            "last_event_direction": target,
            "applied_event_source": winner["source"],
            "applied_event_type": winner["type"],
            "applied_event_key": winner["key"],
            "applied_event_time_key": winner["time_key"],
            "applied_event_direction": target,
            "ema_event_applied": winner["source"] == "EMA520_CROSS",
            "bos_event_applied": winner["source"] == "BOS_CHOCH",
            "direction_changed": before != target,
            "previous_direction": before,
        })

    current["direction"] = _direction(current.get("direction"))
    return current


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
