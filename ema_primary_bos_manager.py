"""EMA-first direction policy and a rolling completed-bar whipsaw circuit breaker."""
from __future__ import annotations

from datetime import datetime, timedelta
from math import isfinite, sqrt
from zoneinfo import ZoneInfo


_KST = ZoneInfo("Asia/Seoul")

_DIRECTIONS = {"BULLISH", "BEARISH"}
_CHOCH_TYPES = {"CHOCH", "BULLISH_CHOCH", "BEARISH_CHOCH"}
_BOS_TYPES = {"BOS", "BULLISH_BOS", "BEARISH_BOS"}


def _direction(value: object) -> str:
    value = str(value or "").upper().strip()
    return value if value in _DIRECTIONS else "NEUTRAL"




def update_primary_direction_signal_latch(
    state: object,
    direction: object,
    *,
    signal_candidate: object = False,
    new_primary_regime: object = False,
) -> dict:
    """Allow one same-direction EMA re-entry signal in each primary-trend regime.

    Existing persisted regimes without this latch are treated as already
    notified, preventing an upgrade from replaying a same-direction alert.
    A newly selected or confirmed changed primary regime resets the latch.
    """
    current = dict(state) if isinstance(state, dict) else {}
    target = _direction(direction)
    if target not in _DIRECTIONS:
        return {
            "state": current,
            "direction": target,
            "emit": False,
            "emitted": bool(current.get("direction_signal_emitted", True)),
        }

    latched_direction = _direction(
        current.get("direction_signal_latch_direction")
    )
    if bool(new_primary_regime):
        current["direction_signal_latch_direction"] = target
        current["direction_signal_emitted"] = False
    elif latched_direction != target:
        # Migration rule: an already-running primary trend may have emitted
        # its direction before this latch existed, so do not replay it.
        current["direction_signal_latch_direction"] = target
        current["direction_signal_emitted"] = True

    emitted = bool(current.get("direction_signal_emitted", True))
    should_emit = bool(signal_candidate) and not emitted
    if should_emit:
        current["direction_signal_emitted"] = True

    return {
        "state": current,
        "direction": target,
        "emit": should_emit,
        "emitted": bool(current.get("direction_signal_emitted", True)),
    }


def classify_bos_ema_relation(ema_direction: object, bos_direction: object) -> dict:
    """Classify a completed 5m structure event against the EMA520 direction at event time."""
    ema = _direction(ema_direction)
    bos = _direction(bos_direction)
    if ema not in _DIRECTIONS or bos not in _DIRECTIONS:
        return {
            "ema_direction": ema,
            "bos_direction": bos,
            "relation": "NO_BASELINE",
            "context_event_type": "UNCLASSIFIED",
            "countertrend": False,
        }
    countertrend = ema != bos
    return {
        "ema_direction": ema,
        "bos_direction": bos,
        "relation": "COUNTERTREND" if countertrend else "ALIGNED",
        "context_event_type": "CHOCH" if countertrend else "BOS",
        "countertrend": countertrend,
    }


def resolve_trade_alert_previous_direction(
    previous_final_direction: object,
    quant_result: object,
    current_direction: object = None,
) -> str:
    """Choose the left side of a trade alert's direction transition.

    A newly confirmed EMA520 event carries its own pre-cross direction. The
    persisted FINAL signal may already have been synchronized to the new value
    by the time Telegram is composed, so only a fresh changed EMA event may
    override the previous FINAL direction.
    """
    result = quant_result if isinstance(quant_result, dict) else {}
    source = str(
        result.get("FINAL_DIRECTION_EVENT_APPLIED_SOURCE") or ""
    ).upper().strip()
    prior_ema = _direction(result.get("EMA520_PREVIOUS_DIRECTION"))
    current = _direction(
        current_direction
        if current_direction is not None
        else result.get("FINAL_SIGNAL_DIRECTION")
    )
    if (
        source == "EMA520_CROSS"
        and bool(result.get(
            "EMA520_ACTIONABLE_DIRECTION_CHANGED",
            result.get("EMA520_DIRECTION_CHANGED", False),
        ))
        and prior_ema in _DIRECTIONS
        and current in _DIRECTIONS
        and prior_ema != current
    ):
        return prior_ema
    return _direction(previous_final_direction)


def evaluate_adaptive_fast_reversal(
    direction: object,
    *,
    move_1m_pct: object,
    move_3m_pct: object,
    atr_pct: object,
    relative_volume: object,
    ema20_slope_3_pct: object,
    ema20_slope_20_pct: object,
    prior_5bar_breakout: object,
    ema510_aligned: object,
    directional_bars: object = 0,
    recent_flip_count: object = 0,
    metrics_ready: object = True,
    fast_score_threshold: object = 8,
) -> dict:
    """Score a completed-bar USA EMA reversal using volatility, volume and structure.

    FAST is allowed only when the data is complete, no recent flip is present,
    the impulse is large relative to recent ATR, relative volume is elevated,
    a prior-five-bar boundary is broken, and the short EMA20 slope agrees.
    Otherwise the caller must retain completed-bar confirmation.
    """
    target = _direction(direction)
    sign = 1.0 if target == "BULLISH" else -1.0 if target == "BEARISH" else 0.0

    def _number(value):
        try:
            number = float(value)
            return number if isfinite(number) else None
        except (TypeError, ValueError, OverflowError):
            return None

    move_1m = _number(move_1m_pct)
    move_3m = _number(move_3m_pct)
    atr = _number(atr_pct)
    rvol = _number(relative_volume)
    slope_3 = _number(ema20_slope_3_pct)
    slope_20 = _number(ema20_slope_20_pct)
    try:
        flips = max(0, int(recent_flip_count or 0))
    except (TypeError, ValueError, OverflowError):
        flips = 0
    try:
        bars = max(0, min(3, int(directional_bars or 0)))
    except (TypeError, ValueError, OverflowError):
        bars = 0
    try:
        threshold = max(1, min(10, int(fast_score_threshold or 8)))
    except (TypeError, ValueError, OverflowError):
        threshold = 8

    ready = bool(
        metrics_ready and sign
        and move_1m is not None and move_3m is not None
        and atr is not None and atr > 0
        and rvol is not None and rvol > 0
        and slope_3 is not None
    )
    signed_1m = move_1m * sign if move_1m is not None else None
    signed_3m = move_3m * sign if move_3m is not None else None
    ratio_1m = signed_1m / atr if signed_1m is not None and atr else None
    ratio_3m = signed_3m / (atr * sqrt(3.0)) if signed_3m is not None and atr else None
    signed_slope_3 = slope_3 * sign if slope_3 is not None else None
    signed_slope_20 = slope_20 * sign if slope_20 is not None else None

    score = 0
    reasons = []
    if ratio_1m is not None:
        if ratio_1m >= 1.0:
            score += 2
            reasons.append("1M_IMPULSE_STRONG")
        elif ratio_1m >= 0.60:
            score += 1
            reasons.append("1M_IMPULSE_PRESENT")
    if ratio_3m is not None:
        if ratio_3m >= 1.20:
            score += 2
            reasons.append("3M_IMPULSE_STRONG")
        elif ratio_3m >= 0.80:
            score += 1
            reasons.append("3M_IMPULSE_PRESENT")
    if rvol is not None:
        if rvol >= 2.0:
            score += 2
            reasons.append("RVOL_SURGE")
        elif rvol >= 1.5:
            score += 1
            reasons.append("RVOL_ELEVATED")
    breakout = bool(prior_5bar_breakout)
    if breakout:
        score += 2
        reasons.append("PRIOR_5BAR_BREAKOUT")
    if signed_slope_3 is not None:
        if signed_slope_3 >= 0.10:
            score += 2
            reasons.append("EMA20_SHORT_SLOPE_STRONG")
        elif signed_slope_3 >= 0.04:
            score += 1
            reasons.append("EMA20_SHORT_SLOPE_ALIGNED")
    if signed_slope_20 is not None and signed_slope_20 > 0:
        score += 1
        reasons.append("EMA20_LONG_SLOPE_ALIGNED")
    if bool(ema510_aligned):
        score += 1
        reasons.append("EMA510_ALIGNED")
    if bars >= 3:
        score += 1
        reasons.append("THREE_DIRECTIONAL_CLOSES")
    if flips:
        score = max(0, score - min(4, flips * 2))
        reasons.append(f"RECENT_FLIPS_{flips}")
    score = max(0, min(10, score))

    short_slope_ok = signed_slope_3 is not None and signed_slope_3 >= 0.04
    impulse_ok = (
        ratio_1m is not None and ratio_1m >= 0.80
        and ratio_3m is not None and ratio_3m >= 0.80
    )
    rvol_ok = rvol is not None and rvol >= 1.50
    fast_allowed = bool(
        ready and flips == 0 and score >= threshold
        and short_slope_ok and impulse_ok and rvol_ok and breakout
    )

    if fast_allowed:
        mode = "FAST"
        required_bars = 1
        reasons.append("FAST_ALL_GATES_PASSED")
    elif flips > 0 or not ready or score <= 3:
        mode = "FAST_BLOCKED"
        required_bars = 3
        if not ready:
            reasons.append("INCOMPLETE_STATISTICS")
        if score <= 3:
            reasons.append("LOW_CONFIDENCE")
    else:
        mode = "CONFIRM_3"
        required_bars = 3
        reasons.append("THREE_BAR_CONFIRMATION")

    return {
        "mode": mode,
        "score": score,
        "score_threshold": threshold,
        "required_bars": required_bars,
        "metrics_ready": ready,
        "impulse_1m_atr": ratio_1m,
        "impulse_3m_atr": ratio_3m,
        "relative_volume": rvol,
        "recent_flip_count": flips,
        "reasons": reasons,
    }




