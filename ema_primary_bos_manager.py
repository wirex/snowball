"""Action policy for EMA-primary direction with BOS/CHoCH trade management."""

from __future__ import annotations


_DIRECTIONS = {"BULLISH", "BEARISH"}
_BOS_TYPES = {"BOS", "BULLISH_BOS", "BEARISH_BOS"}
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
    bos_scale_in_already_used: bool = False,
) -> dict:
    """Resolve independent actions without allowing BOS to replace EMA direction.

    EMA direction changes own initial entry and direction switches.
    A fresh same-direction BOS may request one scale-in.
    A fresh opposite-direction CHoCH requests an exit, never a reverse entry.
    """
    ema = _direction(ema_direction)
    bos = _direction(bos_direction)
    event_type = str(bos_event_type or "").upper().strip()
    has_new_bos_event = bool(bos_new_event)

    ema_entry = bool(ema in _DIRECTIONS and ema_direction_changed)
    bos_add_entry = bool(
        not ema_entry
        and ema in _DIRECTIONS
        and bos == ema
        and has_new_bos_event
        and event_type in _BOS_TYPES
        and not bool(bos_scale_in_already_used)
    )
    choch_exit = bool(
        not ema_entry
        and ema in _DIRECTIONS
        and bos in _DIRECTIONS
        and bos != ema
        and has_new_bos_event
        and event_type in _CHOCH_TYPES
    )

    return {
        "ema_direction": ema,
        "bos_direction": bos,
        "ema_entry": ema_entry,
        "bos_add_entry": bos_add_entry,
        "choch_exit": choch_exit,
    }


def scale_in_quantity(existing_quantity: object, fraction: object = 0.5) -> int:
    """Return one capped, whole-share add-on quantity based on the current position."""
    try:
        quantity = float(existing_quantity)
        ratio = float(fraction)
    except (TypeError, ValueError, OverflowError):
        return 0
    if quantity <= 0 or quantity != quantity or abs(quantity) == float("inf"):
        return 0
    if ratio <= 0 or ratio != ratio or abs(ratio) == float("inf"):
        return 0
    ratio = min(0.95, max(0.05, ratio))
    return max(0, int(quantity * ratio))
