"""Direction labeling for Snowball's rapid-move entry guard.

The USA profile uses only the signed 1m, 2m, and 3m completed-bar moves.
The KOR profile retains its separate legacy 1m/3m/4m/5m labeling inputs.
"""


def _as_finite_pct(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def classify_rapid_move_direction(
    trigger_name,
    move_1m_pct,
    move_3m_pct,
    move_5m_pct,
    min_move_pct=0.02,
    move_4m_pct=None,
    move_2m_pct=None,
):
    """Return the signed direction for the exact completed-bar window that triggered.

    When the trigger is unavailable or unsigned, fall back to the most recent
    meaningful signed move in 1m, 2m, 3m, 4m, then 5m order.
    """
    min_move_pct = max(0.0, float(min_move_pct))
    moves = {
        "1분 변화": ("1분", _as_finite_pct(move_1m_pct)),
        "2분 변화": ("2분", _as_finite_pct(move_2m_pct)),
        "3분 변화": ("3분", _as_finite_pct(move_3m_pct)),
        "4분 변화": ("4분", _as_finite_pct(move_4m_pct)),
        "5분 변화": ("5분", _as_finite_pct(move_5m_pct)),
    }

    selected = moves.get(str(trigger_name or "").strip())
    if selected is None or selected[1] is None or abs(selected[1]) < min_move_pct:
        selected = next(
            (
                moves[name]
                for name in ("1분 변화", "2분 변화", "3분 변화", "4분 변화", "5분 변화")
                if moves[name][1] is not None and abs(moves[name][1]) >= min_move_pct
            ),
            None,
        )

    if selected is None:
        return {
            "direction": "NEUTRAL",
            "icon": "🟡",
            "label": "방향 판정 보류",
            "basis": "방향성 변화 부족",
            "move_pct": None,
        }

    period, move_pct = selected
    if move_pct > 0:
        return {
            "direction": "BULLISH",
            "icon": "🟢",
            "label": "상방 급변동",
            "basis": f"{period} 변화 기준",
            "move_pct": move_pct,
        }
    if move_pct < 0:
        return {
            "direction": "BEARISH",
            "icon": "🔴",
            "label": "하방 급변동",
            "basis": f"{period} 변화 기준",
            "move_pct": move_pct,
        }

    return {
        "direction": "NEUTRAL",
        "icon": "🟡",
        "label": "방향 판정 보류",
        "basis": "방향성 변화 부족",
        "move_pct": None,
    }