def evaluate_primary_fast_reversal_60bar(
    current_direction: object,
    candidate_direction: object,
    *,
    fast_evaluation: object,
    price_breakout_60bar: object,
    ema520_aligned: object,
    bos_status: object = "WAIT",
    bos_event_type: object = "NONE",
    bos_direction: object = "NEUTRAL",
    bos_new_event: object = False,
    bos_price_action_override: object = False,
    enabled: object = True,
) -> dict:
    """Require a 60-bar range break, approved 1m impulse/volume and fresh 5m BOS.

    CHoCH and 1m price-action overrides are intentionally insufficient. The
    candidate may be latched separately while waiting for the structural BOS.
    """
    active = _direction(current_direction)
    target = _direction(candidate_direction)
    fast = dict(fast_evaluation) if isinstance(fast_evaluation, dict) else {}
    fast_mode = str(fast.get("mode") or "").upper().strip()
    status = str(bos_status or "WAIT").upper().strip()
    event_type = str(bos_event_type or "").upper().strip()
    bos = _direction(bos_direction)

    candidate_ready = bool(
        enabled
        and active in _DIRECTIONS
        and target in _DIRECTIONS
        and target != active
        and fast_mode == "FAST"
        and bool(price_breakout_60bar)
        and bool(ema520_aligned)
    )
    confirmed_bos = bool(
        status == "CONFIRMED"
        and event_type in _BOS_TYPES
        and bos == target
        and bool(bos_new_event)
        and not bool(bos_price_action_override)
    )
    allowed = bool(candidate_ready and confirmed_bos)
    reasons = []
    if candidate_ready:
        reasons.append("60BAR_BREAKOUT_FAST_IMPULSE_VOLUME_EMA")
    if confirmed_bos:
        reasons.append("FRESH_CONFIRMED_5M_BOS")
    if not candidate_ready:
        reasons.append("FAST_CANDIDATE_GATE_NOT_MET")
    elif not confirmed_bos:
        reasons.append("WAITING_FOR_FRESH_5M_BOS")

    return {
        "allowed": allowed,
        "candidate_ready": candidate_ready,
        "current_direction": active,
        "direction": target if allowed else "NEUTRAL",
        "fast_mode": fast_mode,
        "fast_score": fast.get("score"),
        "bos_confirmed": confirmed_bos,
        "bos_status": status,
        "bos_event_type": event_type,
        "bos_direction": bos,
        "reasons": reasons,
    }


def update_primary_fast_reversal_candidate(
    state: object,
    *,
    direction: object,
    candidate_ready: object = False,
    fast_evaluation: object = None,
    bar_key: object = "",
    candidate_invalidated: object = False,
    max_age_bars: object = 15,
) -> dict:
    """Remember a qualified 1m fast reversal while awaiting a matching 5m BOS."""
    current = dict(state) if isinstance(state, dict) else {}
    target = _direction(direction)
    key = str(bar_key or "").strip()
    stored_direction = _direction(current.get("fast_reversal_candidate_direction"))
    stored_eval = current.get("fast_reversal_candidate_fast_evaluation")
    if not isinstance(stored_eval, dict):
        stored_eval = {}

    try:
        age = max(0, int(current.get("fast_reversal_candidate_age_bars", 0) or 0))
    except (TypeError, ValueError, OverflowError):
        age = 0
    try:
        maximum_age = max(1, min(60, int(max_age_bars or 15)))
    except (TypeError, ValueError, OverflowError):
        maximum_age = 15

    started = False
    expired = False
    invalidated = False
    last_key = str(current.get("fast_reversal_candidate_last_bar_key") or "")
    new_bar = bool(key and key != last_key)

    def _clear_candidate():
        current.pop("fast_reversal_candidate_direction", None)
        current.pop("fast_reversal_candidate_age_bars", None)
        current.pop("fast_reversal_candidate_bar_key", None)
        current.pop("fast_reversal_candidate_last_bar_key", None)
        current.pop("fast_reversal_candidate_fast_evaluation", None)

    if stored_direction in _DIRECTIONS and bool(candidate_invalidated):
        _clear_candidate()
        stored_direction = "NEUTRAL"
        stored_eval = {}
        invalidated = True
    elif stored_direction in _DIRECTIONS and new_bar:
        age += 1
        if age > maximum_age:
            _clear_candidate()
            stored_direction = "NEUTRAL"
            stored_eval = {}
            expired = True
        else:
            current["fast_reversal_candidate_age_bars"] = age
            current["fast_reversal_candidate_last_bar_key"] = key

    ready = bool(candidate_ready and target in _DIRECTIONS)
    if ready and stored_direction != target:
        _clear_candidate()
        current.update({
            "fast_reversal_candidate_direction": target,
            "fast_reversal_candidate_age_bars": 0,
            "fast_reversal_candidate_bar_key": key,
            "fast_reversal_candidate_last_bar_key": key,
            "fast_reversal_candidate_fast_evaluation": (
                dict(fast_evaluation) if isinstance(fast_evaluation, dict) else {}
            ),
        })
        stored_direction = target
        stored_eval = current["fast_reversal_candidate_fast_evaluation"]
        age = 0
        started = True

    return {
        "state": current,
        "direction": stored_direction,
        "active": stored_direction in _DIRECTIONS,
        "age_bars": age,
        "max_age_bars": maximum_age,
        "fast_evaluation": dict(stored_eval),
        "started": started,
        "expired": expired,
        "invalidated": invalidated,
        "new_bar": new_bar,
    }




