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
VERSION = "1.01.03"
# 1.01.03: Remove disconnected legacy score and strategy modules; preserve BOS direction and execution safeguards.
# USA core direction uses fresh, aligned QQQ/SOXX; VIXY/USO/IEF/UUP are optional weighted support.
# KOR continues to use its separate domestic direction engine.

USA_TREND_MIN_COMPLETED_5M_BARS = 10
USA_SUPPORT_ETF_KEYS = frozenset({"VIXY", "USO", "IEF", "UUP"})
USA_CORE_ETF_KEYS = frozenset({"QQQ", "SOXX"})
# Core anchors must be current. One-minute bars get a tighter limit than a
# native five-minute snapshot whose candle-open timestamp naturally ages.
USA_CORE_ETF_MAX_AGE_1M_SEC = 180.0
USA_CORE_ETF_MAX_AGE_5M_SEC = 300.0
# Supporting ETFs are optional; stale inputs are excluded and their weights
# are redistributed across the remaining valid factors.
USA_SUPPORT_ETF_MAX_AGE_SEC = {
    "VIXY": 600.0,
    "USO": 900.0,
    "IEF": 900.0,
    "UUP": 900.0,
}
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

# This fixed six-ETF score is a read-only USA reference diagnostic.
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

    # The default range-block method is retained for KOR compatibility.
    # USA uses confirmed local swing pivots from real, completed 5m OHLC candles.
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

    structure_metadata = {}
    if not daily and str(structure_method or "").lower() == "confirmed_swings":
        swing = _confirmed_swing_structure(structure_candles)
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
        structure_metadata = {
            "structure_method": "DAILY_RANGE_BLOCKS" if daily else "THREE_BAR_RANGE_BLOCKS"
        }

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
        "structure_pattern": structure_pattern,
        "five_minute_bars": count if not daily else None,
        "daily_bars": count if daily else None,
        "bars_used": count,
        "required_bars": minimum_bars,
        "last_bar_timestamp": (
            candles[-1].get("timestamp") if not daily and candles else None
        ),
        "segment_ranges": segment_ranges,
        **structure_metadata,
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


def _momentum_score(snapshot, horizon_weights=None):
    if not isinstance(snapshot, dict):
        return None
    components = _MOMENTUM_COMPONENTS
    if isinstance(horizon_weights, dict):
        supplied = {
            "1m": _number(horizon_weights.get("1m"), None),
            "5m": _number(horizon_weights.get("5m"), None),
            "15m": _number(horizon_weights.get("15m"), None),
        }
        if all(value is not None and value >= 0.0 for value in supplied.values()):
            total = sum(supplied.values())
            if abs(total - 100.0) <= 0.05:
                components = tuple(
                    (field, supplied[label] / 100.0, scale_pct)
                    for (field, _, scale_pct), label in zip(
                        _MOMENTUM_COMPONENTS, ("1m", "5m", "15m")
                    )
                )
    weighted = 0.0
    total_weight = 0.0
    for field, weight, scale_pct in components:
        change = _number(snapshot.get(field))
        if change is None:
            continue
        weighted += weight * math.tanh(change / scale_pct)
        total_weight += weight
    if total_weight <= 0.0:
        return None
    return _clamp(weighted / total_weight)


