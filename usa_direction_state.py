"""Small, testable state helpers for the USA SOX direction engine."""

from typing import Any, Dict

_VALID_DIRECTIONS = {"BULLISH", "BEARISH"}


def update_sox_intraday_reversal_state(
    state: Dict[str, Any],
    *,
    trade_date: str,
    snapshot_ts: float,
    daily_direction: str,
    strict_direction: str,
    monitor_recent: bool,
) -> Dict[str, Any]:
    """Latch a confirmed intraday SOX reversal until two fresh opposite snapshots.

    The first latch can only be established against a fresh same-cycle daily SOX
    direction. Once established, it survives neutral/stale monitor polls. Releasing
    or reversing the latch requires two distinct, consecutive monitor snapshots
    where both completed 5m and 15m SOX windows agree on the opposite direction.
    """
    previous = dict(state) if isinstance(state, dict) else {}
    active_trade_date = str(trade_date or "").strip()

    if str(previous.get("trade_date") or "") != active_trade_date:
        previous = {
            "trade_date": active_trade_date,
            "confirmed_direction": "",
            "confirmed_count": 0,
            "confirmed_at_ts": 0.0,
            "candidate_direction": "",
            "candidate_count": 0,
            "last_snapshot_ts": 0.0,
        }

    confirmed_direction = str(previous.get("confirmed_direction") or "").upper().strip()
    if confirmed_direction not in _VALID_DIRECTIONS:
        # Migrate the previous in-memory state schema without losing a reversal
        # that had already reached the old two-snapshot confirmation threshold.
        legacy_direction = str(previous.get("direction") or "").upper().strip()
        try:
            legacy_count = int(previous.get("count") or 0)
        except (TypeError, ValueError):
            legacy_count = 0
        if legacy_direction in _VALID_DIRECTIONS and legacy_count >= 2:
            confirmed_direction = legacy_direction
            previous["confirmed_count"] = legacy_count
        else:
            confirmed_direction = ""

    try:
        current_snapshot_ts = float(snapshot_ts or 0.0)
        last_snapshot_ts = float(previous.get("last_snapshot_ts") or 0.0)
    except (TypeError, ValueError):
        current_snapshot_ts = last_snapshot_ts = 0.0

    candidate_direction = str(strict_direction or "").upper().strip()
    if candidate_direction not in _VALID_DIRECTIONS:
        candidate_direction = ""
    daily = str(daily_direction or "").upper().strip()
    if daily not in _VALID_DIRECTIONS:
        daily = ""

    previous["trade_date"] = active_trade_date
    previous["confirmed_direction"] = confirmed_direction
    previous["confirmed_count"] = max(0, int(previous.get("confirmed_count") or 0))
    previous["confirmed_at_ts"] = float(previous.get("confirmed_at_ts") or 0.0)

    # A monitor outage or duplicate poll must never erase a completed reversal.
    # Only a new, fresh monitor snapshot is allowed to advance/release the latch.
    if not monitor_recent:
        previous["candidate_direction"] = ""
        previous["candidate_count"] = 0
        return previous
    if current_snapshot_ts <= last_snapshot_ts + 0.001:
        return previous

    pending_direction = str(previous.get("candidate_direction") or "").upper().strip()
    try:
        pending_count = max(0, int(previous.get("candidate_count") or 0))
    except (TypeError, ValueError):
        pending_count = 0

    if not candidate_direction:
        pending_direction, pending_count = "", 0
    elif candidate_direction == confirmed_direction:
        pending_direction, pending_count = "", 0
    else:
        # The first reversal must oppose the fresh daily direction. Once latched,
        # the opposite side can replace it only after two fresh matching snapshots.
        eligible = bool(
            confirmed_direction
            or (daily in _VALID_DIRECTIONS and candidate_direction != daily)
        )
        if not eligible:
            pending_direction, pending_count = "", 0
        elif pending_direction == candidate_direction:
            pending_count += 1
        else:
            pending_direction, pending_count = candidate_direction, 1

        if pending_count >= 2:
            confirmed_direction = candidate_direction
            previous["confirmed_direction"] = confirmed_direction
            previous["confirmed_count"] = 2
            previous["confirmed_at_ts"] = current_snapshot_ts
            pending_direction, pending_count = "", 0

    previous["candidate_direction"] = pending_direction
    previous["candidate_count"] = pending_count
    previous["last_snapshot_ts"] = current_snapshot_ts
    previous["confirmed_direction"] = confirmed_direction
    return previous