def build_ema_telegram_evidence(quant_result, direction, status_only=False):
    """Build concise, user-readable evidence for confirmed direction Telegram alerts."""
    result = quant_result if isinstance(quant_result, dict) else {}
    direction = str(direction or "NEUTRAL").upper().strip()
    direction_word = "상승" if direction == "BULLISH" else "하락" if direction == "BEARISH" else "중립"

    def _number(key):
        try:
            value = float(result.get(key))
            return value if isfinite(value) else None
        except (TypeError, ValueError, OverflowError):
            return None

    def _pct(value):
        return "미확인" if value is None else f"{value:+.3f}%"

    def _event_word(value):
        event = str(value or "").upper().strip()
        if "CHOCH" in event:
            return "CHoCH"
        if "BOS" in event:
            return "BOS"
        return "구조 이벤트"

    lines = []
    applied_source = str(result.get("FINAL_DIRECTION_EVENT_APPLIED_SOURCE") or "").upper().strip()
    last_source = str(result.get("FINAL_DIRECTION_EVENT_SOURCE") or "").upper().strip()
    event_type = (
        result.get("FINAL_DIRECTION_EVENT_TYPE")
        or result.get("SWING_BOS_5M_EVENT_TYPE")
        or result.get("SWING_BOS_5M_EVENT")
    )
    trigger = str(result.get("EMA520_TRIGGER") or "").upper()
    cross = str(
        result.get("EMA520_CROSS_DIRECTION")
        or result.get("EMA520_RAW_CROSS_DIRECTION")
        or ""
    ).upper().strip()

    if status_only:
        lines.append("• 방향 상태: 저장된 주 추세 방향 복원 (새 교차·신규 주문 신호 아님)")
    elif trigger.startswith("PRIMARY_TREND_FAST_60BAR_CONFIRMED_"):
        lines.append(
            "• 급반전 전환: 60개 완료 1분봉 고점/저점 돌파 + 가격충격·거래량 FAST 승인 + EMA5/EMA20 정렬"
        )
        fast_score = _number("PRIMARY_TREND_FAST_SCORE")
        fast_rvol = _number("PRIMARY_TREND_FAST_RVOL")
        fast_bos = str(result.get("PRIMARY_TREND_FAST_BOS_EVENT") or "BOS").upper().strip()
        fast_details = []
        if fast_score is not None:
            fast_details.append(f"FAST 점수 {int(fast_score)}/10")
        if fast_rvol is not None:
            fast_details.append(f"상대 거래량 {fast_rvol:.2f}배")
        fast_details.append(f"완료 5분봉 {fast_bos} 확정")
        lines.append("• 추가 확인: " + " | ".join(fast_details))
    elif trigger.startswith("PRIMARY_TREND_BREAKOUT_CONFIRMED_") or trigger.startswith(("PRIMARY_TREND_INITIALIZED_FROM_180BAR_", "PRIMARY_TREND_INITIALIZED_FROM_240BAR_")) or trigger.startswith("PRIMARY_TREND_INITIAL_ENTRY_"):
        lines.append(
            "• 방향 확정 근거: 180개 완료 1분봉 주 추세의 고점 돌파/저점 이탈 및 3개 완료봉 확인"
        )
    elif trigger.startswith("PRIMARY_TREND_PULLBACK_RECOVERED_"):
        lines.append(
            "• 관찰: 단기 조정 후 EMA5/EMA20 재정렬 (동일 방향 반복 신호는 제한)"
        )
    elif applied_source == "EMA520_CROSS":
        cross_word = "골든크로스" if direction == "BULLISH" else "데드크로스"
        lines.append(
            f"• 진입 타이밍: EMA5/EMA20 {cross_word} (KIS 완료 1분봉, 주 추세 방향과 일치)"
        )
    elif cross == direction:
        cross_word = "골든크로스" if direction == "BULLISH" else "데드크로스"
        lines.append(
            f"• 방향 확정 근거: EMA5/EMA20 {cross_word} (KIS 완료 1분봉)"
        )
    elif "CONFIRMED" in trigger:
        lines.append("• 방향 확정 근거: EMA5/EMA20 교차 후 완료 1분봉 확인 완료")
    else:
        lines.append("• 방향 기준: EMA5/EMA20 KIS 완료 1분봉의 확정 상태")

    ema_gap = _number("EMA5_EMA20_GAP_PCT")
    ema_slope = _number("EMA20_SLOPE_PCT")
    ema_long_slope = _number("EMA20_TREND_SLOPE_PCT")
    ema_parts = []
    if ema_gap is not None:
        ema_parts.append(f"EMA5/20 이격 {_pct(ema_gap)}")
    if ema_slope is not None:
        ema_parts.append(f"EMA20 단기 기울기 {_pct(ema_slope)}")
    if ema_long_slope is not None:
        ema_parts.append(f"EMA20 장기 기울기 {_pct(ema_long_slope)}")
    if ema_parts:
        lines.append("• EMA 상태: " + " | ".join(ema_parts))

    if not status_only and not trigger.startswith("PRIMARY_TREND_"):
        adaptive_mode = str(result.get("EMA520_ADAPTIVE_FAST_MODE") or "NOT_APPLICABLE").upper().strip()
        adaptive_score = _number("EMA520_ADAPTIVE_FAST_SCORE")
        score_threshold = _number("EMA520_ADAPTIVE_FAST_SCORE_THRESHOLD")
        if score_threshold is None or score_threshold <= 0:
            score_threshold = 8.0
        metrics_ready = bool(result.get("EMA520_ADAPTIVE_FAST_METRICS_READY", False))
        move_1m = _number("EMA520_ADAPTIVE_FAST_MOVE_1M_PCT")
        move_3m = _number("EMA520_ADAPTIVE_FAST_MOVE_3M_PCT")
        atr_pct = _number("EMA520_ADAPTIVE_FAST_ATR_PCT")
        rvol = _number("EMA520_ADAPTIVE_FAST_RVOL")
        recent_flips = int(_number("EMA520_ADAPTIVE_FAST_RECENT_FLIPS") or 0)
        breakout = bool(result.get("EMA520_ADAPTIVE_FAST_BREAKOUT_5BAR", False))
        short_slope = _number("EMA20_SLOPE_PCT")
        sign = 1.0 if direction == "BULLISH" else -1.0 if direction == "BEARISH" else 0.0
        reasons = result.get("EMA520_ADAPTIVE_FAST_REASONS") or []
        if not isinstance(reasons, (list, tuple)):
            reasons = []

        if adaptive_mode in ("FAST", "CONFIRM_3", "FAST_BLOCKED"):
            score_text = (
                f"{int(adaptive_score)}/10점"
                if adaptive_score is not None and metrics_ready
                else "점수 계산 불가"
            )
            if applied_source == "BOS_CHOCH":
                prefix = "EMA 반전 후보 평가"
            else:
                prefix = "전환 속도 판정"

            if adaptive_mode == "FAST":
                lines.append(
                    f"• {prefix}: FAST 승인 ({score_text}, 기준 {int(score_threshold)}점) — 완료 1개 봉으로 확정"
                )
            else:
                lines.append(
                    f"• {prefix}: FAST 보류 ({score_text}, 기준 {int(score_threshold)}점) — 완료 1분봉 3개 확인"
                )

            metric_parts = []
            if move_1m is not None:
                metric_parts.append(f"1분 변화 {_pct(move_1m)}")
            if move_3m is not None:
                metric_parts.append(f"3분 변화 {_pct(move_3m)}")
            if atr_pct is not None:
                metric_parts.append(f"ATR {_pct(atr_pct)}")
            if rvol is not None:
                metric_parts.append(f"상대 거래량 {rvol:.2f}배")
            metric_parts.append("직전 5봉 돌파" if breakout else "직전 5봉 돌파 없음")
            metric_parts.append(f"최근 10분 반전 {recent_flips}회")
            if short_slope is not None:
                metric_parts.append(f"EMA20 기울기 {_pct(short_slope)}")
            lines.append("• 평가 데이터: " + " | ".join(metric_parts))

            if adaptive_mode == "FAST":
                reason_labels = {
                    "1M_IMPULSE_STRONG": "1분 가격 충격 강함",
                    "1M_IMPULSE_PRESENT": "1분 가격 충격 확인",
                    "3M_IMPULSE_STRONG": "3분 가격 충격 강함",
                    "3M_IMPULSE_PRESENT": "3분 가격 충격 확인",
                    "RVOL_SURGE": "거래량 급증",
                    "RVOL_ELEVATED": "거래량 증가",
                    "PRIOR_5BAR_BREAKOUT": "직전 5봉 경계 돌파",
                    "EMA20_SHORT_SLOPE_STRONG": "EMA20 단기 기울기 강함",
                    "EMA20_SHORT_SLOPE_ALIGNED": "EMA20 단기 기울기 방향 일치",
                    "EMA20_LONG_SLOPE_ALIGNED": "EMA20 장기 기울기 방향 일치",
                    "EMA510_ALIGNED": "EMA5/EMA10 정렬 일치",
                    "THREE_DIRECTIONAL_CLOSES": "최근 완료봉 3개 방향 일치",
                }
                passed = [reason_labels[item] for item in reasons if item in reason_labels]
                if passed:
                    lines.append("• FAST 승인 근거: " + " · ".join(passed[:5]))
                else:
                    lines.append("• FAST 승인 근거: 가격 충격·거래량·돌파·EMA 기울기 필수 조건 통과")
            else:
                missing = []
                if not metrics_ready:
                    missing.append("가격·거래량·ATR 통계 부족")
                else:
                    if recent_flips > 0:
                        missing.append(f"최근 10분 방향 반전 {recent_flips}회")
                    if atr_pct is None or atr_pct <= 0:
                        missing.append("ATR 기준값 부족")
                    else:
                        ratio_1m = (move_1m * sign / atr_pct) if move_1m is not None else None
                        ratio_3m = (
                            move_3m * sign / (atr_pct * 3.0 ** 0.5)
                            if move_3m is not None else None
                        )
                        if ratio_1m is None or ratio_1m < 0.80:
                            missing.append("1분 가격 충격 부족")
                        if ratio_3m is None or ratio_3m < 0.80:
                            missing.append("3분 가격 충격 부족")
                    if rvol is None or rvol < 1.50:
                        missing.append("상대 거래량 1.50배 미달")
                    if not breakout:
                        missing.append("직전 5봉 고점/저점 돌파 미확인")
                    signed_slope = short_slope * sign if short_slope is not None else None
                    if signed_slope is None or signed_slope < 0.04:
                        missing.append("EMA20 단기 기울기 약함 또는 반대")
                if adaptive_score is not None and metrics_ready and adaptive_score < score_threshold:
                    missing.append(f"가중 점수 {int(adaptive_score)}점으로 기준 미달")
                if not missing:
                    missing.append("FAST 필수 조건 일부 미충족")
                lines.append("• FAST 보류 사유: " + " · ".join(missing[:6]))
        elif "CONFIRMED" in trigger:
            lines.append("• 전환 확인: EMA5/EMA20 교차 후 완료 1분봉 확인 완료")
        else:
            lines.append("• 전환 확인: FAST 반전 평가 대상이 아닌 기본 EMA 방향 상태")

    bos_status = str(result.get("SWING_BOS_5M_STATUS") or "WAIT").upper().strip()
    bos_event = str(result.get("SWING_BOS_5M_EVENT_TYPE") or result.get("SWING_BOS_5M_EVENT") or "").upper().strip()
    bos_direction = str(result.get("SWING_BOS_5M_DIRECTION") or "").upper().strip()
    structure_bias = str(result.get("SWING_BOS_5M_STRUCTURE_BIAS") or "").upper().strip()
    bos_word = "상승" if bos_direction == "BULLISH" else "하락" if bos_direction == "BEARISH" else "중립"
    if bos_status in ("CONFIRMED", "ACTIVE") and "CHOCH" in bos_event:
        lines.append(f"• 5분 구조 참고: 완료 5분봉 {bos_word} CHoCH 확인 (조기 경고 전용 · 자동매도 없음)")
    elif bos_status in ("CONFIRMED", "ACTIVE") and "BOS" in bos_event:
        if bool(result.get("EMA_PRIMARY_BOS_EXIT_ONLY", False)):
            lines.append("• 5분 구조 참고: 반대방향 완료 BOS 확정 — 전략 보유분 전량청산 신호 (반대 매수 없음)")
        else:
            lines.append(f"• 5분 구조 참고: 완료 5분봉 {bos_word} BOS 확인 (같은방향 연장 관찰 · 추가매수 없음)")
    elif structure_bias in ("BULLISH", "BEARISH"):
        structure_word = "상승" if structure_bias == "BULLISH" else "하락"
        lines.append(f"• 5분 구조 참고: {structure_word} 구조 형성 중 (BOS/CHoCH 미확정)")
    else:
        lines.append("• 5분 구조 참고: 확정된 BOS/CHoCH 없음 (최종 방향은 1분 EMA 기준)")

    lines.append("• 역할 구분: 180개 완료 1분봉 주 추세=최종 ETF 선택 | EMA5/EMA20=단기 조정·재정렬 관찰(주 추세 구간당 동일 방향 신호 1회) | 반대 단기 신호=관찰만·ETF 전환 없음 | 반대 CHoCH=경고만 | 반대 확정 BOS=전략 보유분 전량청산만, 반대 매수 없음")
    return lines


