"""Ordered 30-bar swing BOS direction policy and completed-bar risk helpers."""
from __future__ import annotations

from datetime import datetime, timedelta
from math import atan, ceil, degrees, isfinite, radians, sqrt, tan
from statistics import median
from zoneinfo import ZoneInfo


_KST = ZoneInfo("Asia/Seoul")

_DIRECTIONS = {"BULLISH", "BEARISH"}
_CHOCH_TYPES = {"CHOCH", "BULLISH_CHOCH", "BEARISH_CHOCH"}
_BOS_TYPES = {"BOS", "BULLISH_BOS", "BEARISH_BOS"}


def _direction(value: object) -> str:
    value = str(value or "").upper().strip()
    return value if value in _DIRECTIONS else "NEUTRAL"


def ema_slope_angle_degrees(
    slope_pct: object,
    lookback_bars: object = 1,
) -> float | None:
    """Convert EMA percentage change per candle to a normalized slope angle.

    slope_pct is the percentage change from the EMA20 value lookback_bars ago
    to the latest EMA20 value. Dividing by the number of candles produces
    percentage-points per candle; atan() then maps that slope to degrees.
    Example: +0.39% across 3 candles is atan(0.13) = about +7.41 degrees.
    This avoids the old threshold-ratio transform that could report 50~80
    degrees for ordinary percentage changes. It is a consistent indicator
    angle, not a screen-pixel angle (which changes with chart zoom/axis scale).
    """
    try:
        slope_value = float(slope_pct)
        bars = max(1, int(lookback_bars))
        if not isfinite(slope_value):
            return None
        return degrees(atan(slope_value / bars))
    except (TypeError, ValueError, OverflowError):
        return None


def ema_slope_rule_angle_degrees(
    slope_pct: object,
    threshold_pct: object = None,
    threshold_degrees: float = 2.5,
    lookback_bars: object = 1,
) -> float | None:
    """Backward-compatible name for the percentage-per-candle EMA slope angle.

    threshold_pct and threshold_degrees are retained for callers from older
    versions, but no longer scale the result. Direction is classified against
    the explicit +/-2.5-degree neutral band after the angle is calculated.
    """
    return ema_slope_angle_degrees(slope_pct, lookback_bars=lookback_bars)


def ema_pct_slope_angle_degrees(
    slope_pct: object,
    lookback_bars: object = 1,
) -> float | None:
    """Convert percentage EMA20 change over N bars into a per-bar slope angle.

    slope_pct is expressed in percentage points (e.g. 0.39 means +0.39%).
    Dividing by the actual lookback avoids inflating a multi-bar move into a
    chart-like 50-60 degree angle. This is a consistent normalized slope angle,
    not a pixel angle that depends on chart zoom.
    """
    try:
        slope_value = float(slope_pct)
        bars = float(lookback_bars)
        if not isfinite(slope_value) or not isfinite(bars) or bars <= 0:
            return None
        return degrees(atan(slope_value / bars))
    except (TypeError, ValueError, OverflowError):
        return None


def ema_angle_signal_light(
    angle_degrees: object,
    threshold_degrees: float = 2.5,
    enabled: bool = True,
) -> str:
    """Color normalized angles against their rule-calibrated degree threshold."""
    if not enabled:
        return "⚪"
    try:
        angle = float(angle_degrees)
        threshold = abs(float(threshold_degrees))
        if not isfinite(angle) or not isfinite(threshold) or threshold <= 0.0:
            return "🟡"
        tolerance = 1e-9
        if angle > threshold + tolerance:
            return "🟢"
        if angle < -threshold - tolerance:
            return "🔴"
        return "🟡"
    except (TypeError, ValueError, OverflowError):
        return "🟡"


def build_ema_angle_strength_title(direction: object, angle_degrees: object) -> str:
    """Return a display-only title suffix for an aligned 5m EMA20 trend angle.

    Bands are inclusive at 4, 6 and 8 degrees. This label never changes
    direction confirmation, entry filters, or order decisions.
    """
    trend = _direction(direction)
    if trend not in _DIRECTIONS:
        return ""

    try:
        angle = float(angle_degrees)
    except (TypeError, ValueError, OverflowError):
        return ""
    if not isfinite(angle):
        return ""

    if (trend == "BULLISH" and angle <= 0.0) or (
        trend == "BEARISH" and angle >= 0.0
    ):
        return ""

    direction_word = "상승" if trend == "BULLISH" else "하락"
    magnitude = abs(angle)
    if magnitude >= 8.0:
        emoji = "⚡"
        label = f"5분 매우 강한 {direction_word} 추세"
    elif magnitude >= 6.0:
        emoji = "🚀"
        label = f"5분 강한 {direction_word} 추세"
    elif magnitude >= 4.0:
        emoji = "🔥"
        label = f"5분 {direction_word} 추세 강화"
    else:
        return ""

    return f"{emoji} {label} ({angle:+.2f}°)"


def calculate_atr_percentage_context(
    bars: object,
    period: object = 14,
    baseline_bars: object = 60,
) -> dict:
    """Return current ATR% and a trailing median baseline from completed OHLC bars."""
    try:
        atr_period = max(2, min(100, int(period)))
    except (TypeError, ValueError, OverflowError):
        atr_period = 14
    try:
        baseline_window = max(5, min(300, int(baseline_bars)))
    except (TypeError, ValueError, OverflowError):
        baseline_window = 60
    clean = []
    try:
        for raw in (bars if bars is not None else []):
            if not isinstance(raw, dict):
                continue
            high, low, close = float(raw.get("high")), float(raw.get("low")), float(raw.get("close"))
            if not all(isfinite(value) for value in (high, low, close)):
                continue
            if close <= 0 or high <= 0 or low <= 0 or high < low:
                continue
            clean.append((high, low, close))
    except (TypeError, ValueError, OverflowError):
        clean = []
    if len(clean) < atr_period + 1:
        return {"ready": False, "atr": None, "atr_pct": None,
                "baseline_atr_pct": None, "samples": 0, "period": atr_period}

    true_ranges = []
    for index, (high, low, close) in enumerate(clean):
        if index == 0:
            true_range = high - low
        else:
            previous_close = clean[index - 1][2]
            true_range = max(high - low, abs(high - previous_close), abs(low - previous_close))
        if isfinite(true_range) and true_range >= 0:
            true_ranges.append(true_range)

    atr_pct_series, atr_series = [], []
    for end_index in range(atr_period - 1, len(true_ranges)):
        window = true_ranges[end_index - atr_period + 1:end_index + 1]
        if len(window) != atr_period:
            continue
        atr = sum(window) / atr_period
        close = clean[end_index][2]
        if close > 0 and isfinite(atr):
            atr_series.append(atr)
            atr_pct_series.append(atr / close * 100.0)
    if not atr_pct_series:
        return {"ready": False, "atr": None, "atr_pct": None,
                "baseline_atr_pct": None, "samples": 0, "period": atr_period}

    current_atr, current_atr_pct = atr_series[-1], atr_pct_series[-1]
    baseline_values = atr_pct_series[-(baseline_window + 1):-1]
    if not baseline_values and len(atr_pct_series) > 1:
        baseline_values = atr_pct_series[:-1]
    baseline_atr_pct = float(median(baseline_values)) if baseline_values else current_atr_pct
    if not isfinite(baseline_atr_pct) or baseline_atr_pct <= 0:
        baseline_atr_pct = current_atr_pct
    return {
        "ready": bool(current_atr > 0 and current_atr_pct > 0),
        "atr": float(current_atr),
        "atr_pct": float(current_atr_pct),
        "baseline_atr_pct": float(baseline_atr_pct),
        "samples": int(len(atr_pct_series)),
        "period": atr_period,
    }


def calculate_adaptive_ema_angle_threshold(
    current_atr_pct: object,
    baseline_atr_pct: object,
    base_threshold_degrees: object = 2.5,
    minimum_threshold_degrees: object = 1.5,
    maximum_threshold_degrees: object = 4.5,
    adaptive_enabled: bool = True,
) -> float:
    """Scale EMA angle threshold by sqrt(current ATR% / trailing baseline ATR%)."""
    def _positive(value, fallback):
        try:
            number = float(value)
            return number if isfinite(number) and number > 0 else fallback
        except (TypeError, ValueError, OverflowError):
            return fallback
    base = _positive(base_threshold_degrees, 2.5)
    minimum = _positive(minimum_threshold_degrees, 1.5)
    maximum = _positive(maximum_threshold_degrees, 4.5)
    if maximum < minimum:
        minimum, maximum = maximum, minimum
    if not adaptive_enabled:
        return float(min(max(base, minimum), maximum))
    current = _positive(current_atr_pct, None)
    baseline = _positive(baseline_atr_pct, None)
    if current is None or baseline is None:
        return float(min(max(base, minimum), maximum))
    ratio = current / baseline
    if not isfinite(ratio) or ratio <= 0:
        return float(min(max(base, minimum), maximum))
    return float(min(max(base * sqrt(ratio), minimum), maximum))


def classify_ema20_angle_direction(
    angle_degrees: object,
    threshold_degrees: float = 2.5,
) -> str:
    """Classify EMA20 angle using strict boundaries; exactly +/-2.5 degrees is neutral."""
    try:
        angle = float(angle_degrees)
        threshold = abs(float(threshold_degrees))
        if not isfinite(angle) or not isfinite(threshold) or threshold <= 0.0:
            return "NEUTRAL"
        tolerance = 1e-9
        if angle > threshold + tolerance:
            return "BULLISH"
        if angle < -threshold - tolerance:
            return "BEARISH"
        return "NEUTRAL"
    except (TypeError, ValueError, OverflowError):
        return "NEUTRAL"


def classify_ema_direction_alignment(
    primary_direction: object,
    entry_direction: object,
    primary_ready: bool = True,
    entry_ready: bool = True,
) -> str:
    """Classify 1m entry alignment against the authoritative 5m trend.

    Alignment is an entry-readiness result only; it never changes the
    published 5m primary direction.
    """
    if not bool(primary_ready):
        return "DATA_WAIT"
    primary = _direction(primary_direction)
    if primary not in _DIRECTIONS:
        return "DATA_WAIT"
    if not bool(entry_ready):
        return "DATA_WAIT"
    entry = _direction(entry_direction)
    if entry == "NEUTRAL":
        return "NEUTRAL"
    return "ALIGNED" if entry == primary else "COUNTERTREND"


def resolve_ema_published_direction(
    primary_direction: object,
    entry_direction: object,
    primary_ready: bool = True,
    entry_ready: bool = True,
    reversal_watch_active: object = False,
) -> dict:
    """Publish the completed 5m EMA direction; use 1m only as an entry gate.

    A ready, directional 5m primary remains the published trend even when the
    1m EMA is neutral/opposite or a countertrend reversal watch is active.
    Those conditions are reported through alignment/reason metadata so the
    caller can block new entries and retain risk-only exit handling. If the
    5m primary is not ready, no directional trend is published.
    """
    primary = _direction(primary_direction)
    entry = _direction(entry_direction)
    watch_active = bool(reversal_watch_active)
    primary_is_ready = bool(primary_ready and primary in _DIRECTIONS)
    alignment = classify_ema_direction_alignment(
        primary,
        entry,
        primary_ready=primary_is_ready,
        entry_ready=entry_ready,
    )

    published = primary if primary_is_ready else "NEUTRAL"
    if not primary_is_ready:
        reason = "5분 완료봉 데이터 대기 — 추세 방향 판단 보류"
    elif watch_active:
        reason = f"5분 기준 추세 {primary} 유지 — 1분 반전 감시 중, 신규진입 대기"
    elif alignment == "ALIGNED":
        reason = "5분 기준 추세 유지 — 1분 EMA 방향 일치, 진입 가능"
    elif alignment == "COUNTERTREND":
        reason = f"5분 기준 추세 {primary} 유지 — 1분 방향 {entry} 역방향, 신규진입 대기"
    elif alignment == "NEUTRAL":
        reason = f"5분 기준 추세 {primary} 유지 — 1분 EMA 중립, 신규진입 대기"
    else:
        reason = f"5분 기준 추세 {primary} 유지 — 1분 완료봉 데이터 대기, 신규진입 대기"

    return {
        "direction": published,
        "primary_direction": primary,
        "entry_direction": entry,
        "alignment": alignment,
        "reversal_watch_active": watch_active,
        "reason": reason,
    }


def build_bos_authority_quant_reason(
    final_direction: object,
    five_minute_ema_direction: object,
    one_minute_ema_direction: object,
    *,
    reversal_watch_active: object = False,
    reversal_watch_direction: object = "NEUTRAL",
    entry_allowed: object = False,
    entry_status: object = "WAIT",
) -> str:
    """Describe BOS final direction separately from 5m/1m EMA observations.

    In BOS-authority mode the structure latch owns the published/trading
    direction. EMA directions remain entry/risk evidence and must never be
    presented as the final direction.
    """
    final = _direction(final_direction)
    ema_5m = _direction(five_minute_ema_direction)
    ema_1m = _direction(one_minute_ema_direction)
    watch = _direction(reversal_watch_direction)
    if final not in _DIRECTIONS:
        return "5분 BOS/CHoCH 구조 방향 데이터 대기 — 신규진입 대기"

    parts = [f"5분 BOS/CHoCH 구조 방향 {final} 유지"]
    if ema_5m in _DIRECTIONS and ema_5m != final:
        parts.append(f"5분 EMA20 {ema_5m} 반대 신호")
    elif ema_5m == "NEUTRAL":
        parts.append("5분 EMA20 방향 확인 대기")

    if bool(reversal_watch_active):
        parts.append(f"1분 EMA20 반전 감시 ({watch})")
    elif ema_1m == "NEUTRAL":
        parts.append("1분 EMA20 중립")
    elif ema_1m in _DIRECTIONS and ema_1m != final:
        parts.append(f"1분 EMA20 {ema_1m} 반대 신호")
    else:
        parts.append("1분 EMA20 방향 일치")

    if bool(entry_allowed):
        parts.append("신규진입 허용")
    else:
        status = str(entry_status or "WAIT").upper().strip()
        parts.append(f"신규진입 대기 ({status})")
    return " — ".join(parts)



