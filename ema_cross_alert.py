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
    min_gap_510_pct: float = 0.0,
    min_gap_520_pct: float = 0.0,
    confirm_bars: int = 2,
    candidate_lookback_bars: int = 10,
) -> dict[str, Any]:
    """Track a fresh cross and alert after sustained same-direction EMA gaps.

    Only a fresh primary EMA5/EMA20 cross may establish or re-arm a candidate.
    EMA5/EMA10 crosses are auxiliary and must never restart an existing candidate.
    EMA5 must then align with EMA10 and EMA20 in the candidate direction;
    no minimum percentage separation is required. The candidate expires after
    its lookback window.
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



def update_ema_candidate_story_state(
    state: dict[str, Any],
    *,
    market: str,
    session_date: str,
    bar_key: str,
    cross_direction: str = "",
    cross_source: str = "EMA520",
    ema5: float,
    ema10: float,
    ema20: float,
    ema20_slope_pct: float | None = None,
    ema20_trend_direction: str = "UNKNOWN",
    structure_blocked: bool = False,
    structure_level: float | None = None,
    adaptive_fast_mode: str = "NOT_APPLICABLE",
    required_bars: int = 2,
    lookback_bars: int = 10,
    final_direction: str = "NEUTRAL",
    direction_changed: bool = False,
    final_source: str = "",
) -> dict[str, Any]:
    """Track a completed-bar EMA candidate narrative without changing trade decisions.

    Candidate messages are emitted only on lifecycle transitions: start, strengthen,
    weaken, structural wait, confirmed, invalidated, or expired. Repeated polls of the
    same completed bar are idempotent.
    """
    if not isinstance(state, dict):
        raise TypeError("state must be a dictionary")

    mode = str(market or "").upper().strip()
    if mode not in ("KOR", "USA"):
        mode = "KOR"
    date_key = str(session_date or "").strip()
    key = str(bar_key or "").strip()
    cross = str(cross_direction or "").upper().strip()
    source = str(cross_source or "").upper().strip()
    final = str(final_direction or "").upper().strip()
    trend = str(ema20_trend_direction or "UNKNOWN").upper().strip()
    fast_mode = str(adaptive_fast_mode or "NOT_APPLICABLE").upper().strip()

    def _number(value):
        try:
            result = float(value)
            return result if isfinite(result) else None
        except (TypeError, ValueError, OverflowError):
            return None

    value5, value10, value20 = _number(ema5), _number(ema10), _number(ema20)
    slope = _number(ema20_slope_pct)
    level = _number(structure_level)
    required = max(1, min(10, int(required_bars or 2)))
    lookback = max(required, min(60, int(lookback_bars or 10)))
    if not key or min(
        (value for value in (value5, value10, value20) if value is not None),
        default=0.0,
    ) <= 0 or any(value is None for value in (value5, value10, value20)):
        return {
            "events": [],
            "candidate": None,
            "duplicate": False,
            "reason": "missing completed-bar key or EMA values",
        }

    tracker = state.setdefault("ema_candidate_story", {})
    if not isinstance(tracker, dict) or str(tracker.get("session_date") or "") != date_key:
        tracker = {
            "session_date": date_key,
            "last_bar_key": "",
            "candidate": None,
        }
        state["ema_candidate_story"] = tracker

    if str(tracker.get("last_bar_key") or "") == key:
        candidate = tracker.get("candidate")
        return {
            "events": [],
            "candidate": dict(candidate) if isinstance(candidate, dict) else None,
            "duplicate": True,
            "reason": "duplicate completed bar",
        }

    tracker["last_bar_key"] = key
    candidate = tracker.get("candidate")
    if not isinstance(candidate, dict):
        candidate = None

    events: list[dict[str, Any]] = []
    is_primary_cross = source == "EMA520" and cross in ("BULLISH", "BEARISH")
    new_candidate = False

    if is_primary_cross and candidate and candidate.get("direction") != cross:
        events.append({
            "type": "INVALIDATED",
            "direction": str(candidate.get("direction") or "NEUTRAL"),
            "reason": "반대 방향의 새로운 EMA5/EMA20 교차 발생",
            "age_bars": int(candidate.get("age_bars", 0) or 0),
            "streak_count": int(candidate.get("streak_count", 0) or 0),
        })
        candidate = None

    if is_primary_cross and candidate is None:
        candidate = {
            "direction": cross,
            "start_bar_key": key,
            "age_bars": 0,
            "streak_count": 0,
            "stage": "FORMING",
        }
        new_candidate = True
    elif candidate is not None:
        candidate["age_bars"] = max(0, int(candidate.get("age_bars", 0) or 0)) + 1

    if candidate is None:
        tracker["candidate"] = None
        if events:
            return {
                "events": events,
                "candidate": None,
                "duplicate": False,
                "reason": "candidate invalidated",
            }
        return {
            "events": [],
            "candidate": None,
            "duplicate": False,
            "reason": "no active EMA520 candidate",
        }

    target = str(candidate.get("direction") or "NEUTRAL").upper()
    sign = 1.0 if target == "BULLISH" else -1.0
    if target == "BULLISH":
        aligned = bool(value5 > value10 > value20)
    else:
        aligned = bool(value5 < value10 < value20)

    previous_stage = str(candidate.get("stage") or "FORMING").upper()
    previous_streak = max(0, int(candidate.get("streak_count", 0) or 0))
    streak = previous_streak + 1 if aligned else 0
    slope_aligned = bool(slope is not None and slope * sign >= 0.01)
    trend_supportive = trend in (target, "FLAT", "OFF", "UNKNOWN", "WARMUP")
    fast_approved = fast_mode == "FAST"
    blocked = bool(structure_blocked and not fast_approved)

    if blocked:
        stage = "STRUCTURE_WAIT"
    elif streak >= required and slope_aligned and trend_supportive:
        stage = "SUPPORTED"
    elif streak >= required:
        stage = "ALIGNED"
    elif aligned:
        stage = "FORMING"
    else:
        stage = "WEAKENED" if previous_stage != "FORMING" else "FORMING"

    candidate.update({
        "age_bars": max(0, int(candidate.get("age_bars", 0) or 0)),
        "streak_count": streak,
        "stage": stage,
        "last_bar_key": key,
        "long_trend": trend,
        "structure_blocked": blocked,
    })

    if new_candidate:
        if bool(direction_changed) and final == target:
            event_type = "CONFIRMED"
            reason = "같은 완료봉에서 EMA 후보와 최종 방향이 함께 확정"
        else:
            event_type = "STARTED"
            reason = "완료 1분봉 EMA5/EMA20 교차로 관찰 후보 시작"
        events.append({
            "type": event_type,
            "direction": target,
            "reason": reason,
            "age_bars": candidate["age_bars"],
            "streak_count": streak,
            "required_bars": required,
        })
    elif bool(direction_changed) and final == target:
        events.append({
            "type": "CONFIRMED",
            "direction": target,
            "reason": f"최종 방향 엔진에서 {target} 방향 확정",
            "age_bars": candidate["age_bars"],
            "streak_count": streak,
            "required_bars": required,
            "confirmed_by": str(final_source or "EMA520_CROSS"),
        })
    elif bool(direction_changed) and final in ("BULLISH", "BEARISH") and final != target:
        events.append({
            "type": "INVALIDATED",
            "direction": target,
            "reason": f"최종 확정 방향이 반대 방향 {final}으로 변경",
            "age_bars": candidate["age_bars"],
            "streak_count": streak,
        })
        candidate = None
    elif stage != previous_stage:
        if stage == "STRUCTURE_WAIT":
            transition = "WAITING"
        elif stage == "WEAKENED":
            transition = "WEAKENED"
        elif stage in ("ALIGNED", "SUPPORTED") and previous_stage not in ("ALIGNED", "SUPPORTED"):
            transition = "STRENGTHENED"
        elif stage == "ALIGNED" and previous_stage == "SUPPORTED":
            transition = "WEAKENED"
        elif stage == "SUPPORTED" and previous_stage == "ALIGNED":
            transition = "STRENGTHENED"
        else:
            transition = ""
        if transition:
            events.append({
                "type": transition,
                "direction": target,
                "reason": {
                    "WAITING": "장기 60봉 구조가 아직 후보 방향과 반대",
                    "WEAKENED": "EMA5/EMA10/EMA20 정렬 또는 단기 기울기가 약화",
                    "STRENGTHENED": "EMA 정렬·지속 조건이 이전 단계보다 개선",
                }[transition],
                "age_bars": candidate["age_bars"],
                "streak_count": streak,
                "required_bars": required,
            })

    if candidate is not None and candidate["age_bars"] > lookback:
        events.append({
            "type": "EXPIRED",
            "direction": target,
            "reason": f"{lookback}개 완료봉 안에 다음 확정 조건을 충족하지 못함",
            "age_bars": candidate["age_bars"],
            "streak_count": streak,
        })
        candidate = None

    if any(event.get("type") == "CONFIRMED" for event in events):
        candidate = None

    tracker["candidate"] = dict(candidate) if isinstance(candidate, dict) else None
    return {
        "events": events,
        "candidate": dict(candidate) if isinstance(candidate, dict) else None,
        "duplicate": False,
        "reason": "candidate lifecycle updated",
        "direction": target,
        "age_bars": int(candidate.get("age_bars", 0) or 0) if candidate else None,
        "streak_count": int(candidate.get("streak_count", 0) or 0) if candidate else None,
        "stage": str(candidate.get("stage") or "") if candidate else "",
        "required_bars": required,
    }


def build_ema_candidate_story_message(
    market: str,
    events: list[dict[str, Any]],
    snapshot: dict[str, Any],
) -> str:
    """Render a factual Korean narrative for EMA candidate lifecycle transitions."""
    mode = str(market or "").upper().strip()
    mode = mode if mode in ("KOR", "USA") else "KOR"
    data = snapshot if isinstance(snapshot, dict) else {}
    items = [item for item in (events or []) if isinstance(item, dict)]
    if not items:
        return ""

    def _num(key):
        try:
            value = float(data.get(key))
            return value if isfinite(value) else None
        except (TypeError, ValueError, OverflowError):
            return None

    def _pct(value):
        return "미확인" if value is None else f"{value:+.3f}%"

    def _price(value, usa=False):
        if value is None:
            return "미확인"
        return f"${value:,.2f}" if usa else f"{value:,.0f}원"

    direction = str(data.get("candidate_direction") or items[-1].get("direction") or "NEUTRAL").upper()
    word = "상승" if direction == "BULLISH" else "하락" if direction == "BEARISH" else "중립"
    icon = "🟢" if direction == "BULLISH" else "🔴" if direction == "BEARISH" else "🟡"
    # The first light is the active final direction; the second is the provisional candidate.
    current_direction = str(data.get("final_direction") or "NEUTRAL").upper()
    current_icon = (
        "🟢" if current_direction == "BULLISH"
        else "🔴" if current_direction == "BEARISH"
        else "🟡"
    )
    event_types = [str(item.get("type") or "").upper() for item in items]

    def _confirmed_entry_opinion():
        """Return an observation-only ETF BUY opinion for confirmed directions."""
        if "CONFIRMED" not in event_types:
            return None

        if direction not in ("BULLISH", "BEARISH"):
            return ("🟡 매수 의견: 판단 보류", ["확정 방향을 확인할 수 없음"])

        sign = 1.0 if direction == "BULLISH" else -1.0
        asset = (
            "SOXL" if mode == "USA" and direction == "BULLISH"
            else "SOXS" if mode == "USA"
            else "KODEX 200" if direction == "BULLISH"
            else "KODEX 인버스 2X"
        )
        reasons = []

        final_direction = str(data.get("final_direction") or "NEUTRAL").upper()
        if final_direction != direction:
            reasons.append("최종 방향과 후보 방향이 일치하지 않음")

        ema5, ema10, ema20 = _num("ema5"), _num("ema10"), _num("ema20")
        if None in (ema5, ema10, ema20):
            reasons.append("EMA5/EMA10/EMA20 값 확인 불가")
        else:
            aligned = (
                ema5 > ema10 > ema20 if direction == "BULLISH"
                else ema5 < ema10 < ema20
            )
            if not aligned:
                reasons.append("EMA5/EMA10/EMA20 정렬이 후보 방향과 일치하지 않음")

        short_slope = _num("ema20_slope_pct")
        if short_slope is None or short_slope * sign < 0.01:
            reasons.append("단기 EMA20 기울기가 후보 방향을 충분히 지지하지 않음")

        long_trend = str(data.get("ema20_trend_direction") or "UNKNOWN").upper()
        if long_trend not in (direction, "FLAT", "OFF", "UNKNOWN", "WARMUP"):
            reasons.append(f"장기 EMA20 추세가 {long_trend}로 후보 방향과 반대")

        long_slope = _num("ema20_trend_slope_pct")
        if long_slope is not None and long_slope * sign < -0.01:
            reasons.append(f"장기 EMA20 기울기({_pct(long_slope)})가 후보 방향과 반대")

        if bool(data.get("structure_blocked", False)):
            reasons.append("60봉 장기 가격 구조 잠금이 해제되지 않음")
        if bool(data.get("ema520_warmup_active", False)):
            reasons.append("EMA 완료봉 워밍업이 아직 끝나지 않음")

        if data.get("entry_filter_allowed") is False:
            filter_reason = str(data.get("entry_filter_reason") or "").strip()
            reasons.append(
                "기존 Quant 진입 필터 미충족"
                + (f": {filter_reason}" if filter_reason else "")
            )

        if mode == "USA":
            if direction == "BULLISH" and bool(data.get("nq_risk_blocked", False)):
                reasons.append("기존 나스닥 선물 위험 필터가 SOXL 신규 진입을 차단")
            if bool(data.get("macro_block_all", False)):
                reasons.append("기존 USA 거시 위험 필터가 신규 진입을 차단")
            if direction == "BULLISH" and bool(data.get("macro_block_bullish", False)):
                reasons.append("기존 USA 위험회피 필터가 SOXL 신규 진입을 차단")

            nq5, nq15 = _num("nq_change_5m_pct"), _num("nq_change_15m_pct")
            nq_opposing = [
                label for label, value in (("5분", nq5), ("15분", nq15))
                if value is not None and value * sign < 0
            ]
            if len(nq_opposing) == 2:
                reasons.append("나스닥 선물 5분·15분 흐름이 모두 후보 방향과 반대")
            elif len(nq_opposing) == 1:
                reasons.append(f"나스닥 선물 {nq_opposing[0]} 흐름이 후보 방향과 반대")

            soxx15 = _num("soxx_change_15m_pct")
            if soxx15 is not None and soxx15 * sign < 0:
                reasons.append("SOXX 15분 흐름이 후보 방향과 반대")

        if reasons:
            return (f"🟡 매수 의견: {asset} 매수 대기", reasons)
        return (f"🟢 매수 의견: {asset} 매수 우위 (진입 검토)", [])

    if "CONFIRMED" in event_types:
        title = f"{icon} [{mode} {word} 후보 확정]"
        intro = f"관찰 중이던 {word} 후보가 최종 방향 엔진에서 확정 방향으로 승격됐습니다."
    elif "STARTED" in event_types:
        cross_name = "골든크로스" if direction == "BULLISH" else "데드크로스"
        title = f"{icon} [{mode} EMA5/EMA20 {cross_name} 감지 — {word} 검증 중]"
        intro = (
            f"완료 1분봉에서 EMA5/EMA20 {cross_name}가 감지되어 {word} 방향을 관찰합니다. "
            "아직 최종 방향 확정이 아니며, EMA5/EMA10/EMA20 정렬과 EMA20 기울기를 추가 확인해야 합니다."
        )
    elif "WAITING" in event_types:
        title = f"{icon} [{mode} {word} 후보 — 장기 구조 확인 대기]"
        intro = "단기 EMA 정렬은 나타났지만, 장기 가격 구조가 후보 방향을 아직 허용하지 않습니다."
    elif "STRENGTHENED" in event_types:
        title = f"{icon} [{mode} {word} 후보 강화]"
        intro = "EMA 정렬과 지속 조건이 이전 관찰 단계보다 개선됐습니다."
    elif "WEAKENED" in event_types:
        title = f"{icon} [{mode} {word} 후보 약화]"
        intro = "EMA 정렬 또는 단기 기울기가 약해져 아직 확정하기 어렵습니다."
    elif "INVALIDATED" in event_types:
        title = f"{current_icon} [{mode} {word} 후보 무효화]"
        intro = f"기존 {word} 후보를 유지할 근거가 사라졌습니다."
    elif "EXPIRED" in event_types:
        title = f"{current_icon} [{mode} {word} 후보 만료]"
        intro = f"{word} 후보가 정해진 관찰 기간 안에 다음 조건으로 진행하지 못해 종료됐습니다."
    else:
        title = f"{icon} [{mode} {word} 후보 관찰]"
        intro = f"{word} 후보의 진행 상황을 업데이트합니다."

    lines = [
        title,
        f"• 관찰 시각: {data.get('time_kst') or '-'} KST | 완료봉: {data.get('bar_key') or '-'}",
        intro,
    ]

    for item in items:
        item_type = str(item.get("type") or "").upper()
        if item_type == "INVALIDATED":
            old_word = "상승" if item.get("direction") == "BULLISH" else "하락"
            lines.append(f"• 이전 {old_word} 후보 종료: {item.get('reason') or '반대 방향 변화'}")
        elif item_type == "CONFIRMED":
            lines.append(f"• 확정 근거: EMA5/EMA20 최종 방향 엔진에서 {word} 방향이 확인됨")
        elif item_type == "EXPIRED":
            lines.append(f"• 후보 종료 이유: {item.get('reason')}")
        elif item_type in ("WAITING", "WEAKENED", "STRENGTHENED"):
            lines.append(f"• 진행 변화: {item.get('reason')}")

    ema5, ema10, ema20 = _num("ema5"), _num("ema10"), _num("ema20")
    gap510, gap520 = _num("gap_510_pct"), _num("gap_520_pct")
    fully_aligned = False
    if ema5 is not None and ema10 is not None and ema20 is not None:
        alignment = (
            "EMA5 > EMA10 > EMA20"
            if direction == "BULLISH" and ema5 > ema10 > ema20
            else "EMA5 < EMA10 < EMA20"
            if direction == "BEARISH" and ema5 < ema10 < ema20
            else "아직 완전 정렬되지 않음"
        )
        lines.append(
            f"• 왜 후보인가: {alignment} | EMA5/10 이격 {_pct(gap510)} | EMA5/20 이격 {_pct(gap520)}"
        )
        relation_510 = "상승" if ema5 > ema10 else "하락" if ema5 < ema10 else "중립"
        relation_520 = "상승" if ema5 > ema20 else "하락" if ema5 < ema20 else "중립"
        fully_aligned = (
            ema5 > ema10 > ema20 if direction == "BULLISH"
            else ema5 < ema10 < ema20
        )
        lines.append(
            f"• 교차/정렬 점검: EMA5/20 {('골든크로스' if direction == 'BULLISH' else '데드크로스')} 감지 | "
            f"EMA5/10 {relation_510} 배열 | EMA5/20 {relation_520} 배열 | "
            f"{word} 3중 정렬 {'충족' if fully_aligned else '미충족'}"
        )
        lines.append(
            f"• EMA20 기울기: 단기 {_pct(_num('ema20_slope_pct'))} | "
            f"장기 {_pct(_num('ema20_trend_slope_pct'))} ({data.get('ema20_trend_direction') or 'UNKNOWN'})"
        )

    structure_blocked = bool(data.get("structure_blocked", False))
    structure_level = _num("structure_level")
    fast_mode = str(data.get("adaptive_fast_mode") or "").upper()
    fast_score = _num("adaptive_fast_score")
    if structure_blocked:
        level_label = "직전 60봉 고점" if direction == "BULLISH" else "직전 60봉 저점"
        action = "상향 돌파" if direction == "BULLISH" else "하향 이탈"
        lines.append(
            f"• 장기 구조: {level_label} {(_price(structure_level, mode == 'USA'))} 미해결 — "
            f"완료봉 종가 {action} 또는 적응형 FAST 승인 필요"
        )
    elif data.get("structure_level") is not None:
        lines.append(f"• 장기 구조: 현재 {word} 후보를 막는 60봉 구조 잠금은 해제된 상태")

    current_direction = str(data.get("final_direction") or "NEUTRAL").upper()
    if current_direction in ("BULLISH", "BEARISH"):
        current_word = "상승" if current_direction == "BULLISH" else "하락"
        lines.append(f"• 현재 최종 방향: {current_word} (후보와 별도 관리)")
    else:
        lines.append("• 현재 최종 방향: 아직 확정되지 않음")

    bos_direction = str(data.get("bos_direction") or "NEUTRAL").upper()
    bos_status = str(data.get("bos_status") or "WAIT").upper()
    if bos_direction in ("BULLISH", "BEARISH"):
        bos_word = "상승" if bos_direction == "BULLISH" else "하락"
        alignment_word = "후보와 같은 방향" if bos_direction == direction else "후보와 반대 방향"
        lines.append(
            f"• 5분 구조 참고: {bos_word} {data.get('bos_event_type') or 'BOS/CHoCH'} "
            f"({bos_status}, {alignment_word})"
        )
    else:
        lines.append(f"• 5분 구조 참고: {data.get('bos_reason') or '완료 5분봉 구조 이벤트 대기'}")
    lines.append("• 역할: 1분 EMA가 기본 방향 기준이고, 5분 BOS/CHoCH는 구조·보유 포지션 관리 참고")

    if mode == "USA":
        nq5, nq15, soxx15 = _num("nq_change_5m_pct"), _num("nq_change_15m_pct"), _num("soxx_change_15m_pct")
        if nq5 is not None or nq15 is not None:
            lines.append(
                f"• 나스닥 선물: 5분 {_pct(nq5)} | 15분 {_pct(nq15)}"
                + (f" | SOXX 15분 {_pct(soxx15)}" if soxx15 is not None else "")
            )
            if nq15 is not None and ((direction == "BULLISH" and nq15 < 0) or (direction == "BEARISH" and nq15 > 0)):
                lines.append("• 시장 배경: 나스닥 선물의 단기 흐름은 후보 방향과 반대입니다.")
            elif nq15 is not None:
                lines.append("• 시장 배경: 나스닥 선물의 15분 흐름은 후보 방향을 참고 지원합니다.")
        else:
            lines.append("• 시장 배경: 나스닥 선물 5/15분 데이터는 현재 확인되지 않습니다.")
        if data.get("nq_risk_blocked") or data.get("macro_block_all") or (
            direction == "BULLISH" and data.get("macro_block_bullish")
        ):
            lines.append("• 신규진입 위험: 시장 위험 필터가 현재 매수를 보류하고 있습니다. 방향 판정과 별개입니다.")

    _entry_opinion = _confirmed_entry_opinion()
    if _entry_opinion:
        opinion_text, opinion_reasons = _entry_opinion
        lines.append(opinion_text)
        for _reason in opinion_reasons:
            lines.append(f"  - 대기 이유: {_reason}")
        lines.append("• 주문 실행: 위 의견과 별도이며 /auto·세션·보유/재진입·수량·가격·위험 게이트에서 최종 판정")

    candidate = data.get("candidate") if isinstance(data.get("candidate"), dict) else {}
    if candidate:
        streak = int(candidate.get("streak_count", 0) or 0)
        age = int(candidate.get("age_bars", 0) or 0)
        required = int(data.get("required_bars", candidate.get("required_bars", 2)) or 2)
        lines.append(f"• 진행도: 정렬 확인 {streak}/{required}개 완료봉 | 후보 경과 {age}/{int(data.get('lookback_bars', 10) or 10)}봉")
        if structure_blocked:
            lines.append(
                "• 다음 단계: 장기 구조 저항/지지 해소를 확인해야 합니다. 구조가 해소되기 전에는 일반 후보만으로 최종 방향을 바꾸지 않습니다."
            )
        elif streak < required:
            if not fully_aligned:
                lines.append(
                    f"• 미충족 조건: EMA5/EMA10/EMA20의 {word} 3중 정렬이 아직 아닙니다. 교차 감지만으로 방향을 확정하지 않습니다."
                )
            lines.append(
                f"• 다음 단계: EMA 정렬을 {required}개 완료봉까지 유지하고, EMA20 단기 기울기도 후보 방향을 지지해야 합니다."
            )
        elif str(candidate.get("stage") or "").upper() == "ALIGNED":
            lines.append(
                "• 미충족 조건: 3중 EMA 정렬은 유지됐지만 EMA20 기울기 또는 장기 추세 지지가 부족합니다. 최종 방향 확정은 보류합니다."
            )
        elif fast_mode != "FAST":
            lines.append("• 다음 단계: EMA 완료봉 확인과 최종 방향 이벤트 순서를 기다립니다.")
        else:
            lines.append(f"• 강한 반전 조건: 적응형 FAST {int(fast_score) if fast_score is not None else '-'}점 승인 상태")

    if "CONFIRMED" in event_types:
        lines.append(
            "• 알림 구분: 매수 의견은 현재 지표에 따른 참고 판단이며 주문·체결 알림이 아닙니다. "
            "실제 주문·체결·손절·청산은 기존 매매·위험 관리 경로에서 별도 판정·알림됩니다."
        )
    else:
        lines.append(
            "• 알림 구분: 관찰 후보 보고서이며 매수/매도 지시나 주문·체결 알림이 아닙니다. "
            "실제 주문·체결·손절·청산은 기존 매매·위험 관리 경로에서 별도 알림으로 전달됩니다."
        )
    return "\n".join(lines)
