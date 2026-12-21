"""Independent 1m/2m/3m and 5m/10m rapid-move classifier for completed USA SOXL bars.

This module classifies completed-bar price movement only. The runtime consumes
its result as an official Vertex override and routes any trade through the
existing AUTO, account, session, order, and risk safeguards.
"""
from __future__ import annotations

from typing import Any, Mapping


RAPID_MOVE_THRESHOLDS = ((1, 1.00), (2, 1.25), (3, 1.50))
EXTENDED_DRAWDOWN_THRESHOLDS = ((5, 1.20), (10, 1.50))
MAX_GAP_SECONDS = 90.0
MAX_BAR_AGE_SECONDS = 180.0
THRESHOLD_EPSILON_PCT = 1e-9


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _pct(current: float, previous: float) -> float | None:
    if previous <= 0:
        return None
    return (current / previous - 1.0) * 100.0


def evaluate_usa_rapid_move(
    bars: list[Mapping[str, Any]] | None,
    *,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """Classify completed-bar impulses over 1/2/3/5/10-minute horizons."""
    rows: list[dict[str, float]] = []
    for item in list(bars or [])[-20:]:
        if not isinstance(item, Mapping):
            continue
        timestamp = _finite(item.get("timestamp"))
        close = _finite(item.get("close"))
        if timestamp is None or close is None or close <= 0:
            continue
        rows.append({"timestamp": timestamp, "close": close})

    rows.sort(key=lambda row: row["timestamp"])
    if len(rows) < 4:
        return {
            "ready": False,
            "confirmed": False,
            "category": "DATA_WAIT",
            "direction": "WAIT",
            "reason": f"완료 1분봉 부족({len(rows)}/4)",
            "bars": len(rows),
        }

    recent = rows[-11:]
    short_recent = recent[-4:]
    short_gaps = [
        short_recent[index]["timestamp"] - short_recent[index - 1]["timestamp"]
        for index in range(1, len(short_recent))
    ]
    if len(short_recent) < 4 or any(gap <= 0 or gap > MAX_GAP_SECONDS for gap in short_gaps):
        return {
            "ready": False,
            "confirmed": False,
            "category": "DATA_WAIT",
            "direction": "WAIT",
            "reason": "최근 완료 1분봉 공백 또는 중복 — 급변 판정 보류",
            "bars": len(rows),
        }

    current = recent[-1]
    age_sec = None
    if now_ts is not None:
        now_value = _finite(now_ts)
        if now_value is None:
            return {
                "ready": False,
                "confirmed": False,
                "category": "DATA_WAIT",
                "direction": "WAIT",
                "reason": "현재 시각 데이터 오류",
                "bars": len(rows),
            }
        # KIS minute-bar timestamps identify the start of each completed bar.
        age_sec = max(0.0, now_value - (current["timestamp"] + 60.0))
        if age_sec > MAX_BAR_AGE_SECONDS:
            return {
                "ready": False,
                "confirmed": False,
                "category": "DATA_WAIT",
                "direction": "WAIT",
                "reason": f"SOXL 완료 1분봉 지연({age_sec:.0f}s)",
                "bars": len(rows),
                "age_sec": age_sec,
            }

    short_closes = [row["close"] for row in short_recent]
    changes = {
        minutes: _pct(short_closes[-1], short_closes[-(minutes + 1)])
        for minutes, _ in RAPID_MOVE_THRESHOLDS
    }
    five_recent = recent[-6:]
    five_gaps = [five_recent[i]["timestamp"] - five_recent[i - 1]["timestamp"] for i in range(1, len(five_recent))]
    if len(five_recent) == 6 and all(0 < gap <= MAX_GAP_SECONDS for gap in five_gaps):
        changes[5] = _pct(five_recent[-1]["close"], five_recent[0]["close"])
    ten_gaps = [recent[i]["timestamp"] - recent[i - 1]["timestamp"] for i in range(1, len(recent))]
    if len(recent) == 11 and all(0 < gap <= MAX_GAP_SECONDS for gap in ten_gaps):
        changes[10] = _pct(recent[-1]["close"], recent[0]["close"])
    if any(value is None for value in changes.values()):
        return {
            "ready": False,
            "confirmed": False,
            "category": "DATA_WAIT",
            "direction": "WAIT",
            "reason": "1~10분 가격 기준 데이터 부족",
            "bars": len(rows),
        }

    down_hits = [
        (minutes, float(changes[minutes]), threshold)
        for minutes, threshold in (*RAPID_MOVE_THRESHOLDS, *EXTENDED_DRAWDOWN_THRESHOLDS)
        if minutes in changes and float(changes[minutes]) <= -threshold + THRESHOLD_EPSILON_PCT
    ]
    up_hits = [
        (minutes, float(changes[minutes]), threshold)
        for minutes, threshold in RAPID_MOVE_THRESHOLDS
        if float(changes[minutes]) >= threshold - THRESHOLD_EPSILON_PCT
    ]

    result: dict[str, Any] = {
        "ready": True,
        "confirmed": False,
        "category": "NORMAL",
        "direction": "WAIT",
        "reason": "1~3분 급변 및 5/10분 지속 급락 기준 미도달 — 정상 구간",
        "timestamp": current["timestamp"],
        "source_key": str(int(current["timestamp"])),
        "price": current["close"],
        "change_1m_pct": round(float(changes[1]), 4),
        "change_2m_pct": round(float(changes[2]), 4),
        "change_3m_pct": round(float(changes[3]), 4),
        "change_5m_pct": round(float(changes[5]), 4) if 5 in changes else None,
        "change_10m_pct": round(float(changes[10]), 4) if 10 in changes else None,
        "horizon_minutes": None,
        "threshold_pct": None,
        "move_pct": None,
        "age_sec": age_sec,
        "bars": len(rows),
    }

    if down_hits and up_hits:
        result.update({
            "category": "MIXED",
            "reason": "단기 급등과 다중 구간 급락 기준이 동시 충족 — 방향 판정 보류",
        })
        return result

    selected = down_hits[0] if down_hits else up_hits[0] if up_hits else None
    if selected is None:
        return result

    minutes, change_pct, threshold_pct = selected
    direction = "BEARISH" if down_hits else "BULLISH"
    movement = "급락" if direction == "BEARISH" else "급등"
    result.update({
        "confirmed": True,
        "category": "RAPID_DOWN" if direction == "BEARISH" else "RAPID_UP",
        "direction": direction,
        "reason": (
            f"SOXL {minutes}분 변화 {change_pct:+.2f}% "
            f"(급변 기준 ±{threshold_pct:.2f}%) — {movement} 감지"
        ),
        "horizon_minutes": minutes,
        "threshold_pct": threshold_pct,
        "move_pct": round(change_pct, 4),
    })
    return result