def update_primary_trend_state(
    state: object,
    closes,
    ema20_values,
    *,
    ema5_current: object,
    ema20_current: object,
    short_slope_pct: object,
    bar_key: object,
    lookback_bars: object = 180,
    min_slope_pct: object = 0.30,
    break_buffer_pct: object = 0.10,
    confirm_bars: object = 3,
    fallback_direction: object = "BULLISH",
) -> dict:
    """Maintain a persistent 180-completed-1m-bar primary trend with a confirmed range-break switch.

    A short countertrend EMA turn cannot change the selected side. A bearish
    regime changes to bullish only after three distinct completed 1m closes
    above the prior lookback high plus a buffer, with EMA5/EMA20 and short
    slope aligned. The bullish-to-bearish rule is symmetric. The breakout
    level is frozen while its three-bar confirmation is being counted.
    """
    current = dict(state) if isinstance(state, dict) else {}

    def _number(value):
        try:
            number = float(value)
            return number if isfinite(number) else None
        except (TypeError, ValueError, OverflowError):
            return None

    try:
        lookback = max(30, min(2000, int(lookback_bars or 180)))
    except (TypeError, ValueError, OverflowError):
        lookback = 180
    try:
        min_slope = max(0.0, float(min_slope_pct or 0.30))
    except (TypeError, ValueError, OverflowError):
        min_slope = 0.30
    try:
        buffer_pct = max(0.0, float(break_buffer_pct or 0.10))
    except (TypeError, ValueError, OverflowError):
        buffer_pct = 0.10
    try:
        required_bars = max(2, min(10, int(confirm_bars or 3)))
    except (TypeError, ValueError, OverflowError):
        required_bars = 3

    # Candidate levels counted against a previous lookback window are not valid
    # after the production range changes (e.g. 240 bars -> 180 bars).
    try:
        previous_lookback = int(current.get("lookback_bars") or lookback)
    except (TypeError, ValueError, OverflowError):
        previous_lookback = lookback
    if previous_lookback != lookback:
        current.update({
            "candidate_direction": "",
            "candidate_count": 0,
            "candidate_level": None,
        })

    close_values = [
        number for number in (_number(value) for value in list(closes or []))
        if number is not None and number > 0
    ][-(lookback + 1):]
    ema_values = [
        number for number in (_number(value) for value in list(ema20_values or []))
        if number is not None and number > 0
    ][-(lookback + 1):]
    e5 = _number(ema5_current)
    e20 = _number(ema20_current)
    short_slope = _number(short_slope_pct)
    current_bar_key = str(bar_key or "").strip()
    stored_direction = _direction(current.get("direction"))
    fallback = _direction(fallback_direction)

    ready = bool(
        len(close_values) >= lookback + 1
        and len(ema_values) >= lookback + 1
        and e5 is not None and e20 is not None and e20 > 0
    )
    if not ready:
        selected = stored_direction if stored_direction in _DIRECTIONS else (
            fallback if fallback in _DIRECTIONS else "BULLISH"
        )
        was_unselected = stored_direction not in _DIRECTIONS
        # Lock the chosen fallback while the 180-bar context warms up. Once
        # data is ready, the opposite side still needs a confirmed range break.
        current.update({
            "direction": selected,
            "candidate_direction": "",
            "candidate_count": 0,
            "candidate_level": None,
            "last_bar_key": current_bar_key or str(current.get("last_bar_key") or ""),
            "ready": False,
            "lookback_bars": lookback,
            "min_slope_pct": min_slope,
            "last_reason": "PRIMARY_TREND_WARMUP_HOLD",
        })
        return {
            "state": current,
            "direction": selected,
            "previous_direction": stored_direction if stored_direction in _DIRECTIONS else (
                fallback if fallback in _DIRECTIONS else "NEUTRAL"
            ),
            "ready": False,
            "initialized": was_unselected,
            "switched": False,
            "trend_slope_pct": None,
            "prior_high": None,
            "prior_low": None,
            "candidate_direction": "",
            "candidate_count": 0,
            "candidate_level": None,
            "reason": "PRIMARY_TREND_WARMUP_HOLD",
            "lookback_bars": lookback,
        }

    close_now = close_values[-1]
    ema_base = ema_values[-lookback - 1]
    ema_now = ema_values[-1]
    trend_slope = ((ema_now / ema_base) - 1.0) * 100.0 if ema_base > 0 else 0.0
    prior_closes = close_values[-lookback - 1:-1]
    prior_high = max(prior_closes)
    prior_low = min(prior_closes)
    previous_direction = stored_direction

    initialized = False
    if stored_direction not in _DIRECTIONS:
        # On first installation, use the full lookback slope rather than a
        # recent 1m cross. A flat/ambiguous regime keeps the prior selection;
        # with no prior selection, SOXL/BULLISH is the explicit default.
        if trend_slope >= min_slope:
            regime = "BULLISH"
        elif trend_slope <= -min_slope:
            regime = "BEARISH"
        else:
            regime = fallback if fallback in _DIRECTIONS else "BULLISH"
        initialized = True
        previous_direction = fallback if fallback in _DIRECTIONS else "NEUTRAL"
    else:
        regime = stored_direction

    last_bar_key = str(current.get("last_bar_key") or "")
    new_bar = bool(current_bar_key and current_bar_key != last_bar_key)
    candidate_direction = _direction(current.get("candidate_direction"))
    candidate_count = max(0, int(current.get("candidate_count", 0) or 0))
    candidate_level = _number(current.get("candidate_level"))
    switched = False
    reason = "PRIMARY_TREND_HOLD"

    if new_bar:
        if regime == "BEARISH":
            target = "BULLISH"
            threshold = prior_high * (1.0 + buffer_pct / 100.0)
            aligned = bool(
                close_now > (candidate_level if candidate_direction == target and candidate_level else threshold)
                and e5 > e20 and close_now > e20
                and short_slope is not None and short_slope > 0
            )
            hold_reason = "PRIMARY_TREND_HOLD_BEARISH_PULLBACK"
        else:
            target = "BEARISH"
            threshold = prior_low * (1.0 - buffer_pct / 100.0)
            aligned = bool(
                close_now < (candidate_level if candidate_direction == target and candidate_level else threshold)
                and e5 < e20 and close_now < e20
                and short_slope is not None and short_slope < 0
            )
            hold_reason = "PRIMARY_TREND_HOLD_BULLISH_PULLBACK"

        if aligned:
            if candidate_direction != target or candidate_level is None:
                candidate_direction = target
                candidate_count = 1
                candidate_level = threshold
            else:
                candidate_count += 1
            reason = f"PRIMARY_TREND_BREAK_CONFIRM_{target}_{candidate_count}/{required_bars}"
            if candidate_count >= required_bars:
                regime = target
                switched = True
                reason = f"PRIMARY_TREND_BREAKOUT_CONFIRMED_{target}"
                candidate_direction = ""
                candidate_count = 0
                candidate_level = None
        else:
            candidate_direction = ""
            candidate_count = 0
            candidate_level = None
            reason = hold_reason
        current["last_bar_key"] = current_bar_key

    current.update({
        "direction": regime,
        "candidate_direction": candidate_direction,
        "candidate_count": candidate_count,
        "candidate_level": candidate_level,
        "last_bar_key": current_bar_key or last_bar_key,
        "ready": True,
        "lookback_bars": lookback,
        "min_slope_pct": min_slope,
        "trend_slope_pct": trend_slope,
        "prior_high": prior_high,
        "prior_low": prior_low,
        "last_reason": reason,
    })
    return {
        "state": current,
        "direction": regime,
        "previous_direction": previous_direction,
        "ready": True,
        "initialized": initialized,
        "switched": switched,
        "trend_slope_pct": trend_slope,
        "prior_high": prior_high,
        "prior_low": prior_low,
        "candidate_direction": candidate_direction,
        "candidate_count": candidate_count,
        "candidate_level": candidate_level,
        "reason": reason,
        "lookback_bars": lookback,
    }


