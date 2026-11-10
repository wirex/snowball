"""Whipsaw-resistant, observation-only EMA candidate alert state."""

from math import isfinite
from typing import Any


def update_ema_cross_alert_state(
    state: dict[str, Any],
    *,
    bar_key: str,
    cross_direction: str,
    cross_source: str = "EMA520",
    ema5: float,
    ema10: float,
    ema20: float,
    min_gap_510_pct: float = 0.03,
    min_gap_520_pct: float = 0.05,
    confirm_bars: int = 2,
    candidate_lookback_bars: int = 10,
) -> dict[str, Any]:
    """Track a fresh cross and alert after sustained same-direction EMA gaps.

    Only a fresh primary EMA5/EMA20 cross may establish or re-arm a candidate.
    EMA5/EMA10 crosses are auxiliary and must never restart an existing candidate.
    EMA5 must then be separated from both EMA10 and EMA20 by the configured
    percentage in the candidate direction for the required consecutive
    completed bars. The candidate expires after its lookback window.
    This function only manages an informational alert; it never changes trades.
    """
    if not isinstance(state, dict):
        raise TypeError("state must be a dictionary")

    key = str(bar_key or "").strip()
    try:
        value5 = float(ema5)
        value10 = float(ema10)
        value20 = float(ema20)
        threshold_510 = max(0.0, float(min_gap_510_pct))
        threshold_520 = max(0.0, float(min_gap_520_pct))
        required = max(1, int(confirm_bars))
        lookback = max(1, int(candidate_lookback_bars))
    except (TypeError, ValueError, OverflowError):
        return {
            "direction": "NEUTRAL",
            "gap_510_pct": None,
            "gap_520_pct": None,
            "streak_count": 0,
            "confirm_bars": 1,
            "candidate_age_bars": 0,
            "should_alert": False,
            "reason": "invalid EMA input",
        }

    if (
        not key
        or value10 <= 0
        or value20 <= 0
        or not all(isfinite(value) for value in (value5, value10, value20))
        or not all(isfinite(value) for value in (threshold_510, threshold_520))
    ):
        return {
            "direction": "NEUTRAL",
            "gap_510_pct": None,
            "gap_520_pct": None,
            "streak_count": 0,
            "confirm_bars": required,
            "candidate_age_bars": 0,
            "should_alert": False,
            "reason": "missing bar key or invalid EMA value",
        }

    gap_510 = (value5 / value10 - 1.0) * 100.0
    gap_520 = (value5 / value20 - 1.0) * 100.0

    alert_state = state.setdefault("usa_ema_cross_early_alert", {})
    if not isinstance(alert_state, dict):
        alert_state = {}
        state["usa_ema_cross_early_alert"] = alert_state

    previous_bar_key = str(alert_state.get("last_bar_key") or "")
    candidate_direction = str(alert_state.get("candidate_direction") or "NEUTRAL").upper()
    if candidate_direction not in ("BULLISH", "BEARISH"):
        candidate_direction = "NEUTRAL"
    candidate_age = max(0, int(alert_state.get("candidate_age_bars", 0) or 0))
    streak_count = max(0, int(alert_state.get("streak_count", 0) or 0))
    alert_sent = bool(alert_state.get("alert_sent", False))

    # Repeated polls of the same completed candle must not increment counters.
    if previous_bar_key == key:
        return {
            "direction": candidate_direction,
            "gap_510_pct": gap_510,
            "gap_520_pct": gap_520,
            "streak_count": streak_count,
            "confirm_bars": required,
            "candidate_age_bars": candidate_age,
            "should_alert": False,
            "reason": "duplicate completed bar",
        }

    fresh_cross_source = str(cross_source or "").upper().strip()
    fresh_cross = str(cross_direction or "").upper().strip()
    # EMA5/EMA10 is a secondary alignment signal, not a new primary crossover.
    if fresh_cross_source != "EMA520":
        fresh_cross = ""
    if fresh_cross in ("BULLISH", "BEARISH"):
        candidate_direction = fresh_cross
        candidate_age = 0
        streak_count = 0
        alert_sent = False
    elif candidate_direction in ("BULLISH", "BEARISH"):
        candidate_age += 1

    if candidate_direction in ("BULLISH", "BEARISH") and candidate_age > lookback:
        candidate_direction = "NEUTRAL"
        candidate_age = 0
        streak_count = 0
        alert_sent = False

    if candidate_direction == "BULLISH":
        qualifies = gap_510 >= threshold_510 and gap_520 >= threshold_520
    elif candidate_direction == "BEARISH":
        qualifies = gap_510 <= -threshold_510 and gap_520 <= -threshold_520
    else:
        qualifies = False

    if qualifies:
        streak_count += 1
    else:
        streak_count = 0

    should_alert = bool(
        candidate_direction in ("BULLISH", "BEARISH")
        and streak_count >= required
        and not alert_sent
    )
    if should_alert:
        alert_sent = True

    alert_state.update(
        {
            "last_bar_key": key,
            "candidate_direction": candidate_direction,
            "candidate_age_bars": candidate_age,
            "streak_count": streak_count,
            "alert_sent": alert_sent,
            "last_gap_510_pct": gap_510,
            "last_gap_520_pct": gap_520,
        }
    )

    return {
        "direction": candidate_direction,
        "gap_510_pct": gap_510,
        "gap_520_pct": gap_520,
        "streak_count": streak_count,
        "confirm_bars": required,
        "candidate_age_bars": candidate_age,
        "should_alert": should_alert,
        "reason": "confirmed" if should_alert else "waiting for consecutive completed bars",
    }
