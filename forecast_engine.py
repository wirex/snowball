"""Shared KOR/USA completed-bar forecast calculation and input-quality gates.

Market-specific collectors provide KIS completed-bar trend and momentum features.
This module owns the common trend/momentum blend, fixed-weight score, consensus
confidence, and READY/PARTIAL/DATA_WAIT contract. Missing supporting inputs
contribute zero; a valid trend may be used when minute momentum is unavailable.
It never issues orders or synthesizes market data.
"""
from __future__ import annotations

import math


VERSION = "12.02.34"

USA_TREND_MIN_COMPLETED_5M_BARS = 10
USA_LIVE_ETF_FRESHNESS_SEC = 180.0
USA_NATIVE_5M_COMPLETION_GRACE_SEC = 120.0
USA_CORE_ETF_KEYS = ("QQQ", "SOXX", "VIXY")
USA_SUPPORT_ETF_KEYS = frozenset({"VIXY", "USO", "IEF", "UUP"})
USA_SUPPORT_ETF_MAX_AGE_SEC = 1800.0
# IEF/UUP are slow macro context: retain the last good KIS snapshot for up to 72h.
USA_SLOW_CONTEXT_ETF_KEYS = frozenset({"IEF", "UUP"})
USA_SLOW_CONTEXT_MAX_AGE_SEC = 72.0 * 3600.0
USA_SLOW_CONTEXT_FULL_WEIGHT_SEC = 24.0 * 3600.0
USA_SUPPORT_TREND_MIN_5M_BARS = 4
USA_SUPPORT_TREND_MIN_SPAN_SEC = 900.0

# The two markets have separate input profiles, but use exactly the same
# scoring and confidence calculation below.
SIMPLE_KOR_WEIGHTS = {
    "K200F": 40.0,
    "SAMSUNG": 20.0,
    "SK_HYNIX": 20.0,
    "US_MARKET": 20.0,
}
SIMPLE_US_WEIGHTS = {
    "QQQ": 30.0,
    "SOXX": 30.0,
    "VIXY": 12.0,
    "USO": 8.0,
    "IEF": 12.0,
    "UUP": 8.0,
}

TREND_WEIGHT = 0.70
MOMENTUM_WEIGHT = 0.30
BULLISH_THRESHOLD = 10.0
BEARISH_THRESHOLD = -10.0
MIN_DIRECTION_CONFIDENCE = 60.0

# The same momentum horizons and sensitivity are applied to every factor.
_MOMENTUM_COMPONENTS = (
    ("change_1m_pct", 0.20, 0.12),
    ("change_5m_pct", 0.50, 0.35),
    ("change_15m_pct", 0.30, 0.75),
)
_INVERSE_FACTORS = frozenset({"VIXY", "USO", "UUP"})


def _number(value, default=None):
    try:
        if value is None:
            return default
        result = float(value)
        if not math.isfinite(result):
            return default
        return result
    except (TypeError, ValueError, OverflowError):
        return default


def _clamp(value, low=-1.0, high=1.0):
    value = _number(value, 0.0)
    return max(low, min(high, value))


def _pct_change(current, previous):
    current = _number(current)
    previous = _number(previous)
    if current is None or previous is None or previous <= 0:
        return None
    return (current / previous - 1.0) * 100.0