def evaluate_countertrend_structure_gate(
    previous_direction: object,
    target_direction: object,
    *,
    bullish_structure_blocked: object = False,
    bearish_structure_blocked: object = False,
    fast_reversal_approved: object = False,
) -> dict:
    """Report 60-bar countertrend structure as context without vetoing EMA520.

    Direction confirmation belongs to the completed-bar EMA5/EMA20 engine.
    The 60-bar structure can describe the wider trend, but it cannot suppress
    a direction already confirmed by the EMA engine. Whipsaw protection remains
    in the EMA completed-bar confirmation and adaptive FAST evaluator.
    """
    previous = _direction(previous_direction)
    target = _direction(target_direction)
    countertrend = bool(
        previous in _DIRECTIONS and target in _DIRECTIONS and previous != target
    )
    structure_conflict = bool(
        countertrend
        and (
            (target == "BULLISH" and bullish_structure_blocked)
            or (target == "BEARISH" and bearish_structure_blocked)
        )
    )
    fast_approved = bool(fast_reversal_approved)
    if not countertrend:
        reason = "INITIAL_OR_CONTINUATION"
    elif fast_approved:
        reason = "ADAPTIVE_FAST_APPROVED"
    elif structure_conflict:
        reason = "STRUCTURE_CONTEXT_ONLY"
    else:
        reason = "STRUCTURE_RELEASED"
    return {
        "allowed": True,
        "blocked": False,
        "structure_conflict": structure_conflict,
        "countertrend": countertrend,
        "fast_reversal_approved": fast_approved,
        "target_direction": target,
        "previous_direction": previous,
        "reason": reason,
    }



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
    bos_ema_reference_direction: object = None,
) -> dict:
    """Keep EMA in charge of direction; opposite confirmed BOS is exit-only.

    A countertrend CHoCH is an early warning and never liquidates a position.
    A fresh, latest, confirmed countertrend BOS may liquidate an existing
    strategy position, but it never changes the EMA final direction and never
    creates an opposite-side entry. A newer EMA event always takes precedence.
    """
    ema = _direction(ema_direction)
    bos = _direction(bos_direction)
    prior_bos = _direction(bos_prior_direction)
    structure = _direction(bos_structure_bias)
    current_final = _direction(current_final_direction)
    status = str(bos_status or "WATCH").upper().strip()
    event_type = str(bos_event_type or "").upper().strip()

    relation_ema = (
        _direction(bos_ema_reference_direction)
        if bos_ema_reference_direction is not None else
        current_final if current_final in _DIRECTIONS else ema
    )
    relation = classify_bos_ema_relation(relation_ema, bos)
    fresh_confirmed_structure = bool(
        relation["ema_direction"] in _DIRECTIONS
        and bos_new_event
        and status == "CONFIRMED"
        and bos in _DIRECTIONS
    )
    countertrend_structure_observation = bool(
        fresh_confirmed_structure and relation["countertrend"]
    )
    choch_observation = bool(
        countertrend_structure_observation and event_type in _CHOCH_TYPES
    )

    ema_is_latest = bool(ema_event_is_latest)
    bos_is_latest = (
        bool(bos_event_is_latest)
        if bos_event_is_latest is not None
        else not ema_is_latest
    )
    # Exit eligibility follows the direction that is active now, not only
    # the direction snapshot captured when the 5m structure event occurred.
    # If EMA has since moved into the BOS direction, this BOS is no longer
    # an opposite-direction liquidation trigger.
    active_direction_before_event = (
        current_final if current_final in _DIRECTIONS else
        ema if ema in _DIRECTIONS else "NEUTRAL"
    )
    bos_exit_only = bool(
        countertrend_structure_observation
        and event_type in _BOS_TYPES
        and active_direction_before_event in _DIRECTIONS
        and bos != active_direction_before_event
        and bos_is_latest
        and not ema_is_latest
    )

    # Do not allow an older EMA event to re-enter on the same cycle after
    # a newer opposite BOS has requested a flat position.
    ema_entry = bool(
        ema in _DIRECTIONS
        and ema_direction_changed
        and not bos_exit_only
    )
    return {
        "ema_direction": ema,
        "bos_direction": bos,
        "bos_prior_direction": prior_bos,
        "bos_status": status,
        "bos_structure_bias": structure,
        "bos_ema_reference_direction": relation["ema_direction"],
        "bos_ema_relation": relation["relation"],
        "ema_context_event_type": relation["context_event_type"],
        "ema_entry": ema_entry,
        "ema_entry_blocked_by_bos": False,
        "bos_add_entry": False,
        "countertrend_structure_observation": countertrend_structure_observation,
        "choch_observation": choch_observation,
        "choch_exit": False,
        "bos_exit_only": bos_exit_only,
        "bos_exit_direction": active_direction_before_event if bos_exit_only else "NEUTRAL",
        "bos_exit_reason": (
            "최신 완료 5분봉 반대 BOS 확정 — 전략 보유분 전량청산, 반대방향 신규매수 없음"
            if bos_exit_only else ""
        ),
    }