def _usa_fast_timing_signal(snapshot, now_ts=None):
    """Return a strict, alert-only short-horizon QQQ/SOXX momentum confirmation."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    now_value = _number(now_ts, None)
    if now_value is None:
        import time
        now_value = time.time()

    core_scores = {}
    core_changes = {}
    for key in ("QQQ", "SOXX"):
        item = snapshot.get(key)
        if not isinstance(item, dict):
            return {
                "ready": False, "direction": "NEUTRAL", "score": None,
                "core_scores": core_scores, "reason": f"{key} 데이터 없음",
            }
        source = str(item.get("source") or "").upper()
        frequency = str(item.get("source_frequency") or "").lower()
        age = _snapshot_age(item, now_value)
        change_1m = _number(item.get("change_1m_pct"), None)
        change_5m = _number(item.get("change_5m_pct"), None)
        if not source.startswith("KIS") or frequency != "1m":
            return {
                "ready": False, "direction": "NEUTRAL", "score": None,
                "core_scores": core_scores,
                "reason": f"{key} KIS 완료 1분봉 입력 아님",
            }
        if age is None or age > 180.0:
            return {
                "ready": False, "direction": "NEUTRAL", "score": None,
                "core_scores": core_scores,
                "reason": f"{key} 단기 모멘텀 데이터 지연",
            }
        if change_1m is None or change_5m is None:
            return {
                "ready": False, "direction": "NEUTRAL", "score": None,
                "core_scores": core_scores,
                "reason": f"{key} 1m/5m 변화율 누락",
            }

        signal = _momentum_score(
            item, {"1m": 60.0, "5m": 40.0, "15m": 0.0}
        )
        if signal is None:
            return {
                "ready": False, "direction": "NEUTRAL", "score": None,
                "core_scores": core_scores,
                "reason": f"{key} 단기 모멘텀 계산 불가",
            }
        core_scores[key] = signal
        core_changes[key] = {
            "1m_pct": round(change_1m, 4),
            "5m_pct": round(change_5m, 4),
        }

    # Require both semiconductor-sensitive core ETFs to confirm the same move.
    # A single noisy symbol cannot create an early timing alert.
    weighted_score = (
        25.0 * core_scores["QQQ"] + 35.0 * core_scores["SOXX"]
    ) / 60.0
    bearish = (
        core_scores["QQQ"] <= -0.25
        and core_scores["SOXX"] <= -0.25
        and weighted_score <= -0.35
    )
    bullish = (
        core_scores["QQQ"] >= 0.25
        and core_scores["SOXX"] >= 0.25
        and weighted_score >= 0.35
    )
    direction = "BEARISH" if bearish else "BULLISH" if bullish else "NEUTRAL"
    return {
        "ready": direction in {"BULLISH", "BEARISH"},
        "direction": direction,
        "score": round(weighted_score * 100.0, 2),
        "core_scores": {
            key: round(value * 100.0, 2) for key, value in core_scores.items()
        },
        "core_changes": core_changes,
        "method": "KIS 완료 1m/5m 모멘텀 (1m 60%, 5m 40%)",
        "reason": (
            "QQQ와 SOXX 단기 모멘텀 동시 하락"
            if bearish else
            "QQQ와 SOXX 단기 모멘텀 동시 상승"
            if bullish else
            "QQQ/SOXX 양방향 단기 모멘텀 확정 조건 미충족"
        ),
    }




def _factor_signal(
    key,
    snapshot,
    *,
    now_ts,
    max_age_sec=None,
    enforce_freshness=True,
    inverse=False,
    allow_trend_only=False,
    allow_momentum_only=False,
    trend_quality_factor=1.0,
    trend_quality_r2=None,
    trend_weight=TREND_WEIGHT,
    momentum_weight=MOMENTUM_WEIGHT,
    momentum_horizon_weights=None,
):
    """Build a factor signal with optional source and age gating."""
    row = {
        "score": None,
        "trend_score": None,
        "momentum_score": None,
        "momentum_fallback": "",
        "last_value": _number((snapshot or {}).get("last")) if isinstance(snapshot, dict) else None,
        "previous_close": _number((snapshot or {}).get("previous_regular_close")) if isinstance(snapshot, dict) else None,
        "previous_close_cycle_key": str((snapshot or {}).get("previous_regular_close_cycle_key") or "") if isinstance(snapshot, dict) else "",
        "age_sec": _snapshot_age(snapshot, now_ts),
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
        "signal_quality_factor": 1.0,
        "missing_fields": [],
    }
    if enforce_freshness:
        if max_age_sec is None:
            raise ValueError("max_age_sec is required when freshness enforcement is enabled")
        row["freshness_limit_sec"] = float(max_age_sec)
        row["freshness_ok"] = (
            row["age_sec"] is not None
            and row["age_sec"] <= float(max_age_sec)
        )
    if not isinstance(snapshot, dict):
        row["missing_fields"] = ["snapshot"]
        return None, row, "데이터 없음"

    source = row["source"].upper()
    if not source.startswith("KIS"):
        row["missing_fields"].append("KIS source")
    age = row["age_sec"]
    if enforce_freshness:
        if age is None:
            row["missing_fields"].append("timestamp/age")
        elif age > float(max_age_sec):
            row["missing_fields"].append("stale")

    nested = snapshot.get("trend")
    trend_direction_value = (
        nested.get("trend_direction")
        if isinstance(nested, dict) and nested.get("trend_direction") is not None
        else snapshot.get("trend_direction")
    )
    row["trend_direction"] = str(trend_direction_value or "WAIT").upper().strip()
    if isinstance(nested, dict):
        row["trend_ready"] = bool(nested.get("ready", True))
        row["trend_bars"] = int(_number(nested.get("five_minute_bars"), 0) or 0)
        row["trend_required_bars"] = int(_number(nested.get("required_bars"), 0) or 0)
        row["trend_reason"] = str(nested.get("reason") or "").strip()
        row["trend_basis"] = str(nested.get("basis") or "").strip()
        row["structure_pattern"] = str(nested.get("structure_pattern") or "").upper()
        row["structure_method"] = str(nested.get("structure_method") or "").upper()
        structure_event = nested.get("structure_event")
        row["structure_event"] = (
            dict(structure_event) if isinstance(structure_event, dict) else None
        )
    trend = _snapshot_trend_score(snapshot)
    if trend is None:
        if not allow_momentum_only:
            row["missing_fields"].append("completed trend score")
    else:
        row["trend_score"] = round(_clamp(trend / 100.0) * 100.0, 2)

    momentum_source_frequency = str(snapshot.get("source_frequency") or "").lower()
    momentum = (
        _momentum_score(snapshot, momentum_horizon_weights)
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
                details.append("회귀 적합도 부족")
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
    trend_share = max(0.0, min(1.0, _number(trend_weight, TREND_WEIGHT)))
    momentum_share = max(0.0, min(1.0, _number(momentum_weight, MOMENTUM_WEIGHT)))
    if abs((trend_share + momentum_share) - 1.0) > 1e-6:
        trend_share, momentum_share = TREND_WEIGHT, MOMENTUM_WEIGHT
    if trend is None and momentum is not None and allow_momentum_only:
        # Only the observed momentum share contributes while trend is waiting.
        signal = momentum_share * momentum
        row["signal_quality_factor"] = momentum_share
    elif momentum is None:
        # Missing momentum is not renormalized into the trend share.
        signal = trend_share * trend_signal
        row["signal_quality_factor"] = trend_share * row["trend_quality_factor"]
    else:
        signal = _clamp(
            trend_share * trend_signal + momentum_share * momentum
        )
        row["signal_quality_factor"] = (
            trend_share * row["trend_quality_factor"] + momentum_share
        )
    row["trend_quality_adjusted_score"] = round(
        trend_signal * 100.0, 2
    )
    # Keep the pre-inversion blend visible so diagnostics can explain
    # why raw ETF direction and market contribution may point oppositely.
    row["raw_signal_score"] = round(signal * 100.0, 2)
    # Normalize inverse risk proxies into the same market-impact convention:
    # positive means supportive for risk assets; negative means adverse.
    row["inverse_adjustment"] = bool(inverse or key in _INVERSE_FACTORS)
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
    data_key="",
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
        "data_key": str(data_key or ""),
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




def _kor_weight_profile(snapshot):
    """Select the KOR factor weights from KOR and current U.S. market sessions."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    off_session = bool(snapshot.get("off_session"))
    usa_session = str(snapshot.get("usa_session") or "CLOSED").upper().strip()
    if not off_session:
        return dict(SIMPLE_KOR_WEIGHTS), "KOR_REGULAR"
    if usa_session == "REGULAR":
        return dict(KOR_US_REGULAR_WEIGHTS), "KOR_OFF_US_REGULAR"
    if usa_session in {"PREMARKET", "DAY", "AFTER"}:
        return dict(KOR_US_ACTIVE_WEIGHTS), "KOR_OFF_US_ACTIVE"
    return dict(SIMPLE_KOR_WEIGHTS), "KOR_OFF_US_INACTIVE"


def _kor_apply_domestic_freshness(weights, rows, available_values, *, active_us_session):
    """Fade old KOR-only observations during active U.S. sessions.

    The weight removed from an available but stale domestic factor is reassigned
    to the U.S. ETF group, keeping the total factor weight at exactly 100%.
    Missing/unavailable factors keep their fixed zero-contribution allocation.
    """
    adjusted = dict(weights)
    freshness = {}
    reallocated = 0.0
    if not active_us_session:
        return adjusted, freshness, reallocated

    for key in ("K200F", "SAMSUNG", "SK_HYNIX"):
        row = rows.get(key) if isinstance(rows, dict) else None
        row = row if isinstance(row, dict) else {}
        missing_fields = {
            str(item).strip().lower()
            for item in (row.get("missing_fields") or [])
        }
        # Reallocate an over-age factor even when the freshness gate has
        # already rejected its score. Other unavailable/malformed inputs keep
        # their existing zero-contribution allocation.
        if key not in available_values and "stale" not in missing_fields:
            continue
        age = _number(row.get("age_sec"), None)
        if age is None:
            factor = 0.0
        elif age <= KOR_DOMESTIC_FRESHNESS_START_SEC:
            factor = 1.0
        else:
            factor = max(
                0.0,
                min(
                    1.0,
                    (KOR_DOMESTIC_FRESHNESS_MAX_AGE_SEC - age)
                    / (
                        KOR_DOMESTIC_FRESHNESS_MAX_AGE_SEC
                        - KOR_DOMESTIC_FRESHNESS_START_SEC
                    ),
                ),
            )
        base_weight = float(adjusted.get(key, 0.0))
        effective_weight = base_weight * factor
        moved_weight = max(0.0, base_weight - effective_weight)
        adjusted[key] = effective_weight
        reallocated += moved_weight
        freshness[key] = {
            "age_sec": age,
            "factor": round(factor, 4),
            "base_weight": round(base_weight, 4),
            "effective_weight": round(effective_weight, 4),
            "reallocated_weight": round(moved_weight, 4),
        }

    adjusted["US_MARKET"] = float(adjusted.get("US_MARKET", 0.0)) + reallocated
    return adjusted, freshness, reallocated