def _aggregate_completed_five_minute_bars(values):
    """Aggregate only five-minute buckets containing all five completed 1m candles."""
    grouped = []
    for index, item in enumerate(list(values or [])[-3000:]):
        if not isinstance(item, dict):
            continue
        close = _number(item.get("close"))
        high = _number(item.get("high"), close)
        low = _number(item.get("low"), close)
        stamp = _number(item.get("timestamp"))
        if close is None or close <= 0 or stamp is None or stamp <= 0:
            continue
        high = max(close, high if high is not None else close)
        low = min(close, low if low is not None else close)
        bucket = int(stamp // 300.0)
        minute_offset = int((int(stamp) % 300) // 60)
        if grouped and grouped[-1]["bucket"] == bucket:
            grouped[-1]["high"] = max(grouped[-1]["high"], high)
            grouped[-1]["low"] = min(grouped[-1]["low"], low)
            grouped[-1]["close"] = close
            grouped[-1]["minute_count"] += 1
            grouped[-1]["minute_offsets"].add(minute_offset)
        else:
            grouped.append({
                "bucket": bucket,
                "timestamp": stamp,
                "high": high,
                "low": low,
                "close": close,
                "minute_count": 1,
                "minute_offsets": {minute_offset},
            })

    # A missing 1m source candle makes the whole 5m bucket incomplete.
    complete = []
    for candle in grouped:
        if candle["minute_offsets"] == {0, 1, 2, 3, 4}:
            candle.pop("minute_offsets", None)
            complete.append(candle)
    return complete[-120:]


def _normalize_native_five_minute_bars(values):
    """Normalize KIS-native 5m OHLC candles without pretending they are 1m bars."""
    by_bucket = {}
    for item in list(values or [])[-1200:]:
        if not isinstance(item, dict):
            continue
        stamp = _number(item.get("timestamp"))
        close = _number(item.get("close"))
        if stamp is None or close is None or close <= 0:
            continue
        high = _number(item.get("high"), close)
        low = _number(item.get("low"), close)
        bucket = int(stamp // 300.0)
        by_bucket[bucket] = {
            "bucket": bucket,
            "timestamp": stamp,
            "high": max(close, high if high is not None else close),
            "low": min(close, low if low is not None else close),
            "close": close,
            "minute_count": 5,
        }
    return [by_bucket[key] for key in sorted(by_bucket)][-120:]



def _analyze_sparse_intraday_trend(candles, interval_minutes=5):
    """Score sparse but timestamped completed 5m candles without fabricating bars.

    When a low-volume ETF has gaps between prints, use real elapsed-time
    horizons and three time-based OHLC structure windows. Missing time buckets
    remain missing; they are never filled with synthetic candles.
    """
    candles = list(candles or [])
    count = len(candles)
    minimum_bars = USA_TREND_MIN_COMPLETED_5M_BARS
    interval_seconds = max(1, int(_number(interval_minutes, 5))) * 60.0
    timestamps = [
        _number(item.get("timestamp"), None)
        for item in candles if isinstance(item, dict)
    ]
    timestamps = [stamp for stamp in timestamps if stamp is not None]
    if count < minimum_bars or len(timestamps) != count:
        return {
            "ready": False,
            "trend_score": None,
            "trend_direction": "WAIT",
            "basis": "COMMON_TIME_BASED_SPARSE_5M_STRUCTURE",
            "five_minute_bars": count,
            "required_bars": minimum_bars,
            "reason": f"희소 5m 완료봉 부족({count}/{minimum_bars})",
        }

    latest_ts = timestamps[-1]
    first_ts = timestamps[0]
    span_seconds = max(0.0, latest_ts - first_ts)
    minimum_span_seconds = 45.0 * 60.0
    if span_seconds < minimum_span_seconds:
        return {
            "ready": False,
            "trend_score": None,
            "trend_direction": "WAIT",
            "basis": "COMMON_TIME_BASED_SPARSE_5M_STRUCTURE",
            "five_minute_bars": count,
            "required_bars": minimum_bars,
            "time_span_minutes": round(span_seconds / 60.0, 2),
            "minimum_span_minutes": 45.0,
            "reason": (
                "희소 5m 시간 범위 부족("
                f"{span_seconds / 60.0:.1f}/45.0분)"
            ),
        }

    # Keep the same horizon weights and scales as the dense-bar path. A
    # horizon contributes only when a real candle exists near its target time.
    if span_seconds >= 4.0 * 3600.0:
        horizons = (
            ("15m", 15, 0.30, 10.0),
            ("1h", 60, 0.60, 20.0),
            ("2h", 120, 1.00, 25.0),
            ("4h", 240, 1.80, 25.0),
        )
    elif span_seconds >= 2.0 * 3600.0:
        horizons = (
            ("15m", 15, 0.30, 10.0),
            ("30m", 30, 0.45, 15.0),
            ("1h", 60, 0.60, 20.0),
            ("2h", 120, 1.00, 35.0),
        )
    elif span_seconds >= 60.0 * 60.0:
        horizons = (
            ("15m", 15, 0.30, 20.0),
            ("30m", 30, 0.45, 25.0),
            ("1h", 60, 0.60, 35.0),
        )
    else:
        horizons = (
            ("15m", 15, 0.30, 20.0),
            ("30m", 30, 0.45, 25.0),
            ("45m", 45, 0.60, 35.0),
        )

    horizon_returns = {}
    horizon_score = 0.0
    prior_rows = candles[:-1]
    for label, minutes, scale_pct, weight in horizons:
        target_ts = latest_ts - minutes * 60.0
        eligible = [
            item for item in prior_rows
            if _number(item.get("timestamp"), latest_ts + 1.0) <= target_ts
        ]
        if not eligible:
            continue
        prior = eligible[-1]
        prior_ts = float(prior["timestamp"])
        # Accept modestly irregular prints, but do not silently substitute a
        # much older quote for the requested horizon.
        tolerance_seconds = max(interval_seconds * 2.0, minutes * 60.0 * 0.20)
        if target_ts - prior_ts > tolerance_seconds:
            continue
        change = _pct_change(candles[-1]["close"], prior["close"])
        if change is None:
            continue
        horizon_returns[label] = round(change, 4)
        horizon_score += weight * math.tanh(change / scale_pct)

    # Require both a short and a wider horizon so a single isolated return
    # cannot manufacture a trend direction.
    has_short_horizon = any(key in horizon_returns for key in ("15m", "30m"))
    has_wide_horizon = any(key in horizon_returns for key in ("45m", "1h", "2h", "4h"))
    if len(horizon_returns) < 2 or not (has_short_horizon and has_wide_horizon):
        return {
            "ready": False,
            "trend_score": None,
            "trend_direction": "WAIT",
            "basis": "COMMON_TIME_BASED_SPARSE_5M_STRUCTURE",
            "five_minute_bars": count,
            "required_bars": minimum_bars,
            "time_span_minutes": round(span_seconds / 60.0, 2),
            "horizon_returns_pct": horizon_returns,
            "reason": (
                "희소 5m 시간 기준 추세 변화율 부족("
                f"유효 구간 {len(horizon_returns)}/2 이상)"
            ),
        }

    # Compare three equal elapsed-time windows over at most the last four
    # hours. Each window needs at least two real candles for HH/HL or LH/LL.
    structure_span = min(span_seconds, 4.0 * 3600.0)
    structure_start = latest_ts - structure_span
    segment_width_seconds = structure_span / 3.0
    structure_rows = [
        item for item in candles
        if float(item["timestamp"]) >= structure_start
    ]
    segments = [[], [], []]
    for item in structure_rows:
        offset = float(item["timestamp"]) - structure_start
        segment_index = min(2, int(offset / segment_width_seconds))
        segments[segment_index].append(item)
    segment_counts = [len(segment) for segment in segments]
    if any(len(segment) < 2 for segment in segments):
        return {
            "ready": False,
            "trend_score": None,
            "trend_direction": "WAIT",
            "basis": "COMMON_TIME_BASED_SPARSE_5M_STRUCTURE",
            "five_minute_bars": count,
            "required_bars": minimum_bars,
            "time_span_minutes": round(span_seconds / 60.0, 2),
            "structure_segment_counts": segment_counts,
            "horizon_returns_pct": horizon_returns,
            "reason": (
                "희소 5m 구조 구간 데이터 부족("
                + "/".join(str(value) for value in segment_counts)
                + "; 각 구간 2개 이상 필요)"
            ),
        }

    segment_ranges = [
        {
            "high": max(_number(item.get("high"), item["close"]) for item in segment),
            "low": min(_number(item.get("low"), item["close"]) for item in segment),
        }
        for segment in segments
    ]

    def _step_direction(current, previous):
        delta = _pct_change(current, previous)
        if delta is None or abs(delta) < 0.05:
            return 0.0
        return 1.0 if delta > 0 else -1.0

    high_progression = (
        _step_direction(segment_ranges[1]["high"], segment_ranges[0]["high"])
        + _step_direction(segment_ranges[2]["high"], segment_ranges[1]["high"])
    ) / 2.0
    low_progression = (
        _step_direction(segment_ranges[1]["low"], segment_ranges[0]["low"])
        + _step_direction(segment_ranges[2]["low"], segment_ranges[1]["low"])
    ) / 2.0
    structure_score = (high_progression + low_progression) / 2.0
    score = horizon_score + structure_score * 20.0

    return_15m = horizon_returns.get("15m", 0.0)
    return_1h = horizon_returns.get("1h")
    if return_1h is not None:
        if return_15m <= -0.65 and return_1h <= 0.05 and structure_score <= -0.35:
            score = min(score, -24.0)
        elif return_15m >= 0.65 and return_1h >= -0.05 and structure_score >= 0.35:
            score = max(score, 24.0)

    score = max(-100.0, min(100.0, score))
    direction = (
        "BULLISH" if score >= 18.0
        else "BEARISH" if score <= -18.0
        else "WAIT"
    )
    bucket_values = [
        int(float(item["timestamp"]) // 300.0) for item in candles
    ]
    consecutive_tail = 1
    for index in range(len(bucket_values) - 1, 0, -1):
        if bucket_values[index] == bucket_values[index - 1] + 1:
            consecutive_tail += 1
        else:
            break
    return {
        "ready": True,
        "trend_score": round(score, 2),
        "trend_direction": direction,
        "basis": "COMMON_TIME_BASED_SPARSE_5M_STRUCTURE",
        "horizon_returns_pct": horizon_returns,
        "horizons_used": list(horizon_returns),
        "high_progression": round(high_progression, 3),
        "low_progression": round(low_progression, 3),
        "structure_score": round(structure_score * 100.0, 2),
        "five_minute_bars": count,
        "daily_bars": None,
        "bars_used": count,
        "required_bars": minimum_bars,
        "consecutive_five_minute_bars": consecutive_tail,
        "gaps_present": consecutive_tail < count,
        "time_span_minutes": round(span_seconds / 60.0, 2),
        "structure_segment_counts": segment_counts,
        "last_bar_timestamp": latest_ts,
        "segment_ranges": segment_ranges,
        "reason": (
            f"희소 5m 완료봉 시간기반 추세 분석({count}개, "
            f"연속 {consecutive_tail}개, 공백 유지)"
        ),
    }


def analyze_support_sparse_intraday_trend(
    candles, interval_minutes=5, window_minutes=90.0, max_gap_minutes=45.0,
):
    """Low-density trend fallback for USA supporting ETFs, using real completed candles only.

    This deliberately does not relax QQQ/SOXX anchor requirements or the common
    10-bar trend model. It is used only by the USA support-ETF collector when
    the normal sparse 5m structure is not ready.
    """
    interval = max(1, int(_number(interval_minutes, 5)))
    if interval == 1:
        normalized = _aggregate_completed_five_minute_bars(candles)
    elif interval == 5:
        normalized = _normalize_native_five_minute_bars(candles)
    else:
        normalized = []

    valid = []
    for item in normalized:
        stamp = _number(item.get("timestamp"))
        close = _number(item.get("close"))
        if stamp is None or close is None or close <= 0:
            continue
        valid.append({
            "timestamp": stamp,
            "close": close,
            "high": _number(item.get("high"), close) or close,
            "low": _number(item.get("low"), close) or close,
        })
    valid.sort(key=lambda row: row["timestamp"])
    if not valid:
        return {
            "ready": False, "trend_score": None, "trend_direction": "WAIT",
            "basis": "SUPPORT_SPARSE_5M_REGRESSION",
            "five_minute_bars": 0,
            "required_bars": USA_SUPPORT_TREND_MIN_5M_BARS,
            "reason": "보조 ETF 희소 추세 입력 없음",
        }

    latest_ts = valid[-1]["timestamp"]
    # Use a bounded real-candle window. Slow IEF/UUP context may span
    # multiple sessions; gaps remain real gaps and are never filled synthetically.
    window_sec = max(15.0 * 60.0, _number(window_minutes, 90.0) * 60.0)
    recent = [
        row for row in valid
        if row["timestamp"] >= latest_ts - window_sec
    ]
    count = len(recent)
    span_seconds = (
        recent[-1]["timestamp"] - recent[0]["timestamp"] if count >= 2 else 0.0
    )
    base = {
        "ready": False,
        "trend_score": None,
        "trend_direction": "WAIT",
        "basis": "SUPPORT_SPARSE_5M_REGRESSION",
        "five_minute_bars": count,
        "required_bars": USA_SUPPORT_TREND_MIN_5M_BARS,
        "time_span_minutes": round(span_seconds / 60.0, 2),
        "last_bar_timestamp": recent[-1]["timestamp"] if recent else None,
    }
    if count < USA_SUPPORT_TREND_MIN_5M_BARS:
        return dict(base, reason=f"보조 ETF 희소 5m 완료봉 부족({count}/4)")
    if span_seconds < USA_SUPPORT_TREND_MIN_SPAN_SEC:
        return dict(base, reason=(
            f"보조 ETF 희소 5m 시간 범위 부족({span_seconds / 60.0:.1f}/15.0분)"
        ))

    gaps = [
        (recent[index]["timestamp"] - recent[index - 1]["timestamp"])
        for index in range(1, count)
    ]
    max_gap_seconds = max(gaps, default=0.0)
    max_allowed_gap_sec = max(
        15.0 * 60.0, _number(max_gap_minutes, 45.0) * 60.0
    )
    if max_gap_seconds > max_allowed_gap_sec:
        return dict(base, reason=(
            f"보조 ETF 희소 5m 공백 과다"
            f"({max_gap_seconds / 60.0:.1f}/"
            f"{max_allowed_gap_sec / 60.0:.1f}분)"
        ))

    # OLS on log-price against elapsed 30-minute units. This uses actual
    # timestamps and observed closes, not row positions or synthetic candles.
    xs = [
        (row["timestamp"] - recent[0]["timestamp"]) / 1800.0
        for row in recent
    ]
    ys = [math.log(row["close"]) for row in recent]
    mean_x = sum(xs) / count
    mean_y = sum(ys) / count
    variance_x = sum((value - mean_x) ** 2 for value in xs)
    if variance_x <= 0.0:
        return dict(base, reason="보조 ETF 희소 5m 시간 분산 부족")
    slope = sum(
        (xs[index] - mean_x) * (ys[index] - mean_y)
        for index in range(count)
    ) / variance_x
    intercept = mean_y - slope * mean_x
    residual_sum = sum(
        (ys[index] - (intercept + slope * xs[index])) ** 2
        for index in range(count)
    )
    total_sum = sum((value - mean_y) ** 2 for value in ys)
    fit_r2 = (
        max(0.0, min(1.0, 1.0 - residual_sum / total_sum))
        if total_sum > 1e-12 else 0.0
    )
    move_30m_pct = (math.exp(max(-5.0, min(5.0, slope))) - 1.0) * 100.0
    # Return the raw slope score. The scorer applies sqrt(R²) to the trend
    # portion only, so real 1m momentum remains usable when sparse regression
    # fit quality is low.
    score = max(-100.0, min(
        100.0, 100.0 * math.tanh(move_30m_pct / 0.45)
    ))
    direction = (
        "BULLISH" if score >= 18.0
        else "BEARISH" if score <= -18.0
        else "WAIT"
    )
    return {
        **base,
        "ready": True,
        "trend_score": round(score, 2),
        "trend_direction": direction,
        "regression_30m_change_pct": round(move_30m_pct, 4),
        "regression_r2": round(fit_r2, 4),
        "max_gap_minutes": round(max_gap_seconds / 60.0, 2),
        "reason": (
            f"보조 ETF 희소 5m 회귀 추세({count}개 실측봉, "
            f"{span_seconds / 60.0:.1f}분, R²={fit_r2:.2f})"
        ),
    }


def analyze_completed_trend(values, daily=False, input_interval_minutes=1):
    """Score completed-bar trends with multi-horizon returns and HH/HL vs LH/LL structure.

    Intraday inputs may be completed 1-minute OHLC bars (strictly aggregated
    into complete 5-minute candles) or native KIS 5-minute OHLC bars. The score
    intentionally does not use EMA or a single daily percentage change.
    Daily ETF history uses 5/10/20/40-day returns and range progression.
    """
    if daily:
        closes = [
            _number(value.get("close") if isinstance(value, dict) else value)
            for value in list(values or [])[-220:]
        ]
        candles = [
            {"high": value, "low": value, "close": value}
            for value in closes if value is not None and value > 0
        ]
        horizons = (
            ("5d", 5, 0.8, 10.0),
            ("10d", 10, 1.5, 20.0),
            ("20d", 20, 3.0, 25.0),
            ("40d", 40, 6.0, 25.0),
        )
        minimum_bars = 55
        segment_width = 20
        bar_label = "daily"
    else:
        interval = max(1, int(_number(input_interval_minutes, 1)))
        candles = (
            _normalize_native_five_minute_bars(values)
            if interval == 5 else _aggregate_completed_five_minute_bars(values)
        )
        # Preserve every real candle in the trade cycle. Dense markets retain
        # the established consecutive-bar formula; sparse ETFs use a separate
        # timestamp-based path below instead of discarding older valid candles.
        all_candles = candles
        contiguous = []
        for candle in all_candles:
            if contiguous and candle["bucket"] != contiguous[-1]["bucket"] + 1:
                contiguous = []
            contiguous.append(candle)
        consecutive_count = len(contiguous)
        minimum_bars = USA_TREND_MIN_COMPLETED_5M_BARS
        if consecutive_count < minimum_bars:
            sparse_result = _analyze_sparse_intraday_trend(
                all_candles,
                interval_minutes=5,
            )
            sparse_result["consecutive_five_minute_bars"] = consecutive_count
            sparse_result.setdefault("gaps_present", consecutive_count < len(all_candles))
            return sparse_result
        candles = contiguous[-96:]
        count = len(candles)
        if count >= 49:
            horizons = (
                ("15m", 3, 0.30, 10.0),
                ("1h", 12, 0.60, 20.0),
                ("2h", 24, 1.00, 25.0),
                ("4h", 48, 1.80, 25.0),
            )
        elif count >= 25:
            horizons = (
                ("15m", 3, 0.30, 10.0),
                ("30m", 6, 0.45, 15.0),
                ("1h", 12, 0.60, 20.0),
                ("2h", 24, 1.00, 35.0),
            )
        elif count >= 13:
            horizons = (
                ("15m", 3, 0.30, 20.0),
                ("30m", 6, 0.45, 25.0),
                ("1h", 12, 0.60, 35.0),
            )
        else:
            horizons = (
                ("15m", 3, 0.30, 20.0),
                ("30m", 6, 0.45, 25.0),
                ("45m", 9, 0.60, 35.0),
            )
        # Use three equal, populated structure blocks at every warm-up stage.
        segment_width = min(16, max(3, count // 3))
        bar_label = "5m"

    count = len(candles)
    if count < minimum_bars:
        return {
            "ready": False,
            "trend_score": None,
            "trend_direction": "WAIT",
            "basis": "COMMON_MULTI_HORIZON_STRUCTURE",
            "five_minute_bars": count if not daily else None,
            "daily_bars": count if daily else None,
            "required_bars": minimum_bars,
            "reason": f"{bar_label} 추세 분석 데이터 부족({count}/{minimum_bars})",
        }

    closes = [float(item["close"]) for item in candles]
    horizon_returns = {}
    horizon_score = 0.0
    for label, periods, scale_pct, weight in horizons:
        change = _pct_change(closes[-1], closes[-1 - periods])
        if change is None:
            return {
                "ready": False,
                "trend_score": None,
                "trend_direction": "WAIT",
                "basis": "COMMON_MULTI_HORIZON_STRUCTURE",
                "reason": f"{label} 추세 변화율 계산 불가",
            }
        horizon_returns[label] = round(change, 4)
        horizon_score += weight * math.tanh(change / scale_pct)

    # Compare the high and low ranges of three consecutive blocks. Rising
    # highs AND rising lows indicate HH/HL; falling highs AND lows indicate LH/LL.
    required_structure_bars = segment_width * 3
    structure_candles = candles[-required_structure_bars:]
    segments = [
        structure_candles[index:index + segment_width]
        for index in range(0, required_structure_bars, segment_width)
    ]
    segment_ranges = [
        {
            "high": max(item["high"] for item in segment),
            "low": min(item["low"] for item in segment),
        }
        for segment in segments
    ]

    def _step_direction(current, previous):
        delta = _pct_change(current, previous)
        if delta is None or abs(delta) < 0.05:
            return 0.0
        return 1.0 if delta > 0 else -1.0

    high_progression = (
        _step_direction(segment_ranges[1]["high"], segment_ranges[0]["high"])
        + _step_direction(segment_ranges[2]["high"], segment_ranges[1]["high"])
    ) / 2.0
    low_progression = (
        _step_direction(segment_ranges[1]["low"], segment_ranges[0]["low"])
        + _step_direction(segment_ranges[2]["low"], segment_ranges[1]["low"])
    ) / 2.0
    structure_score = (high_progression + low_progression) / 2.0
    score = horizon_score + structure_score * 20.0

    # A rapid counter-move changes the decision only when the broader one-hour
    # move and the high/low structure confirm it; a routine pullback is not a trend flip.
    if not daily:
        return_15m = horizon_returns.get("15m", 0.0)
        return_1h = horizon_returns.get("1h")
        # A 1h confirmation is unavailable during the 10–12 bar warm-up.
        # Never substitute a neutral zero for a horizon that has not formed.
        if return_1h is not None:
            if return_15m <= -0.65 and return_1h <= 0.05 and structure_score <= -0.35:
                score = min(score, -24.0)
            elif return_15m >= 0.65 and return_1h >= -0.05 and structure_score >= 0.35:
                score = max(score, 24.0)

    score = max(-100.0, min(100.0, score))
    direction = (
        "BULLISH" if score >= 18.0
        else "BEARISH" if score <= -18.0
        else "WAIT"
    )
    return {
        "ready": True,
        "trend_score": round(score, 2),
        "trend_direction": direction,
        "basis": "COMMON_MULTI_HORIZON_5M_OHLC_STRUCTURE",
        "horizon_returns_pct": horizon_returns,
        "high_progression": round(high_progression, 3),
        "low_progression": round(low_progression, 3),
        "structure_score": round(structure_score * 100.0, 2),
        "five_minute_bars": count if not daily else None,
        "daily_bars": count if daily else None,
        "bars_used": count,
        "required_bars": minimum_bars,
        "last_bar_timestamp": (
            candles[-1].get("timestamp") if not daily and candles else None
        ),
        "segment_ranges": segment_ranges,
    }



def momentum_features_from_bars(values, max_gap_sec=90.0):
    """Build 1m/5m/15m returns only from timestamped completed 1m candles.

    Missing timestamps or gaps larger than the allowed minute-candle tolerance
    produce None for that horizon; array position is never treated as elapsed
    time.
    """
    normalized = []
    for item in list(values or [])[-1200:]:
        if not isinstance(item, dict):
            continue
        stamp = _number(item.get("timestamp"))
        close = _number(item.get("close"))
        if stamp is None or close is None or close <= 0:
            continue
        normalized.append({"timestamp": stamp, "close": close})
    normalized.sort(key=lambda row: row["timestamp"])
    deduplicated = {}
    for row in normalized:
        deduplicated[row["timestamp"]] = row
    normalized = [deduplicated[key] for key in sorted(deduplicated)]
    if len(normalized) < 2:
        return {
            "change_1m_pct": None,
            "change_5m_pct": None,
            "change_15m_pct": None,
        }

    latest = normalized[-1]
    latest_ts = latest["timestamp"]

    def elapsed_change(minutes):
        target = latest_ts - float(minutes) * 60.0
        previous_rows = [
            row for row in normalized[:-1]
            if row["timestamp"] <= target
        ]
        if not previous_rows:
            return None
        previous = previous_rows[-1]
        if target - previous["timestamp"] > float(max_gap_sec):
            return None
        return _pct_change(latest["close"], previous["close"])

    return {
        "change_1m_pct": elapsed_change(1),
        "change_5m_pct": elapsed_change(5),
        "change_15m_pct": elapsed_change(15),
    }

def _snapshot_age(snapshot, now_ts):
    if not isinstance(snapshot, dict):
        return None
    age = _number(snapshot.get("age_sec"))
    if age is not None:
        return max(0.0, age)
    stamp = _number(snapshot.get("timestamp"))
    if stamp is None or stamp <= 0:
        return None
    return max(0.0, float(now_ts) - stamp)


def _snapshot_trend_score(snapshot):
    if not isinstance(snapshot, dict):
        return None
    nested = snapshot.get("trend")
    if isinstance(nested, dict) and nested.get("ready") is False:
        return None
    trend = _number(snapshot.get("trend_score"))
    if trend is None and isinstance(nested, dict):
        trend = _number(nested.get("trend_score"))
    return trend


def _momentum_score(snapshot):
    if not isinstance(snapshot, dict):
        return None
    weighted = 0.0
    total_weight = 0.0
    for field, weight, scale_pct in _MOMENTUM_COMPONENTS:
        change = _number(snapshot.get(field))
        if change is None:
            continue
        weighted += weight * math.tanh(change / scale_pct)
        total_weight += weight
    if total_weight <= 0.0:
        return None
    return _clamp(weighted / total_weight)




def _factor_signal(
    key,
    snapshot,
    *,
    now_ts,
    max_age_sec,
    inverse=False,
    allow_trend_only=False,
    allow_momentum_only=False,
    trend_quality_factor=1.0,
    trend_quality_r2=None,
    trend_freshness_factor=1.0,
):
    """Build a KIS signal; optionally fall back to a valid trend when momentum is absent."""
    row = {
        "score": None,
        "trend_score": None,
        "momentum_score": None,
        "momentum_fallback": "",
        "last_value": _number((snapshot or {}).get("last")) if isinstance(snapshot, dict) else None,
        "age_sec": _snapshot_age(snapshot, now_ts),
        "freshness_limit_sec": float(max_age_sec),
        "freshness_ok": None,
        "timestamp": _number((snapshot or {}).get("timestamp")) if isinstance(snapshot, dict) else None,
        "source": str((snapshot or {}).get("source") or "") if isinstance(snapshot, dict) else "",
        "symbol": str((snapshot or {}).get("symbol") or (snapshot or {}).get("source_symbol") or "") if isinstance(snapshot, dict) else "",
        "proxy_symbol": str((snapshot or {}).get("proxy_symbol") or "") if isinstance(snapshot, dict) else "",
        "source_exchange": str((snapshot or {}).get("source_exchange") or "") if isinstance(snapshot, dict) else "",
        "request_pinc": str((snapshot or {}).get("request_pinc") or "") if isinstance(snapshot, dict) else "",
        "source_frequency": str((snapshot or {}).get("source_frequency") or "") if isinstance(snapshot, dict) else "",
        "trend_source_frequency": str((snapshot or {}).get("trend_source_frequency") or "") if isinstance(snapshot, dict) else "",
        "exchange_diagnostics": list((snapshot or {}).get("exchange_diagnostics") or []) if isinstance(snapshot, dict) else [],
        "exchange_errors": list((snapshot or {}).get("exchange_errors") or []) if isinstance(snapshot, dict) else [],
        "trend_ready": False,
        "trend_bars": 0,
        "trend_required_bars": 0,
        "trend_reason": "",
        "trend_basis": "",
        "trend_quality_factor": max(
            0.0, min(1.0, _number(trend_quality_factor, 1.0) or 0.0)
        ),
        "trend_quality_r2": _number(trend_quality_r2, None),
        "trend_freshness_factor": max(
            0.0, min(1.0, _number(trend_freshness_factor, 1.0) or 0.0)
        ),
        "signal_quality_factor": 1.0,
        "missing_fields": [],
    }
    if not isinstance(snapshot, dict):
        row["missing_fields"] = ["snapshot"]
        return None, row, "데이터 없음"

    source = row["source"].upper()
    if not source.startswith("KIS"):
        row["missing_fields"].append("KIS source")
    age = row["age_sec"]
    row["freshness_ok"] = age is not None and age <= float(max_age_sec)
    if age is None:
        row["missing_fields"].append("timestamp/age")
    elif age > float(max_age_sec):
        row["missing_fields"].append("stale")

    nested = snapshot.get("trend")
    if isinstance(nested, dict):
        row["trend_ready"] = bool(nested.get("ready", True))
        row["trend_bars"] = int(_number(nested.get("five_minute_bars"), 0) or 0)
        row["trend_required_bars"] = int(_number(nested.get("required_bars"), 0) or 0)
        row["trend_reason"] = str(nested.get("reason") or "").strip()
        row["trend_basis"] = str(nested.get("basis") or "").strip()
    trend = _snapshot_trend_score(snapshot)
    if trend is None:
        if not allow_momentum_only:
            row["missing_fields"].append("completed trend score")
    else:
        row["trend_score"] = round(_clamp(trend / 100.0) * 100.0, 2)

    momentum_source_frequency = str(snapshot.get("source_frequency") or "").lower()
    momentum = (
        _momentum_score(snapshot)
        if momentum_source_frequency == "1m" else None
    )
    if momentum is None:
        if allow_trend_only and trend is not None:
            row["momentum_fallback"] = "TREND_ONLY"
        else:
            row["missing_fields"].append("completed 1m/5m/15m momentum")
    else:
        row["momentum_score"] = round(momentum * 100.0, 2)
        if trend is None and allow_momentum_only:
            row["momentum_fallback"] = "MOMENTUM_ONLY"

    if trend is not None and row["trend_quality_factor"] <= 0.0 and momentum is None:
        row["missing_fields"].append("trend quality unavailable")

    if row["missing_fields"]:
        if "stale" in row["missing_fields"]:
            reason = f"오래된 분봉({age:.0f}s, 허용 {float(max_age_sec):.0f}s)"
        elif "KIS source" in row["missing_fields"]:
            reason = f"KIS 데이터가 아님({row['source'] or '출처 없음'})"
        elif "timestamp/age" in row["missing_fields"]:
            reason = "완료봉 시각 정보 없음"
        else:
            details = []
            if not row["trend_ready"]:
                required = row["trend_required_bars"] or USA_TREND_MIN_COMPLETED_5M_BARS
                if row["trend_reason"]:
                    details.append(
                        f"추세 대기(실측 {row['trend_bars']}봉, 기준 {required}봉): "
                        f"{row['trend_reason']}"
                    )
                else:
                    details.append(
                        f"추세 완료봉 부족({row['trend_bars']}/{required})"
                    )
            elif trend is None:
                details.append("완료봉 추세 점수 없음")
            if "trend quality unavailable" in row["missing_fields"]:
                details.append("추세 이력 만료 또는 회귀 적합도 0")
            if "completed 1m/5m/15m momentum" in row["missing_fields"]:
                if momentum_source_frequency != "1m":
                    details.append(
                        f"1분봉 기반 모멘텀 없음({momentum_source_frequency or '소스 주기 미상'})"
                    )
                else:
                    missing_horizons = [
                        label for field, label in (
                            ("change_1m_pct", "1m"),
                            ("change_5m_pct", "5m"),
                            ("change_15m_pct", "15m"),
                        )
                        if _number(snapshot.get(field)) is None
                    ]
                    details.append(
                        "모멘텀 입력 누락(" + ",".join(missing_horizons) + ")"
                        if missing_horizons else "완료봉 모멘텀 계산 불가"
                    )
            reason = " · ".join(details) or "필수 완료봉 입력 부족"
        return None, row, reason

    trend_signal = (
        _clamp(trend / 100.0) * row["trend_quality_factor"]
        if trend is not None else 0.0
    )
    if trend is None and momentum is not None and allow_momentum_only:
        # Preserve the original 70/30 allocation: without a usable trend,
        # only the actually observed 30% momentum share contributes.
        signal = MOMENTUM_WEIGHT * momentum
        row["signal_quality_factor"] = MOMENTUM_WEIGHT
    elif momentum is None:
        signal = trend_signal
        row["signal_quality_factor"] = row["trend_quality_factor"]
    else:
        signal = _clamp(
            TREND_WEIGHT * trend_signal + MOMENTUM_WEIGHT * momentum
        )
        row["signal_quality_factor"] = (
            TREND_WEIGHT * row["trend_quality_factor"] + MOMENTUM_WEIGHT
        )
    row["trend_quality_adjusted_score"] = round(
        trend_signal * 100.0, 2
    )
    if inverse or key in _INVERSE_FACTORS:
        signal = -signal
    row["score"] = round(signal * 100.0, 2)
    return signal, row, ""




def _weighted_summary(values, weights):
    score = _clamp(sum(float(weights[key]) * float(values[key]) for key in weights) / 100.0)
    bullish_weight = sum(
        float(weights[key]) for key in weights if values[key] > 0
    )
    bearish_weight = sum(
        float(weights[key]) for key in weights if values[key] < 0
    )
    confidence = max(bullish_weight, bearish_weight)
    if score >= BULLISH_THRESHOLD / 100.0 and bullish_weight >= MIN_DIRECTION_CONFIDENCE:
        direction = "BULLISH"
    elif score <= BEARISH_THRESHOLD / 100.0 and bearish_weight >= MIN_DIRECTION_CONFIDENCE:
        direction = "BEARISH"
    else:
        direction = "NEUTRAL"
    return round(score * 100.0, 2), direction, round(confidence, 2)


def _missing_result(
    market,
    reason,
    *,
    weights,
    component_scores,
    factor_rows,
    missing,
    extra=None,
):
    result = {
        "market": market,
        "status": "DATA_WAIT",
        "direction": "WAIT",
        "score": None,
        "confidence": 0.0,
        "confidence_threshold": MIN_DIRECTION_CONFIDENCE,
        "confidence_basis": "weighted_directional_consensus_pct",
        "reason": reason,
        "component_scores": component_scores,
        "factor_weights": dict(weights),
        "factor_rows": factor_rows,
        "missing": list(missing),
        "data_key": "",
    }
    if isinstance(extra, dict):
        result.update(extra)
    return result


def _ready_result(
    market,
    values,
    weights,
    *,
    component_rows,
    data_key,
    reason,
    extra=None,
    consensus_values=None,
    consensus_weights=None,
    component_values=None,
):
    score, direction, confidence = _weighted_summary(values, weights)
    if isinstance(consensus_values, dict) and isinstance(consensus_weights, dict):
        _, direction, confidence = _weighted_summary(
            consensus_values, consensus_weights
        )
    result = {
        "market": market,
        "status": "READY",
        "direction": direction,
        "score": score,
        "confidence": confidence,
        "confidence_threshold": MIN_DIRECTION_CONFIDENCE,
        "confidence_basis": "weighted_directional_consensus_pct",
        "reason": reason,
        "component_scores": {
            key: round(
                (component_values if isinstance(component_values, dict) else values).get(key, values[key])
                * 100.0, 2
            )
            for key in weights
        },
        "factor_weights": dict(weights),
        "factor_rows": component_rows,
        "missing": [],
        "data_key": str(data_key or ""),
    }
    if isinstance(extra, dict):
        result.update(extra)
    return result


def _partial_result(
    market,
    values,
    weights,
    *,
    component_rows,
    data_key,
    reason,
    missing,
    extra=None,
    consensus_values=None,
    consensus_weights=None,
    component_values=None,
):
    """Score available factors at fixed weights; unavailable factors contribute zero."""
    weighted_values = {
        key: _clamp(values.get(key, 0.0))
        for key in weights
    }
    score, direction, confidence = _weighted_summary(weighted_values, weights)
    if isinstance(consensus_values, dict) and isinstance(consensus_weights, dict):
        consensus_complete = {
            key: _clamp(consensus_values.get(key, 0.0))
            for key in consensus_weights
        }
        _, direction, confidence = _weighted_summary(
            consensus_complete, consensus_weights
        )
    result = {
        "market": market,
        "status": "PARTIAL",
        "direction": direction,
        "score": score,
        "confidence": confidence,
        "confidence_threshold": MIN_DIRECTION_CONFIDENCE,
        "confidence_basis": "weighted_directional_consensus_pct",
        "reason": reason,
        "component_scores": {
            key: round(
                _clamp(
                    (component_values if isinstance(component_values, dict) else values).get(key)
                ) * 100.0, 2
            )
            if key in (component_values if isinstance(component_values, dict) else values)
            else None
            for key in weights
        },
        "factor_weights": dict(weights),
        "factor_rows": component_rows,
        "missing": list(missing),
        "data_key": str(data_key or ""),
    }
    if isinstance(extra, dict):
        result.update(extra)
    return result


def _data_key(*snapshots):
    stamps = []
    for item in snapshots:
        stamp = _number((item or {}).get("timestamp")) if isinstance(item, dict) else None
        stamps.append(str(int(stamp // 60)) if stamp is not None and stamp > 0 else "NA")
    return ":".join(stamps)


def score_kor_decision(snapshot, now_ts=None):
    """KOR: KOSPI200 is the anchor; missing supporting factors contribute zero."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    now_value = _number(now_ts, None)
    if now_value is None:
        import time
        now_value = time.time()
    off_session = bool(snapshot.get("off_session"))
    domestic_limit = 86400.0 if off_session else 180.0
    us_context_limit = 259200.0
    stocks = snapshot.get("stocks") if isinstance(snapshot.get("stocks"), dict) else {}
    us_market = snapshot.get("us_market") if isinstance(snapshot.get("us_market"), dict) else {}

    missing = []
    fallbacks = []
    top_values = {}
    top_rows = {}
    all_snapshots = []

    domestic_inputs = (
        ("K200F", snapshot.get("futures")),
        ("SAMSUNG", stocks.get("SAMSUNG")),
        ("SK_HYNIX", stocks.get("SK_HYNIX")),
    )
    for key, source_snapshot in domestic_inputs:
        signal, row, reason = _factor_signal(
            key,
            source_snapshot,
            now_ts=now_value,
            max_age_sec=domestic_limit,
            allow_trend_only=True,
        )
        top_rows[key] = row
        all_snapshots.append(source_snapshot)
        if signal is None:
            missing.append(f"{key} ({reason})")
        else:
            top_values[key] = signal
            if row.get("momentum_fallback"):
                fallbacks.append(f"{key}: 추세 점수만 사용")

    # KOSPI200 futures remain the indispensable KOR anchor. The other domestic
    # factors and all U.S. ETF context inputs are supporting factors.
    if "K200F" not in top_values:
        component_scores = {
            key: round(top_values[key] * 100.0, 2) if key in top_values else None
            for key in SIMPLE_KOR_WEIGHTS
        }
        return _missing_result(
            "KOR",
            "KOSPI200 선물의 유효 완료봉 추세가 없어 국장 방향 판정을 보류합니다: "
            + next((item for item in missing if item.startswith("K200F ")), "K200F 데이터 없음"),
            weights=SIMPLE_KOR_WEIGHTS,
            component_scores=component_scores,
            factor_rows=top_rows,
            missing=missing or ["K200F (필수 선물 입력 없음)"],
            extra={"source_errors": dict(snapshot.get("errors") or {})},
        )

    us_values = {}
    us_rows = {}
    for key in SIMPLE_US_WEIGHTS:
        source_snapshot = us_market.get(key)
        signal, row, reason = _factor_signal(
            key,
            source_snapshot,
            now_ts=now_value,
            max_age_sec=us_context_limit,
            inverse=key in _INVERSE_FACTORS,
            allow_trend_only=True,
        )
        us_rows[key] = row
        all_snapshots.append(source_snapshot)
        if signal is None:
            missing.append(f"US_{key} ({reason})")
        else:
            us_values[key] = signal
            if row.get("momentum_fallback"):
                fallbacks.append(f"US_{key}: 추세 점수만 사용")

    if us_values:
        us_group_signal = _clamp(sum(
            float(SIMPLE_US_WEIGHTS[key]) * us_values.get(key, 0.0)
            for key in SIMPLE_US_WEIGHTS
        ) / 100.0)
        top_values["US_MARKET"] = us_group_signal
        us_group_score = round(us_group_signal * 100.0, 2)
    else:
        us_group_score = None
        missing.append("US_MARKET (0/6개 준비; 미국시장 입력 없음)")

    if us_values and len(us_values) < len(SIMPLE_US_WEIGHTS):
        missing_us = [
            key for key in SIMPLE_US_WEIGHTS if key not in us_values
        ]
        missing.append(
            f"US_MARKET ({len(us_values)}/{len(SIMPLE_US_WEIGHTS)}개 준비; "
            f"누락: {', '.join(missing_us)})"
        )

    top_rows["US_MARKET"] = {
        "score": us_group_score,
        "confidence": max(
            sum(SIMPLE_US_WEIGHTS[key] for key, value in us_values.items() if value > 0),
            sum(SIMPLE_US_WEIGHTS[key] for key, value in us_values.items() if value < 0),
        ),
        "members": {key: dict(us_rows[key]) for key in SIMPLE_US_WEIGHTS},
        "available_inputs": len(us_values),
        "required_inputs": len(SIMPLE_US_WEIGHTS),
    }

    us_market_scores = {
        key: round(us_values[key] * 100.0, 2) if key in us_values else None
        for key in SIMPLE_US_WEIGHTS
    }
    extra = {
        "us_market_scores": us_market_scores,
        "us_market_weights": dict(SIMPLE_US_WEIGHTS),
        "us_market_rows": us_rows,
        "source_errors": dict(snapshot.get("errors") or {}),
        "momentum_fallbacks": fallbacks,
    }
    component_scores = {
        key: round(top_values[key] * 100.0, 2) if key in top_values else None
        for key in SIMPLE_KOR_WEIGHTS
    }
    data_key = _data_key(
        snapshot.get("futures"),
        stocks.get("SAMSUNG"),
        stocks.get("SK_HYNIX"),
        *(us_market.get(key) for key in SIMPLE_US_WEIGHTS),
    )
    consensus_values = {
        "K200F": top_values.get("K200F", 0.0),
        "SAMSUNG": top_values.get("SAMSUNG", 0.0),
        "SK_HYNIX": top_values.get("SK_HYNIX", 0.0),
        **{
            f"US_{key}": us_values.get(key, 0.0)
            for key in SIMPLE_US_WEIGHTS
        },
    }
    consensus_weights = {
        "K200F": 40.0,
        "SAMSUNG": 20.0,
        "SK_HYNIX": 20.0,
        **{
            f"US_{key}": SIMPLE_KOR_WEIGHTS["US_MARKET"] * inner_weight / 100.0
            for key, inner_weight in SIMPLE_US_WEIGHTS.items()
        },
    }

    if missing or fallbacks:
        reasons = []
        if missing:
            reasons.append("일부 입력 누락은 해당 가중치 0점 처리: " + "; ".join(missing))
        if fallbacks:
            reasons.append("모멘텀 입력 부족은 추세 점수만 사용: " + ", ".join(fallbacks))
        return _partial_result(
            "KOR",
            top_values,
            SIMPLE_KOR_WEIGHTS,
            component_rows=top_rows,
            data_key=data_key,
            reason="공통 예측엔진 KOR 부분 점수 | " + " | ".join(reasons),
            missing=missing + fallbacks,
            extra=extra,
            consensus_values=consensus_values,
            consensus_weights=consensus_weights,
        )

    return _ready_result(
        "KOR",
        top_values,
        SIMPLE_KOR_WEIGHTS,
        component_rows=top_rows,
        data_key=data_key,
        reason=(
            "공통 예측 계산: 완료봉 추세 70% + 1m/5m/15m 모멘텀 30%; "
            "KOSPI200 40% · 삼성전자 20% · SK하이닉스 20% · 미국 ETF 묶음 20%"
        ),
        extra=extra,
        consensus_values=consensus_values,
        consensus_weights=consensus_weights,
    )




def _usa_support_freshness_profile(age_sec, key=None):
    """Return freshness multiplier; slow macro ETFs retain recent last-known context."""
    age = _number(age_sec, None)
    symbol = str(key or "").upper().strip()
    if symbol in USA_SLOW_CONTEXT_ETF_KEYS:
        if age is None or age < 0.0:
            return 0.0, "AGE_N/A"
        if age <= USA_SLOW_CONTEXT_FULL_WEIGHT_SEC:
            return 1.0, "CACHED_CONTEXT" if age > 180.0 else "FRESH"
        if age <= 48.0 * 3600.0:
            return 0.75, "CONTEXT_DELAYED_75"
        if age <= USA_SLOW_CONTEXT_MAX_AGE_SEC:
            return 0.5, "CONTEXT_DELAYED_50"
        return 0.0, "EXPIRED"
    if age is None or age < 0.0:
        return 0.0, "AGE_N/A"
    if age <= 180.0:
        return 1.0, "FRESH"
    if age <= 300.0:
        return 0.8, "DELAYED_80"
    if age <= 600.0:
        return 0.5, "DELAYED_50"
    if age <= USA_SUPPORT_ETF_MAX_AGE_SEC:
        return 0.25, "DELAYED_25"
    return 0.0, "EXPIRED"


def score_usa_decision(snapshot, now_ts=None):
    """USA: require QQQ/SOXX/VIXY; decay stale context and sparse-fit trend quality."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    now_value = _number(now_ts, None)
    if now_value is None:
        import time
        now_value = time.time()
    values = {}
    raw_values = {}
    rows = {}
    missing = []
    fallbacks = []
    freshness_fallbacks = []
    trend_fallbacks = []
    signal_quality_fallbacks = []
    consensus_weights = {}

    for key in SIMPLE_US_WEIGHTS:
        item = snapshot.get(key)
        source_frequency = (
            str((item or {}).get("source_frequency") or "1m").lower()
            if isinstance(item, dict) else "1m"
        )
        source_delay = max(
            0.0,
            _number((item or {}).get("source_delay_minutes"), 0.0) or 0.0,
        ) * 60.0 if isinstance(item, dict) else 0.0
        is_support = key in USA_SUPPORT_ETF_KEYS

        # QQQ/SOXX remain strict. Supporting ETFs may contribute stale context
        # for at most 30 minutes, with a time-based contribution multiplier.
        limit = (
            (USA_SLOW_CONTEXT_MAX_AGE_SEC if key in USA_SLOW_CONTEXT_ETF_KEYS else USA_SUPPORT_ETF_MAX_AGE_SEC)
            if is_support else USA_LIVE_ETF_FRESHNESS_SEC
        )
        if key == "SOXX" and source_frequency == "5m":
            limit += USA_NATIVE_5M_COMPLETION_GRACE_SEC
        if not is_support:
            limit += source_delay

        scoring_item = item
        if key in USA_SLOW_CONTEXT_ETF_KEYS and isinstance(item, dict):
            # IEF/UUP are macro context, not intraminute triggers; use their last
            # completed trend only and never replay cached 1m momentum.
            scoring_item = dict(item)
            scoring_item["source_frequency"] = "5m"
        trend_quality_factor = 1.0
        trend_quality_r2 = None
        trend_age = _number(
            (item or {}).get("usa_support_trend_age_sec")
            if isinstance(item, dict)
            and isinstance((item or {}).get("usa_support_trend"), dict)
            and bool((item or {}).get("usa_support_trend", {}).get("ready"))
            else (item or {}).get("trend_age_sec"),
            None,
        ) if isinstance(item, dict) else None
        trend_freshness_factor = 1.0
        trend_effective_age = (
            trend_age + source_delay if trend_age is not None else None
        )
        if key == "VIXY" and trend_effective_age is not None:
            trend_freshness_factor, _ = _usa_support_freshness_profile(
                trend_effective_age, key
            )
        if is_support and isinstance(item, dict):
            usa_support_trend = item.get("usa_support_trend")
            if isinstance(usa_support_trend, dict) and bool(usa_support_trend.get("ready")):
                scoring_item = dict(item)
                scoring_item["trend"] = dict(usa_support_trend)
                scoring_item["trend_score"] = usa_support_trend.get("trend_score")
                scoring_item["trend_direction"] = usa_support_trend.get("trend_direction")
                scoring_item["trend_history_bars"] = usa_support_trend.get(
                    "five_minute_bars"
                )
                scoring_item["trend_source_basis"] = item.get(
                    "usa_support_trend_source_basis"
                ) or "symbol_db_support_sparse_regression"
                if str(usa_support_trend.get("basis") or "").upper() == (
                    "SUPPORT_SPARSE_5M_REGRESSION"
                ):
                    trend_quality_r2 = _number(
                        usa_support_trend.get("regression_r2"), 0.0
                    )
                    trend_quality_factor = math.sqrt(max(
                        0.0, min(1.0, trend_quality_r2 or 0.0)
                    ))
        trend_fit_quality_factor = trend_quality_factor
        if key == "VIXY":
            trend_quality_factor *= trend_freshness_factor
        signal, row, reason = _factor_signal(
            key,
            scoring_item,
            now_ts=now_value,
            max_age_sec=limit,
            inverse=key in _INVERSE_FACTORS,
            allow_trend_only=True,
            allow_momentum_only=(key == "VIXY"),
            trend_quality_factor=trend_quality_factor,
            trend_quality_r2=trend_quality_r2,
            trend_freshness_factor=trend_freshness_factor,
        )
        row["trend_fit_quality_factor"] = trend_fit_quality_factor
        row["trend_effective_age_sec"] = trend_effective_age
        age = row.get("age_sec")
        freshness_factor = 1.0
        freshness_state = "FRESH" if row.get("freshness_ok") else "STALE_EXCLUDED"
        if is_support:
            row["price_age_sec"] = age
            row["trend_age_sec"] = trend_age
            if key == "VIXY":
                # VIXY's latest completed quote controls price/momentum freshness.
                # An older 5m trend history only discounts the trend leg above.
                effective_age = (
                    float(age) + source_delay if age is not None else None
                )
            else:
                base_age = max(
                    float(value) for value in (age, trend_age)
                    if value is not None
                ) if age is not None or trend_age is not None else None
                effective_age = (
                    base_age + source_delay if base_age is not None else None
                )
            row["age_sec"] = effective_age
            freshness_factor, freshness_state = _usa_support_freshness_profile(
                effective_age, key
            )
            row["freshness_standard_limit_sec"] = USA_LIVE_ETF_FRESHNESS_SEC
            row["freshness_decay_age_sec"] = effective_age
            row["freshness_factor"] = freshness_factor
            row["price_freshness_factor"] = freshness_factor
            row["trend_freshness_factor"] = trend_freshness_factor
            row["freshness_state"] = freshness_state
            row["freshness_usable"] = freshness_factor > 0.0
            row["freshness_ok"] = freshness_state == "FRESH"
            if freshness_factor <= 0.0 and signal is not None:
                signal = None
                reason = (
                    f"보조 ETF 데이터 만료({effective_age:.0f}s, "
                    f"최대 {USA_SUPPORT_ETF_MAX_AGE_SEC:.0f}s)"
                )
                if "stale" not in row["missing_fields"]:
                    row["missing_fields"].append("stale")
            elif freshness_factor < 1.0 and signal is not None:
                freshness_fallbacks.append(
                    f"{key} {effective_age:.0f}s → {freshness_factor * 100:.0f}% 반영"
                )
        else:
            row["freshness_factor"] = 1.0 if signal is not None else 0.0
            row["freshness_state"] = (
                "FRESH" if signal is not None and row.get("freshness_ok")
                else "STALE_EXCLUDED" if age is not None and age > limit
                else "TREND_WAIT"
            )
            row["freshness_usable"] = signal is not None

        nested_trend = (
            scoring_item.get("trend")
            if isinstance(scoring_item, dict) else None
        )
        if signal is not None:
            if (
                is_support and key not in USA_SLOW_CONTEXT_ETF_KEYS
                and isinstance(nested_trend, dict)
                and str(nested_trend.get("basis") or "").upper()
                == "SUPPORT_SPARSE_5M_REGRESSION"
                and bool(nested_trend.get("ready"))
                and row.get("trend_quality_factor", 1.0) > 0.0
            ):
                trend_fallbacks.append(f"{key}: 실측 희소 5m 회귀 추세")
            raw_values[key] = signal
            effective_signal = signal * freshness_factor
            values[key] = effective_signal
            row["raw_score"] = round(signal * 100.0, 2)
            row["effective_score"] = round(effective_signal * 100.0, 2)
            row["score"] = row["raw_score"]
            signal_quality_factor = max(
                0.0,
                min(1.0, _number(row.get("signal_quality_factor"), 1.0) or 0.0),
            )
            consensus_weights[key] = (
                float(SIMPLE_US_WEIGHTS[key])
                * freshness_factor
                * signal_quality_factor
            )
            if signal_quality_factor < 0.9999 and key not in USA_SLOW_CONTEXT_ETF_KEYS:
                r2 = row.get("trend_quality_r2")
                r2_label = f"R²={r2:.2f}" if r2 is not None else "R²=N/A"
                signal_quality_fallbacks.append(
                    f"{key} {r2_label} → 추세 {row['trend_quality_factor'] * 100:.0f}% / "
                    f"종합신호 {signal_quality_factor * 100:.0f}%"
                )
            if row.get("momentum_fallback") == "TREND_ONLY":
                # Low-frequency IEF/UUP are expected to contribute cached trend context.
                if key not in USA_SLOW_CONTEXT_ETF_KEYS:
                    fallbacks.append(f"{key}: 모멘텀 미수신, 추세 점수만 사용")
            elif row.get("momentum_fallback") == "MOMENTUM_ONLY":
                fallbacks.append(
                    f"{key}: 추세 대기, 최신 확인 모멘텀 30%만 사용"
                )
        else:
            missing.append(f"{key} ({reason})")
            row["raw_score"] = None
            row["effective_score"] = None
            row["score"] = None
            consensus_weights[key] = 0.0
        rows[key] = row

    primary_missing = [
        key for key in USA_CORE_ETF_KEYS if key not in values
    ]
    component_scores = {
        key: round(raw_values[key] * 100.0, 2) if key in raw_values else None
        for key in SIMPLE_US_WEIGHTS
    }
    effective_factor_weights = {
        key: round(consensus_weights.get(key, 0.0), 2)
        for key in SIMPLE_US_WEIGHTS
    }
    extra = {
        "source_errors": dict(snapshot.get("errors") or {}),
        "momentum_fallbacks": fallbacks,
        "freshness_fallbacks": freshness_fallbacks,
        "trend_fallbacks": trend_fallbacks,
        "signal_quality_fallbacks": signal_quality_fallbacks,
        "effective_factor_weights": effective_factor_weights,
    }
    data_key = _data_key(*(snapshot.get(key) for key in SIMPLE_US_WEIGHTS))

    if primary_missing:
        required_missing = [
            "핵심 ETF 입력 누락: " + ", ".join(primary_missing)
        ]
        return _missing_result(
            "USA",
            "USA 3대 핵심 ETF(QQQ/SOXX/VIXY) 입력 부족: "
            + "; ".join(required_missing)
            + (" | " + "; ".join(missing) if missing else ""),
            weights=SIMPLE_US_WEIGHTS,
            component_scores=component_scores,
            factor_rows=rows,
            missing=missing + required_missing,
            extra=extra,
        )

    # PARTIAL describes missing/expired inputs or an actual scoring fallback.
    # Sparse-regression R² has already reduced the trend and consensus weights;
    # do not downgrade complete six-factor coverage a second time for quality
    # attenuation alone.
    degraded_inputs = bool(freshness_fallbacks)
    if (
        len(values) < len(SIMPLE_US_WEIGHTS)
        or fallbacks
        or degraded_inputs
    ):
        reasons = []
        if missing:
            reasons.append("미수신/만료 가중치는 0점 처리: " + "; ".join(missing))
        if fallbacks:
            reasons.append("모멘텀 입력 부족은 추세 점수만 사용: " + ", ".join(fallbacks))
        if freshness_fallbacks:
            reasons.append(
                "지연 보조 ETF는 경과시간에 따라 점수·합의도 감쇠: "
                + ", ".join(freshness_fallbacks)
            )
        if trend_fallbacks:
            reasons.append("희소 데이터 보완 추세: " + ", ".join(trend_fallbacks))
        if signal_quality_fallbacks:
            reasons.append(
                "희소 회귀 적합도에 따라 추세·합의 가중치 감쇠: "
                + ", ".join(signal_quality_fallbacks)
            )
        return _partial_result(
            "USA",
            values,
            SIMPLE_US_WEIGHTS,
            component_rows=rows,
            data_key=data_key,
            reason="USA 핵심 ETF(QQQ/SOXX/VIXY) + 선택 보조 ETF 부분 점수 | " + " | ".join(reasons),
            missing=missing + fallbacks + freshness_fallbacks + trend_fallbacks,
            extra=extra,
            consensus_values=raw_values,
            consensus_weights=consensus_weights,
            component_values=raw_values,
        )

    return _ready_result(
        "USA",
        values,
        SIMPLE_US_WEIGHTS,
        component_rows=rows,
        data_key=data_key,
        reason=(
            "공통 예측 계산: 완료봉 추세 70% + 1m/5m/15m 모멘텀 30%; "
            "QQQ 30% · SOXX 30% · VIXY 12% · USO 8% · IEF 12% · UUP 8%"
        ),
        extra=extra,
        consensus_values=raw_values,
        consensus_weights=consensus_weights,
        component_values=raw_values,
    )



def score_market_forecast(market, snapshot, now_ts=None):
    """Public single scoring entry point; market modules only select input shape."""
    market_code = str(market or "").upper().strip()
    if market_code == "KOR":
        return score_kor_decision(snapshot, now_ts=now_ts)
    if market_code == "USA":
        return score_usa_decision(snapshot, now_ts=now_ts)
    raise ValueError("market must be 'KOR' or 'USA'")