def _event_time_key(
    value: object,
    offset_minutes: int = 0,
    source_timezone: object = "Asia/Seoul",
) -> str:
    """Convert a source-local KIS bar key into a sortable KST minute key."""
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())[:12]
    if len(digits) != 12:
        return ""
    try:
        source_tz = (
            source_timezone
            if isinstance(source_timezone, ZoneInfo)
            else ZoneInfo(str(source_timezone or "Asia/Seoul"))
        )
        stamp = datetime.strptime(digits, "%Y%m%d%H%M").replace(
            tzinfo=source_tz
        ).astimezone(_KST)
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
    source_timezone: object = "Asia/Seoul",
    allow_structural_direction: bool = False,
) -> dict:
    """Persist EMA direction events; keep 5m BOS/CHoCH as observation-only by default."""
    current = dict(state) if isinstance(state, dict) else {}
    session = str(session_date or "").strip()
    initial = _direction(initial_direction)
    ema = _direction(ema_direction)
    bos = _direction(bos_direction)
    event_type = str(bos_event_type or "").upper().strip()
    bos_key = str(bos_event_key or "").strip()
    ema_key = str(ema_bar_key or "").strip()
    baseline = ema if ema in _DIRECTIONS else initial

    if current.get("session_date") != session:
        current = {
            "session_date": session,
            "direction": baseline,
            "direction_source": "EMA_BASELINE" if baseline in _DIRECTIONS else "NONE",
            "last_event_source": "",
            "last_event_type": "",
            "last_event_key": "",
            "last_event_time_key": "",
            "last_event_priority": 0,
            "last_event_direction": baseline,
            "last_ema_event_key": "",
            "last_ema_event_time_key": "",
            "last_bos_event_key": "",
            "last_bos_event_time_key": "",
            "last_event_time_zone": "KST",
            "direction_policy": "EMA520_ONLY",
        }

    if str(current.get("last_event_time_zone") or "") != "KST":
        current["last_event_time_key"] = _event_time_key(
            current.get("last_event_time_key"),
            source_timezone=source_timezone,
        )
        if current.get("last_event_source") == "EMA520_CROSS":
            current["last_ema_event_time_key"] = current["last_event_time_key"]
        if current.get("last_bos_event_time_key"):
            current["last_bos_event_time_key"] = _event_time_key(
                current.get("last_bos_event_time_key"),
                source_timezone=source_timezone,
            )
        current["last_event_time_zone"] = "KST"

    if (
        current.get("last_event_source") == "EMA520_CROSS"
        and not current.get("last_ema_event_time_key")
    ):
        stored_ema_key = str(current.get("last_ema_event_key") or "")
        stored_parts = stored_ema_key.split(":")
        if len(stored_parts) >= 3:
            current["last_ema_event_time_key"] = _event_time_key(
                stored_parts[1],
                source_timezone=source_timezone,
            )
        if not current.get("last_ema_event_time_key"):
            current["last_ema_event_time_key"] = str(
                current.get("last_event_time_key") or ""
            )

    # Migrate older saved states where CHoCH was persisted as the final direction.
    legacy_direction_source = str(current.get("direction_source") or "").upper().strip()
    legacy_event_source = str(current.get("last_event_source") or "").upper().strip()
    if (
        not allow_structural_direction
        and ("BOS_CHOCH" in (legacy_direction_source, legacy_event_source))
    ):
        if baseline in _DIRECTIONS:
            current["direction"] = baseline
            current["direction_source"] = "EMA_BASELINE"
            current["last_event_direction"] = baseline
        current["last_event_source"] = (
            "EMA520_CROSS" if current.get("last_ema_event_key") else "EMA_BASELINE"
        )
        current["last_event_type"] = (
            "EMA_CROSS" if current.get("last_ema_event_key") else "BASELINE"
        )
        current["last_event_key"] = str(current.get("last_ema_event_key") or "")
        current["last_event_time_key"] = str(
            current.get("last_ema_event_time_key") or ""
        )
        current["last_event_priority"] = (
            1 if current.get("last_ema_event_key") else 0
        )

    current["direction_policy"] = (
        "EMA520_BOS_CHOCH_EVENT_ORDER"
        if allow_structural_direction else "EMA520_ONLY"
    )
    previous_direction = _direction(current.get("direction"))
    if previous_direction not in _DIRECTIONS and baseline in _DIRECTIONS:
        current["direction"] = baseline
        current["direction_source"] = "EMA_BASELINE"
        previous_direction = baseline

    current.update({
        "applied_event_source": "",
        "applied_event_type": "",
        "applied_event_key": "",
        "applied_event_time_key": "",
        "applied_event_direction": "NEUTRAL",
        "ema_event_applied": False,
        "bos_event_applied": False,
        "bos_observation_event_type": "",
        "bos_observation_event_key": "",
        "bos_observation_direction": "NEUTRAL",
        "direction_changed": False,
        "previous_direction": previous_direction,
    })

    candidates = []
    if bool(ema_direction_changed) and ema in _DIRECTIONS and ema_key:
        event_key = f"EMA520_CROSS:{ema_key}:{ema}"
        event_time = _event_time_key(ema_key, source_timezone=source_timezone)
        if event_time and event_key != str(current.get("last_ema_event_key") or ""):
            current["last_ema_event_key"] = event_key
            current["last_ema_event_time_key"] = event_time
            candidates.append({
                "source": "EMA520_CROSS",
                "type": "EMA_CROSS",
                "key": event_key,
                "time_key": event_time,
                "direction": ema,
                "priority": 1,
            })

    # A new 5m structure event is consumed and reported, but does not join the
    # executable/final-direction event candidates unless explicitly enabled.
    bos_observed = False
    structural_types = _CHOCH_TYPES | {"BOS", "IMPULSE"}
    if bool(bos_new_event) and bos in _DIRECTIONS and event_type in structural_types:
        if not bos_key:
            bos_key = (
                f"BOS_EVENT:{_event_time_key(bos_confirm_bar_key, source_timezone=source_timezone) or _event_time_key(bos_bar_key, 4, source_timezone=source_timezone)}:"
                f"{event_type}:{bos}"
            )
        bos_time = (
            _event_time_key(bos_confirm_bar_key, source_timezone=source_timezone)
            or _event_time_key(bos_bar_key, 4, source_timezone=source_timezone)
        )
        if bos_time and bos_key != str(current.get("last_bos_event_key") or ""):
            current["last_bos_event_key"] = bos_key
            current["last_bos_event_time_key"] = bos_time
            bos_observed = True
            if allow_structural_direction:
                structural_reversal = (
                    event_type in (_CHOCH_TYPES | {"IMPULSE"})
                    or (previous_direction in _DIRECTIONS and bos != previous_direction)
                )
                candidates.append({
                    "source": "BOS_CHOCH",
                    "type": event_type,
                    "key": bos_key,
                    "time_key": bos_time,
                    "direction": bos,
                    "priority": 2 if structural_reversal else 0,
                })

    last_time = str(
        current.get("last_ema_event_time_key")
        or (
            current.get("last_event_time_key")
            if current.get("last_event_source") == "EMA520_CROSS"
            else ""
        )
        or ""
    )
    try:
        last_priority = int(current.get("last_event_priority", 0) or 0)
    except (TypeError, ValueError, OverflowError):
        last_priority = 0

    eligible = [
        item for item in candidates
        if not last_time or (item["time_key"], item["priority"]) >= (last_time, last_priority)
    ]
    if eligible:
        winner = max(eligible, key=lambda item: (item["time_key"], item["priority"]))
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
        if winner["source"] == "EMA520_CROSS":
            current["last_ema_event_time_key"] = winner["time_key"]

    if bos_observed:
        current.update({
            "bos_event_applied": True,
            "bos_observation_event_type": event_type,
            "bos_observation_event_key": bos_key,
            "bos_observation_direction": bos,
        })

    current["last_event_time_zone"] = "KST"
    current["direction"] = _direction(current.get("direction"))
    current["direction_policy"] = (
        "EMA520_BOS_CHOCH_EVENT_ORDER"
        if allow_structural_direction else "EMA520_ONLY"
    )
    return current