def resolve_bos_trade_decision(
    structure_direction: object,
    entry_direction: object,
    *,
    structure_ready: object = True,
    entry_ready: object = True,
    entry_allowed: object = False,
    reversal_watch_active: object = False,
    reversal_watch_direction: object = "NEUTRAL",
    authority: object = "BOS_CHOCH",
) -> dict:
    """Separate the latched structural trend from the direction currently safe to trade.

    The structural direction remains available for position/risk management. A
    tradable direction is published only when the entry timeframe agrees and
    its persistence gate has passed. During a reversal watch or data conflict,
    the trading decision is WAIT and no leveraged ETF target is published.
    """
    structure = _direction(structure_direction)
    entry = _direction(entry_direction)
    watch = bool(reversal_watch_active)
    ready = bool(structure_ready and structure in _DIRECTIONS)
    entry_is_ready = bool(entry_ready and entry in _DIRECTIONS)
    allowed = bool(entry_allowed)

    if not ready:
        status = "WAIT"
        reason = "구조 방향 미확정 — 신규매수 대기"
    elif watch:
        status = "WAIT"
        reason = (
            f"주구조 {structure} 유지 중 { _direction(reversal_watch_direction) } "
            "반전 감시 — 방향 충돌, 신규매수 금지"
        )
    elif not entry_is_ready:
        status = "WAIT"
        reason = f"주구조 {structure} / 진입 EMA 데이터 대기 — 신규매수 대기"
    elif entry != structure:
        status = "WAIT"
        reason = (
            f"주구조 {structure}와 진입 EMA {entry} 반대 — "
            "방향 충돌, 신규매수 금지"
        )
    elif not allowed:
        status = "WAIT"
        reason = f"주구조 {structure} / 진입 EMA {entry} 일치 — 지속성·진입조건 확인 대기"
    else:
        status = "ALLOW"
        reason = f"주구조 {structure}와 진입 EMA {entry} 일치 — 신규진입 허용"

    return {
        "structure_direction": structure if ready else "NEUTRAL",
        "entry_direction": entry if entry_is_ready else "NEUTRAL",
        "trade_direction": structure if status == "ALLOW" else "NEUTRAL",
        "status": status,
        "allowed": status == "ALLOW",
        "authority": str(authority or "BOS_CHOCH").strip().upper(),
        "reason": reason,
    }


def update_ema_direction_confirmation(
    state: object,
    candidate_direction: object,
    bar_key: object,
    required_confirmations: object = 2,
) -> dict:
    """Publish directional EMA changes only after consecutive completed-bar confirmations.

    A repeated evaluation of the same completed bar never increments the count.
    NEUTRAL is applied immediately and clears any pending directional candidate.
    """
    current = dict(state) if isinstance(state, dict) else {}
    direction = _direction(current.get("direction"))
    last_confirmed_direction = _direction(
        current.get("last_confirmed_direction") or direction
    )
    pending_direction = _direction(current.get("pending_direction"))
    try:
        pending_count = max(0, int(current.get("pending_count", 0) or 0))
    except (TypeError, ValueError, OverflowError):
        pending_count = 0
    try:
        required = max(1, int(required_confirmations))
    except (TypeError, ValueError, OverflowError):
        required = 2
    key = str(bar_key or "").strip()
    previous_direction = direction
    last_bar_key = str(current.get("last_bar_key") or "").strip()

    processed = bool(key and key != last_bar_key)
    changed = False
    if processed:
        candidate = _direction(candidate_direction)
        if candidate == "NEUTRAL":
            direction = "NEUTRAL"
            pending_direction = "NEUTRAL"
            pending_count = 0
        elif candidate == direction:
            direction = candidate
            last_confirmed_direction = candidate
            pending_direction = "NEUTRAL"
            pending_count = 0
        else:
            if candidate == pending_direction:
                pending_count += 1
            else:
                pending_direction = candidate
                pending_count = 1

            if pending_count >= required:
                direction = candidate
                last_confirmed_direction = candidate
                pending_direction = "NEUTRAL"
                pending_count = 0
            else:
                direction = previous_direction

        current["last_bar_key"] = key
        changed = direction != previous_direction

    current["direction"] = direction
    current["last_confirmed_direction"] = last_confirmed_direction
    current["pending_direction"] = pending_direction if pending_count > 0 else ""
    current["pending_count"] = pending_count
    return {
        "state": current,
        "direction": direction,
        "last_confirmed_direction": last_confirmed_direction,
        "pending_direction": pending_direction if pending_count > 0 else "NEUTRAL",
        "pending_count": pending_count,
        "processed": processed,
        "changed": changed,
        "required_confirmations": required,
    }


def ema_trend_signal_light(direction: object) -> str:
    """Use the existing EMA20 trend-direction result for its traffic-light color."""
    trend = str(direction or "").upper().strip()
    if trend == "BULLISH":
        return "🟢"
    if trend == "BEARISH":
        return "🔴"
    if trend == "OFF":
        return "⚪"
    return "🟡"


def apply_5m_direction_backup(
    ema_direction: object,
    previous_selected_direction: object,
    backup_direction: object,
    *,
    backup_ready: object = False,
) -> dict:
    """Use completed 5m BOS only to confirm an opposite 1m primary reversal.

    If the valid 5m BOS still agrees with the previously selected direction,
    hold an opposite 1m reversal. If 5m confirms the new direction, release it.
    Missing, neutral, building, or unconfirmed 5m context never blocks 1m.
    """
    ema = _direction(ema_direction)
    previous = _direction(previous_selected_direction)
    backup = _direction(backup_direction)
    ready = bool(backup_ready and backup in _DIRECTIONS)
    blocked = bool(
        ready and previous in _DIRECTIONS and ema in _DIRECTIONS
        and ema != previous and backup == previous
    )
    final_direction = (
        previous if blocked
        else ema if ema in _DIRECTIONS
        else previous if previous in _DIRECTIONS
        else "NEUTRAL"
    )
    if blocked:
        reason = "WAITING_FOR_5M_BOS_CONFIRMATION"
    elif ema in _DIRECTIONS and previous in _DIRECTIONS and ema != previous:
        reason = "1M_REVERSAL_RELEASED_BY_5M_OR_NO_CONFLICT"
    elif ema in _DIRECTIONS:
        reason = "1M_PRIMARY_DIRECTION"
    else:
        reason = "HOLD_PREVIOUS_DIRECTION"
    return {
        "direction": final_direction,
        "ema_direction": ema,
        "previous_direction": previous,
        "backup_direction": backup,
        "backup_ready": ready,
        "blocked": blocked,
        "reason": reason,
    }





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


def classify_ema_trend_persistence(
    published_direction: object,
    angle_degrees: object,
    previous_angle_degrees: object = None,
    previous_angle_2_degrees: object = None,
    price_aligned_bars: object = 0,
    price_opposite_bars: object = 0,
    higher_low: object = False,
    lower_high: object = False,
    aligned_bos: object = False,
    minimum_confirmed_angle_degrees: object = 2.5,
) -> dict:
    """Grade EMA trend persistence without changing the published direction.

    New entries are allowed only when the published direction matches the EMA
    angle sign, two completed closes agree with EMA20, and HL/LH or an aligned
    BOS breakout confirms structure. EARLY is observation-only.
    """
    published = _direction(published_direction)

    def _number(value):
        try:
            number = float(value)
            return number if isfinite(number) else None
        except (TypeError, ValueError, OverflowError):
            return None

    angle = _number(angle_degrees)
    previous = _number(previous_angle_degrees)
    previous_2 = _number(previous_angle_2_degrees)
    try:
        aligned_bars = max(0, min(2, int(price_aligned_bars or 0)))
    except (TypeError, ValueError, OverflowError):
        aligned_bars = 0
    try:
        opposite_bars = max(0, min(2, int(price_opposite_bars or 0)))
    except (TypeError, ValueError, OverflowError):
        opposite_bars = 0

    if angle is None:
        candidate = "NEUTRAL"
    elif angle > 0:
        candidate = "BULLISH"
    elif angle < 0:
        candidate = "BEARISH"
    else:
        candidate = "NEUTRAL"

    higher = bool(higher_low)
    lower = bool(lower_high)
    bos_aligned = bool(aligned_bos)
    try:
        minimum_angle = abs(float(minimum_confirmed_angle_degrees))
        if not isfinite(minimum_angle):
            minimum_angle = 2.5
    except (TypeError, ValueError, OverflowError):
        minimum_angle = 2.5
    angle_threshold_confirmed = bool(angle is not None and abs(angle) > minimum_angle)
    structure_support = (
        (higher or bos_aligned) if candidate == "BULLISH"
        else (lower or bos_aligned) if candidate == "BEARISH"
        else False
    )

    angle_improving = False
    if angle is not None and previous is not None and previous_2 is not None:
        if candidate == "BULLISH":
            angle_improving = angle > previous > previous_2
        elif candidate == "BEARISH":
            angle_improving = angle < previous < previous_2

    status = "WAIT"
    reason = "각도·EMA 위치·HL/LH/BOS 지속성 근거 대기"
    if candidate == "NEUTRAL":
        reason = "EMA20 각도가 상승/하락 후보 방향을 아직 만들지 못함"
    else:
        direction_mismatch = published in _DIRECTIONS and published != candidate
        early_evidence = bool(angle_improving and (aligned_bars >= 1 or structure_support))
        opposite_structure = lower if candidate == "BULLISH" else higher
        if (opposite_bars >= 2 and not structure_support) or (
            direction_mismatch and not early_evidence
            and (opposite_bars >= 1 or opposite_structure)
        ):
            status = "WHIPSAW_RISK"
            reason = (
                "EMA 각도 후보가 현재 확정 방향과 반대이며 가격/구조 지지가 부족함"
                if direction_mismatch else
                "완료 5분봉 2개가 EMA20 반대편에 있고 지지 구조(HL/LH·BOS)가 없음"
            )
        elif published == candidate and angle_threshold_confirmed and aligned_bars >= 2 and structure_support:
            status = "CONFIRMED"
            side_text = "EMA20 위" if candidate == "BULLISH" else "EMA20 아래"
            structure_text = "Higher Low/BOS" if candidate == "BULLISH" else "Lower High/BOS"
            reason = f"확정 방향 일치 + 완료 5분봉 2개 {side_text} 유지 + {structure_text} 확인"
        elif early_evidence:
            status = "EARLY"
            reason = "EMA 각도 2회 연속 개선 + 가격 또는 구조의 초기 지지 확인"

    return {
        "status": status,
        "candidate_direction": candidate,
        "published_direction": published,
        "angle_improving": bool(angle_improving),
        "price_aligned_bars": aligned_bars,
        "price_opposite_bars": opposite_bars,
        "higher_low": higher,
        "lower_high": lower,
        "aligned_bos": bos_aligned,
        "structure_confirmed": bool(structure_support),
        "minimum_confirmed_angle_degrees": minimum_angle,
        "angle_threshold_confirmed": angle_threshold_confirmed,
        "entry_allowed": bool(status == "CONFIRMED" and published == candidate),
        "reason": reason,
    }