def _kor_weight_profile_description(profile, weights, reallocated):
    """Create a concise audit string for the selected KOR factor schedule."""
    if profile == "KOR_REGULAR":
        label = "국장 정규장"
    elif profile == "KOR_OFF_US_REGULAR":
        label = "국장 장외·미국 정규장"
    elif profile == "KOR_OFF_US_ACTIVE":
        label = "국장 장외·미국 프리마켓/DAY/AFTER"
    else:
        label = "국장 장외·미국 비활성"
    text = (
        f"가중치 프로필 {label}: "
        f"KOSPI200 {weights['K200F']:.1f}% · "
        f"삼성전자 {weights['SAMSUNG']:.1f}% · "
        f"SK하이닉스 {weights['SK_HYNIX']:.1f}% · "
        f"미국시장 {weights['US_MARKET']:.1f}% · "
        f"외국인 수급 {weights['FOREIGN_FLOW']:.1f}% · "
        f"원/달러 {weights['USDKRW']:.1f}%"
    )
    if reallocated > 0.01:
        text += f" (국내 입력 경과시간 보정으로 미국시장에 {reallocated:.1f}% 재배분)"
    return text


def _kor_context_factor(context, key, now_ts):
    """Convert existing foreign-flow and USD/KRW context into bounded KOR signals."""
    context = context if isinstance(context, dict) else {}
    stamp = _number(context.get("timestamp"), None)
    reported_age = _number(context.get("age_sec"), None)
    if stamp is None and reported_age is not None:
        stamp = float(now_ts) - reported_age
    age = max(0.0, float(now_ts) - stamp) if stamp is not None else None
    row = {"timestamp": stamp, "age_sec": age, "source": "KIS_CONTEXT"}
    if key == "FOREIGN_FLOW":
        if age is None or age > 600.0:
            row.update({"score": None, "reason": "수급 표본 없음/10분 초과"})
            return None, row
        parts = []
        futures = _number(context.get("futures_foreign_net_qty"), None)
        spot = _number(context.get("spot_foreign_net_qty"), None)
        if futures is not None:
            parts.append((0.70, math.tanh(futures / 1000.0)))
        if spot is not None:
            parts.append((0.30, math.tanh(spot / 10000.0)))
        if not parts:
            row.update({"score": None, "reason": "외국인 선물·현물 수급 없음"})
            return None, row
        total_weight = sum(weight for weight, _ in parts)
        signal = sum(weight * value for weight, value in parts) / total_weight
        row.update({
            "score": round(signal * 100.0, 2),
            "raw_signal_score": round(signal * 100.0, 2),
            "inverse_adjustment": False,
            "futures_foreign_net_qty": futures,
            "spot_foreign_net_qty": spot,
            "reason": "외국인 선물 70%·현물 30% (가용 입력 기준)",
        })
        return _clamp(signal), row

    if key == "USDKRW":
        if str(context.get("status") or "").upper() != "READY" or age is None or age > 300.0:
            row.update({"score": None, "reason": "환율 추세 미확정/5분 초과"})
            return None, row
        trend_score = _number(context.get("trend_score"), None)
        change_15m = _number(context.get("change_15m_pct"), None)
        if trend_score is not None:
            raw_signal = _clamp(trend_score / 100.0)
        elif change_15m is not None:
            raw_signal = math.tanh(change_15m / 0.15)
        else:
            row.update({"score": None, "reason": "환율 추세 점수 없음"})
            return None, row
        signal = -raw_signal
        row.update({
            "score": round(signal * 100.0, 2),
            "raw_signal_score": round(raw_signal * 100.0, 2),
            "inverse_adjustment": True,
            "last": _number(context.get("last"), None),
            "last_value": _number(context.get("last"), None),
            "previous_close": _number(context.get("previous_close"), None),
            "previous_close_cycle_key": str(
                context.get("previous_close_cycle_key") or ""
            ),
            "change_15m_pct": change_15m,
            "reason": "원/달러 상승은 부정적, 하락은 긍정적",
        })
        return _clamp(signal), row

    raise ValueError(f"unsupported KOR context factor: {key}")


