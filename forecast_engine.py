"""Shared KOR/USA completed-bar forecast calculation and input-quality gates.

Market-specific collectors provide KIS completed-bar trend and momentum features.
This module owns the common trend/momentum blend, session-selected KOR factor
weights, fixed USA ETF weights, consensus confidence, and READY/PARTIAL/DATA_WAIT contract. Missing supporting inputs
contribute zero; a valid trend may be used when minute momentum is unavailable.
It never issues orders or synthesizes market data.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
VERSION = "12.22.14"
# USA inputs are prioritized QQQ, SOXX, VIXY, then supporting ETFs.
# KOR continues to use its separate domestic direction engine.

USA_TREND_MIN_COMPLETED_5M_BARS = 10
USA_SUPPORT_ETF_KEYS = frozenset({"VIXY", "USO", "IEF", "UUP"})
# IEF/UUP are low-frequency macro context; use their completed trend only.
USA_SLOW_CONTEXT_ETF_KEYS = frozenset({"IEF", "UUP"})
USA_SUPPORT_TREND_MIN_5M_BARS = 4
USA_SUPPORT_TREND_MIN_SPAN_SEC = 900.0

# The two markets have separate input profiles, but use exactly the same
# scoring and confidence calculation below.
# KOR weights follow the active market session. SIMPLE_KOR_WEIGHTS remains
# the KOR regular-session default for backward-compatible callers/tests.
SIMPLE_KOR_WEIGHTS = {
    "K200F": 35.0,
    "SAMSUNG": 15.0,
    "SK_HYNIX": 15.0,
    "US_MARKET": 20.0,
    "FOREIGN_FLOW": 5.0,
    "USDKRW": 10.0,
}
KOR_US_ACTIVE_WEIGHTS = {
    "K200F": 30.0,
    "SAMSUNG": 10.0,
    "SK_HYNIX": 10.0,
    "US_MARKET": 35.0,
    "FOREIGN_FLOW": 5.0,
    "USDKRW": 10.0,
}
KOR_US_REGULAR_WEIGHTS = {
    "K200F": 25.0,
    "SAMSUNG": 10.0,
    "SK_HYNIX": 10.0,
    "US_MARKET": 40.0,
    "FOREIGN_FLOW": 5.0,
    "USDKRW": 10.0,
}
KOR_DOMESTIC_FRESHNESS_START_SEC = 180.0
KOR_DOMESTIC_FRESHNESS_MAX_AGE_SEC = 86400.0

SIMPLE_US_WEIGHTS = {
    "SOXX": 40.0,
    "VIXY": 25.0,
    "QQQ": 20.0,
    "USO": 5.0,
    "IEF": 5.0,
    "UUP": 5.0,
}

# This fixed six-ETF score is the sole official USA direction input.
# Inverse price factors are normalized by _factor_signal before scoring.
USA_DIRECTION_WEIGHTS = dict(SIMPLE_US_WEIGHTS)

# Confirmed swing structure is a hard gate for the two liquid directional anchors.
# Supporting/macro ETFs contribute with quality-adjusted consensus even when
# sparse prints cannot confirm two pivot pairs.
USA_STRUCTURE_REQUIRED_ETF_KEYS = frozenset({"QQQ", "SOXX"})

TREND_WEIGHT = 0.60
MOMENTUM_WEIGHT = 0.40
BULLISH_THRESHOLD = 10.0
BEARISH_THRESHOLD = -10.0
MIN_DIRECTION_CONFIDENCE = 60.0

# The same momentum horizons and sensitivity are applied to every factor.
_MOMENTUM_COMPONENTS = (
    ("change_1m_pct", 0.20, 0.12),
    ("change_5m_pct", 0.50, 0.35),
    ("change_15m_pct", 0.30, 0.75),
)
MARKET_DIRECTION_INVERSE_ETF_KEYS = frozenset({"VIXY", "USO", "UUP"})
_INVERSE_FACTORS = MARKET_DIRECTION_INVERSE_ETF_KEYS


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


def _structure_pattern_from_progression(high_progression, low_progression):
    """Require both consecutive highs and lows to rise/fall for structure confirmation."""
    high_value = _number(high_progression, 0.0) or 0.0
    low_value = _number(low_progression, 0.0) or 0.0
    if high_value >= 0.999 and low_value >= 0.999:
        return "HH_HL"
    if high_value <= -0.999 and low_value <= -0.999:
        return "LH_LL"
    return "MIXED"


def _confirmed_swing_structure(candles, pivot_window=2, min_change_pct=0.05):
    """Classify structure from confirmed local swing highs and lows.

    A pivot is confirmed only after pivot_window completed candles have
    printed on its right. Nearby extrema are de-duplicated, and no synthetic
    candles are inserted for missing timestamps.
    """
    rows = []
    for item in list(candles or []):
        if not isinstance(item, dict):
            continue
        close = _number(item.get("close"), None)
        high = _number(item.get("high"), close)
        low = _number(item.get("low"), close)
        stamp = _number(item.get("timestamp"), None)
        if close is None or close <= 0 or high is None or low is None:
            continue
        rows.append({
            "timestamp": stamp,
            "high": max(close, high),
            "low": min(close, low),
            "close": close,
        })

    window = max(1, int(_number(pivot_window, 2)))
    empty = {
        "ready": False,
        "method": "CONFIRMED_SWING_PIVOTS",
        "structure_pattern": "UNCONFIRMED",
        "high_progression": 0.0,
        "low_progression": 0.0,
        "high_change_pct": None,
        "low_change_pct": None,
        "pivot_counts": {"high": 0, "low": 0},
        "high_pivots": [],
        "low_pivots": [],
        "structure_event": None,
    }
    if len(rows) < (window * 2 + 4):
        empty["reason"] = (
            f"완료봉 부족({len(rows)}개; 스윙 피벗 판정 최소 {window * 2 + 4}개)"
        )
        return empty

    def collect_pivots(field, is_high):
        candidates = []
        for index in range(window, len(rows) - window):
            price = rows[index][field]
            left = [rows[pos][field] for pos in range(index - window, index)]
            right = [rows[pos][field] for pos in range(index + 1, index + window + 1)]
            neighbors = left + right
            is_extreme = (
                price >= max(neighbors) if is_high
                else price <= min(neighbors)
            )
            has_reversal = (
                price > max(left) and price > max(right) if is_high
                else price < min(left) and price < min(right)
            )
            if not (is_extreme and has_reversal):
                continue
            candidate = {
                "index": index,
                "timestamp": rows[index]["timestamp"],
                "price": price,
            }
            if candidates and index - candidates[-1]["index"] <= window * 2:
                previous = candidates[-1]
                more_extreme = (
                    price >= previous["price"] if is_high
                    else price <= previous["price"]
                )
                if more_extreme:
                    candidates[-1] = candidate
            else:
                candidates.append(candidate)
        return candidates

    high_pivots = collect_pivots("high", True)
    low_pivots = collect_pivots("low", False)
    result = {
        **empty,
        "pivot_counts": {
            "high": len(high_pivots),
            "low": len(low_pivots),
        },
        "high_pivots": high_pivots[-3:],
        "low_pivots": low_pivots[-3:],
    }
    if len(high_pivots) < 2 or len(low_pivots) < 2:
        result["reason"] = (
            "확정 스윙 피벗 부족("
            f"고점 {len(high_pivots)}/2, 저점 {len(low_pivots)}/2)"
        )
        return result

    prior_high, latest_high = high_pivots[-2:]
    prior_low, latest_low = low_pivots[-2:]
    high_change = _pct_change(latest_high["price"], prior_high["price"])
    low_change = _pct_change(latest_low["price"], prior_low["price"])

    def progression(change):
        if change is None or abs(change) < float(min_change_pct):
            return 0.0
        return 1.0 if change > 0 else -1.0

    high_progression = progression(high_change)
    low_progression = progression(low_change)
    pattern = _structure_pattern_from_progression(
        high_progression, low_progression
    )
    structure_event = None
    if pattern in {"HH_HL", "LH_LL"} and len(rows) >= 2:
        previous_close = rows[-2]["close"]
        latest_close = rows[-1]["close"]
        latest_high_price = latest_high["price"]
        latest_low_price = latest_low["price"]
        event_type = ""
        event_direction = ""
        event_level = None

        # HH/HL continuation breaks the latest swing high (BOS); losing the
        # latest higher low is a countertrend change of character (CHoCH).
        if pattern == "HH_HL":
            if latest_close > latest_high_price and previous_close <= latest_high_price:
                event_type, event_direction = "BOS", "BULLISH"
                event_level = latest_high_price
            elif latest_close < latest_low_price and previous_close >= latest_low_price:
                event_type, event_direction = "CHoCH", "BEARISH"
                event_level = latest_low_price
        # LH/LL continuation breaks the latest swing low (BOS); reclaiming the
        # latest lower high is a countertrend change of character (CHoCH).
        else:
            if latest_close < latest_low_price and previous_close >= latest_low_price:
                event_type, event_direction = "BOS", "BEARISH"
                event_level = latest_low_price
            elif latest_close > latest_high_price and previous_close <= latest_high_price:
                event_type, event_direction = "CHoCH", "BULLISH"
                event_level = latest_high_price

        event_timestamp = rows[-1]["timestamp"]
        if event_type and event_level is not None and event_timestamp is not None:
            structure_event = {
                "type": event_type,
                "direction": event_direction,
                "level": round(float(event_level), 8),
                "close": round(float(latest_close), 8),
                "timestamp": float(event_timestamp),
                "key": (
                    f"{int(event_timestamp)}:{event_type}:{event_direction}:"
                    f"{float(event_level):.8f}"
                ),
                "structure_pattern": pattern,
            }

    result.update({
        "ready": pattern in {"HH_HL", "LH_LL"},
        "structure_pattern": pattern,
        "high_progression": high_progression,
        "low_progression": low_progression,
        "high_change_pct": round(high_change, 4) if high_change is not None else None,
        "low_change_pct": round(low_change, 4) if low_change is not None else None,
        "structure_event": structure_event,
        "reason": (
            "확정 스윙 고점·저점 상승" if pattern == "HH_HL"
            else "확정 스윙 고점·저점 하락" if pattern == "LH_LL"
            else "스윙 고점·저점 방향 불일치 또는 변화폭 부족"
        ),
    })
    return result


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



def _analyze_sparse_intraday_trend(
    candles, interval_minutes=5, structure_method="range_blocks",
):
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

    # Keep legacy range-block structure for shared KOR callers. USA requests
    # confirmed swing pivots instead, so one isolated wick in a time block
    # cannot overturn the sequence of actual higher/lower swing points.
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
    segment_ranges = []
    if all(segments):
        segment_ranges = [
            {
                "high": max(_number(item.get("high"), item["close"]) for item in segment),
                "low": min(_number(item.get("low"), item["close"]) for item in segment),
            }
            for segment in segments
        ]

    structure_metadata = {}
    if str(structure_method or "").lower() == "confirmed_swings":
        swing = _confirmed_swing_structure(structure_rows)
        high_progression = swing["high_progression"]
        low_progression = swing["low_progression"]
        structure_pattern = swing["structure_pattern"]
        structure_metadata = {
            "structure_method": swing["method"],
            "structure_pivot_counts": swing["pivot_counts"],
            "structure_high_change_pct": swing["high_change_pct"],
            "structure_low_change_pct": swing["low_change_pct"],
            "swing_high_pivots": swing["high_pivots"],
            "swing_low_pivots": swing["low_pivots"],
            "structure_reason": swing["reason"],
            "structure_event": swing.get("structure_event"),
        }
    else:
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
        structure_pattern = _structure_pattern_from_progression(
            high_progression, low_progression
        )
        structure_metadata = {"structure_method": "THREE_TIME_RANGE_BLOCKS"}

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
        "structure_pattern": structure_pattern,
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
        **structure_metadata,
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
    # Sparse support ETFs use actual confirmed pivots too. Four real candles may
    # support a regression score, but cannot establish two swing highs and lows.
    swing = _confirmed_swing_structure(recent)
    structure_pattern = swing["structure_pattern"]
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
        "structure_pattern": structure_pattern,
        "structure_method": swing["method"],
        "structure_pivot_counts": swing["pivot_counts"],
        "structure_high_change_pct": swing["high_change_pct"],
        "structure_low_change_pct": swing["low_change_pct"],
        "swing_high_pivots": swing["high_pivots"],
        "swing_low_pivots": swing["low_pivots"],
        "structure_reason": swing["reason"],
        "structure_event": swing.get("structure_event"),
        "max_gap_minutes": round(max_gap_seconds / 60.0, 2),
        "reason": (
            f"보조 ETF 희소 5m 회귀 추세({count}개 실측봉, "
            f"{span_seconds / 60.0:.1f}분, R²={fit_r2:.2f})"
        ),
    }



def _analyze_kor_opening_session_trend(values):
    """Score the first 45 KST minutes from today's real completed 1m candles.

    Opening-session candles are deliberately isolated from prior sessions.
    Returns None outside the opening window so the established 5m model runs
    unchanged for the rest of the session.
    """
    kst = timezone(timedelta(hours=9))
    normalized = []
    for item in list(values or [])[-1200:]:
        if not isinstance(item, dict):
            continue
        stamp = _number(item.get("timestamp"))
        close = _number(item.get("close"))
        if stamp is None or close is None or close <= 0:
            continue
        try:
            local_dt = datetime.fromtimestamp(stamp, tz=kst)
        except (OverflowError, OSError, ValueError):
            continue
        normalized.append({
            "timestamp": float(stamp),
            "close": float(close),
            "high": max(float(close), _number(item.get("high"), close) or close),
            "low": min(float(close), _number(item.get("low"), close) or close),
            "session_date": local_dt.date(),
            "session_minute": local_dt.hour * 60 + local_dt.minute,
        })
    if not normalized:
        return None
    normalized.sort(key=lambda row: row["timestamp"])
    deduplicated = {row["timestamp"]: row for row in normalized}
    normalized = [deduplicated[key] for key in sorted(deduplicated)]
    latest = normalized[-1]
    # 09:00–09:44 KST: use only this session's completed 1m bars.
    if not 540 <= latest["session_minute"] < 585:
        return None
    session_rows = [
        {key: value for key, value in row.items()
         if key not in ("session_date", "session_minute")}
        for row in normalized
        if row["session_date"] == latest["session_date"]
        and 540 <= row["session_minute"] < 930
    ]
    count = len(session_rows)
    base = {
        "ready": False,
        "trend_score": None,
        "trend_direction": "WAIT",
        "basis": "KOR_OPENING_SESSION_1M_STRUCTURE",
        "five_minute_bars": count,
        "bar_interval_minutes": 1,
        "required_bars": 10,
        "bars_used": count,
        "last_bar_timestamp": session_rows[-1]["timestamp"] if session_rows else None,
    }
    if count < 10:
        return dict(base, reason=f"당일 정규장 초기 1분봉 부족({count}/10)")
    latest_ts = session_rows[-1]["timestamp"]
    first_ts = session_rows[0]["timestamp"]
    span_seconds = max(0.0, latest_ts - first_ts)
    base["time_span_minutes"] = round(span_seconds / 60.0, 2)
    if span_seconds < 9.0 * 60.0:
        return dict(base, reason=(
            f"당일 정규장 초기 데이터 시간 범위 부족({span_seconds / 60.0:.1f}/9.0분)"
        ))

    # Short and wider real-time horizons; no previous-session substitution.
    horizons = (
        ("3m", 3, 0.20, 20.0),
        ("5m", 5, 0.30, 25.0),
        ("8m", 8, 0.45, 25.0),
        ("15m", 15, 0.60, 30.0),
    )
    horizon_returns = {}
    horizon_score = 0.0
    for label, minutes, scale_pct, weight in horizons:
        target_ts = latest_ts - minutes * 60.0
        eligible = [
            row for row in session_rows[:-1]
            if row["timestamp"] <= target_ts
        ]
        if not eligible:
            continue
        prior = eligible[-1]
        tolerance_seconds = max(120.0, minutes * 60.0 * 0.20)
        if target_ts - prior["timestamp"] > tolerance_seconds:
            continue
        change = _pct_change(session_rows[-1]["close"], prior["close"])
        if change is None:
            continue
        horizon_returns[label] = round(change, 4)
        horizon_score += weight * math.tanh(change / scale_pct)

    has_short = any(key in horizon_returns for key in ("3m", "5m"))
    has_wide = any(key in horizon_returns for key in ("5m", "8m", "15m"))
    if len(horizon_returns) < 2 or not (has_short and has_wide):
        return dict(base, horizon_returns_pct=horizon_returns, reason=(
            "당일 정규장 초기 추세 구간 부족("
            f"유효 구간 {len(horizon_returns)}/2 이상)"
        ))

    structure_span = min(span_seconds, 15.0 * 60.0)
    structure_start = latest_ts - structure_span
    segment_width = structure_span / 3.0
    segments = [[], [], []]
    for row in session_rows:
        if row["timestamp"] < structure_start:
            continue
        segment_index = min(2, int((row["timestamp"] - structure_start) / segment_width))
        segments[segment_index].append(row)
    segment_counts = [len(segment) for segment in segments]
    if any(len(segment) < 2 for segment in segments):
        return dict(base, horizon_returns_pct=horizon_returns,
                    structure_segment_counts=segment_counts,
                    reason="당일 정규장 초기 구조 구간 부족("
                    + "/".join(str(value) for value in segment_counts)
                    + "; 각 구간 2개 이상 필요)")

    ranges = [
        {"high": max(row["high"] for row in segment),
         "low": min(row["low"] for row in segment)}
        for segment in segments
    ]

    def step_direction(current, previous):
        delta = _pct_change(current, previous)
        if delta is None or abs(delta) < 0.03:
            return 0.0
        return 1.0 if delta > 0 else -1.0

    high_progression = (
        step_direction(ranges[1]["high"], ranges[0]["high"])
        + step_direction(ranges[2]["high"], ranges[1]["high"])
    ) / 2.0
    low_progression = (
        step_direction(ranges[1]["low"], ranges[0]["low"])
        + step_direction(ranges[2]["low"], ranges[1]["low"])
    ) / 2.0
    structure_score = (high_progression + low_progression) / 2.0
    score = max(-100.0, min(100.0, horizon_score + structure_score * 20.0))
    direction = "BULLISH" if score >= 18.0 else "BEARISH" if score <= -18.0 else "WAIT"
    return dict(base, ready=True, trend_score=round(score, 2),
                trend_direction=direction, horizon_returns_pct=horizon_returns,
                horizons_used=list(horizon_returns),
                high_progression=round(high_progression, 3),
                low_progression=round(low_progression, 3),
                structure_score=round(structure_score * 100.0, 2),
                structure_segment_counts=segment_counts,
                segment_ranges=ranges,
                reason=f"당일 정규장 초기 1분봉 추세 분석({count}개, "
                       f"{span_seconds / 60.0:.1f}분; 전일 데이터 제외)")


def analyze_completed_trend(
    values, daily=False, input_interval_minutes=1, opening_session=False,
    structure_method="range_blocks",
):
    """Score completed-bar trends with multi-horizon returns and HH/HL vs LH/LL structure.

    Intraday inputs may be completed 1-minute OHLC bars (strictly aggregated
    into complete 5-minute candles) or native KIS 5-minute OHLC bars. The score
    intentionally does not use EMA or a single daily percentage change.
    Daily ETF history uses 5/10/20/40-day returns and range progression.
    """
    if not daily and opening_session:
        opening_result = _analyze_kor_opening_session_trend(values)
        if opening_result is not None:
            return opening_result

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
                structure_method=structure_method,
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