def resolve_trade_alert_previous_direction(
    previous_final_direction: object,
    quant_result: object,
    current_direction: object = None,
) -> str:
    """Choose the left side of a confirmed final-direction transition.

    A new EMA520 or 20-bar swing-structure event carries its pre-change direction.
    The persisted FINAL signal may already have been synchronized to the new value,
    so only a fresh changed direction event may override the previous FINAL side.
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
        source in ("EMA20_1M", "EMA20_5M", "EMA20_5M_1M_HYBRID", "EMA20_1M_5M_CONFIRM", "EMA520_CROSS", "SWING20_STRUCTURE_20", "SWING30_STRUCTURE_30")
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






def evaluate_swing_entry_observation(
    completed_5m_bars,
    direction,
    *,
    break_level=None,
    current_close=None,
    lookback_bars=20,
    fvg_lookback_bars=30,
    min_fvg_gap_pct=0.02,
):
    """Measure 5m FVG, relative volume, liquidity sweep and ATR as OBSERVATIONS ONLY.

    These values are deliberately descriptive: callers must not use them to
    veto a confirmed 30-bar BOS, select an ETF, authorize an entry, or submit
    an order. All calculations use completed exchange-local 5m candles.
    """
    target = _direction(direction)
    result = {
        "direction": target,
        "bar_key": "",
        "fvg_type": "NONE",
        "fvg_status": "NO_ACTIVE_FVG",
        "fvg_lower": None,
        "fvg_upper": None,
        "fvg_gap_pct": None,
        "fvg_bar_key": "",
        "fvg_touch_bar_key": "",
        "relative_volume": None,
        "volume_status": "INSUFFICIENT",
        "volume_sample_bars": 0,
        "liquidity_sweep": "INSUFFICIENT",
        "sweep_level": None,
        "atr14": None,
        "atr14_pct": None,
        "bos_distance_atr": None,
        "observation_only": True,
    }

    def _number(value, *, positive=False):
        try:
            number = float(value)
            if not isfinite(number) or (positive and number <= 0):
                return None
            return number
        except (TypeError, ValueError, OverflowError):
            return None

    def _stamp(value):
        key = "".join(ch for ch in str(value or "") if ch.isdigit())[:12]
        if len(key) != 12:
            return "", None
        try:
            stamp = datetime.strptime(key, "%Y%m%d%H%M")
        except ValueError:
            return "", None
        if stamp.minute % 5:
            return "", None
        return key, stamp

    def _contiguous(rows):
        if len(rows) < 2:
            return bool(rows)
        return all(
            (right["timestamp"] - left["timestamp"]).total_seconds() == 300
            for left, right in zip(rows, rows[1:])
        )

    clean = []
    for raw in list(completed_5m_bars or []):
        if not isinstance(raw, dict):
            continue
        key, stamp = _stamp(raw.get("bar_key"))
        open_price = _number(raw.get("open"), positive=True)
        high = _number(raw.get("high"), positive=True)
        low = _number(raw.get("low"), positive=True)
        close = _number(raw.get("close"), positive=True)
        volume = _number(raw.get("volume"), positive=True)
        if (
            not key or stamp is None
            or None in (open_price, high, low, close)
            or high < max(open_price, close)
            or low > min(open_price, close)
            or high < low
        ):
            continue
        clean.append({
            "bar_key": key,
            "timestamp": stamp,
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        })

    # Deduplicate and sort source-local candle keys to avoid double-counting.
    by_key = {item["bar_key"]: item for item in clean}
    clean = [by_key[key] for key in sorted(by_key)]
    if not clean:
        return result
    result["bar_key"] = clean[-1]["bar_key"]

    try:
        lookback = max(5, min(60, int(lookback_bars or 20)))
    except (TypeError, ValueError, OverflowError):
        lookback = 20
    try:
        fvg_lookback = max(3, min(60, int(fvg_lookback_bars or 30)))
    except (TypeError, ValueError, OverflowError):
        fvg_lookback = 30
    try:
        min_gap = max(0.0, min(2.0, float(min_fvg_gap_pct or 0.02)))
    except (TypeError, ValueError, OverflowError):
        min_gap = 0.02

    # 1) FVG: use the classic three-candle wick gap, and retain only the
    # latest still-active zone in the current 30-bar directional context.
    if target in _DIRECTIONS and len(clean) >= 3:
        first_index = max(0, len(clean) - fvg_lookback)
        for index in range(len(clean) - 3, first_index - 1, -1):
            first, middle, third = clean[index:index + 3]
            subsequent = clean[index + 3:]
            if not _contiguous([first, middle, third] + subsequent):
                continue

            if target == "BULLISH":
                lower = first["high"]
                upper = third["low"]
                pattern_ok = (
                    upper > lower
                    and middle["close"] > middle["open"]
                )
                fvg_type = "BULLISH_FVG"
                invalidated = any(item["close"] < lower for item in subsequent)
            else:
                lower = third["high"]
                upper = first["low"]
                pattern_ok = (
                    upper > lower
                    and middle["close"] < middle["open"]
                )
                fvg_type = "BEARISH_FVG"
                invalidated = any(item["close"] > upper for item in subsequent)

            if not pattern_ok:
                continue
            gap_pct = (upper - lower) / ((upper + lower) / 2.0) * 100.0
            if gap_pct < min_gap or invalidated:
                continue

            touches = [
                item for item in subsequent
                if item["low"] <= upper and item["high"] >= lower
            ]
            current = clean[-1]
            current_in_zone = lower <= current["close"] <= upper
            if current_in_zone:
                fvg_status = "IN_ZONE"
            elif touches:
                fvg_status = "RETESTED_HOLD"
            else:
                fvg_status = "WAIT_RETEST"

            result.update({
                "fvg_type": fvg_type,
                "fvg_status": fvg_status,
                "fvg_lower": lower,
                "fvg_upper": upper,
                "fvg_gap_pct": gap_pct,
                "fvg_bar_key": third["bar_key"],
                "fvg_touch_bar_key": touches[-1]["bar_key"] if touches else "",
            })
            break

    # 2) Relative volume and 3) liquidity sweep: compare the latest completed
    # candle with the immediately preceding 20 contiguous completed 5m candles.
    sample = clean[-(lookback + 1):]
    if len(sample) == lookback + 1 and _contiguous(sample):
        previous = sample[:-1]
        current = sample[-1]
        volumes = [item["volume"] for item in previous]
        if current["volume"] is not None and all(value is not None for value in volumes):
            average_volume = sum(volumes) / len(volumes)
            if average_volume > 0:
                relative_volume = current["volume"] / average_volume
                result["relative_volume"] = relative_volume
                result["volume_sample_bars"] = lookback
                result["volume_status"] = (
                    "SURGE" if relative_volume >= 2.0
                    else "ELEVATED" if relative_volume >= 1.5
                    else "NORMAL"
                )

        prior_high = max(item["high"] for item in previous)
        prior_low = min(item["low"] for item in previous)
        swept_low = current["low"] < prior_low and current["close"] > prior_low
        swept_high = current["high"] > prior_high and current["close"] < prior_high
        broke_low = current["low"] < prior_low
        broke_high = current["high"] > prior_high
        if swept_low and swept_high:
            result["liquidity_sweep"] = "BOTH_SWEEP"
            result["sweep_level"] = (prior_low, prior_high)
        elif swept_low:
            result["liquidity_sweep"] = "BULLISH_SWEEP"
            result["sweep_level"] = prior_low
        elif swept_high:
            result["liquidity_sweep"] = "BEARISH_SWEEP"
            result["sweep_level"] = prior_high
        elif broke_low and broke_high:
            result["liquidity_sweep"] = "BOTH_BREAK_NO_RECLAIM"
        elif broke_low:
            result["liquidity_sweep"] = "LOW_BREAK_NO_RECLAIM"
            result["sweep_level"] = prior_low
        elif broke_high:
            result["liquidity_sweep"] = "HIGH_BREAK_NO_RECLAIM"
            result["sweep_level"] = prior_high
        else:
            result["liquidity_sweep"] = "NONE"

    # 4) ATR14 is measured for later comparison only; it does not replace the
    # fixed BOS close buffer or change whether the existing BOS is confirmed.
    atr_window = clean[-15:]
    if len(atr_window) == 15 and _contiguous(atr_window):
        true_ranges = []
        for previous, current in zip(atr_window, atr_window[1:]):
            true_ranges.append(max(
                current["high"] - current["low"],
                abs(current["high"] - previous["close"]),
                abs(current["low"] - previous["close"]),
            ))
        atr14 = sum(true_ranges) / len(true_ranges)
        if atr14 > 0:
            result["atr14"] = atr14
            result["atr14_pct"] = atr14 / clean[-1]["close"] * 100.0
            level = _number(break_level, positive=True)
            close = _number(current_close, positive=True)
            if level is not None and close is not None:
                distance = (
                    close - level if target == "BULLISH"
                    else level - close if target == "BEARISH"
                    else -1.0
                )
                if distance >= 0:
                    result["bos_distance_atr"] = distance / atr14

    return result



def evaluate_one_hour_structure_context(completed_5m_bars, *, tolerance_pct=0.10):
    """Classify the last four contiguous, fully completed 1h candles.

    Each exchange-local hour must contain all twelve completed 5m candles.
    BULLISH requires three consecutive Higher High + Higher Low transitions;
    BEARISH requires three consecutive Lower High + Lower Low transitions.
    This is explanatory context only and must never veto a 5m BOS or order.
    """
    try:
        tolerance = max(0.0, min(1.0, float(tolerance_pct or 0.10)))
    except (TypeError, ValueError, OverflowError):
        tolerance = 0.10

    def _number(value):
        try:
            number = float(value)
            return number if isfinite(number) and number > 0 else None
        except (TypeError, ValueError, OverflowError):
            return None

    grouped = {}
    latest_5m_timestamp = None
    for raw in list(completed_5m_bars or []):
        if not isinstance(raw, dict):
            continue
        key = str(raw.get("bar_key") or "").strip()
        if len(key) != 12 or not key.isdigit():
            continue
        try:
            stamp = datetime.strptime(key, "%Y%m%d%H%M")
        except ValueError:
            continue
        if stamp.minute % 5:
            continue
        high = _number(raw.get("high"))
        low = _number(raw.get("low"))
        close = _number(raw.get("close"))
        open_price = _number(raw.get("open")) or close
        if (
            high is None or low is None or close is None
            or open_price is None or high < low
        ):
            continue
        latest_5m_timestamp = (
            stamp if latest_5m_timestamp is None
            else max(latest_5m_timestamp, stamp)
        )
        hour_start = stamp.replace(minute=0)
        grouped.setdefault(hour_start, []).append({
            "timestamp": stamp,
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
        })

    hourly = []
    expected_minutes = list(range(0, 60, 5))
    for hour_start, members in sorted(grouped.items()):
        members.sort(key=lambda item: item["timestamp"])
        minute_slots = [item["timestamp"].minute for item in members]
        if len(members) != 12 or minute_slots != expected_minutes:
            continue
        hourly.append({
            "timestamp": hour_start,
            "bar_key": hour_start.strftime("%Y%m%d%H%M"),
            "open": members[0]["open"],
            "high": max(item["high"] for item in members),
            "low": min(item["low"] for item in members),
            "close": members[-1]["close"],
        })

    # Do not bridge overnight, session, or missing-hour gaps.
    contiguous = []
    if hourly:
        contiguous = [hourly[-1]]
        for candle in reversed(hourly[:-1]):
            if (
                contiguous[0]["timestamp"] - candle["timestamp"]
            ).total_seconds() == 3600:
                contiguous.insert(0, candle)
            else:
                break

        # If fresh 5m data resumed more than one hour after the latest full
        # hourly candle, the prior context is stale and must not be presented.
        latest_source_hour = (
            latest_5m_timestamp.replace(minute=0)
            if latest_5m_timestamp is not None else None
        )
        latest_full_hour = hourly[-1]["timestamp"]
        if (
            latest_source_hour is not None
            and (latest_source_hour - latest_full_hour).total_seconds()
            not in (0.0, 3600.0)
        ):
            contiguous = []

    available = len(contiguous)
    base = {
        "timeframe": "1H",
        "direction": "NEUTRAL",
        "status": "INSUFFICIENT",
        "sequence": f"완료 1시간봉 {available}/4",
        "completed_hour_bars": available,
        "bars_used": 0,
        "last_bar_key": contiguous[-1]["bar_key"] if contiguous else "",
        "tolerance_pct": tolerance,
        "latest_5m_bar_key": (
            latest_5m_timestamp.strftime("%Y%m%d%H%M")
            if latest_5m_timestamp is not None else ""
        ),
    }
    if available < 4:
        return base

    window = contiguous[-4:]
    transitions = []
    for previous, current in zip(window, window[1:]):
        high_change = (current["high"] / previous["high"] - 1.0) * 100.0
        low_change = (current["low"] / previous["low"] - 1.0) * 100.0
        if high_change > tolerance and low_change > tolerance:
            transitions.append("HH_HL")
        elif high_change < -tolerance and low_change < -tolerance:
            transitions.append("LH_LL")
        else:
            transitions.append("MIXED")

    if all(item == "HH_HL" for item in transitions):
        base.update({
            "direction": "BULLISH",
            "status": "CONFIRMED",
            "sequence": "HH/HL 3연속",
            "bars_used": 4,
        })
    elif all(item == "LH_LL" for item in transitions):
        base.update({
            "direction": "BEARISH",
            "status": "CONFIRMED",
            "sequence": "LH/LL 3연속",
            "bars_used": 4,
        })
    else:
        base.update({
            "direction": "NEUTRAL",
            "status": "MIXED",
            "sequence": "혼조/횡보(연속 HH/HL 또는 LH/LL 미확인)",
            "bars_used": 4,
        })
    return base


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

    # BOS/CHoCH has explicit priority over EMA direction once the latch is active.
    # Keep this branch before SESSION_EMA_ENGINE_ENABLED so an EMA-only summary
    # can never mislabel the final direction in BOS-authority mode.
    if bool(result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False)):
        bos_direction = str(
            result.get("BOS_CHOCH_5M_DIRECTION") or direction or "NEUTRAL"
        ).upper().strip()
        one_minute_direction = str(
            result.get("EMA20_1M_DIRECTION") or "NEUTRAL"
        ).upper().strip()
        bos_event = str(
            result.get("SWING_BOS_5M_EVENT_TYPE")
            or result.get("SWING_BOS_5M_EVENT")
            or "확정 구조 유지"
        ).upper().strip()
        bos_angle = _number("EMA20_1M_ANGLE_DEG")
        bos_threshold = _number("EMA20_1M_ANGLE_THRESHOLD_DEG")
        angle_text = "미확인" if bos_angle is None else f"{bos_angle:+.2f}°"
        threshold_text = "미확인" if bos_threshold is None else f"±{bos_threshold:.2f}°"
        entry_status = str(result.get("BOS_EMA_ENTRY_STATUS") or "WAIT").upper().strip()
        entry_allowed = bool(result.get("BOS_EMA_ENTRY_ALLOWED", False))
        entry_reason = str(
            result.get("BOS_EMA_ENTRY_REASON")
            or result.get("MAJOR_SWING_ENTRY_FILTER_REASON")
            or "1분 EMA 방향·완료봉 지속성 확인 대기"
        )
        lines.append(f"• 최종 방향: {bos_direction} — 5분 BOS/CHoCH 확정 방향(EMA가 변경하지 않음)")
        lines.append(f"• 구조 이벤트: {_event_word(bos_event)} | 상태={str(result.get('SWING_BOS_5M_STATUS') or 'ACTIVE').upper().strip()}")
        lines.append(
            f"• 1분 EMA20 진입 방향: {one_minute_direction} "
            f"| 각도={angle_text} | 가변 기준={threshold_text}"
        )
        if entry_allowed:
            lines.append("• 신규진입 판정: CONFIRMED — BOS 방향과 1분 EMA·완료봉 지속성 일치")
        else:
            lines.append(f"• 신규진입 판정: {entry_status} / BLOCKED — {entry_reason}")
        if bool(result.get("EMA_REVERSAL_WATCH_ACTIVE", False)):
            watch_direction = str(result.get("EMA_REVERSAL_WATCH_DIRECTION") or "NEUTRAL").upper().strip()
            lines.append(f"• 반대방향 감시: {watch_direction} — 감시 중에는 신규진입 차단, BOS 최종 방향은 유지")
        lines.append("• 역할 구분: 5분 BOS/CHoCH=최종 방향·ETF 선택 | 1분 EMA20=신규진입 타이밍·위험 확인")
        return lines

    # SESSION_EMA alerts keep the authoritative 5m trend separate from
    # the 1m entry direction, so a countertrend/neutral 1m reading cannot be
    # mistaken for an actionable SOXL/SOXS entry.
    if bool(result.get("SESSION_EMA_ENGINE_ENABLED", False)):
        lines.append(f"• 최종 방향(5분 기준 추세): {direction}")
        one_minute_direction = str(
            result.get("EMA20_1M_DIRECTION") or "NEUTRAL"
        ).upper().strip()
        alignment = str(
            result.get("EMA_TREND_DIRECTION_ALIGNMENT") or "DATA_WAIT"
        ).upper().strip()
        five_angle = _number("EMA20_5M_ANGLE_DEG")
        one_angle = _number("EMA20_1M_ANGLE_DEG")
        five_angle_text = "미확인" if five_angle is None else f"{five_angle:+.2f}°"
        one_angle_text = "미확인" if one_angle is None else f"{one_angle:+.2f}°"
        lines.append(
            f"• 5분 기준 추세: {direction} ({five_angle_text})"
            f" | 1분 진입방향: {one_minute_direction} ({one_angle_text})"
        )
        if alignment == "ALIGNED":
            if bool(result.get("EMA_TREND_PERSISTENCE_ENTRY_ALLOWED", False)):
                lines.append("• 신규진입: 허용 조건 확인")
            else:
                wait_reason = str(
                    result.get("MAJOR_SWING_ENTRY_FILTER_REASON")
                    or result.get("EMA_TREND_PERSISTENCE_REASON")
                    or "가격·구조 지속성 확인 대기"
                )
                lines.append(f"• 신규진입: 대기 — {wait_reason}")
        elif alignment == "NEUTRAL":
            lines.append(
                "• 신규진입: 차단 — 1분 EMA20 중립, 반등/조정 관찰"
            )
        elif alignment == "COUNTERTREND":
            lines.append(
                f"• 신규진입: 차단 — 1분 {one_minute_direction} 반대추세, "
                "5분 기준 추세 전환 여부 관찰"
            )
        else:
            lines.append("• 신규진입: 차단 — 1분/5분 추세 데이터 확인 대기")
        return lines

    if status_only:
        lines.append("• 방향 상태: 저장된 EMA5/EMA20 1분봉 최종 방향 복원 (신규 주문 신호 아님)")
    elif applied_source == "SWING30_STRUCTURE_30":
        high_relation = str(result.get("SWING30_HIGH_RELATION") or "미확인")
        low_relation = str(result.get("SWING30_LOW_RELATION") or "미확인")
        event = str(result.get("SWING30_BOS_EVENT") or "")
        setup_type = str(result.get("SWING30_BOS_SETUP_PIVOT_TYPE") or "")
        setup_price = result.get("SWING30_BOS_SETUP_PIVOT_PRICE")
        prior_pivot = result.get("SWING30_BOS_PRIOR_PIVOT_PRICE")
        break_level = result.get("SWING30_BOS_BREAK_LEVEL")
        previous_close = result.get("SWING30_BOS_PREVIOUS_CLOSE")
        current_close = result.get("SWING30_BOS_CURRENT_CLOSE")
        if direction == "BULLISH":
            structure_label = "상승 BOS"
            setup_label = "Higher Low"
        elif direction == "BEARISH":
            structure_label = "하락 BOS"
            setup_label = "Lower High"
        else:
            structure_label = "BOS 미확정"
            setup_label = setup_type or "스윙 구조"
        lines.append(
            f"• 방향 확정 근거: 최근 30개 완료 5분봉 {structure_label} "
            f"| 고점={high_relation} | 저점={low_relation}"
        )
        if event and break_level is not None and current_close is not None:
            if setup_price is not None and prior_pivot is not None:
                compare_symbol = ">" if direction == "BULLISH" else "<"
                lines.append(
                    f"• 구조 형성: {setup_label} {float(setup_price):.4f} "
                    f"{compare_symbol} 이전 피벗 {float(prior_pivot):.4f}"
                )
            if previous_close is not None:
                lines.append(
                    f"• BOS 기준선: {float(break_level):.4f} "
                    f"| 종가: {float(current_close):.4f} "
                    f"(직전 {float(previous_close):.4f})"
                )

            # TMGM's valid-BOS checklist, rendered as evidence for this confirmed event.
            bullish = direction == "BULLISH"
            interval = int(_number("SWING30_BAR_INTERVAL_MINUTES") or 5)
            pivot_width = int(_number("SWING30_PIVOT_WIDTH") or 2)
            tolerance = _number("SWING30_TOLERANCE_PCT")
            if tolerance is None:
                tolerance = 0.10
            buffer_pct = _number("SWING30_BOS_BUFFER_PCT")
            if buffer_pct is None:
                buffer_pct = 0.03
            threshold = (
                float(break_level) * (1.0 + buffer_pct / 100.0)
                if bullish else float(break_level) * (1.0 - buffer_pct / 100.0)
            )
            trend_sequence = (
                "Higher Low 이후 저항 상향 돌파 → Higher High 확장"
                if bullish else
                "Lower High 이후 지지 하향 이탈 → Lower Low 확장"
            )
            break_label = "저항 상향 돌파" if bullish else "지지 하향 이탈"
            setup_value_text = (
                f"{setup_label} {float(setup_price):.4f} / 이전 피벗 {float(prior_pivot):.4f}"
                if setup_price is not None and prior_pivot is not None
                else f"{setup_label} 피벗 확인"
            )
            lines.append(f"① 지배 추세: {trend_sequence}")
            lines.append(
                f"② 유의미한 스윙: {setup_value_text} "
                f"| 좌·우 각 {pivot_width}개 완료 {interval}분봉 확정 "
                f"| 구조 차이 기준 {tolerance:.2f}%"
            )
            lines.append(
                f"③ 돌파 대기선 통과: {break_label} "
                f"| 기준선 {float(break_level):.4f} "
                f"| 버퍼 적용 기준 {threshold:.4f}"
            )
            if previous_close is not None:
                lines.append(
                    f"④ 캔들 종가 확인: 직전 {float(previous_close):.4f} "
                    f"→ 완료 {interval}분봉 종가 {float(current_close):.4f} "
                    f"| 종가 기준 통과 (꼬리만 돌파는 제외)"
                )

            primary_context = str(result.get("PRIMARY_TREND_DIRECTION") or "UNKNOWN").upper()
            ema20_context = str(result.get("EMA20_TREND_DIRECTION") or "UNKNOWN").upper()
            primary_slope = _number("PRIMARY_TREND_SLOPE_PCT")
            range_pct = _number("SWING30_WINDOW_RANGE_PCT")
            range_atr = _number("SWING30_RANGE_ATR_MULTIPLE")
            range_position = _number("SWING30_CLOSE_POSITION_PCT")
            hourly_direction = _direction(result.get("SWING1H_CONTEXT_DIRECTION"))
            hourly_status = str(result.get("SWING1H_CONTEXT_STATUS") or "INSUFFICIENT").upper()
            hourly_sequence = str(
                result.get("SWING1H_CONTEXT_SEQUENCE") or "완료 1시간봉 데이터 부족"
            )
            hourly_count = int(_number("SWING1H_CONTEXT_COMPLETED_BARS") or 0)
            if hourly_status == "CONFIRMED" and hourly_direction == direction:
                hourly_relation = "5분 BOS와 같은 방향"
            elif hourly_status == "CONFIRMED" and hourly_direction in _DIRECTIONS:
                hourly_relation = "5분 BOS와 반대 방향(역추세 주의)"
            elif hourly_status == "MIXED":
                hourly_relation = "혼조/횡보"
            else:
                hourly_relation = f"완료 1시간봉 부족({hourly_count}/4)"
            hourly_word = (
                "상승" if hourly_direction == "BULLISH"
                else "하락" if hourly_direction == "BEARISH"
                else "중립"
            )
            context_directions = [
                item for item in (primary_context, ema20_context)
                if item in _DIRECTIONS
            ]
            if len(context_directions) == 2 and all(item == direction for item in context_directions):
                context_relation = "180봉·EMA20 방향 일치"
            elif any(item != direction for item in context_directions):
                context_relation = "장기/단기 맥락 일부 또는 전체 역행 주의"
            elif context_directions:
                context_relation = "맥락 일부만 확인"
            else:
                context_relation = "추세 맥락 미확인"
            context_parts = [
                f"180봉={primary_context}",
                f"EMA20={ema20_context}",
                f"1시간봉={hourly_word} ({hourly_sequence}; {hourly_relation})",
                context_relation,
            ]
            if primary_slope is not None:
                context_parts.append(f"180봉 기울기 {_pct(primary_slope)}")
            if range_pct is not None:
                context_parts.append(f"30×5분 고저폭 {range_pct:.2f}%")
            if range_atr is not None:
                context_parts.append(f"범위/ATR14 {range_atr:.1f}배")
            if range_position is not None:
                context_parts.append(f"범위 내 종가 위치 {range_position:.0f}%")
            lines.append(
                "⑤ 시장 맥락: " + " | ".join(context_parts)
                + " (1시간봉은 상위 추세 참고 정보이며, BOS 확정·방향·주문을 차단하거나 변경하지 않음)"
            )
            lines.append(
                "• 추가 확인: 돌파선 재테스트는 아직 미확인 "
                "(최초 BOS 확정의 필수 조건은 아님)"
            )
        early_direction = _direction(result.get("SWING20_EARLY_STRUCTURE_DIRECTION"))
        if early_direction in _DIRECTIONS and direction in _DIRECTIONS and early_direction != direction:
            early_word = "상승" if early_direction == "BULLISH" else "하락"
            final_word = "상승" if direction == "BULLISH" else "하락"
            lines.append(
                f"• 조기 경고: 20봉 단기 구조는 {early_word}이나, 30봉 최종 방향은 {final_word} 유지 (주문 방향 변경 없음)"
            )
    elif applied_source == "SWING20_STRUCTURE_20":
        high_relation = str(result.get("SWING20_HIGH_RELATION") or "미확인")
        low_relation = str(result.get("SWING20_LOW_RELATION") or "미확인")
        structure_label = (
            "상승 구조(HH·HL)" if direction == "BULLISH"
            else "하락 구조(LH·LL)" if direction == "BEARISH"
            else "중립 구조"
        )
        lines.append(
            f"• 방향 확정 근거: 최근 20개 완료 1분봉 {structure_label} "
            f"| 고점={high_relation} | 저점={low_relation} "
            "| 스윙 고점·저점 동시 확인"
        )
    elif bool(result.get("SWING30_FINAL_AUTHORITY", False)):
        high_relation = str(result.get("SWING30_HIGH_RELATION") or "미확인")
        low_relation = str(result.get("SWING30_LOW_RELATION") or "미확인")
        structure_label = (
            "상승 구조(HH·HL)" if direction == "BULLISH"
            else "하락 구조(LH·LL)" if direction == "BEARISH"
            else "혼조/중립"
        )
        lines.append(
            f"• 방향 기준: 최근 30개 완료 1분봉 {structure_label} "
            f"| 고점={high_relation} | 저점={low_relation}"
        )
        early_direction = _direction(result.get("SWING20_EARLY_STRUCTURE_DIRECTION"))
        if early_direction in _DIRECTIONS and direction in _DIRECTIONS and early_direction != direction:
            early_word = "상승" if early_direction == "BULLISH" else "하락"
            final_word = "상승" if direction == "BULLISH" else "하락"
            lines.append(
                f"• 조기 경고: 20봉 단기 구조는 {early_word}이나, 30봉 최종 방향은 {final_word} 유지 (주문 방향 변경 없음)"
            )
    elif bool(result.get("SWING30_FINAL_AUTHORITY", False)):
        high_relation = str(result.get("SWING20_HIGH_RELATION") or "미확인")
        low_relation = str(result.get("SWING20_LOW_RELATION") or "미확인")
        structure_label = (
            "상승 구조(HH·HL)" if direction == "BULLISH"
            else "하락 구조(LH·LL)" if direction == "BEARISH"
            else "혼조/중립"
        )
        lines.append(
            f"• 방향 기준: 최근 20개 완료 1분봉 {structure_label} "
            f"| 고점={high_relation} | 저점={low_relation}"
        )
    elif trigger.startswith("PRIMARY_TREND_BREAKOUT_CONFIRMED_") or trigger.startswith(("PRIMARY_TREND_INITIALIZED_FROM_180BAR_", "PRIMARY_TREND_INITIALIZED_FROM_240BAR_")) or trigger.startswith("PRIMARY_TREND_INITIAL_ENTRY_"):
        lines.append(
            "• 180봉 추세 참고: 주 추세 범위 돌파/이탈 확인 (30봉 스윙 구조의 최종 방향·ETF 선택을 제한하지 않음)"
        )
    elif trigger.startswith("PRIMARY_TREND_PULLBACK_RECOVERED_"):
        lines.append(
            "• 관찰: 단기 조정 후 EMA5/EMA20 재정렬 (동일 방향 반복 신호는 제한)"
        )
    elif applied_source == "EMA520_CROSS":
        cross_word = "골든크로스" if direction == "BULLISH" else "데드크로스"
        lines.append(
            f"• 방향 확정 근거: EMA5/EMA20 {cross_word} (KIS 완료 1분봉) - 최종 방향 결정"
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

    # A prior final direction can remain active while an opposite EMA reversal
    # is completing its required distinct-bar confirmation. Show that pending
    # state so the current direction is never presented without its qualification.
    pending_direction = str(result.get("EMA520_PENDING_DIRECTION") or "").upper().strip()
    pending_count = max(0, int(_number("EMA520_PENDING_COUNT") or 0))
    pending_required = max(
        2,
        int(
            _number("EMA520_REQUIRED_CONFIRM_BARS")
            or _number("EMA520_CONFIRM_BARS")
            or 3
        ),
    )
    if (
        pending_direction in ("BULLISH", "BEARISH")
        and pending_count > 0
        and not bool(result.get("SWING30_FINAL_AUTHORITY", False))
    ):
        pending_word = "상승" if pending_direction == "BULLISH" else "하락"
        current_word = "상승" if direction == "BULLISH" else "하락" if direction == "BEARISH" else "중립"
        if pending_direction != direction:
            lines.append(
                f"• 반대 방향 EMA 확인: {pending_word} ({pending_direction}) 후보 "
                f"{pending_count}/{pending_required} 완료봉 확인 중"
            )
            lines.append(
                f"• 현재 유지 사유: 기존 {current_word} 최종 방향 유지 — "
                "반대 방향 확인봉 완료 전에는 전환 미확정"
            )
        else:
            lines.append(
                f"• EMA 방향 확인: {pending_word} 후보 "
                f"{pending_count}/{pending_required} 완료봉 확인 중"
            )

    primary_direction = str(result.get("PRIMARY_TREND_DIRECTION") or "").upper().strip()
    primary_slope = _number("PRIMARY_TREND_SLOPE_PCT")
    primary_high = _number("PRIMARY_TREND_PRIOR_HIGH")
    primary_low = _number("PRIMARY_TREND_PRIOR_LOW")
    if primary_direction in ("BULLISH", "BEARISH"):
        primary_word = "상승" if primary_direction == "BULLISH" else "하락"
        primary_ready = bool(result.get("PRIMARY_TREND_READY", False))
        primary_parts = [
            f"{primary_word} ({primary_direction})",
            f"180봉 EMA20 기울기 {_pct(primary_slope)}",
            "데이터 확보" if primary_ready else "데이터 워밍업/저장상태 유지",
        ]
        if primary_high is not None:
            primary_parts.append(f"이전 고점 {primary_high:.4f}")
        if primary_low is not None:
            primary_parts.append(f"이전 저점 {primary_low:.4f}")
        lines.append(
            "• 180봉 추세 참고: " + " | ".join(primary_parts)
            + " | 최종 방향·ETF 선택을 제한하지 않음"
        )

    if (
        not status_only
        and not bool(result.get("SWING30_FINAL_AUTHORITY", False))
        and not trigger.startswith("PRIMARY_TREND_")
    ):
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
        lines.append("• 5분 구조 참고: 확정된 BOS/CHoCH 없음 (최종 방향은 30봉 스윙 고점·저점 기준)" if bool(result.get("SWING30_FINAL_AUTHORITY", False)) else "• 5분 구조 참고: 확정된 BOS/CHoCH 없음 (최종 방향은 20봉 스윙 고점·저점 기준)")

    if bool(result.get("SWING30_FINAL_AUTHORITY", False)):
        lines.append("• 역할 구분: 30봉 스윙 고점·저점=최종 방향·ETF 선택 | 20봉=빠른 조기 경고(관찰만) | EMA5/EMA20·180봉=보조 참고 | CHoCH=조기 경고 | 반대 확정 BOS=기존 전략 보유분 위험청산만(반대 매수 없음)")
    else:
        lines.append("• 역할 구분: 최근 20개 완료 1분봉 스윙 고점·저점(HH·HL/LH·LL)=최종 방향·ETF 선택 | EMA5/EMA20=단기 참고 | 180봉 추세=보조 참고 | CHoCH=조기 경고 | 반대 확정 BOS=기존 전략 보유분 위험청산만(반대 매수 없음)")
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
    """Track a rolling 180-completed-1m-bar trend as diagnostic context only.

    The returned context state tracks the 180-bar EMA20 slope and confirmed
    range break, but it does not select the final direction or ETF. Completed
    EMA5/EMA20 remains the final direction authority; a context disagreement
    must never veto or delay an EMA-confirmed direction change.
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



