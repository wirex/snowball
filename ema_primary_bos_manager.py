"""EMA-first direction policy and a daily completed-bar whipsaw circuit breaker."""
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
) -> dict:
    """EMA owns direction/first entry; BOS never adds to an existing position.

    A fresh opposite 5m CHoCH is a completed-close structure break (LH+LL or
    HH+HL reversal), so it exits the held position without reverse entry.
    """
    ema = _direction(ema_direction)
    bos = _direction(bos_direction)
    event_type = str(bos_event_type or "").upper().strip()
    ema_entry = bool(ema in _DIRECTIONS and ema_direction_changed)
    opposite = bool(ema in _DIRECTIONS and bos in _DIRECTIONS and bos != ema)
    choch_exit = bool(not ema_entry and opposite and bos_new_event and event_type in _CHOCH_TYPES)
    return {
        "ema_direction": ema,
        "bos_direction": bos,
        "ema_entry": ema_entry,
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
    """Allow one return to the original direction within N minutes.

    A subsequent direction flip after that quick recovery latches the strategy
    off for the remainder of the market session. Only distinct completed KIS
    minute bars can advance this state.
    """
    current = dict(state) if isinstance(state, dict) else {}
    session = str(session_date or "").strip()
    if current.get("session_date") != session:
        current = {
            "session_date": session,
            "first_flip_from": "", "first_flip_to": "", "first_flip_bar_key": "",
            "quick_recovery_seen": False, "recovery_direction": "", "recovery_bar_key": "",
            "recovery_elapsed_minutes": None, "last_processed_flip_bar_key": "",
            "shutdown": False, "shutdown_bar_key": "", "shutdown_reason": "",
            "shutdown_alerted": False,
        }
    if current.get("shutdown") or not direction_changed:
        return current
    previous = _direction(previous_direction)
    target = _direction(direction)
    key = str(bar_key or "").strip()
    if previous not in _DIRECTIONS or target not in _DIRECTIONS or previous == target or not key:
        return current
    if key == str(current.get("last_processed_flip_bar_key") or ""):
        return current
    current["last_processed_flip_bar_key"] = key

    if current.get("quick_recovery_seen"):
        current.update({
            "shutdown": True,
            "shutdown_bar_key": key,
            "shutdown_reason": f"빠른 복귀({current.get('recovery_bar_key')}) 후 재반전({key})",
        })
        return current

    first_key = str(current.get("first_flip_bar_key") or "")
    first_from = _direction(current.get("first_flip_from"))
    first_dt, current_dt = _minute_datetime(first_key), _minute_datetime(key)
    if first_key and first_from in _DIRECTIONS and target == first_from:
        elapsed = None
        if first_dt is not None and current_dt is not None:
            elapsed = int((current_dt - first_dt).total_seconds() // 60)
        window = max(1, int(window_minutes or 10))
        if elapsed is not None and 0 <= elapsed <= window:
            current.update({
                "quick_recovery_seen": True,
                "recovery_direction": target,
                "recovery_bar_key": key,
                "recovery_elapsed_minutes": elapsed,
            })
            return current

    current.update({
        "first_flip_from": previous,
        "first_flip_to": target,
        "first_flip_bar_key": key,
        "quick_recovery_seen": False,
        "recovery_direction": "",
        "recovery_bar_key": "",
        "recovery_elapsed_minutes": None,
    })
    return current


def is_ema520_gap_actionable(gap_pct: object, minimum_gap_pct: object = 0.003) -> bool:
    """True when absolute EMA5/EMA20 separation meets the configured percent gap."""
    try:
        gap = abs(float(gap_pct))
        minimum = max(0.0, float(minimum_gap_pct))
    except (TypeError, ValueError, OverflowError):
        return False
    return gap == gap and gap != float("inf") and gap >= minimum