def _minute_datetime(
    value: object,
    source_timezone: object = "Asia/Seoul",
):
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())[:12]
    if len(digits) != 12:
        return None
    try:
        source_tz = (
            source_timezone
            if isinstance(source_timezone, ZoneInfo)
            else ZoneInfo(str(source_timezone or "Asia/Seoul"))
        )
        return datetime.strptime(digits, "%Y%m%d%H%M").replace(
            tzinfo=source_tz
        ).astimezone(_KST)
    except (TypeError, ValueError, OverflowError):
        return None


def update_ema_whipsaw_state(
    state: object,
    session_date: object,
    previous_direction: object,
    direction: object,
    direction_changed: bool,
    bar_key: object,
    window_minutes: int = 10,
    source_timezone: object = "Asia/Seoul",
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
    current_dt = _minute_datetime(key, source_timezone)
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
        stored_kst_key = str(event.get("time_key_kst") or "").strip()
        event_dt = (
            _minute_datetime(stored_kst_key, "Asia/Seoul")
            if stored_kst_key else
            _minute_datetime(event.get("bar_key"), source_timezone)
        )
        if event_dt is None:
            continue
        elapsed = (current_dt - event_dt).total_seconds() / 60.0
        if 0 <= elapsed <= window:
            kept.append({
                "bar_key": str(event.get("bar_key") or ""),
                "time_key_kst": event_dt.strftime("%Y%m%d%H%M"),
                "from": _direction(event.get("from")),
                "to": _direction(event.get("to")),
            })

    kept.append({
        "bar_key": key,
        "time_key_kst": current_dt.strftime("%Y%m%d%H%M"),
        "from": previous,
        "to": target,
    })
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
        second_dt = _minute_datetime(kept[1]["time_key_kst"], "Asia/Seoul")
        first_dt = _minute_datetime(kept[0]["time_key_kst"], "Asia/Seoul")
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



def update_bullish_dead_cross_watch(
    state: object,
    *,
    bar_key: object,
    new_bar: object,
    dead_cross: object,
    golden_cross: object,
    previous_direction: object,
    direction: object,
    ema20_trend_direction: object,
    ema20_trend_slope_pct: object,
    ema20_short_slope_pct: object,
    gap_pct: object,
    bos_status: object,
    bos_direction: object,
    bos_structure_bias: object = "MIXED",
    enabled: object = True,
    window_bars: object = 5,
) -> dict:
    """Observe a bearish EMA5/EMA20 cross that opposes a confirmed bullish regime.

    This helper is diagnostic only. It never changes the caller's final direction,
    pending confirmation, order, stop, or liquidation state. Age advances only on
    distinct completed one-minute bars.
    """
    current = state if isinstance(state, dict) else {}
    key = str(bar_key or "").strip()
    previous = _direction(previous_direction)
    final_direction = _direction(direction)
    long_trend = str(ema20_trend_direction or "").upper().strip()
    bos_state = str(bos_status or "").upper().strip()
    bos_dir = _direction(bos_direction)
    bos_bias = _direction(bos_structure_bias)

    def _number(value):
        try:
            number = float(value)
            return number if isfinite(number) else None
        except (TypeError, ValueError, OverflowError):
            return None

    long_slope = _number(ema20_trend_slope_pct)
    short_slope = _number(ema20_short_slope_pct)
    gap = _number(gap_pct)
    try:
        window = max(1, min(20, int(window_bars or 5)))
    except (TypeError, ValueError, OverflowError):
        window = 5

    watch = current.get("bullish_dead_cross_watch")
    if not isinstance(watch, dict):
        watch = {}

    def _result(event=""):
        return {
            "active": bool(watch.get("active", False)),
            "status": str(watch.get("status") or "IDLE"),
            "event": event,
            "age_bars": max(0, int(watch.get("age_bars", 0) or 0)),
            "window_bars": window,
            "start_bar_key": str(watch.get("start_bar_key") or ""),
            "last_bar_key": str(watch.get("last_bar_key") or ""),
            "gap_pct": gap if gap is not None else watch.get("last_gap_pct"),
            "gap_change_pct": watch.get("last_gap_change_pct"),
            "gap_trend": str(watch.get("gap_trend") or "UNKNOWN"),
            "ema20_short_slope_pct": short_slope,
            "ema20_long_slope_pct": long_slope,
            "reason": str(watch.get("reason") or ""),
        }

    if not bool(enabled):
        if watch.get("active") and bool(new_bar) and key and key != str(
            current.get("bullish_dead_cross_watch_last_bar_key") or ""
        ):
            watch.update({
                "active": False,
                "status": "DISABLED",
                "reason": "WATCH_DISABLED_BY_CONFIG",
                "last_bar_key": key,
            })
            current["bullish_dead_cross_watch"] = watch
            current["bullish_dead_cross_watch_last_bar_key"] = key
            return _result("DISABLED")
        return _result()

    if not bool(new_bar) or not key:
        return _result()

    if key == str(current.get("bullish_dead_cross_watch_last_bar_key") or ""):
        return _result()
    current["bullish_dead_cross_watch_last_bar_key"] = key

    bullish_bos_confirmed = bool(
        bos_state == "CONFIRMED"
        and (bos_dir == "BULLISH" or bos_bias == "BULLISH")
    )
    bearish_bos_confirmed = bool(
        bos_state == "CONFIRMED"
        and (bos_dir == "BEARISH" or bos_bias == "BEARISH")
    )

    if bool(watch.get("active")):
        age = max(0, int(watch.get("age_bars", 0) or 0))
        prior_gap = _number(watch.get("last_gap_pct"))
        gap_change = gap - prior_gap if gap is not None and prior_gap is not None else None
        if gap_change is None or abs(gap_change) <= 0.005:
            gap_trend = "STABLE"
        elif gap_change > 0:
            gap_trend = "RECOVERING"
        else:
            gap_trend = "WIDENING"

        age += 1
        watch.update({
            "age_bars": age,
            "last_bar_key": key,
            "last_gap_pct": gap if gap is not None else watch.get("last_gap_pct"),
            "last_gap_change_pct": gap_change,
            "gap_trend": gap_trend,
            "last_short_slope_pct": short_slope,
            "last_long_slope_pct": long_slope,
        })

        if bool(golden_cross):
            watch.update({
                "active": False,
                "status": "GOLDEN_CROSS_RETURNED",
                "reason": "EMA520_GOLDEN_CROSS_RETURNED_WITHIN_WATCH_WINDOW",
            })
            current["bullish_dead_cross_watch"] = watch
            return _result("GOLDEN_CROSS_RETURNED")
        if final_direction == "BEARISH":
            watch.update({
                "active": False,
                "status": "BEARISH_CONFIRMED",
                "reason": "EMA_FINAL_DIRECTION_CONFIRMED_BEARISH",
            })
            current["bullish_dead_cross_watch"] = watch
            return _result("BEARISH_DIRECTION_CONFIRMED")
        if long_trend != "BULLISH":
            watch.update({
                "active": False,
                "status": "LONG_TREND_LOST",
                "reason": f"EMA20_LONG_TREND_{long_trend or 'UNKNOWN'}",
            })
            current["bullish_dead_cross_watch"] = watch
            return _result("LONG_TREND_LOST")
        if bearish_bos_confirmed:
            watch.update({
                "active": False,
                "status": "BOS_TURNED_BEARISH",
                "reason": "CONFIRMED_5M_BOS_STRUCTURE_TURNED_BEARISH",
            })
            current["bullish_dead_cross_watch"] = watch
            return _result("BOS_TURNED_BEARISH")
        if age >= window:
            watch.update({
                "active": False,
                "status": "EXPIRED",
                "reason": f"NO_GOLDEN_CROSS_WITHIN_{window}_COMPLETED_BARS",
            })
            current["bullish_dead_cross_watch"] = watch
            return _result("NO_GOLDEN_WITHIN_WINDOW")

        watch.update({"active": True, "status": "WATCHING"})
        current["bullish_dead_cross_watch"] = watch
        return _result("BAR_UPDATE")

    if (
        bool(dead_cross)
        and previous == "BULLISH"
        and final_direction == "BULLISH"
        and long_trend == "BULLISH"
        and bullish_bos_confirmed
    ):
        watch = {
            "active": True,
            "status": "WATCHING",
            "start_bar_key": key,
            "last_bar_key": key,
            "age_bars": 0,
            "start_gap_pct": gap,
            "last_gap_pct": gap,
            "last_gap_change_pct": None,
            "gap_trend": "INITIAL",
            "last_short_slope_pct": short_slope,
            "last_long_slope_pct": long_slope,
            "reason": "BEARISH_CROSS_OPPOSES_BULLISH_EMA20_AND_CONFIRMED_5M_STRUCTURE",
        }
        current["bullish_dead_cross_watch"] = watch
        return _result("STARTED")

    current["bullish_dead_cross_watch"] = watch
    return _result()