def _update_swing_structure_state(
    state: object,
    highs,
    lows,
    *,
    bar_key: object,
    lookback_bars: object = 20,
    pivot_width: object = 2,
    tolerance_pct: object = 0.02,
    confirm_bars: object = 2,
    state_prefix: object = "swing20",
) -> dict:
    """Select direction from confirmed HH/HL or LH/LL pivots in a completed 1m-bar window.

    A local pivot is confirmed only after pivot_width bars have closed to
    its right. Both the latest two swing highs and latest two swing lows must
    agree: HH+HL selects BULLISH, LH+LL selects BEARISH. Mixed structure keeps
    the prior direction. A reversal must be present on distinct completed bars.
    """
    current = dict(state) if isinstance(state, dict) else {}
    prefix = str(state_prefix or "swing20").strip().lower()
    if not prefix.replace("_", "").isalnum():
        prefix = "swing20"
    def _state_key(suffix):
        return f"{prefix}_{suffix}"
    reason_prefix = prefix.upper()

    def _number(value):
        try:
            number = float(value)
            return number if isfinite(number) and number > 0 else None
        except (TypeError, ValueError, OverflowError):
            return None

    try:
        lookback = max(10, min(60, int(lookback_bars or 20)))
    except (TypeError, ValueError, OverflowError):
        lookback = 20
    try:
        width = max(1, min(4, int(pivot_width or 2)))
    except (TypeError, ValueError, OverflowError):
        width = 2
    try:
        tolerance = max(0.0, min(1.0, float(tolerance_pct or 0.0)))
    except (TypeError, ValueError, OverflowError):
        tolerance = 0.02
    try:
        required = max(1, min(5, int(confirm_bars or 2)))
    except (TypeError, ValueError, OverflowError):
        required = 2

    high_raw = list(highs or [])
    low_raw = list(lows or [])
    pair_count = min(len(high_raw), len(low_raw))
    rows = []
    for high_value, low_value in zip(
        high_raw[-pair_count:] if pair_count else [],
        low_raw[-pair_count:] if pair_count else [],
    ):
        high_value = _number(high_value)
        low_value = _number(low_value)
        if high_value is None or low_value is None or high_value < low_value:
            continue
        rows.append((high_value, low_value))
    rows = rows[-lookback:]

    current_bar_key = str(bar_key or "").strip()
    last_bar_key = str(current.get(_state_key("last_bar_key")) or "")
    new_bar = bool(current_bar_key and current_bar_key != last_bar_key)
    stored_direction = _direction(
        current.get(_state_key("direction")) or current.get("direction")
    )
    previous_direction = stored_direction
    regime = stored_direction

    high_pivots = []
    low_pivots = []
    structure_direction = "NEUTRAL"
    high_relation = "UNKNOWN"
    low_relation = "UNKNOWN"
    previous_swing_high = current_swing_high = None
    previous_swing_low = current_swing_low = None
    ready = len(rows) >= lookback

    if ready:
        high_values = [row[0] for row in rows]
        low_values = [row[1] for row in rows]
        for index in range(width, len(rows) - width):
            left_highs = high_values[index - width:index]
            right_highs = high_values[index + 1:index + width + 1]
            left_lows = low_values[index - width:index]
            right_lows = low_values[index + 1:index + width + 1]
            # Rightmost member wins on a flat/plateau pivot, avoiding duplicates.
            if high_values[index] >= max(left_highs) and high_values[index] > max(right_highs):
                high_pivots.append((index, high_values[index]))
            if low_values[index] <= min(left_lows) and low_values[index] < min(right_lows):
                low_pivots.append((index, low_values[index]))

        if len(high_pivots) >= 2 and len(low_pivots) >= 2:
            previous_swing_high, current_swing_high = (
                high_pivots[-2][1], high_pivots[-1][1]
            )
            previous_swing_low, current_swing_low = (
                low_pivots[-2][1], low_pivots[-1][1]
            )
            high_delta_pct = (
                (current_swing_high / previous_swing_high) - 1.0
            ) * 100.0
            low_delta_pct = (
                (current_swing_low / previous_swing_low) - 1.0
            ) * 100.0
            high_relation = (
                "HH" if high_delta_pct > tolerance
                else "LH" if high_delta_pct < -tolerance else "EQUAL"
            )
            low_relation = (
                "HL" if low_delta_pct > tolerance
                else "LL" if low_delta_pct < -tolerance else "EQUAL"
            )
            if high_relation == "HH" and low_relation == "HL":
                structure_direction = "BULLISH"
            elif high_relation == "LH" and low_relation == "LL":
                structure_direction = "BEARISH"

    initialized = False
    switched = False
    changed = False
    candidate_direction = _direction(current.get(_state_key("candidate_direction")))
    candidate_count = max(0, int(current.get(_state_key("candidate_count"), 0) or 0))
    reason = f"{reason_prefix}_WARMUP_WAIT" if not ready else f"{reason_prefix}_STRUCTURE_MIXED"

    if ready and not bool(current.get(_state_key("initialized"), False)):
        # Migration/startup: initialize once from the configured lookback structure.
        # If the structure is mixed, keep a previously saved direction (if any).
        initialized = True
        current[_state_key("initialized")] = True
        if structure_direction in _DIRECTIONS:
            regime = structure_direction
            changed = previous_direction != regime
            reason = f"{reason_prefix}_INITIALIZED_{regime}"
            candidate_direction, candidate_count = "", 0
        else:
            reason = f"{reason_prefix}_INITIALIZED_HOLD_MIXED"
            candidate_direction, candidate_count = "", 0
    elif ready and structure_direction in _DIRECTIONS:
        if structure_direction == regime:
            candidate_direction, candidate_count = "", 0
            reason = f"{reason_prefix}_HOLD_{regime}_STRUCTURE_ALIGNED"
        elif regime == "NEUTRAL":
            regime = structure_direction
            changed = True
            initialized = True
            reason = f"{reason_prefix}_INITIALIZED_{regime}"
            candidate_direction, candidate_count = "", 0
        elif new_bar:
            if candidate_direction == structure_direction:
                candidate_count += 1
            else:
                candidate_direction, candidate_count = structure_direction, 1
            reason = (
                f"{reason_prefix}_REVERSAL_CONFIRM_{structure_direction}_"
                f"{candidate_count}/{required}"
            )
            if candidate_count >= required:
                regime = structure_direction
                switched = True
                changed = True
                reason = f"{reason_prefix}_CONFIRMED_{regime}"
                candidate_direction, candidate_count = "", 0
    elif ready:
        candidate_direction, candidate_count = "", 0
        reason = (
            f"{reason_prefix}_HOLD_{regime}_MIXED_STRUCTURE"
            if regime in _DIRECTIONS else f"{reason_prefix}_DIRECTION_UNCLEAR"
        )

    if new_bar:
        current[_state_key("last_bar_key")] = current_bar_key

    current.update({
        "direction": regime,
        _state_key("direction"): regime,
        _state_key("candidate_direction"): candidate_direction,
        _state_key("candidate_count"): candidate_count,
        _state_key("last_bar_key"): current_bar_key or last_bar_key,
        _state_key("initialized"): bool(current.get(_state_key("initialized"), initialized)),
        _state_key("lookback_bars"): lookback,
        _state_key("pivot_width"): width,
        _state_key("high_relation"): high_relation,
        _state_key("low_relation"): low_relation,
        _state_key("previous_high"): previous_swing_high,
        _state_key("current_high"): current_swing_high,
        _state_key("previous_low"): previous_swing_low,
        _state_key("current_low"): current_swing_low,
        _state_key("structure_direction"): structure_direction,
        _state_key("ready"): bool(ready and structure_direction in _DIRECTIONS),
        _state_key("last_reason"): reason,
    })
    return {
        "state": current,
        "direction": regime,
        "previous_direction": previous_direction,
        "changed": bool(changed),
        "initialized": bool(initialized),
        "switched": bool(switched),
        "ready": bool(ready),
        "structure_ready": bool(ready and structure_direction in _DIRECTIONS),
        "structure_direction": structure_direction,
        "high_relation": high_relation,
        "low_relation": low_relation,
        "previous_high": previous_swing_high,
        "current_high": current_swing_high,
        "previous_low": previous_swing_low,
        "current_low": current_swing_low,
        "candidate_direction": candidate_direction,
        "candidate_count": candidate_count,
        "reason": reason,
        "lookback_bars": lookback,
        "pivot_width": width,
    }