def score_kor_decision(snapshot, now_ts=None):
    """KOR: KOSPI200 is the anchor; missing supporting factors contribute zero."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    now_value = _number(now_ts, None)
    if now_value is None:
        import time
        now_value = time.time()
    off_session = bool(snapshot.get("off_session"))
    usa_session = str(snapshot.get("usa_session") or "CLOSED").upper().strip()
    base_kor_weights, kor_weight_profile = _kor_weight_profile(snapshot)
    active_us_session = off_session and usa_session in {
        "PREMARKET", "DAY", "REGULAR", "AFTER"
    }
    domestic_limit = 86400.0 if off_session else 180.0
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
            allow_momentum_only=True,
        )
        top_rows[key] = row
        all_snapshots.append(source_snapshot)
        if signal is None:
            missing.append(f"{key} ({reason})")
        else:
            top_values[key] = signal
            fallback = str(row.get("momentum_fallback") or "").upper()
            if fallback == "TREND_ONLY":
                fallbacks.append(
                    f"{key}: 모멘텀 미수신, 완료 추세 {TREND_WEIGHT * 100:.0f}%만 사용"
                )
            elif fallback == "MOMENTUM_ONLY":
                fallbacks.append(
                    f"{key}: 추세 미확정, 확인된 모멘텀 {MOMENTUM_WEIGHT * 100:.0f}%만 사용"
                )

    # Use the exact USA Decision Engine scorer for every embedded U.S. ETF.
    # This preserves its session-specific trend anchors, support-trend fallbacks,
    # 1m momentum handling, inverse adjustments, and quality-weighted consensus.
    usa_context_result = score_usa_decision(
        us_market, now_ts=now_value, apply_core_support_policy=False,
    )
    usa_component_scores = (
        usa_context_result.get("component_scores")
        if isinstance(usa_context_result.get("component_scores"), dict) else {}
    )
    usa_component_values = (
        usa_context_result.get("component_values")
        if isinstance(usa_context_result.get("component_values"), dict) else {}
    )
    us_rows = (
        usa_context_result.get("factor_rows")
        if isinstance(usa_context_result.get("factor_rows"), dict) else {}
    )
    us_effective_weights = (
        usa_context_result.get("unrounded_effective_factor_weights")
        if isinstance(usa_context_result.get("unrounded_effective_factor_weights"), dict)
        else usa_context_result.get("effective_factor_weights")
        if isinstance(usa_context_result.get("effective_factor_weights"), dict)
        else dict(SIMPLE_US_WEIGHTS)
    )
    us_values = {}
    for key in SIMPLE_US_WEIGHTS:
        source_snapshot = us_market.get(key)
        all_snapshots.append(source_snapshot)
        row = us_rows.get(key) if isinstance(us_rows.get(key), dict) else {}
        signal = _number(usa_component_values.get(key), None)
        component_score = _number(usa_component_scores.get(key), None)
        if signal is None or component_score is None:
            missing_fields = [
                str(item).strip()
                for item in (row.get("missing_fields") or [])
                if str(item).strip()
            ]
            reason = " · ".join(missing_fields) or "미장 공통 점수 미산출"
            missing.append(f"US_{key} ({reason})")
        else:
            # Keep the unrounded signal for the KOR composite and directional
            # consensus; the displayed factor score remains the USA scorer's
            # identical two-decimal component score.
            us_values[key] = _clamp(signal)
        fallback = str(row.get("momentum_fallback") or "").upper()
        if fallback == "TREND_ONLY":
            fallbacks.append(f"US_{key}: 미장과 동일하게 완료 추세만 사용")
        elif fallback == "MOMENTUM_ONLY":
            fallbacks.append(f"US_{key}: 미장과 동일하게 확인된 모멘텀만 사용")
    for field in ("trend_fallbacks", "signal_quality_fallbacks"):
        for item in (usa_context_result.get(field) or []):
            item_text = str(item).strip()
            if item_text:
                fallbacks.append(f"미국시장 {item_text}")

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

    flow_signal, flow_row = _kor_context_factor(
        snapshot.get("foreign_flow"), "FOREIGN_FLOW", now_value
    )
    fx_signal, fx_row = _kor_context_factor(
        snapshot.get("usdkrw"), "USDKRW", now_value
    )
    for key, signal, row in (
        ("FOREIGN_FLOW", flow_signal, flow_row),
        ("USDKRW", fx_signal, fx_row),
    ):
        top_rows[key] = row
        if signal is None:
            missing.append(f"{key} ({row.get('reason') or '데이터 없음'})")
        else:
            top_values[key] = signal

    top_rows["US_MARKET"] = {
        "score": us_group_score,
        "confidence": max(
            sum(
                _number(us_effective_weights.get(key), SIMPLE_US_WEIGHTS[key]) or 0.0
                for key, value in us_values.items() if value > 0
            ),
            sum(
                _number(us_effective_weights.get(key), SIMPLE_US_WEIGHTS[key]) or 0.0
                for key, value in us_values.items() if value < 0
            ),
        ),
        "members": {key: dict(us_rows[key]) for key in SIMPLE_US_WEIGHTS},
        "available_inputs": len(us_values),
        "required_inputs": len(SIMPLE_US_WEIGHTS),
    }

    us_market_scores = {
        key: _number(usa_component_scores.get(key), None)
        for key in SIMPLE_US_WEIGHTS
    }
    kor_weights, domestic_freshness, domestic_weight_reallocated = (
        _kor_apply_domestic_freshness(
            base_kor_weights,
            top_rows,
            top_values,
            active_us_session=active_us_session,
        )
    )
    weight_profile_text = _kor_weight_profile_description(
        kor_weight_profile, kor_weights, domestic_weight_reallocated
    )
    extra = {
        "us_market_scores": us_market_scores,
        "us_market_weights": dict(SIMPLE_US_WEIGHTS),
        "us_market_rows": us_rows,
        "us_market_effective_weights": dict(us_effective_weights),
        "us_market_engine_status": str(usa_context_result.get("status") or ""),
        "kor_weight_profile": kor_weight_profile,
        "kor_base_factor_weights": dict(base_kor_weights),
        "kor_domestic_freshness": domestic_freshness,
        "kor_domestic_weight_reallocated_to_us_pct": round(
            domestic_weight_reallocated, 2
        ),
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
        snapshot.get("foreign_flow"),
        snapshot.get("usdkrw"),
    )
    consensus_values = {
        "K200F": top_values.get("K200F", 0.0),
        "SAMSUNG": top_values.get("SAMSUNG", 0.0),
        "SK_HYNIX": top_values.get("SK_HYNIX", 0.0),
        "FOREIGN_FLOW": top_values.get("FOREIGN_FLOW", 0.0),
        "USDKRW": top_values.get("USDKRW", 0.0),
        **{
            f"US_{key}": us_values.get(key, 0.0)
            for key in SIMPLE_US_WEIGHTS
        },
    }
    # Apply the same data-quality adjustment to KOR confidence as USA:
    # trend-only factors carry 60% weight and momentum-only factors 40%.
    domestic_effective_weights = {}
    for key in ("K200F", "SAMSUNG", "SK_HYNIX"):
        row = top_rows.get(key) if isinstance(top_rows.get(key), dict) else {}
        quality = _number(row.get("signal_quality_factor"), 0.0) or 0.0
        quality = max(0.0, min(1.0, quality)) if key in top_values else 0.0
        domestic_effective_weights[key] = float(kor_weights[key]) * quality

    us_effective_share = sum(
        max(0.0, _number(us_effective_weights.get(key), 0.0) or 0.0)
        for key in SIMPLE_US_WEIGHTS
    )
    effective_factor_weights = {
        **{
            key: round(domestic_effective_weights[key], 2)
            for key in domestic_effective_weights
        },
        "US_MARKET": round(
            float(kor_weights["US_MARKET"])
            * max(0.0, min(100.0, us_effective_share)) / 100.0,
            2,
        ),
        "FOREIGN_FLOW": (
            float(kor_weights["FOREIGN_FLOW"]) if flow_signal is not None else 0.0
        ),
        "USDKRW": (
            float(kor_weights["USDKRW"]) if fx_signal is not None else 0.0
        ),
    }
    consensus_weights = {
        "K200F": effective_factor_weights["K200F"],
        "SAMSUNG": effective_factor_weights["SAMSUNG"],
        "SK_HYNIX": effective_factor_weights["SK_HYNIX"],
        "FOREIGN_FLOW": effective_factor_weights["FOREIGN_FLOW"],
        "USDKRW": effective_factor_weights["USDKRW"],
        **{
            f"US_{key}": kor_weights["US_MARKET"] * (
                _number(us_effective_weights.get(key), inner_weight) or 0.0
            ) / 100.0
            for key, inner_weight in SIMPLE_US_WEIGHTS.items()
        },
    }
    extra["effective_factor_weights"] = effective_factor_weights

    # Evaluate every KOR factor before applying the indispensable KOSPI200
    # direction gate. Supporting scores remain visible even while final direction
    # is DATA_WAIT because the futures anchor is missing or stale.
    if "K200F" not in top_values:
        anchor_reason = next(
            (item for item in missing if item.startswith("K200F ")),
            "K200F 데이터 없음",
        )
        return _missing_result(
            "KOR",
            "KOSPI200 선물의 유효 완료봉 추세 또는 확인된 모멘텀이 없어 최종 국장 방향 판정을 보류합니다: "
            + anchor_reason
            + " | 나머지 항목은 개별 평가 완료 | "
            + weight_profile_text,
            weights=kor_weights,
            component_scores=component_scores,
            factor_rows=top_rows,
            missing=missing + fallbacks,
            extra=extra,
            data_key=data_key,
        )

    if missing or fallbacks:
        reasons = []
        if missing:
            reasons.append("일부 입력 누락은 해당 가중치 0점 처리: " + "; ".join(missing))
        if fallbacks:
            reasons.append("추세/모멘텀 일부 미수신은 확인된 비중만 반영: " + ", ".join(fallbacks))
        return _partial_result(
            "KOR",
            top_values,
            kor_weights,
            component_rows=top_rows,
            data_key=data_key,
            reason="공통 예측엔진 KOR 부분 점수 | " + weight_profile_text + " | " + " | ".join(reasons),
            missing=missing + fallbacks,
            extra=extra,
            consensus_values=consensus_values,
            consensus_weights=consensus_weights,
        )

    return _ready_result(
        "KOR",
        top_values,
        kor_weights,
        component_rows=top_rows,
        data_key=data_key,
        reason=(
            "공통 예측 계산: 완료봉 추세 60% + 1m/5m/15m 모멘텀 40%; "
            + weight_profile_text
        ),
        extra=extra,
        consensus_values=consensus_values,
        consensus_weights=consensus_weights,
    )




def score_usa_decision(
    snapshot, now_ts=None, adaptive_profile=None, *,
    weights_override=None, require_hh_hl_lh_ll=False,
    apply_core_support_policy=True,
):
    """Score U.S. ETF inputs; optional swing-structure gating is disabled by default."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    now_value = _number(now_ts, None)
    if now_value is None:
        import time
        now_value = time.time()
    usa_weights = dict(weights_override or SIMPLE_US_WEIGHTS)
    adaptive_used = False
    trend_weight = TREND_WEIGHT
    momentum_weight = MOMENTUM_WEIGHT
    horizon_weights = {"1m": 20.0, "5m": 50.0, "15m": 30.0}
    if isinstance(adaptive_profile, dict) and weights_override is None:
        candidate_etf = adaptive_profile.get("etf_weights")
        candidate_blend = adaptive_profile.get("trend_momentum_weights")
        candidate_horizons = adaptive_profile.get("momentum_horizon_weights")
        try:
            parsed_etf = {key: float(candidate_etf[key]) for key in SIMPLE_US_WEIGHTS}
            parsed_blend = {
                "trend": float(candidate_blend["trend"]),
                "momentum": float(candidate_blend["momentum"]),
            }
            parsed_horizons = {
                key: float(candidate_horizons[key]) for key in ("1m", "5m", "15m")
            }
            all_values = list(parsed_etf.values()) + list(parsed_blend.values()) + list(parsed_horizons.values())
            etf_limits = {
                "SOXX": (37.0, 43.0), "VIXY": (22.0, 28.0),
                "QQQ": (17.0, 23.0), "USO": (2.0, 8.0),
                "IEF": (2.0, 8.0), "UUP": (2.0, 8.0),
            }
            horizon_limits = {
                "1m": (15.0, 25.0), "5m": (45.0, 55.0), "15m": (25.0, 35.0),
            }
            within_bounds = (
                all(
                    abs(parsed_etf[key] - SIMPLE_US_WEIGHTS[key]) <= 3.0
                    and low <= parsed_etf[key] <= high
                    for key, (low, high) in etf_limits.items()
                )
                and 55.0 <= parsed_blend["trend"] <= 65.0
                and 35.0 <= parsed_blend["momentum"] <= 45.0
                and 15.0 <= parsed_horizons["1m"] <= 25.0
                and abs(parsed_horizons["1m"] - 20.0) <= 5.0
                and 45.0 <= parsed_horizons["5m"] <= 55.0
                and abs(parsed_horizons["5m"] - 50.0) <= 5.0
                and 25.0 <= parsed_horizons["15m"] <= 35.0
                and abs(parsed_horizons["15m"] - 30.0) <= 5.0
            )
            if (
                all(math.isfinite(value) and value >= 0.0 for value in all_values)
                and abs(sum(parsed_etf.values()) - 100.0) <= 0.05
                and abs(sum(parsed_blend.values()) - 100.0) <= 0.05
                and abs(sum(parsed_horizons.values()) - 100.0) <= 0.05
                and within_bounds
            ):
                usa_weights = parsed_etf
                adaptive_used = True
                trend_weight = parsed_blend["trend"] / 100.0
                momentum_weight = parsed_blend["momentum"] / 100.0
                horizon_weights = parsed_horizons
        except (KeyError, TypeError, ValueError, OverflowError):
            # Invalid profiles never affect scoring; retain the fixed baseline.
            pass
    values = {}
    raw_values = {}
    rows = {}
    missing = []
    fallbacks = []
    trend_fallbacks = []
    signal_quality_fallbacks = []
    structure_fallbacks = []
    consensus_weights = {}

    for key in usa_weights:
        item = snapshot.get(key)
        if not isinstance(item, dict):
            scoring_item = item
        else:
            scoring_item = dict(item)
            if key in USA_SLOW_CONTEXT_ETF_KEYS:
                # IEF/UUP are low-frequency macro context. Use completed trend
                # only; never replay a cached minute-momentum value.
                scoring_item["source_frequency"] = "5m"

        session_value = (
            scoring_item.get("session")
            if isinstance(scoring_item, dict) else None
        ) or snapshot.get("session") or ""
        session = str(session_value).upper()
        day_core_input = session == "DAY" and key in {"QQQ", "SOXX"}
        if day_core_input and isinstance(scoring_item, dict):
            current_trend_score = _snapshot_trend_score(scoring_item)
            day_anchor = item.get("usa_day_anchor_trend")
            if (
                current_trend_score is None
                and isinstance(day_anchor, dict)
                and bool(day_anchor.get("ready"))
                and _number(day_anchor.get("trend_score"), None) is not None
            ):
                scoring_item["trend"] = dict(day_anchor)
                scoring_item["trend_score"] = day_anchor.get("trend_score")
                scoring_item["trend_direction"] = day_anchor.get("trend_direction")
                scoring_item["trend_history_bars"] = day_anchor.get(
                    "five_minute_bars"
                )
                scoring_item["trend_source_basis"] = (
                    "PREVIOUS_REGULAR_TREND_DURING_DAY_WARMUP"
                )
                trend_fallbacks.append(
                    f"{key}: DAY 추세 준비 중 — 직전 REGULAR 완료 5분봉 추세 + 현재 DAY 모멘텀 사용"
                )

        trend_quality_factor = 1.0
        trend_quality_r2 = None
        if key in USA_SUPPORT_ETF_KEYS and isinstance(item, dict):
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
                if key in USA_SLOW_CONTEXT_ETF_KEYS:
                    scoring_item["source_frequency"] = "5m"

        if apply_core_support_policy and key in USA_SLOW_CONTEXT_ETF_KEYS and isinstance(scoring_item, dict):
            # Slow macro trend age is measured independently of the latest
            # quote. Use the older timestamp so a recent price cannot make an
            # hours-old IEF/UUP trend look fresh.
            quote_age = _snapshot_age(scoring_item, now_value)
            trend_age = _number(
                item.get("usa_support_trend_age_sec"), None
            ) if isinstance(item, dict) else None
            known_ages = [
                value for value in (quote_age, trend_age)
                if value is not None
            ]
            if known_ages:
                scoring_item["age_sec"] = max(known_ages)

        source_frequency = (
            str(scoring_item.get("source_frequency") or "").lower().strip()
            if isinstance(scoring_item, dict) else ""
        )
        max_age_sec = None
        enforce_freshness = False
        if apply_core_support_policy and key in USA_CORE_ETF_KEYS:
            max_age_sec = (
                USA_CORE_ETF_MAX_AGE_5M_SEC
                if source_frequency == "5m"
                else USA_CORE_ETF_MAX_AGE_1M_SEC
            )
            enforce_freshness = True
        elif apply_core_support_policy and key in USA_SUPPORT_ETF_MAX_AGE_SEC:
            max_age_sec = USA_SUPPORT_ETF_MAX_AGE_SEC[key]
            enforce_freshness = True
        elif not apply_core_support_policy and key == "VIXY":
            # Preserve the previous U.S. macro reference contract inside KOR.
            max_age_sec = 600.0
            enforce_freshness = True

        # VIXY candle freshness must use the actual market-bar timestamp,
        # never the database receive time. Other factors use their normalized
        # completed-candle age from _snapshot_age.
        if key == "VIXY" and isinstance(scoring_item, dict):
            vixy_bar_ts = _number(scoring_item.get("timestamp"))
            scoring_item["age_sec"] = (
                max(0.0, float(now_value) - vixy_bar_ts)
                if vixy_bar_ts is not None else None
            )
        signal, row, reason = _factor_signal(
            key,
            scoring_item,
            now_ts=now_value,
            max_age_sec=max_age_sec,
            enforce_freshness=enforce_freshness,
            inverse=key in _INVERSE_FACTORS,
            allow_trend_only=True,
            # Every directional ETF can use its latest confirmed 1m momentum
            # while its completed trend is unavailable. The fixed 40% momentum
            # share remains the only contribution; IEF/UUP stay trend-only.
            allow_momentum_only=(key not in USA_SLOW_CONTEXT_ETF_KEYS or day_core_input),
            trend_quality_factor=trend_quality_factor,
            trend_quality_r2=trend_quality_r2,
            trend_weight=trend_weight,
            momentum_weight=momentum_weight,
            momentum_horizon_weights=horizon_weights,
        )
        # Keep no age/freshness fields in the USA score contract. Data age does
        # not block a score, reduce its value, or alter its consensus weight.
        row.pop("age_sec", None)
        row.pop("timestamp", None)
        row["trend_fit_quality_factor"] = trend_quality_factor
        if reason:
            row["reason"] = str(reason)

        nested_trend = (
            scoring_item.get("trend")
            if isinstance(scoring_item, dict) else None
        )
        if signal is not None:
            if require_hh_hl_lh_ll:
                structure_pattern = (
                    str(nested_trend.get("structure_pattern") or "").upper()
                    if isinstance(nested_trend, dict) else ""
                )
                if not structure_pattern and isinstance(scoring_item, dict):
                    structure_pattern = str(
                        scoring_item.get("structure_pattern") or ""
                    ).upper()
                if (
                    structure_pattern in {"", "MIXED"}
                    and isinstance(nested_trend, dict)
                ):
                    high_progression = _number(
                        nested_trend.get("high_progression"), None
                    )
                    low_progression = _number(
                        nested_trend.get("low_progression"), None
                    )
                    if high_progression is not None and low_progression is not None:
                        structure_pattern = _structure_pattern_from_progression(
                            high_progression, low_progression
                        )
                raw_price_signal = _number(row.get("raw_signal_score"), None)
                structure_market_direction = (
                    "BULLISH" if structure_pattern == "HH_HL"
                    else "BEARISH" if structure_pattern == "LH_LL"
                    else "NEUTRAL"
                )
                if key in _INVERSE_FACTORS:
                    structure_market_direction = (
                        "BEARISH" if structure_market_direction == "BULLISH"
                        else "BULLISH" if structure_market_direction == "BEARISH"
                        else "NEUTRAL"
                    )
                structure_matches = (
                    (structure_pattern == "HH_HL" and raw_price_signal is not None and raw_price_signal > 0.0)
                    or (structure_pattern == "LH_LL" and raw_price_signal is not None and raw_price_signal < 0.0)
                )
                row["structure_pattern"] = structure_pattern or "UNCONFIRMED"
                row["structure_method"] = (
                    str(nested_trend.get("structure_method") or "LEGACY_RANGE_BLOCKS")
                    if isinstance(nested_trend, dict) else "LEGACY_RANGE_BLOCKS"
                )
                if isinstance(nested_trend, dict):
                    row["structure_high_change_pct"] = nested_trend.get(
                        "structure_high_change_pct"
                    )
                    row["structure_low_change_pct"] = nested_trend.get(
                        "structure_low_change_pct"
                    )
                    row["structure_pivot_counts"] = nested_trend.get(
                        "structure_pivot_counts"
                    )
                row["structure_direction"] = (
                    "BULLISH" if structure_pattern == "HH_HL"
                    else "BEARISH" if structure_pattern == "LH_LL"
                    else "NEUTRAL"
                )
                row["structure_market_direction"] = structure_market_direction
                if key in USA_STRUCTURE_REQUIRED_ETF_KEYS:
                    row["structure_gate"] = "PASS" if structure_matches else "WAIT"
                    if not structure_matches:
                        blocked_score = (
                            raw_price_signal
                            if raw_price_signal is not None else signal * 100.0
                        )
                        row["structure_blocked_score"] = round(blocked_score, 2)
                        high_delta = row.get("structure_high_change_pct")
                        low_delta = row.get("structure_low_change_pct")
                        pivot_counts = row.get("structure_pivot_counts")
                        detail_parts = []
                        if high_delta is not None:
                            detail_parts.append(f"고점 Δ={float(high_delta):+.2f}%")
                        if low_delta is not None:
                            detail_parts.append(f"저점 Δ={float(low_delta):+.2f}%")
                        if isinstance(pivot_counts, dict):
                            detail_parts.append(
                                f"피벗 H/L={pivot_counts.get('high', 0)}/"
                                f"{pivot_counts.get('low', 0)}"
                            )
                        detail_parts.append(
                            f"원시신호={raw_price_signal:+.1f}"
                            if raw_price_signal is not None else "원시신호=N/A"
                        )
                        structure_fallbacks.append(
                            f"{key}: 구조={structure_pattern or 'UNCONFIRMED'} "
                            f"({'; '.join(detail_parts)})"
                        )
                        signal = 0.0
                else:
                    # Supporting ETFs still contribute; sparse regression R²
                    # discounts their confidence weight without deleting their score.
                    row["structure_gate"] = "NOT_REQUIRED"

            if (
                key in USA_SUPPORT_ETF_KEYS
                and key not in USA_SLOW_CONTEXT_ETF_KEYS
                and isinstance(nested_trend, dict)
                and str(nested_trend.get("basis") or "").upper()
                == "SUPPORT_SPARSE_5M_REGRESSION"
                and bool(nested_trend.get("ready"))
                and row.get("trend_quality_factor", 1.0) > 0.0
            ):
                trend_fallbacks.append(f"{key}: 실측 희소 5m 회귀 추세")
            raw_values[key] = signal
            values[key] = signal
            row["raw_score"] = round(signal * 100.0, 2)
            row["effective_score"] = row["raw_score"]
            row["score"] = row["raw_score"]
            signal_quality_factor = max(
                0.0,
                min(1.0, _number(row.get("signal_quality_factor"), 1.0) or 0.0),
            )
            consensus_weights[key] = (
                float(usa_weights[key]) * signal_quality_factor
            )
            if signal_quality_factor < 0.9999 and key not in USA_SLOW_CONTEXT_ETF_KEYS:
                r2 = row.get("trend_quality_r2")
                r2_label = f"R²={r2:.2f}" if r2 is not None else "R²=N/A"
                signal_quality_fallbacks.append(
                    f"{key} {r2_label} → 추세 {row['trend_quality_factor'] * 100:.0f}% / "
                    f"종합신호 {signal_quality_factor * 100:.0f}%"
                )
            if row.get("momentum_fallback") == "TREND_ONLY":
                if key not in USA_SLOW_CONTEXT_ETF_KEYS:
                    fallbacks.append(f"{key}: 모멘텀 미수신, 추세 점수만 사용")
            elif row.get("momentum_fallback") == "MOMENTUM_ONLY":
                if day_core_input:
                    trend_fallbacks.append(
                        f"{key}: DAY 초기 추세 미확정 — 실측 완료 1분 모멘텀 {momentum_weight * 100:.0f}%만 사용"
                    )
                else:
                    fallbacks.append(
                        f"{key}: 추세 대기, 최신 확인 모멘텀 {momentum_weight * 100:.0f}%만 사용"
                    )
        else:
            missing.append(f"{key} ({reason})")
            row["raw_score"] = None
            row["effective_score"] = None
            row["score"] = None
            consensus_weights[key] = 0.0
        rows[key] = row

    if not apply_core_support_policy:
        # The KOR composite keeps its original fixed six-ETF reference weights
        # and PARTIAL semantics. The new core/support contract is USA-only.
        missing_weight_keys = [key for key in usa_weights if key not in values]
        missing_weight_total = sum(
            float(usa_weights.get(key, 0.0)) for key in missing_weight_keys
        )
        vixy_excluded = "VIXY" in missing_weight_keys
        if missing_weight_keys and values:
            priority_targets = ("QQQ", "SOXX", "VIXY", "IEF", "USO", "UUP")
            transfer_target = next(
                (key for key in priority_targets if key in values), None
            )
            if transfer_target is not None:
                usa_weights[transfer_target] = (
                    float(usa_weights.get(transfer_target, 0.0))
                    + missing_weight_total
                )
            for key in missing_weight_keys:
                usa_weights[key] = 0.0
            consensus_weights = {
                key: (
                    float(usa_weights.get(key, 0.0))
                    * max(0.0, min(
                        1.0,
                        _number(
                            rows.get(key, {}).get("signal_quality_factor"), 1.0
                        ) or 0.0,
                    ))
                    if key in values else 0.0
                )
                for key in usa_weights
            }

        primary_missing = [] if values else ["유효한 USA ETF 입력"]
        component_scores = {
            key: round(raw_values[key] * 100.0, 2) if key in raw_values else None
            for key in usa_weights
        }
        effective_factor_weights = {
            key: round(consensus_weights.get(key, 0.0), 2)
            for key in usa_weights
        }
        extra = {
            "fast_timing_signal": _usa_fast_timing_signal(
                snapshot, now_ts=now_value
            ),
            "adaptive_profile_used": adaptive_used,
            "structure_required": bool(require_hh_hl_lh_ll),
            "structure_required_etfs": sorted(USA_STRUCTURE_REQUIRED_ETF_KEYS),
            "structure_optional_etfs": [
                key for key in usa_weights
                if key not in USA_STRUCTURE_REQUIRED_ETF_KEYS
            ],
            "structure_fallbacks": list(structure_fallbacks),
            "adaptive_profile": {
                "etf_weights": dict(usa_weights),
                "trend_momentum_weights": {
                    "trend": round(trend_weight * 100.0, 2),
                    "momentum": round(momentum_weight * 100.0, 2),
                },
                "momentum_horizon_weights": dict(horizon_weights),
            },
            "source_errors": dict(snapshot.get("errors") or {}),
            "momentum_fallbacks": fallbacks,
            "trend_fallbacks": trend_fallbacks,
            "signal_quality_fallbacks": signal_quality_fallbacks,
            "effective_factor_weights": effective_factor_weights,
            "component_values": {
                key: raw_values.get(key) for key in usa_weights
            },
            "unrounded_effective_factor_weights": dict(consensus_weights),
        }
        data_key = _data_key(*(snapshot.get(key) for key in usa_weights))
        if primary_missing:
            required_missing = [
                "유효한 ETF 입력 없음: " + ", ".join(primary_missing)
            ]
            return _missing_result(
                "USA",
                "USA 유효 ETF 입력 부족: "
                + "; ".join(required_missing)
                + (" | " + "; ".join(missing) if missing else ""),
                weights=usa_weights,
                component_scores=component_scores,
                factor_rows=rows,
                missing=missing + required_missing,
                extra=extra,
            )
        if (
            len(values) < len(usa_weights)
            or fallbacks or trend_fallbacks or structure_fallbacks
        ):
            reasons = []
            if missing:
                reasons.append("미수신 입력: " + "; ".join(missing))
                reasons.append(
                    "결측 ETF 비중 재배분 순서=QQQ→SOXX→VIXY→IEF→USO→UUP"
                )
            if vixy_excluded:
                reasons.append("VIXY 제외 — 캔들 신선도 기준 미충족 또는 데이터 없음")
            if fallbacks:
                reasons.append(
                    "모멘텀 입력 부족은 추세 점수만 사용: " + ", ".join(fallbacks)
                )
            if trend_fallbacks:
                reasons.append(
                    "희소 데이터 보완 추세: " + ", ".join(trend_fallbacks)
                )
            if structure_fallbacks:
                reasons.append(
                    "시장 구조 확인 대기: " + ", ".join(structure_fallbacks)
                )
            if signal_quality_fallbacks:
                reasons.append(
                    "희소 회귀 적합도에 따라 추세·합의 가중치 감쇠: "
                    + ", ".join(signal_quality_fallbacks)
                )
            return _partial_result(
                "USA", values, usa_weights, component_rows=rows,
                data_key=data_key,
                reason="USA 6개 ETF 부분 점수 | " + " | ".join(reasons),
                missing=missing + fallbacks + trend_fallbacks + structure_fallbacks,
                extra=extra, consensus_values=raw_values,
                consensus_weights=consensus_weights, component_values=raw_values,
            )
        return _ready_result(
            "USA", values, usa_weights, component_rows=rows,
            data_key=data_key,
            reason=(
                f"공통 예측 계산: 완료봉 추세 {trend_weight * 100:.0f}% + "
                f"1m/5m/15m 모멘텀 {momentum_weight * 100:.0f}%; "
                + " · ".join(
                    f"{key} {usa_weights[key]:.0f}%" for key in usa_weights
                )
            ),
            extra=extra, consensus_values=raw_values,
            consensus_weights=consensus_weights, component_values=raw_values,
        )

    missing_weight_keys = [key for key in usa_weights if key not in values]
    core_missing = [key for key in USA_CORE_ETF_KEYS if key not in values]
    optional_missing = [
        key for key in USA_SUPPORT_ETF_KEYS if key not in values
    ]
    core_directions = {
        key: (
            "BULLISH" if values[key] > 0.0
            else "BEARISH" if values[key] < 0.0
            else "NEUTRAL"
        )
        for key in USA_CORE_ETF_KEYS if key in values
    }
    core_aligned = (
        not core_missing
        and len(core_directions) == len(USA_CORE_ETF_KEYS)
        and len(set(core_directions.values())) == 1
        and next(iter(core_directions.values())) in {"BULLISH", "BEARISH"}
    )
    core_direction = (
        next(iter(core_directions.values())) if core_aligned else "WAIT"
    )

    # Keep the fixed relative mix among valid inputs, then renormalize it to
    # 100%. Core QQQ/SOXX retain their full configured authority; sparse quality
    # discounts apply only to optional supporting factors.
    available_weights = {}
    for key in usa_weights:
        if key not in values:
            available_weights[key] = 0.0
            continue
        row = rows.get(key) if isinstance(rows.get(key), dict) else {}
        quality = (
            1.0 if key in USA_CORE_ETF_KEYS
            else max(0.0, min(
                1.0, _number(row.get("signal_quality_factor"), 1.0) or 0.0
            ))
        )
        available_weights[key] = float(usa_weights[key]) * quality

    available_weight_total = sum(available_weights.values())
    if available_weight_total > 0.0:
        normalized_weights = {
            key: round(weight / available_weight_total * 100.0, 6)
            for key, weight in available_weights.items()
        }
        residual = round(100.0 - sum(normalized_weights.values()), 6)
        if residual:
            target = max(normalized_weights, key=normalized_weights.get)
            normalized_weights[target] = round(
                normalized_weights[target] + residual, 6
            )
    else:
        normalized_weights = {key: 0.0 for key in usa_weights}

    complete_values = {
        key: _clamp(values.get(key, 0.0))
        for key in usa_weights
    }
    component_scores = {
        key: round(raw_values[key] * 100.0, 2) if key in raw_values else None
        for key in usa_weights
    }
    effective_factor_weights = {
        key: round(normalized_weights.get(key, 0.0), 2)
        for key in usa_weights
    }
    optional_exclusion_reasons = {
        key: str(
            (rows.get(key) or {}).get("reason")
            or "점수 계산 입력 부족"
        )
        for key in optional_missing
    }
    optional_warning_items = [
        f"{key} 제외({optional_exclusion_reasons[key]})"
        for key in optional_missing
    ]
    optional_warning_items.extend(fallbacks)
    optional_warning_items.extend(trend_fallbacks)
    optional_warning_items.extend(signal_quality_fallbacks)

    extra = {
        "fast_timing_signal": _usa_fast_timing_signal(snapshot, now_ts=now_value),
        "adaptive_profile_used": adaptive_used,
        "structure_required": bool(require_hh_hl_lh_ll),
        "structure_required_etfs": sorted(USA_STRUCTURE_REQUIRED_ETF_KEYS),
        "structure_optional_etfs": [
            key for key in usa_weights if key not in USA_STRUCTURE_REQUIRED_ETF_KEYS
        ],
        "structure_fallbacks": list(structure_fallbacks),
        "adaptive_profile": {
            "etf_weights": dict(usa_weights),
            "trend_momentum_weights": {
                "trend": round(trend_weight * 100.0, 2),
                "momentum": round(momentum_weight * 100.0, 2),
            },
            "momentum_horizon_weights": dict(horizon_weights),
        },
        "source_errors": dict(snapshot.get("errors") or {}),
        "momentum_fallbacks": fallbacks,
        "trend_fallbacks": trend_fallbacks,
        "signal_quality_fallbacks": signal_quality_fallbacks,
        "effective_factor_weights": effective_factor_weights,
        "unrounded_effective_factor_weights": dict(normalized_weights),
        "component_values": {
            key: raw_values.get(key) for key in usa_weights
        },
        "core_etf_keys": sorted(USA_CORE_ETF_KEYS),
        "core_etf_ready": bool(not core_missing),
        "core_etf_aligned": bool(core_aligned),
        "core_etf_direction": core_direction,
        "core_etf_directions": dict(core_directions),
        "core_etf_missing": list(core_missing),
        "support_etf_excluded": list(optional_missing),
        "support_etf_exclusion_reasons": optional_exclusion_reasons,
        "support_etf_weights_rebalanced": bool(optional_missing),
        "valid_etf_inputs": sorted(values),
    }
    data_key = _data_key(*(snapshot.get(key) for key in usa_weights))

    if core_missing:
        required_missing = [
            f"핵심 ETF {key} 입력 누락·지연 또는 계산 불가"
            for key in core_missing
        ]
        return _missing_result(
            "USA",
            "USA 핵심 QQQ/SOXX 자료가 유효하지 않아 방향 확인 보류: "
            + ", ".join(required_missing),
            weights=normalized_weights,
            component_scores=component_scores,
            factor_rows=rows,
            missing=missing + required_missing,
            extra=extra,
            data_key=data_key,
        )

    if not core_aligned:
        conflict_reason = (
            "핵심 QQQ/SOXX 방향 불일치 — 두 종목이 같은 방향으로 확인될 때까지 대기"
            f" (QQQ={core_directions.get('QQQ', 'N/A')}, "
            f"SOXX={core_directions.get('SOXX', 'N/A')})"
        )
        return _partial_result(
            "USA",
            complete_values,
            normalized_weights,
            component_rows=rows,
            data_key=data_key,
            reason=conflict_reason,
            missing=missing + [conflict_reason] + optional_warning_items,
            extra=extra,
            consensus_values=complete_values,
            consensus_weights=normalized_weights,
            component_values=raw_values,
        )

    if available_weight_total <= 0.0:
        return _missing_result(
            "USA",
            "USA 핵심 ETF 점수 가중치가 유효하지 않아 방향 확인 보류",
            weights=normalized_weights,
            component_scores=component_scores,
            factor_rows=rows,
            missing=missing + ["유효 가중치 없음"],
            extra=extra,
            data_key=data_key,
        )

    reason_parts = [
        f"핵심 QQQ/SOXX 방향 일치({core_direction})",
        f"유효 ETF {len(values)}/6종 가중치 재계산",
        f"완료봉 추세 {trend_weight * 100:.0f}% + "
        f"확인된 1m/5m/15m 모멘텀 {momentum_weight * 100:.0f}%",
    ]
    if optional_warning_items:
        reason_parts.append(
            "보조 ETF/일부 구성요소 제외·보완: "
            + " · ".join(optional_warning_items)
        )
    result = _ready_result(
        "USA",
        complete_values,
        normalized_weights,
        component_rows=rows,
        data_key=data_key,
        reason="; ".join(reason_parts),
        extra=extra,
        consensus_values=complete_values,
        consensus_weights=normalized_weights,
        component_values=raw_values,
    )
    # READY means the two required core ETFs are fresh and directionally
    # aligned. Optional ETF exclusions remain visible as diagnostic warnings.
    result["missing"] = list(optional_warning_items)
    result["component_scores"] = dict(component_scores)
    return result

def score_market_forecast(market, snapshot, now_ts=None):
    """Public single scoring entry point; market modules only select input shape."""
    market_code = str(market or "").upper().strip()
    if market_code == "KOR":
        return score_kor_decision(snapshot, now_ts=now_ts)
    if market_code == "USA":
        # Match the 12.07.01 live scoring contract: completed-bar trend and
        # confirmed momentum determine each ETF score. Swing structure remains
        # diagnostic only and must not zero the QQQ/SOXX contribution.
        return score_usa_decision(snapshot, now_ts=now_ts)
    raise ValueError("market must be 'KOR' or 'USA'")