def update_20bar_swing_structure_state(
    state: object, highs, lows, *, bar_key: object,
    lookback_bars: object = 20, pivot_width: object = 2,
    tolerance_pct: object = 0.02, confirm_bars: object = 2,
) -> dict:
    """Backward-compatible 20-bar swing-structure state updater."""
    return _update_swing_structure_state(
        state, highs, lows, bar_key=bar_key, lookback_bars=lookback_bars,
        pivot_width=pivot_width, tolerance_pct=tolerance_pct,
        confirm_bars=confirm_bars, state_prefix="swing20",
    )


def update_30bar_swing_structure_state(
    state: object, highs, lows, closes=None, *, bar_key: object,
    lookback_bars: object = 30, pivot_width: object = 2,
    tolerance_pct: object = 0.10, bos_buffer_pct: object = 0.03,
) -> dict:
    """Confirm final direction only after an ordered 5m swing setup breaks on close.

    Bullish: prior swing low -> resistance -> Higher Low -> completed 5m close
    above that resistance. Bearish: prior swing high -> support -> Lower High ->
    completed 5m close below that support. Each pivot has ``pivot_width`` completed
    candles on both sides. A wick touch never confirms BOS.

    The returned range/ATR values are context evidence only; they never gate BOS.
    """
    current = dict(state) if isinstance(state, dict) else {}

    def _number(value):
        try:
            number = float(value)
            return number if isfinite(number) and number > 0 else None
        except (TypeError, ValueError, OverflowError):
            return None

    try:
        lookback = max(30, min(60, int(lookback_bars or 30)))
    except (TypeError, ValueError, OverflowError):
        lookback = 30
    try:
        width = max(1, min(4, int(pivot_width or 2)))
    except (TypeError, ValueError, OverflowError):
        width = 2
    try:
        tolerance = max(0.0, min(1.0, float(tolerance_pct or 0.0)))
    except (TypeError, ValueError, OverflowError):
        tolerance = 0.10
    try:
        buffer = max(0.0, min(2.0, float(bos_buffer_pct or 0.0)))
    except (TypeError, ValueError, OverflowError):
        buffer = 0.03
    high_raw = list(highs or [])
    low_raw = list(lows or [])
    close_raw = list(closes or [])
    pair_count = min(len(high_raw), len(low_raw), len(close_raw))
    rows = []
    if pair_count:
        high_raw, low_raw, close_raw = (
            high_raw[-pair_count:], low_raw[-pair_count:], close_raw[-pair_count:]
        )
        for high_value, low_value, close_value in zip(high_raw, low_raw, close_raw):
            high_value = _number(high_value)
            low_value = _number(low_value)
            close_value = _number(close_value)
            if (
                high_value is None or low_value is None or close_value is None
                or high_value < low_value
            ):
                continue
            rows.append((high_value, low_value, close_value))
    rows = rows[-lookback:]

    current_bar_key = str(bar_key or "").strip()
    last_bar_key = str(current.get("swing30_last_bar_key") or "")
    stored_direction = _direction(current.get("swing30_direction"))
    if stored_direction not in _DIRECTIONS:
        stored_direction = _direction(current.get("direction"))
    previous_direction = stored_direction
    regime = stored_direction

    high_pivots = []
    low_pivots = []
    high_relation = "UNKNOWN"
    low_relation = "UNKNOWN"
    previous_swing_high = current_swing_high = None
    previous_swing_low = current_swing_low = None
    previous_close = current_close = None
    ready = len(rows) >= lookback

    if len(rows) >= 2:
        previous_close, current_close = rows[-2][2], rows[-1][2]

    # TMGM checklist context: describe the whole 30x5m range and its recent
    # volatility without imposing an untested range/extension veto on BOS.
    window_high = max((row[0] for row in rows), default=None)
    window_low = min((row[1] for row in rows), default=None)
    window_range = (
        window_high - window_low
        if window_high is not None and window_low is not None
        else None
    )
    window_range_pct = (
        window_range / current_close * 100.0
        if window_range is not None and current_close is not None and current_close > 0
        else None
    )
    true_ranges = []
    for row_index, (high_value, low_value, close_value) in enumerate(rows):
        prior_close_value = rows[row_index - 1][2] if row_index > 0 else close_value
        true_ranges.append(max(
            high_value - low_value,
            abs(high_value - prior_close_value),
            abs(low_value - prior_close_value),
        ))
    atr_values = true_ranges[-14:]
    atr14 = sum(atr_values) / len(atr_values) if len(atr_values) >= 14 else None
    atr14_pct = (
        atr14 / current_close * 100.0
        if atr14 is not None and current_close is not None and current_close > 0
        else None
    )
    range_atr_multiple = (
        window_range / atr14
        if window_range is not None and atr14 is not None and atr14 > 0
        else None
    )
    close_position_pct = (
        (current_close - window_low) / window_range * 100.0
        if (
            current_close is not None and window_low is not None
            and window_range is not None and window_range > 0
        )
        else None
    )

    if ready:
        high_values = [row[0] for row in rows]
        low_values = [row[1] for row in rows]
        for index in range(width, len(rows) - width):
            left_highs = high_values[index - width:index]
            right_highs = high_values[index + 1:index + width + 1]
            left_lows = low_values[index - width:index]
            right_lows = low_values[index + 1:index + width + 1]
            # The rightmost member wins on a flat/plateau pivot.
            if high_values[index] >= max(left_highs) and high_values[index] > max(right_highs):
                high_pivots.append((index, high_values[index]))
            if low_values[index] <= min(left_lows) and low_values[index] < min(right_lows):
                low_pivots.append((index, low_values[index]))

    def _relation(previous_value, current_value, positive_relation, negative_relation):
        if previous_value is None or current_value is None or previous_value <= 0:
            return "UNKNOWN"
        delta_pct = (current_value / previous_value - 1.0) * 100.0
        if delta_pct > tolerance:
            return positive_relation
        if delta_pct < -tolerance:
            return negative_relation
        return "EQUAL"

    if len(high_pivots) >= 2:
        previous_swing_high, current_swing_high = high_pivots[-2][1], high_pivots[-1][1]
        high_relation = _relation(previous_swing_high, current_swing_high, "HH", "LH")
    if len(low_pivots) >= 2:
        previous_swing_low, current_swing_low = low_pivots[-2][1], low_pivots[-1][1]
        low_relation = _relation(previous_swing_low, current_swing_low, "HL", "LL")

    bullish_setup = None
    if len(low_pivots) >= 2:
        prior_low, higher_low = low_pivots[-2], low_pivots[-1]
        if higher_low[1] > prior_low[1] * (1.0 + tolerance / 100.0):
            intervening_highs = [
                pivot for pivot in high_pivots
                if prior_low[0] < pivot[0] < higher_low[0]
            ]
            if intervening_highs:
                resistance = intervening_highs[-1]
                bullish_setup = {
                    "direction": "BULLISH",
                    "setup_index": higher_low[0],
                    "pivot_type": "HIGHER_LOW",
                    "prior_pivot": prior_low[1],
                    "setup_pivot": higher_low[1],
                    "break_level": resistance[1],
                }

    bearish_setup = None
    if len(high_pivots) >= 2:
        prior_high, lower_high = high_pivots[-2], high_pivots[-1]
        if lower_high[1] < prior_high[1] * (1.0 - tolerance / 100.0):
            intervening_lows = [
                pivot for pivot in low_pivots
                if prior_high[0] < pivot[0] < lower_high[0]
            ]
            if intervening_lows:
                support = intervening_lows[-1]
                bearish_setup = {
                    "direction": "BEARISH",
                    "setup_index": lower_high[0],
                    "pivot_type": "LOWER_HIGH",
                    "prior_pivot": prior_high[1],
                    "setup_pivot": lower_high[1],
                    "break_level": support[1],
                }

    setups = [item for item in (bullish_setup, bearish_setup) if item is not None]
    active_setup = max(setups, key=lambda item: item["setup_index"]) if setups else None
    setup_direction = active_setup["direction"] if active_setup else "NEUTRAL"
    setup_pivot_type = active_setup["pivot_type"] if active_setup else ""
    setup_pivot_price = active_setup["setup_pivot"] if active_setup else None
    prior_setup_pivot_price = active_setup["prior_pivot"] if active_setup else None
    break_level = active_setup["break_level"] if active_setup else None

    bos_event = ""
    bos_direction = "NEUTRAL"
    reason = "SWING30_WAIT_30_COMPLETED_BARS" if not ready else "SWING30_WAIT_ORDERED_BOS_SETUP"
    if ready and active_setup is not None and previous_close is not None and current_close is not None:
        target = active_setup["direction"]
        threshold = (
            break_level * (1.0 + buffer / 100.0)
            if target == "BULLISH"
            else break_level * (1.0 - buffer / 100.0)
        )
        crossed = current_close > threshold if target == "BULLISH" else current_close < threshold
        crossed_on_this_bar = (
            previous_close <= threshold if target == "BULLISH"
            else previous_close >= threshold
        )
        if crossed and crossed_on_this_bar:
            bos_direction = target
            bos_event = f"{target}_BOS"
            reason = (
                f"SWING30_{target}_BOS_CONFIRMED | "
                f"{setup_pivot_type}={setup_pivot_price:.4f} "
                f"after prior pivot={prior_setup_pivot_price:.4f} | "
                f"break={break_level:.4f} close={current_close:.4f} "
                f"previous_close={previous_close:.4f}"
            )
        elif target == "BULLISH":
            reason = (
                f"SWING30_HIGHER_LOW_WAIT_RESISTANCE_CLOSE | "
                f"higher_low={setup_pivot_price:.4f} prior_low={prior_setup_pivot_price:.4f} "
                f"resistance={break_level:.4f} close={current_close:.4f}"
            )
        else:
            reason = (
                f"SWING30_LOWER_HIGH_WAIT_SUPPORT_CLOSE | "
                f"lower_high={setup_pivot_price:.4f} prior_high={prior_setup_pivot_price:.4f} "
                f"support={break_level:.4f} close={current_close:.4f}"
            )

    changed = bool(bos_direction in _DIRECTIONS and bos_direction != regime)
    initialized = bool(changed and previous_direction == "NEUTRAL")
    switched = bool(changed and previous_direction in _DIRECTIONS)
    if changed:
        regime = bos_direction
        reason = f"SWING30_{bos_direction}_BOS_DIRECTION_CHANGED | {reason}"

    current.update({
        "direction": regime,
        "swing30_direction": regime,
        "swing30_initialized": bool(current.get("swing30_initialized", False) or initialized),
        "swing30_last_bar_key": current_bar_key or last_bar_key,
        "swing30_candidate_direction": "",
        "swing30_candidate_count": 0,
        "swing30_lookback_bars": lookback,
        "swing30_pivot_width": width,
        "swing30_high_relation": high_relation,
        "swing30_low_relation": low_relation,
        "swing30_previous_high": previous_swing_high,
        "swing30_current_high": current_swing_high,
        "swing30_previous_low": previous_swing_low,
        "swing30_current_low": current_swing_low,
        "swing30_bos_event": bos_event,
        "swing30_bos_setup_direction": setup_direction,
        "swing30_bos_setup_pivot_type": setup_pivot_type,
        "swing30_bos_setup_pivot_price": setup_pivot_price,
        "swing30_bos_prior_pivot_price": prior_setup_pivot_price,
        "swing30_bos_break_level": break_level,
        "swing30_bos_previous_close": previous_close,
        "swing30_bos_current_close": current_close,
        "swing30_bos_buffer_pct": buffer,
        "swing30_last_reason": reason,
    })
    return {
        "state": current,
        "direction": regime,
        "previous_direction": previous_direction,
        "changed": changed,
        "initialized": initialized,
        "switched": switched,
        "ready": bool(ready),
        "structure_ready": bool(bos_event),
        "structure_direction": bos_direction,
        "high_relation": high_relation,
        "low_relation": low_relation,
        "previous_high": previous_swing_high,
        "current_high": current_swing_high,
        "previous_low": previous_swing_low,
        "current_low": current_swing_low,
        "candidate_direction": "",
        "candidate_count": 0,
        "setup_direction": setup_direction,
        "setup_pivot_type": setup_pivot_type,
        "setup_pivot_price": setup_pivot_price,
        "prior_setup_pivot_price": prior_setup_pivot_price,
        "break_level": break_level,
        "previous_close": previous_close,
        "current_close": current_close,
        "bos_event": bos_event,
        "bos_buffer_pct": buffer,
        "window_high": window_high,
        "window_low": window_low,
        "window_range_pct": window_range_pct,
        "atr14_pct": atr14_pct,
        "range_atr_multiple": range_atr_multiple,
        "close_position_pct": close_position_pct,
        "reason": reason,
        "lookback_bars": lookback,
        "pivot_width": width,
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
    """Resolve legacy EMA-primary observer actions and countertrend risk.

    When the BOS_CHOCH_5M priority latch is active, final direction and ETF
    selection are owned by that separate latch; this helper's EMA/BOS observations
    must not replace it. In legacy non-latched operation, a countertrend CHoCH
    remains an early warning, while a fresh confirmed countertrend BOS may
    request an exit-only liquidation without buying the opposite ETF.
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



def _event_session_day_key(value: object) -> str:
    """Return the source trading-date component of a session/bar key."""
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits[:8] if len(digits) >= 8 else ""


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
    direction_event_source: object = "SESSION_EMA",
) -> dict:
    """Persist EMA fallback and latch confirmed BOS/CHoCH as the higher-priority direction."""
    current = dict(state) if isinstance(state, dict) else {}
    session = str(session_date or "").strip()
    initial = _direction(initial_direction)
    ema = _direction(ema_direction)
    event_source = str(direction_event_source or "SESSION_EMA").upper().strip()
    direction_event_sources = {"SESSION_EMA", "EMA20_1M", "EMA20_5M", "EMA20_1M_5M_CONFIRM", "EMA520_CROSS", event_source}
    bos = _direction(bos_direction)
    event_type = str(bos_event_type or "").upper().strip()
    bos_key = str(bos_event_key or "").strip()
    ema_key = str(ema_bar_key or "").strip()
    bos_bar_value = str(bos_bar_key or "").strip()
    bos_confirm_value = str(bos_confirm_bar_key or "").strip()
    session_day_key = _event_session_day_key(session)
    bos_bar_day_key = _event_session_day_key(bos_bar_value)
    bos_confirm_day_key = _event_session_day_key(bos_confirm_value)
    bos_event_session_valid = bool(
        not session_day_key
        or (
            bos_bar_day_key
            and bos_bar_day_key == session_day_key
            and (
                not bos_confirm_value
                or bos_confirm_day_key == session_day_key
            )
        )
    )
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
            "direction_policy": "SESSION_EMA_ONLY",
        }

    if str(current.get("last_event_time_zone") or "") != "KST":
        current["last_event_time_key"] = _event_time_key(
            current.get("last_event_time_key"),
            source_timezone=source_timezone,
        )
        if current.get("last_event_source") in direction_event_sources:
            current["last_ema_event_time_key"] = current["last_event_time_key"]
        if current.get("last_bos_event_time_key"):
            current["last_bos_event_time_key"] = _event_time_key(
                current.get("last_bos_event_time_key"),
                source_timezone=source_timezone,
            )
        current["last_event_time_zone"] = "KST"

    if (
        current.get("last_event_source") in direction_event_sources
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
            event_source if current.get("last_ema_event_key") else "EMA_BASELINE"
        )
        current["last_event_type"] = (
            "EMA20_ANGLE_CONFIRM" if current.get("last_ema_event_key") else "BASELINE"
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
        if allow_structural_direction else "SESSION_EMA_ONLY"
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
        event_key = f"{event_source}:{ema_key}:{ema}"
        event_time = _event_time_key(ema_key, source_timezone=source_timezone)
        if event_time and event_key != str(current.get("last_ema_event_key") or ""):
            current["last_ema_event_key"] = event_key
            current["last_ema_event_time_key"] = event_time
            candidates.append({
                "source": event_source,
                "type": (
                    "SESSION_EMA_ANGLE"
                    if event_source == "SESSION_EMA" or event_source in ("EMA20_1M", "EMA20_3M", "EMA20_5M", "EMA30_3M")
                    else "EMA20_ANGLE_CONFIRM"
                    if event_source in ("EMA20_1M", "EMA20_5M", "EMA20_1M_5M_CONFIRM")
                    else "SWING_STRUCTURE"
                    if event_source in ("SWING20_STRUCTURE_20", "SWING30_STRUCTURE_30")
                    else "EMA_CROSS"
                ),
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
        if not bos_event_session_valid:
            # Archived EMA warm-up bars can never seed/release today's structural direction.
            # Consume the stale key once so the same historical event is not replayed every loop.
            current.update({
                "last_bos_event_key": bos_key,
                "stale_bos_event_ignored": True,
                "stale_bos_event_key": bos_key,
                "stale_bos_event_bar_key": bos_bar_value,
                "stale_bos_event_session_date": session_day_key,
            })
        elif bos_time and bos_key != str(current.get("last_bos_event_key") or ""):
            current.update({
                "last_bos_event_key": bos_key,
                "last_bos_event_time_key": bos_time,
                "stale_bos_event_ignored": False,
            })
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
            if current.get("last_event_source") in direction_event_sources
            else ""
        )
        or ""
    )
    try:
        last_priority = int(current.get("last_event_priority", 0) or 0)
    except (TypeError, ValueError, OverflowError):
        last_priority = 0

    if allow_structural_direction:
        structural_candidates = [
            item for item in candidates if item["source"] == "BOS_CHOCH"
        ]
        if structural_candidates:
            # A fresh confirmed 5m BOS/CHoCH always outranks EMA, including
            # when its timestamp is equal to or older than the latest 1m EMA bar.
            eligible = structural_candidates
        elif str(current.get("direction_source") or "").upper().strip() == "BOS_CHOCH":
            # Once structure owns direction, EMA changes are informational only.
            # Only another new, confirmed structural event may release/flip it.
            eligible = []
        else:
            eligible = [
                item for item in candidates
                if item["source"] != "BOS_CHOCH"
                and (
                    not last_time
                    or (item["time_key"], item["priority"]) >= (last_time, last_priority)
                )
            ]
    else:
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
            "ema_event_applied": winner["source"] in direction_event_sources,
            "bos_event_applied": winner["source"] == "BOS_CHOCH",
            "direction_changed": before != target,
            "previous_direction": before,
        })
        if winner["source"] in direction_event_sources:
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
        "BOS_CHOCH_5M_PRIORITY_LATCH"
        if allow_structural_direction else (
            "SWING20_STRUCTURE_20_ONLY"
            if event_source in ("SWING20_STRUCTURE_20", "SWING30_STRUCTURE_30")
            else "SESSION_EMA_ONLY"
            if event_source == "SESSION_EMA" or event_source in ("EMA20_1M", "EMA20_3M", "EMA20_5M", "EMA30_3M")
            else "EMA520_ONLY"
        )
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
    max_daily_trades: int = 6,
) -> dict:
    """Track completed whipsaw round-trips, exponential cooldowns, and day shutdown.

    One whipsaw is a completed A->B->A round-trip within the recovery window.
    The consecutive-cycle counter controls exponential cooldowns and may reset
    after a stable interval. The separate daily counter never decays during the
    same trading date. Reaching MAX_DAILY_TRADES latches shutdown until the next
    trading date or an explicit /reset. Manual risk exits remain independent.
    """
    try:
        window = max(1, min(60, int(window_minutes or 10)))
    except (TypeError, ValueError, OverflowError):
        window = 10
    try:
        stage_limit = max(1, int(max_daily_trades or 6))
    except (TypeError, ValueError, OverflowError):
        stage_limit = 6

    current = dict(state) if isinstance(state, dict) else {}
    session = str(session_date or "").strip()
    if current.get("session_date") != session:
        current = {
            "session_date": session,
            "recent_flip_events": [],
            "recent_whipsaw_cycles": [],
            "flip_count_10m": 0,
            "whipsaw_count_10m": 0,
            "first_flip_from": "",
            "first_flip_to": "",
            "first_flip_bar_key": "",
            "quick_recovery_seen": False,
            "recovery_direction": "",
            "recovery_bar_key": "",
            "recovery_elapsed_minutes": None,
            "pending_flip_from": "",
            "pending_flip_to": "",
            "pending_flip_bar_key": "",
            "pending_flip_time_key_kst": "",
            "last_processed_flip_bar_key": "",
            "last_direction": "NEUTRAL",
            "last_completed_whipsaw_time_key_kst": "",
            "consecutive_whipsaw_cycles": 0,
            "cooldown_stage": 0,
            "cooldown_duration_minutes": 0,
            "cooldown_until_ts": 0.0,
            "daily_whipsaw_count": 0,
            "daily_whipsaw_limit": stage_limit,
            "shutdown": False,
            "shutdown_bar_key": "",
            "shutdown_reason": "",
            "shutdown_alerted": False,
            "shutdown_action_done": False,
        }
    elif (
        "recent_whipsaw_cycles" not in current
        or "pending_flip_time_key_kst" not in current
    ):
        # One-time migration from the previous flip-count-only state. Old
        # state did not preserve a reliable daily round-trip count.
        current.update({
            "recent_flip_events": [],
            "recent_whipsaw_cycles": [],
            "flip_count_10m": 0,
            "whipsaw_count_10m": 0,
            "first_flip_from": "",
            "first_flip_to": "",
            "first_flip_bar_key": "",
            "quick_recovery_seen": False,
            "recovery_direction": "",
            "recovery_bar_key": "",
            "recovery_elapsed_minutes": None,
            "pending_flip_from": "",
            "pending_flip_to": "",
            "pending_flip_bar_key": "",
            "pending_flip_time_key_kst": "",
            "last_processed_flip_bar_key": "",
            "last_direction": "NEUTRAL",
            "last_completed_whipsaw_time_key_kst": "",
            "consecutive_whipsaw_cycles": 0,
            "cooldown_stage": 0,
            "cooldown_duration_minutes": 0,
            "cooldown_until_ts": 0.0,
            "daily_whipsaw_count": 0,
            "daily_whipsaw_limit": stage_limit,
            "shutdown": False,
            "shutdown_bar_key": "",
            "shutdown_reason": "",
            "shutdown_alerted": False,
            "shutdown_action_done": False,
        })

    current.setdefault("daily_whipsaw_count", 0)
    current.setdefault("daily_whipsaw_limit", stage_limit)
    current.setdefault("shutdown", False)
    current.setdefault("shutdown_bar_key", "")
    current.setdefault("shutdown_reason", "")
    current.setdefault("shutdown_alerted", False)
    current.setdefault("shutdown_action_done", False)
    current["daily_whipsaw_limit"] = stage_limit
    try:
        daily_count = max(0, int(current.get("daily_whipsaw_count", 0) or 0))
    except (TypeError, ValueError, OverflowError):
        daily_count = 0
    current["daily_whipsaw_count"] = daily_count
    if daily_count >= stage_limit:
        current["shutdown"] = True
        if not current.get("shutdown_reason"):
            current["shutdown_reason"] = f"DAILY_WHIPSAW_LIMIT:{daily_count}/{stage_limit}"

    key = str(bar_key or "").strip()
    current_dt = _minute_datetime(key, source_timezone)
    if current_dt is None:
        return current
    current_ts = current_dt.timestamp()

    try:
        cooldown_until_ts = float(current.get("cooldown_until_ts", 0.0) or 0.0)
    except (TypeError, ValueError, OverflowError):
        cooldown_until_ts = 0.0
    if cooldown_until_ts > 0 and current_ts >= cooldown_until_ts:
        current["cooldown_until_ts"] = 0.0
        current["cooldown_stage"] = 0
        current["cooldown_duration_minutes"] = 0
        cooldown_until_ts = 0.0

    last_cycle_key = str(
        current.get("last_completed_whipsaw_time_key_kst") or ""
    ).strip()
    last_cycle_dt = (
        _minute_datetime(last_cycle_key, "Asia/Seoul")
        if last_cycle_key else None
    )
    if last_cycle_dt is not None:
        last_cycle_age = (current_dt - last_cycle_dt).total_seconds() / 60.0
        if last_cycle_age > window:
            current["consecutive_whipsaw_cycles"] = 0

    pending_key = str(current.get("pending_flip_time_key_kst") or "").strip()
    pending_dt = (
        _minute_datetime(pending_key, "Asia/Seoul")
        if pending_key else None
    )
    pending_from = _direction(current.get("pending_flip_from"))
    pending_to = _direction(current.get("pending_flip_to"))
    if pending_dt is not None:
        pending_age = (current_dt - pending_dt).total_seconds() / 60.0
        if pending_age < 0 or pending_age > window:
            pending_dt = None
            pending_from = "NEUTRAL"
            pending_to = "NEUTRAL"
            current["pending_flip_from"] = ""
            current["pending_flip_to"] = ""
            current["pending_flip_bar_key"] = ""
            current["pending_flip_time_key_kst"] = ""

    # Rolling observations expire on every completed bar, independently from
    # the non-decaying daily_whipsaw_count.
    recent = current.get("recent_flip_events")
    if not isinstance(recent, list):
        recent = []
    kept_flips = []
    for event in recent:
        if not isinstance(event, dict):
            continue
        event_key_kst = str(event.get("time_key_kst") or "").strip()
        event_dt = (
            _minute_datetime(event_key_kst, "Asia/Seoul")
            if event_key_kst else
            _minute_datetime(event.get("bar_key"), source_timezone)
        )
        if event_dt is None:
            continue
        elapsed = (current_dt - event_dt).total_seconds() / 60.0
        if 0 <= elapsed <= window:
            kept_flips.append({
                "bar_key": str(event.get("bar_key") or ""),
                "time_key_kst": event_dt.strftime("%Y%m%d%H%M"),
                "from": _direction(event.get("from")),
                "to": _direction(event.get("to")),
            })
    current["recent_flip_events"] = kept_flips
    current["flip_count_10m"] = len(kept_flips)

    recent_cycles = current.get("recent_whipsaw_cycles")
    if not isinstance(recent_cycles, list):
        recent_cycles = []
    kept_cycles = []
    for cycle in recent_cycles:
        if not isinstance(cycle, dict):
            continue
        cycle_key = str(cycle.get("time_key_kst") or "").strip()
        cycle_dt = _minute_datetime(cycle_key, "Asia/Seoul") if cycle_key else None
        if cycle_dt is None:
            continue
        elapsed = (current_dt - cycle_dt).total_seconds() / 60.0
        if 0 <= elapsed <= window:
            kept_cycles.append({
                "bar_key": str(cycle.get("bar_key") or ""),
                "time_key_kst": cycle_dt.strftime("%Y%m%d%H%M"),
            })
    current["recent_whipsaw_cycles"] = kept_cycles
    current["whipsaw_count_10m"] = len(kept_cycles)
    current["quick_recovery_seen"] = bool(kept_cycles)
    if not kept_cycles:
        current["first_flip_from"] = ""
        current["first_flip_to"] = ""
        current["first_flip_bar_key"] = ""
        current["recovery_direction"] = ""
        current["recovery_bar_key"] = ""
        current["recovery_elapsed_minutes"] = None

    if not direction_changed:
        return current

    previous = _direction(previous_direction)
    target = _direction(direction)
    if (
        previous not in _DIRECTIONS
        or target not in _DIRECTIONS
        or previous == target
        or key == str(current.get("last_processed_flip_bar_key") or "")
    ):
        return current

    kept_flips.append({
        "bar_key": key,
        "time_key_kst": current_dt.strftime("%Y%m%d%H%M"),
        "from": previous,
        "to": target,
    })
    current["recent_flip_events"] = kept_flips
    current["flip_count_10m"] = len(kept_flips)
    current["last_processed_flip_bar_key"] = key
    current["last_direction"] = target

    # Preserve the first unpaired flip as a pending half-cycle. A second flip
    # completes a whipsaw only when it returns to the starting direction.
    if pending_dt is None and len(kept_flips) % 2 == 1:
        last_flip = kept_flips[-1]
        pending_from = last_flip["from"]
        pending_to = last_flip["to"]
        pending_dt = _minute_datetime(last_flip["time_key_kst"], "Asia/Seoul")
        current["pending_flip_from"] = pending_from
        current["pending_flip_to"] = pending_to
        current["pending_flip_bar_key"] = last_flip["bar_key"]
        current["pending_flip_time_key_kst"] = last_flip["time_key_kst"]

    completed_cycle = bool(
        pending_dt is not None
        and pending_from in _DIRECTIONS
        and pending_to in _DIRECTIONS
        and previous == pending_to
        and target == pending_from
        and 0 <= (current_dt - pending_dt).total_seconds() / 60.0 <= window
    )

    if completed_cycle:
        cycle_elapsed = int((current_dt - pending_dt).total_seconds() // 60)
        gap_from_last_cycle = (
            (current_dt - last_cycle_dt).total_seconds() / 60.0
            if last_cycle_dt is not None else None
        )
        if gap_from_last_cycle is not None and 0 <= gap_from_last_cycle <= window:
            prior_cycles = int(
                current.get("consecutive_whipsaw_cycles", len(kept_cycles)) or 0
            )
            consecutive_cycles = prior_cycles + 1
        else:
            consecutive_cycles = 1

        # Consecutive-cycle stage controls exponential cooldowns only.
        # The daily counter below continues even after a stable interval.
        stage = min(stage_limit, consecutive_cycles)
        multiplier = 1 if stage <= 2 else 2 ** (stage - 2)
        wait_minutes = window * multiplier
        current["cooldown_until_ts"] = current_ts + float(wait_minutes * 60)
        current["cooldown_stage"] = stage
        current["cooldown_duration_minutes"] = wait_minutes
        current["consecutive_whipsaw_cycles"] = stage
        current["last_completed_whipsaw_time_key_kst"] = (
            current_dt.strftime("%Y%m%d%H%M")
        )

        daily_count += 1
        current["daily_whipsaw_count"] = daily_count
        current["daily_whipsaw_limit"] = stage_limit
        if daily_count >= stage_limit and not bool(current.get("shutdown", False)):
            current["shutdown"] = True
            current["shutdown_bar_key"] = key
            current["shutdown_reason"] = (
                f"DAILY_WHIPSAW_LIMIT:{daily_count}/{stage_limit}"
            )

        kept_cycles.append({
            "bar_key": key,
            "time_key_kst": current_dt.strftime("%Y%m%d%H%M"),
        })
        current["recent_whipsaw_cycles"] = kept_cycles
        current["whipsaw_count_10m"] = len(kept_cycles)
        current["quick_recovery_seen"] = True
        current["first_flip_from"] = pending_from
        current["first_flip_to"] = pending_to
        current["first_flip_bar_key"] = str(
            current.get("pending_flip_bar_key") or ""
        )
        current["recovery_direction"] = target
        current["recovery_bar_key"] = key
        current["recovery_elapsed_minutes"] = cycle_elapsed

        current["pending_flip_from"] = ""
        current["pending_flip_to"] = ""
        current["pending_flip_bar_key"] = ""
        current["pending_flip_time_key_kst"] = ""
    else:
        # A first leg is not itself a whipsaw. If a stale pending leg was
        # present, this new completed-bar flip becomes the new first leg.
        if not (
            pending_dt is not None
            and pending_from in _DIRECTIONS
            and pending_to in _DIRECTIONS
            and previous == pending_to
            and target == pending_from
        ):
            current["pending_flip_from"] = previous
            current["pending_flip_to"] = target
            current["pending_flip_bar_key"] = key
            current["pending_flip_time_key_kst"] = current_dt.strftime("%Y%m%d%H%M")
        current["whipsaw_count_10m"] = len(kept_cycles)
        current["quick_recovery_seen"] = bool(kept_cycles)
        if not kept_cycles:
            current["recovery_direction"] = ""
            current["recovery_bar_key"] = ""
            current["recovery_elapsed_minutes"] = None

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


def update_ema520_cross_verification(
    state: object,
    *,
    bar_key: object,
    new_bar: object,
    raw_cross_direction: object,
    close_price: object,
    ema5_slope_pct: object,
    min_confirm_bars: object = 3,
    max_confirm_bars: object = 5,
    min_net_move_pct: object = 0.01,
    min_ema5_slope_pct: object = 0.005,
    directional_ratio: object = 0.60,
) -> dict:
    """Confirm a raw EMA5/EMA20 cross against the next 3-5 completed closes.

    This is deliberately observation-only. It never changes final direction,
    order eligibility, ETF selection, position sizing, or execution state.
    A cross is confirmed only when price movement and EMA5 slope agree.
    Distinct completed bar keys are counted once.
    """
    current = state if isinstance(state, dict) else {}
    key = str(bar_key or "").strip()

    def _number(value):
        try:
            number = float(value)
            return number if isfinite(number) else None
        except (TypeError, ValueError, OverflowError):
            return None

    price = _number(close_price)
    slope = _number(ema5_slope_pct)
    try:
        minimum = max(3, min(5, int(min_confirm_bars or 3)))
        maximum = max(minimum, min(5, int(max_confirm_bars or 5)))
    except (TypeError, ValueError, OverflowError):
        minimum, maximum = 3, 5
    min_move = max(0.0, _number(min_net_move_pct) or 0.0)
    min_slope = max(0.0, _number(min_ema5_slope_pct) or 0.0)
    try:
        vote_ratio = max(0.50, min(1.0, float(directional_ratio or 0.60)))
    except (TypeError, ValueError, OverflowError):
        vote_ratio = 0.60

    tracker = current.get("ema520_cross_verification")
    if not isinstance(tracker, dict):
        tracker = {
            "last_bar_key": "",
            "candidate": None,
            "last_result": {},
        }
        current["ema520_cross_verification"] = tracker

    previous_bar_key = str(tracker.get("last_bar_key") or "")
    candidate = tracker.get("candidate")
    if not isinstance(candidate, dict):
        candidate = None
    last_result = tracker.get("last_result")
    if not isinstance(last_result, dict):
        last_result = {}

    def _pack(event="", status=None, active=None, **extra):
        active = active if isinstance(active, dict) else None
        target = _direction(active.get("direction")) if active else "NEUTRAL"
        closes = list(active.get("closes") or []) if active else []
        trend = str(extra.pop("price_trend", "") or "UNKNOWN")
        return {
            "active": bool(active),
            "event": str(event or ""),
            "status": str(status or ("WAITING" if active else "IDLE")),
            "candidate_direction": target if active else "",
            "confirmed_direction": str(extra.pop("confirmed_direction", "") or ""),
            "age_bars": max(0, int(extra.pop("age_bars", active.get("age_bars", 0) if active else 0) or 0)),
            "min_confirm_bars": minimum,
            "max_confirm_bars": maximum,
            "price_trend": trend,
            "price_change_pct": extra.pop("price_change_pct", None),
            "up_bars": int(extra.pop("up_bars", 0) or 0),
            "down_bars": int(extra.pop("down_bars", 0) or 0),
            "ema5_slope_pct": slope,
            "last_bar_key": key or previous_bar_key,
            "replaced_direction": str(extra.pop("replaced_direction", "") or ""),
            "reason": str(extra.pop("reason", "") or ""),
            **extra,
        }

    # Only completed, distinct one-minute bars may change the candidate.
    if not bool(new_bar) or not key or key == previous_bar_key:
        if candidate:
            result = _pack(
                status="WAITING",
                active=candidate,
                price_trend=str(candidate.get("price_trend") or "UNKNOWN"),
                price_change_pct=candidate.get("price_change_pct"),
                up_bars=candidate.get("up_bars", 0),
                down_bars=candidate.get("down_bars", 0),
                reason="duplicate or non-completed bar; confirmation count unchanged",
            )
            result["event"] = ""
            return result
        return {
            "active": False,
            "event": "",
            "status": "IDLE",
            "candidate_direction": "",
            "confirmed_direction": "",
            "age_bars": 0,
            "min_confirm_bars": minimum,
            "max_confirm_bars": maximum,
            "price_trend": "UNKNOWN",
            "price_change_pct": None,
            "up_bars": 0,
            "down_bars": 0,
            "ema5_slope_pct": slope,
            "last_bar_key": previous_bar_key,
            "last_status": str(last_result.get("status") or ""),
            "last_event": str(last_result.get("event") or ""),
            "reason": "no active EMA520 cross candidate",
        }

    tracker["last_bar_key"] = key
    raw_cross = _direction(raw_cross_direction)
    if raw_cross in _DIRECTIONS:
        replaced_direction = ""
        if candidate and _direction(candidate.get("direction")) != raw_cross:
            replaced_direction = _direction(candidate.get("direction"))
            candidate = None
        if candidate is None:
            candidate = {
                "direction": raw_cross,
                "start_bar_key": key,
                "last_bar_key": key,
                "age_bars": 0,
                "closes": [price] if price is not None and price > 0 else [],
                "price_trend": "UNKNOWN",
                "price_change_pct": None,
                "up_bars": 0,
                "down_bars": 0,
            }
            tracker["candidate"] = candidate
            result = _pack(
                event="RESTARTED" if replaced_direction else "STARTED",
                status="WAITING",
                active=candidate,
                replaced_direction=replaced_direction,
                reason="raw EMA5/EMA20 cross detected; waiting for completed-bar price trend",
            )
            tracker["last_result"] = dict(result)
            return result

    if candidate is None:
        tracker["candidate"] = None
        return {
            "active": False,
            "event": "",
            "status": "IDLE",
            "candidate_direction": "",
            "confirmed_direction": "",
            "age_bars": 0,
            "min_confirm_bars": minimum,
            "max_confirm_bars": maximum,
            "price_trend": "UNKNOWN",
            "price_change_pct": None,
            "up_bars": 0,
            "down_bars": 0,
            "ema5_slope_pct": slope,
            "last_bar_key": key,
            "last_status": str(last_result.get("status") or ""),
            "last_event": str(last_result.get("event") or ""),
            "reason": "no active EMA520 cross candidate",
        }

    if str(candidate.get("last_bar_key") or "") == key:
        result = _pack(status="WAITING", active=candidate)
        result["event"] = ""
        return result

    candidate["last_bar_key"] = key
    candidate["age_bars"] = max(0, int(candidate.get("age_bars", 0) or 0)) + 1
    closes = list(candidate.get("closes") or [])
    if price is not None and price > 0:
        closes.append(price)
    candidate["closes"] = closes[-(maximum + 1):]

    moves = []
    for previous_close, current_close in zip(candidate["closes"], candidate["closes"][1:]):
        if previous_close and previous_close > 0 and current_close and current_close > 0:
            moves.append((current_close / previous_close - 1.0) * 100.0)
    up_bars = sum(1 for move in moves if move > 0)
    down_bars = sum(1 for move in moves if move < 0)
    first_close = candidate["closes"][0] if candidate["closes"] else None
    last_close = candidate["closes"][-1] if candidate["closes"] else None
    net_change = (
        (last_close / first_close - 1.0) * 100.0
        if first_close and first_close > 0 and last_close and last_close > 0
        else None
    )
    if up_bars > down_bars:
        price_trend = "UP"
    elif down_bars > up_bars:
        price_trend = "DOWN"
    else:
        price_trend = "MIXED"

    target = _direction(candidate.get("direction"))
    sign = 1.0 if target == "BULLISH" else -1.0
    aligned_votes = up_bars if target == "BULLISH" else down_bars
    opposite_votes = down_bars if target == "BULLISH" else up_bars
    required_votes = max(1, ceil(len(moves) * vote_ratio)) if moves else 1
    signed_net = (net_change * sign) if net_change is not None else None
    slope_aligned = slope is not None and slope * sign >= min_slope
    enough_bars = candidate["age_bars"] >= minimum and len(moves) >= minimum

    supportive = bool(
        enough_bars
        and signed_net is not None
        and signed_net >= min_move
        and aligned_votes >= required_votes
        and slope_aligned
    )
    countertrend = bool(
        enough_bars
        and signed_net is not None
        and signed_net <= -min_move
        and opposite_votes >= required_votes
    )

    candidate.update({
        "price_trend": price_trend,
        "price_change_pct": net_change,
        "up_bars": up_bars,
        "down_bars": down_bars,
        "last_ema5_slope_pct": slope,
    })

    common = {
        "age_bars": candidate["age_bars"],
        "price_trend": price_trend,
        "price_change_pct": net_change,
        "up_bars": up_bars,
        "down_bars": down_bars,
    }
    if supportive:
        tracker["candidate"] = None
        result = _pack(
            event="CONFIRMED",
            status="CONFIRMED",
            active=None,
            confirmed_direction=target,
            reason="3-5 completed closes and EMA5 slope agree with crossover direction",
            **common,
        )
    elif countertrend:
        tracker["candidate"] = None
        result = _pack(
            event="REJECTED_COUNTERTREND",
            status="REJECTED_COUNTERTREND",
            active=None,
            reason="completed close trend moved against the raw EMA5/EMA20 cross",
            **common,
        )
    elif candidate["age_bars"] >= maximum:
        tracker["candidate"] = None
        result = _pack(
            event="UNCONFIRMED",
            status="UNCONFIRMED",
            active=None,
            reason="price trend and EMA5 slope did not jointly confirm within five completed bars",
            **common,
        )
    else:
        candidate["status"] = "WAITING"
        tracker["candidate"] = candidate
        result = _pack(
            event="PROGRESS",
            status="WAITING",
            active=candidate,
            reason="waiting for aligned price trend and EMA5 slope",
            **common,
        )

    tracker["last_result"] = dict(result)
    return result

def update_ema_reversal_watch(
    state: object,
    primary_direction: object,
    candidate_direction: object,
    angle_degrees: object,
    angle_improving: object = False,
    price_aligned_bars: object = 0,
    structure_confirmed: object = False,
    bar_key: object = "",
    context_key: object = "",
    threshold_degrees: object = 2.5,
) -> dict:
    """Track an early 1m countertrend reversal without changing the 5m trend.

    The watch activates only on a distinct completed 1m bar when the opposite
    EMA20 angle is outside the neutral band, two completed closes are aligned
    with that candidate, and the angle is improving or structure supports it.
    Once active, it remains latched until the 5m primary confirms that direction
    or two completed 1m closes/angle realign with the existing primary trend.
    """
    current = dict(state) if isinstance(state, dict) else {}
    primary = _direction(primary_direction)
    candidate = _direction(candidate_direction)
    key = str(bar_key or "").strip()
    context = str(context_key or "").strip()

    try:
        angle = float(angle_degrees)
        angle_valid = isfinite(angle)
    except (TypeError, ValueError, OverflowError):
        angle = None
        angle_valid = False

    try:
        threshold = abs(float(threshold_degrees))
        if not isfinite(threshold) or threshold <= 0.0:
            threshold = 2.5
    except (TypeError, ValueError, OverflowError):
        threshold = 2.5

    try:
        aligned_bars = max(0, min(2, int(price_aligned_bars or 0)))
    except (TypeError, ValueError, OverflowError):
        aligned_bars = 0

    previous_context = str(current.get("context_key") or "").strip()
    if context and previous_context and context != previous_context:
        current = {}

    active = bool(current.get("active", False))
    watch_direction = _direction(current.get("watch_direction"))
    previous_bar_key = str(current.get("last_bar_key") or "").strip()
    processed = bool(key and key != previous_bar_key)
    triggered_now = False
    cleared_now = False
    cleared_by_primary = False
    reason = str(current.get("reason") or "")

    # A completed 5m primary flip owns the final direction and immediately
    # resolves the prior watch, even if the newest 1m bar key did not advance.
    if active and primary in _DIRECTIONS and primary == watch_direction:
        active = False
        cleared_now = True
        cleared_by_primary = True
        reason = f"5분 기준 추세가 반전 후보 {watch_direction} 방향으로 확정됨"
    elif processed:
        qualifies = bool(
            primary in _DIRECTIONS
            and candidate in _DIRECTIONS
            and candidate != primary
            and angle_valid
            and abs(angle) > threshold
            and aligned_bars >= 2
            and (bool(angle_improving) or bool(structure_confirmed))
        )
        if qualifies:
            if not active or watch_direction != candidate:
                triggered_now = True
            active = True
            watch_direction = candidate
            reason = (
                f"5분 기준 추세 {primary} 유지 중 1분 EMA20 {candidate} 반전 후보 "
                f"(각도={angle:+.2f}°, EMA20 같은 편 완료봉={aligned_bars}/2, "
                f"각도개선={bool(angle_improving)}, 구조확인={bool(structure_confirmed)})"
            )
        elif (
            active
            and primary in _DIRECTIONS
            and candidate == primary
            and angle_valid
            and abs(angle) > threshold
            and aligned_bars >= 2
        ):
            active = False
            cleared_now = True
            cleared_by_primary = False
            reason = (
                f"1분 EMA20이 기존 5분 기준 추세 {primary} 방향으로 복귀하고 "
                "완료봉 2개가 EMA20 같은 편에 정렬됨"
            )

    if processed:
        current["last_bar_key"] = key
    current.update({
        "active": bool(active),
        "watch_direction": watch_direction if active else "",
        "context_key": context,
        "reason": reason if active else "",
    })

    return {
        "state": current,
        "active": bool(active),
        "watch_direction": watch_direction if active else "NEUTRAL",
        "triggered_now": bool(triggered_now),
        "cleared_now": bool(cleared_now),
        "cleared_by_primary": bool(cleared_by_primary),
        "processed": bool(processed),
        "reason": reason,
        "confirmation_bars": aligned_bars,
        "threshold_degrees": threshold,
    }


def update_ema_countertrend_risk_exit(
    state: object,
    primary_direction: object,
    candidate_direction: object,
    angle_degrees: object,
    price_aligned_bars: object,
    bar_key: object,
    context_key: object = "",
    threshold_degrees: float = 2.5,
    required_confirmations: object = 2,
) -> dict:
    """Confirm a strong 1m EMA reversal for risk-only liquidation.

    This observer never changes the published 5m direction and never authorizes
    an opposite-side entry. It triggers only after the same opposite 1m EMA
    direction has appeared on two consecutive, distinct completed 1m bars,
    with the latest two closes on the corresponding side of EMA20 and the
    normalized angle strictly outside the +/- threshold.
    """
    current = dict(state) if isinstance(state, dict) else {}
    primary = _direction(primary_direction)
    candidate = _direction(candidate_direction)
    key = str(bar_key or "").strip()
    context = str(context_key or "").strip()

    try:
        angle = float(angle_degrees)
        angle_valid = isfinite(angle)
    except (TypeError, ValueError, OverflowError):
        angle = None
        angle_valid = False

    try:
        aligned_bars = max(0, min(2, int(price_aligned_bars or 0)))
    except (TypeError, ValueError, OverflowError):
        aligned_bars = 0

    try:
        threshold = abs(float(threshold_degrees))
        if not isfinite(threshold) or threshold <= 0:
            threshold = 2.5
    except (TypeError, ValueError, OverflowError):
        threshold = 2.5

    try:
        required = max(1, int(required_confirmations))
    except (TypeError, ValueError, OverflowError):
        required = 2

    previous_context = str(current.get("context_key") or "").strip()
    previous_primary = _direction(current.get("primary_direction"))
    if context and previous_context and context != previous_context:
        current = {}
        previous_primary = "NEUTRAL"

    if (
        primary not in _DIRECTIONS
        or (previous_primary in _DIRECTIONS and previous_primary != primary)
    ):
        current["pending_direction"] = ""
        current["pending_count"] = 0
        current["triggered"] = False
        current["triggered_event_key"] = ""

    previous_bar_key = str(current.get("last_bar_key") or "").strip()
    processed = bool(key and key != previous_bar_key)
    consecutive_completed_minute = True
    if processed and previous_bar_key:
        try:
            current_bar_time = datetime.strptime(key, "%Y%m%d%H%M")
            previous_bar_time = datetime.strptime(previous_bar_key, "%Y%m%d%H%M")
            consecutive_completed_minute = (
                current_bar_time - previous_bar_time == timedelta(minutes=1)
            )
        except (TypeError, ValueError, OverflowError):
            consecutive_completed_minute = False

    triggered_now = False
    qualifying = bool(
        primary in _DIRECTIONS
        and candidate in _DIRECTIONS
        and candidate != primary
        and angle_valid
        and abs(angle) > threshold
        and aligned_bars >= 2
        and (
            (candidate == "BULLISH" and angle > threshold)
            or (candidate == "BEARISH" and angle < -threshold)
        )
    )

    pending_direction = _direction(current.get("pending_direction"))
    try:
        pending_count = max(0, int(current.get("pending_count", 0) or 0))
    except (TypeError, ValueError, OverflowError):
        pending_count = 0
    triggered = bool(current.get("triggered", False))
    if processed and not consecutive_completed_minute:
        pending_direction = "NEUTRAL"
        pending_count = 0

    if processed:
        if candidate == primary:
            pending_direction = "NEUTRAL"
            pending_count = 0
            triggered = False
            current["triggered_event_key"] = ""
        elif qualifying:
            if pending_direction == candidate:
                pending_count = min(required, pending_count + 1)
            else:
                pending_direction = candidate
                pending_count = 1
            if pending_count >= required and not triggered:
                triggered = True
                triggered_now = True
                current["triggered_event_key"] = (
                    f"{context or 'SESSION'}:{primary}:{candidate}:{key}"
                )
        else:
            pending_direction = "NEUTRAL"
            pending_count = 0

        current["last_bar_key"] = key

    current["context_key"] = context
    current["primary_direction"] = primary
    current["pending_direction"] = pending_direction if pending_count > 0 else ""
    current["pending_count"] = pending_count
    current["triggered"] = triggered

    status = (
        "TRIGGERED" if triggered else
        "CONFIRMING" if pending_count > 0 else
        "WAIT"
    )
    angle_text = f"{angle:+.2f}°" if angle_valid else "미확인"
    if triggered:
        reason = (
            f"1분 EMA20 반대방향 {pending_count}/{required}회 확인 완료 "
            f"(각도={angle_text}, EMA20 같은 방향 위/아래 완료봉 2개)"
        )
    elif pending_count > 0:
        reason = (
            f"1분 EMA20 반대방향 위험 확인 중 "
            f"({pending_count}/{required}개 서로 다른 연속 완료봉)"
        )
    elif candidate == primary:
        reason = "1분 EMA20이 5분 최종 방향과 다시 일치 — 위험 확인 상태 해제"
    else:
        reason = "반대방향 각도 임계값 및 EMA20 같은 방향 완료봉 2개 조건 대기"

    return {
        "state": current,
        "primary_direction": primary,
        "candidate_direction": candidate,
        "status": status,
        "processed": processed,
        "qualifying": qualifying,
        "confirmation_count": pending_count,
        "required_confirmations": required,
        "triggered": triggered,
        "triggered_now": triggered_now,
        "event_key": (
            str(current.get("triggered_event_key") or "") if triggered_now else ""
        ),
        "reason": reason,
    }

