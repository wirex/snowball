"""Shared KOR/USA pattern engine (official direction engine, 12.19.01).

This module is intentionally pure: it reads completed OHLC bars and returns
a candidate plus coordinator state. It never calls a broker, mutates live
strategy state, sends notifications, or authorizes orders.
"""
from __future__ import annotations

import math

VERSION = "12.19.04"
ENGINE_ID = "COMMON_PATTERN_ENGINE_V1"

PROFILES = {
    "KOR": {
        "symbol": "069500",
        "pivot_reversal_pct": 0.18,
        "pivot_change_pct": 0.15,
        "window_bias_pct": 0.40,
        "bar_max_age_sec": 180.0,
        "min_signal_gap_sec": 180.0,
        "rapid_min_gap_sec": 180.0,
        "rapid_thresholds": ((1, 0.46), (2, 0.63), (3, 0.80)),
        "rapid_followthrough_pct": 0.10,
    },
    "USA": {
        "symbol": "SOXL",
        "pivot_reversal_pct": 0.25,
        "pivot_change_pct": 0.20,
        "window_bias_pct": 0.40,
        "bar_max_age_sec": 180.0,
        "min_signal_gap_sec": 180.0,
        "rapid_min_gap_sec": 60.0,
        "rapid_thresholds": ((1, 1.00), (2, 1.25), (3, 1.50)),
    },
}

PRIORITY = {
    "RAPID_MOVE": 100,
    "CLASSIC_PATTERN": 80,
    "PIVOT_STRUCTURE": 70,
    "TREND_30M": 50,
    "COUNTERTREND_15M": 40,
}


def _number(value, default=None):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def _clean_bars(bars, now_ts=None, bar_seconds=60.0):
    selected = {}
    for raw in list(bars or []):
        if not isinstance(raw, dict):
            continue
        stamp = _number(raw.get("timestamp"))
        close = _number(raw.get("close"))
        open_price = _number(raw.get("open"), close)
        high = _number(raw.get("high"), close)
        low = _number(raw.get("low"), close)
        volume = _number(raw.get("volume"), 0.0)
        if (
            stamp is None or stamp <= 0 or close is None or close <= 0
            or open_price is None or high is None or low is None
            or min(open_price, high, low) <= 0
            or high < max(open_price, close) or low > min(open_price, close)
            or high < low
        ):
            continue
        # KIS timestamps denote the beginning of a one-minute candle.
        if now_ts is not None and stamp + float(bar_seconds) > float(now_ts) + 1e-6:
            continue
        selected[int(stamp)] = {
            "timestamp": float(int(stamp)),
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": max(0.0, volume or 0.0),
        }
    return [selected[key] for key in sorted(selected)]


def _aggregate_5m(bars):
    buckets = {}
    for bar in bars:
        stamp = int(bar["timestamp"])
        bucket = (stamp // 300) * 300
        buckets.setdefault(bucket, []).append(bar)
    result = []
    for bucket, rows in sorted(buckets.items()):
        rows = sorted(rows, key=lambda item: item["timestamp"])
        expected = [bucket + offset * 60 for offset in range(5)]
        if [int(item["timestamp"]) for item in rows] != expected:
            continue
        result.append({
            "timestamp": float(bucket),
            "open": rows[0]["open"],
            "high": max(item["high"] for item in rows),
            "low": min(item["low"] for item in rows),
            "close": rows[-1]["close"],
            "volume": sum(item["volume"] for item in rows),
        })
    return result


def _aggregate_10m(bars):
    """Build complete 10-minute candles from contiguous completed 1m bars."""
    buckets = {}
    for bar in bars:
        stamp = int(bar["timestamp"])
        bucket = (stamp // 600) * 600
        buckets.setdefault(bucket, []).append(bar)
    result = []
    for bucket, rows in sorted(buckets.items()):
        rows = sorted(rows, key=lambda item: item["timestamp"])
        expected = [bucket + offset * 60 for offset in range(10)]
        if [int(item["timestamp"]) for item in rows] != expected:
            continue
        result.append({
            "timestamp": float(bucket),
            "open": rows[0]["open"],
            "high": max(item["high"] for item in rows),
            "low": min(item["low"] for item in rows),
            "close": rows[-1]["close"],
            "volume": sum(item["volume"] for item in rows),
        })
    return result


def _trend_10m(bars, now_ts=None):
    """Classify the 100-minute completed 10m structure, ignoring small pullbacks."""
    rows = _aggregate_10m(bars)[-10:]
    if len(rows) < 10:
        return {
            "pattern_id": "TREND_10M",
            "priority": 90,
            "valid": False,
            "direction": "WAIT",
            "reason": f"완료 10분봉 부족({len(rows)}/10; 100분 구조 대기)",
            "completed_10m_bars": len(rows),
        }
    latest_ts = rows[-1]["timestamp"]
    age = float(now_ts) - (latest_ts + 600.0) if now_ts is not None else 0.0
    if age > 900.0:
        return {
            "pattern_id": "TREND_10M",
            "priority": 90,
            "valid": False,
            "direction": "WAIT",
            "reason": f"최신 완료 10분봉 지연({age:.0f}s)",
            "completed_10m_bars": len(rows),
            "latest_10m_timestamp": latest_ts,
        }
    prior, recent = rows[:5], rows[5:]
    change_pct = (rows[-1]["close"] / rows[0]["close"] - 1.0) * 100.0
    prior_high = max(bar["high"] for bar in prior)
    recent_high = max(bar["high"] for bar in recent)
    prior_low = min(bar["low"] for bar in prior)
    recent_low = min(bar["low"] for bar in recent)
    rising_structure = recent_high > prior_high and recent_low > prior_low
    falling_structure = recent_high < prior_high and recent_low < prior_low
    if change_pct >= 0.30 and rising_structure:
        direction, reason = "BULLISH", "최근 100분 10분봉 고점·저점 상승 구조"
    elif change_pct <= -0.30 and falling_structure:
        direction, reason = "BEARISH", "최근 100분 10분봉 고점·저점 하락 구조"
    else:
        direction, reason = "WAIT", "최근 100분 10분봉 구조 전환 미확인"
    return {
        "pattern_id": "TREND_10M",
        "priority": 90,
        "valid": True,
        "direction": direction,
        "reason": f"{reason} (순변화 {change_pct:+.2f}%; 중간 눌림은 구조 전환 전까지 무시)",
        "change_100m_pct": change_pct,
        "rising_structure": rising_structure,
        "falling_structure": falling_structure,
        "prior_range_high": prior_high,
        "prior_range_low": prior_low,
        "latest_10m_timestamp": latest_ts,
        "current_price": rows[-1]["close"],
        "completed_10m_bars": len(rows),
    }


def _confirmed_pivots(bars, reversal_pct):
    """Fractal pivots: three completed bars left, two completed bars right."""
    highs, lows = [], []
    left, right = 3, 2
    reversal = max(0.0, float(reversal_pct)) / 100.0
    for index in range(left, len(bars) - right):
        row = bars[index]
        before = bars[index-left:index]
        after = bars[index+1:index+right+1]
        high_neighbors = before + after
        low_neighbors = high_neighbors
        is_high = (
            all(row["high"] >= item["high"] for item in high_neighbors)
            and any(row["high"] > item["high"] for item in before)
            and any(row["high"] > item["high"] for item in after)
        )
        is_low = (
            all(row["low"] <= item["low"] for item in low_neighbors)
            and any(row["low"] < item["low"] for item in before)
            and any(row["low"] < item["low"] for item in after)
        )
        if is_high:
            retreat = (row["high"] - min(item["close"] for item in after)) / row["high"]
            if retreat + 1e-12 >= reversal:
                highs.append({"index": index, "timestamp": row["timestamp"], "price": row["high"]})
        if is_low:
            rebound = (max(item["close"] for item in after) - row["low"]) / row["low"]
            if rebound + 1e-12 >= reversal:
                lows.append({"index": index, "timestamp": row["timestamp"], "price": row["low"]})
    return highs, lows


def _sequence_direction(points, threshold_pct):
    if len(points) < 3:
        return "WAIT"
    prices = [float(item["price"]) for item in points[-3:]]
    changes = [right / left - 1.0 for left, right in zip(prices, prices[1:]) if left > 0]
    if not changes:
        return "WAIT"
    required = max(1, math.ceil(len(changes) * 0.60))
    rising = sum(value > 0 for value in changes)
    falling = sum(value < 0 for value in changes)
    net_pct = (prices[-1] / prices[0] - 1.0) * 100.0
    if net_pct >= threshold_pct and rising >= required:
        return "BULLISH"
    if net_pct <= -threshold_pct and falling >= required:
        return "BEARISH"
    return "WAIT"


def _pivot_structure(bars, profile):
    window = bars[-100:]
    if len(window) < 100:
        return {
            "pattern_id": "PIVOT_STRUCTURE",
            "valid": False,
            "direction": "WAIT",
            "trend_bias": "WAIT",
            "reason": f"100분 피봇 분석 봉 부족({len(window)}/100)",
        }
    highs, lows = _confirmed_pivots(window, profile["pivot_reversal_pct"])
    high_trend = _sequence_direction(highs, profile["pivot_change_pct"])
    low_trend = _sequence_direction(lows, profile["pivot_change_pct"])
    net_pct = (window[-1]["close"] / window[0]["close"] - 1.0) * 100.0
    # Endpoint return is diagnostic only. A positive/negative net move can be
    # caused by a single rebound and must not override the confirmed swing sequence.
    net_bias = (
        "BULLISH" if net_pct >= profile["window_bias_pct"]
        else "BEARISH" if net_pct <= -profile["window_bias_pct"]
        else "WAIT"
    )
    if high_trend == low_trend and high_trend in {"BULLISH", "BEARISH"}:
        direction = high_trend
        bias = high_trend
        reason = (
            f"최근 100분 확정 고점·저점 순서 {direction} "
            f"(순변화 {net_pct:+.2f}%, 참고 {net_bias})"
        )
    else:
        direction = "WAIT"
        bias = "WAIT"
        reason = (
            f"최근 100분 고점/저점 구조 미합의 "
            f"(high={high_trend}, low={low_trend}, 순변화={net_pct:+.2f}%)"
        )
    return {
        "pattern_id": "PIVOT_STRUCTURE",
        "priority": PRIORITY["PIVOT_STRUCTURE"],
        "valid": True,
        "direction": direction,
        "trend_bias": bias,
        "high_trend": high_trend,
        "low_trend": low_trend,
        "net_100m_pct": net_pct,
        "net_return_bias": net_bias,
        "high_pivots": highs[-3:],
        "low_pivots": lows[-3:],
        "reason": reason,
    }


def _classic_pattern(bars):
    window = bars[-120:]
    if len(window) < 30:
        return {"pattern_id": "CLASSIC_PATTERN", "priority": 80, "valid": False, "direction": "WAIT", "reason": "고전 패턴 분석 봉 부족"}
    highs, lows = _confirmed_pivots(window, 0.10)
    close = window[-1]["close"]
    result = {
        "pattern_id": "CLASSIC_PATTERN",
        "priority": PRIORITY["CLASSIC_PATTERN"],
        "valid": True,
        "direction": "WAIT",
        "formation": "NONE",
        "reason": "확정 돌파 패턴 없음",
    }
    if len(highs) >= 2:
        pair = highs[-2:]
        neck = [item["price"] for item in lows if pair[0]["index"] < item["index"] < pair[1]["index"]]
        similar = abs(pair[1]["price"] - pair[0]["price"]) / max(pair[0]["price"], pair[1]["price"]) <= 0.003
        if similar and neck and close < min(neck) * 0.9995:
            result.update(direction="BEARISH", formation="DOUBLE_TOP", reason="쌍봉 넥라인 종가 하향 이탈")
    if len(lows) >= 2:
        pair = lows[-2:]
        neck = [item["price"] for item in highs if pair[0]["index"] < item["index"] < pair[1]["index"]]
        similar = abs(pair[1]["price"] - pair[0]["price"]) / max(pair[0]["price"], pair[1]["price"]) <= 0.003
        if similar and neck and close > max(neck) * 1.0005:
            result.update(direction="BULLISH", formation="DOUBLE_BOTTOM", reason="쌍바닥 넥라인 종가 상향 돌파")
    if result["direction"] == "WAIT" and len(highs) >= 3 and len(lows) >= 3:
        hs, ls = highs[-3:], lows[-3:]
        high_change = (hs[-1]["price"] / hs[0]["price"] - 1.0) * 100.0
        low_change = (ls[-1]["price"] / ls[0]["price"] - 1.0) * 100.0
        high_flat, low_flat = abs(high_change) <= 0.20, abs(low_change) <= 0.20
        if high_flat and low_change >= 0.20 and close > sum(p["price"] for p in hs) / 3.0 * 1.0005:
            result.update(direction="BULLISH", formation="ASCENDING_TRIANGLE", reason="상승삼각형 저항 돌파")
        elif low_flat and high_change <= -0.20 and close < sum(p["price"] for p in ls) / 3.0 * 0.9995:
            result.update(direction="BEARISH", formation="DESCENDING_TRIANGLE", reason="하락삼각형 지지 이탈")
        elif high_change <= -0.20 and low_change >= 0.20:
            if close > hs[-1]["price"] * 1.0005:
                result.update(direction="BULLISH", formation="SYMMETRICAL_TRIANGLE_UP", reason="대칭삼각형 상향 돌파")
            elif close < ls[-1]["price"] * 0.9995:
                result.update(direction="BEARISH", formation="SYMMETRICAL_TRIANGLE_DOWN", reason="대칭삼각형 하향 이탈")
    if result["direction"] == "WAIT" and len(window) >= 24:
        pole_pct = (window[-9]["close"] / window[-24]["close"] - 1.0) * 100.0
        pause = window[-8:]
        pause_drift = (pause[-1]["close"] / pause[0]["close"] - 1.0) * 100.0
        pause_high = max(item["high"] for item in pause)
        pause_low = min(item["low"] for item in pause)
        if pole_pct >= 1.0 and abs(pause_drift) <= 0.6 and close > pause_high:
            result.update(direction="BULLISH", formation="BULL_FLAG", reason="상승깃발 상단 돌파")
        elif pole_pct <= -1.0 and abs(pause_drift) <= 0.6 and close < pause_low:
            result.update(direction="BEARISH", formation="BEAR_FLAG", reason="하락깃발 하단 이탈")
    return result


def _trend_30m(bars_5m, profile, now_ts):
    rows = bars_5m[-12:]
    if len(rows) < 12:
        return {"pattern_id": "TREND_30M", "priority": 50, "valid": False, "direction": "WAIT", "reason": f"완료 5분봉 부족({len(rows)}/12)"}
    if now_ts is not None and now_ts - (rows[-1]["timestamp"] + 300.0) > 600.0:
        return {"pattern_id": "TREND_30M", "priority": 50, "valid": False, "direction": "WAIT", "reason": "최근 완료 5분봉 지연"}
    gaps = [rows[i]["timestamp"] - rows[i-1]["timestamp"] for i in range(1, len(rows))]
    if any(gap < 240.0 or gap > 600.0 for gap in gaps):
        return {"pattern_id": "TREND_30M", "priority": 50, "valid": False, "direction": "WAIT", "reason": "30분 추세 구간에 5분봉 공백"}
    closes = [item["close"] for item in rows[5:]]
    n = len(closes)
    x_mean = (n - 1) / 2.0
    y_mean = sum(closes) / n
    denominator = sum((x - x_mean) ** 2 for x in range(n))
    slope = sum((x - x_mean) * (value - y_mean) for x, value in enumerate(closes)) / denominator if denominator else 0.0
    slope_pct = slope * (n - 1) / y_mean * 100.0 if y_mean else 0.0
    direction = "BULLISH" if slope_pct >= 0.05 else "BEARISH" if slope_pct <= -0.05 else "WAIT"
    return {
        "pattern_id": "TREND_30M",
        "priority": PRIORITY["TREND_30M"],
        "valid": True,
        "direction": direction,
        "slope_30m_pct": slope_pct,
        "reason": f"30분 완료 5분봉 기울기 {slope_pct:+.3f}%",
    }


def _countertrend_15m(bars, now_ts, profile):
    window = bars[-15:]
    if len(window) < 10:
        return {"pattern_id": "COUNTERTREND_15M", "priority": 40, "valid": False, "direction": "WAIT", "reason": "15분 단기 봉 부족"}
    if now_ts is not None and now_ts - (window[-1]["timestamp"] + 60.0) > profile["bar_max_age_sec"]:
        return {"pattern_id": "COUNTERTREND_15M", "priority": 40, "valid": False, "direction": "WAIT", "reason": "15분 단기 봉 지연"}
    gaps = [window[i]["timestamp"] - window[i-1]["timestamp"] for i in range(1, len(window))]
    if any(gap < 30.0 or gap > 150.0 for gap in gaps):
        return {"pattern_id": "COUNTERTREND_15M", "priority": 40, "valid": False, "direction": "WAIT", "reason": "15분 단기 구간에 분봉 공백"}
    change_pct = (window[-1]["close"] / window[0]["close"] - 1.0) * 100.0
    direction = "BULLISH" if change_pct >= 0.25 else "BEARISH" if change_pct <= -0.25 else "WAIT"
    return {
        "pattern_id": "COUNTERTREND_15M",
        "priority": PRIORITY["COUNTERTREND_15M"],
        "valid": True,
        "direction": direction,
        "change_15m_pct": change_pct,
        "reason": f"15분 단기 변화 {change_pct:+.2f}% (관찰 전용)",
    }


def _rapid_move(bars, now_ts, profile):
    followthrough_threshold = _number(
        profile.get("rapid_followthrough_pct"), 0.0
    ) or 0.0
    if followthrough_threshold > 0.0:
        # KOR 069500 rapid candidates use a stricter two-step confirmation:
        # the shock bar must cross its calibrated threshold, then the next
        # completed minute must continue in the same direction.
        if len(bars) < 5:
            return {
                "pattern_id": "RAPID_MOVE", "priority": 100, "valid": False,
                "confirmed": False, "direction": "WAIT",
                "reason": f"급등락/후속 확인 완료봉 부족({len(bars)}/5)",
            }
        recent = bars[-5:]
        gaps = [
            recent[i]["timestamp"] - recent[i - 1]["timestamp"]
            for i in range(1, 5)
        ]
        if any(gap <= 0 or gap > 90.0 for gap in gaps):
            return {
                "pattern_id": "RAPID_MOVE", "priority": 100, "valid": False,
                "confirmed": False, "direction": "WAIT",
                "reason": "급등락 후속 확인 분봉 공백",
            }
        age = (
            now_ts - (recent[-1]["timestamp"] + 60.0)
            if now_ts is not None else 0.0
        )
        if age > profile["bar_max_age_sec"]:
            return {
                "pattern_id": "RAPID_MOVE", "priority": 100, "valid": False,
                "confirmed": False, "direction": "WAIT",
                "reason": f"급등락 후속 완료봉 지연({age:.0f}s)",
            }
        impulse_bars = recent[:-1]
        closes = [item["close"] for item in impulse_bars]
        moves = {
            1: (closes[-1] / closes[-2] - 1.0) * 100.0,
            2: (closes[-1] / closes[-3] - 1.0) * 100.0,
            3: (closes[-1] / closes[-4] - 1.0) * 100.0,
        }
        thresholds = dict(profile["rapid_thresholds"])
        up = [
            (minutes, value, thresholds[minutes])
            for minutes, value in moves.items()
            if value >= thresholds[minutes]
        ]
        down = [
            (minutes, value, thresholds[minutes])
            for minutes, value in moves.items()
            if value <= -thresholds[minutes]
        ]
        if up and down:
            return {
                "pattern_id": "RAPID_MOVE", "priority": 100, "valid": True,
                "confirmed": False, "direction": "WAIT",
                "reason": "1~3분 급등·급락이 동시 충족되어 방향 보류",
                "moves": moves,
            }
        hits = down or up
        if not hits:
            return {
                "pattern_id": "RAPID_MOVE", "priority": 100, "valid": True,
                "confirmed": False, "direction": "WAIT",
                "reason": "KOR 급등락 보정 기준 미도달",
                "moves": moves,
            }
        minutes, value, threshold = hits[0]
        direction = "BEARISH" if down else "BULLISH"
        followthrough_pct = (
            (recent[-1]["close"] / impulse_bars[-1]["close"] - 1.0) * 100.0
        )
        aligned_followthrough = (
            followthrough_pct if direction == "BULLISH" else -followthrough_pct
        )
        details = {
            "pattern_id": "RAPID_MOVE",
            "priority": PRIORITY["RAPID_MOVE"],
            "valid": True,
            "confirmed": False,
            "direction": "WAIT",
            "impulse_direction": direction,
            "horizon_minutes": minutes,
            "move_pct": value,
            "threshold_pct": threshold,
            "followthrough_pct": followthrough_pct,
            "followthrough_threshold_pct": followthrough_threshold,
            "impulse_bar_timestamp": impulse_bars[-1]["timestamp"],
            "confirmation_bar_timestamp": recent[-1]["timestamp"],
            "moves": moves,
        }
        if aligned_followthrough < followthrough_threshold:
            details["reason"] = (
                f"{minutes}분 {value:+.2f}% 급변 감지; 다음 완료 1분봉 "
                f"후속 확인 {aligned_followthrough:+.2f}%/"
                f"{followthrough_threshold:.2f}% 미달"
            )
            return details
        details.update({
            "confirmed": True,
            "direction": direction,
            "reason": (
                f"{minutes}분 {value:+.2f}% 급변 + 다음 완료 1분봉 "
                f"후속 {aligned_followthrough:+.2f}% 확인"
            ),
        })
        return details

    # USA keeps the original same-bar confirmation rule.
    if len(bars) < 4:
        return {"pattern_id": "RAPID_MOVE", "priority": 100, "valid": False, "confirmed": False, "direction": "WAIT", "reason": f"급등락 완료봉 부족({len(bars)}/4)"}
    recent = bars[-4:]
    gaps = [recent[i]["timestamp"] - recent[i-1]["timestamp"] for i in range(1, 4)]
    if any(gap <= 0 or gap > 90.0 for gap in gaps):
        return {"pattern_id": "RAPID_MOVE", "priority": 100, "valid": False, "confirmed": False, "direction": "WAIT", "reason": "급등락 분봉 공백"}
    age = now_ts - (recent[-1]["timestamp"] + 60.0) if now_ts is not None else 0.0
    if age > profile["bar_max_age_sec"]:
        return {"pattern_id": "RAPID_MOVE", "priority": 100, "valid": False, "confirmed": False, "direction": "WAIT", "reason": f"급등락 최신 완료봉 지연({age:.0f}s)"}
    closes = [item["close"] for item in recent]
    moves = {
        1: (closes[-1] / closes[-2] - 1.0) * 100.0,
        2: (closes[-1] / closes[-3] - 1.0) * 100.0,
        3: (closes[-1] / closes[-4] - 1.0) * 100.0,
    }
    thresholds = dict(profile["rapid_thresholds"])
    up = [(minutes, value, thresholds[minutes]) for minutes, value in moves.items() if value >= thresholds[minutes]]
    down = [(minutes, value, thresholds[minutes]) for minutes, value in moves.items() if value <= -thresholds[minutes]]
    if up and down:
        return {"pattern_id": "RAPID_MOVE", "priority": 100, "valid": True, "confirmed": False, "direction": "WAIT", "reason": "1~3분 급등·급락이 동시 충족되어 방향 보류", "moves": moves}
    hits = down or up
    if not hits:
        return {"pattern_id": "RAPID_MOVE", "priority": 100, "valid": True, "confirmed": False, "direction": "WAIT", "reason": "급등락 기준 미도달", "moves": moves}
    minutes, value, threshold = hits[0]
    direction = "BEARISH" if down else "BULLISH"
    return {
        "pattern_id": "RAPID_MOVE",
        "priority": PRIORITY["RAPID_MOVE"],
        "valid": True,
        "confirmed": True,
        "direction": direction,
        "horizon_minutes": minutes,
        "move_pct": value,
        "threshold_pct": threshold,
        "reason": f"{minutes}분 {value:+.2f}% 급변 확정(기준 ±{threshold:.2f}%)",
    }

def evaluate_common_pattern(
    market, bars_1m, bars_5m=None, *, now_ts=None, state=None,
    session_date=None, direction_change_window_key=None,
    change_window_active=True, regular_session=False,
    kor_entry_start_minutes=540,
    kor_entry_end_minutes=15 * 60 + 20,
):
    """Return the official direction candidate and updated alternation state."""
    market = str(market or "").upper().strip()
    if market not in PROFILES:
        raise ValueError(f"Unsupported market profile: {market}")
    profile = PROFILES[market]
    one = _clean_bars(bars_1m, now_ts=now_ts)
    five = _clean_bars(bars_5m, now_ts=now_ts, bar_seconds=300.0) if bars_5m else _aggregate_5m(one)
    previous = dict(state) if isinstance(state, dict) else {}
    last_direction = str(previous.get("last_accepted_direction") or "").upper()
    if last_direction not in {"BULLISH", "BEARISH"}:
        last_direction = ""
    previous_direction = last_direction or "WAIT"
    latest_ts = one[-1]["timestamp"] if one else 0.0
    result = {
        "engine_id": ENGINE_ID,
        "version": VERSION,
        "market": market,
        "symbol": profile["symbol"],
        "status": "DATA_WAIT",
        "candidate_direction": "WAIT",
        "direction": last_direction or "WAIT",
        "previous_direction": previous_direction,
        "current_price": one[-1]["close"] if one else None,
        "bar_count": len(one),
        "selected_pattern": "NONE",
        "reason": "완료 1분봉 대기",
        "patterns": [],
        "rapid_move": {},
        "state": previous,
        "event": False,
        "latest_1m_timestamp": latest_ts,
        "shadow_only": False,
        "broker_order_submitted": False,
    }
    if len(one) < 4:
        result["reason"] = f"급등락 판정용 완료 1분봉 부족({len(one)}/4)"
        return result
    latest_age = now_ts - (latest_ts + 60.0) if now_ts is not None else 0.0
    if latest_age > profile["bar_max_age_sec"]:
        result["reason"] = f"최신 완료 1분봉 지연({latest_age:.0f}s)"
        return result

    # RAPID_MOVE is evaluated before the slower structural warm-up. A confirmed
    # 1m/2m/3m shock can therefore become the first official direction event
    # without waiting for 30 completed one-minute candles.
    rapid = _rapid_move(one, now_ts, profile)
    if len(one) < 30 and not rapid.get("confirmed"):
        result.update({
            "rapid_move": rapid,
            "patterns": [rapid],
            "reason": (
                f"구조 패턴 워밍업 중({len(one)}/30) | "
                + str(rapid.get("reason") or "급등락 기준 미도달")
            ),
        })
        return result
    if len(one) < 30:
        pivot = {
            "pattern_id": "PIVOT_STRUCTURE", "priority": PRIORITY["PIVOT_STRUCTURE"],
            "valid": False, "direction": "WAIT", "trend_bias": "WAIT",
            "reason": f"구조 피봇 워밍업 중({len(one)}/30)",
        }
        classic = {
            "pattern_id": "CLASSIC_PATTERN", "priority": PRIORITY["CLASSIC_PATTERN"],
            "valid": False, "direction": "WAIT", "reason": "고전 패턴 워밍업 중",
        }
        slope = {
            "pattern_id": "TREND_30M", "priority": PRIORITY["TREND_30M"],
            "valid": False, "direction": "WAIT", "reason": "30분 추세 워밍업 중",
        }
        short = _countertrend_15m(one, now_ts, profile)
    else:
        pivot = _pivot_structure(one, profile)
        classic = _classic_pattern(one)
        slope = _trend_30m(five, profile, now_ts)
        short = _countertrend_15m(one, now_ts, profile)
    trend_10m = _trend_10m(one, now_ts) if market == "USA" else None
    patterns = [rapid, classic, pivot, slope, short]
    if trend_10m is not None:
        patterns.append(trend_10m)

    structural = [
        item for item in (classic, pivot, slope)
        if item.get("valid") and item.get("direction") in {"BULLISH", "BEARISH"}
    ]
    structural.sort(key=lambda item: int(item.get("priority", 0)), reverse=True)
    structural_selected = structural[0] if structural else None

    # KOR must not let the 100-minute pivot alone veto a confirmed reversal
    # pattern or a fresh 30-minute trend. The pivot is a lower-weight structure
    # reference; classic breakout patterns and completed 5m trend carry more
    # weight. Conflicting evidence is WAIT rather than a forced pivot direction.
    kor_consensus = None
    if market == "KOR":
        weights = (
            (classic, 3, "CLASSIC_PATTERN"),
            (slope, 2, "TREND_30M"),
            (pivot, 1, "PIVOT_STRUCTURE"),
        )
        score = 0
        evidence = []
        for item, weight, label in weights:
            item_direction = str(item.get("direction") or "WAIT").upper()
            if item.get("valid") and item_direction in {"BULLISH", "BEARISH"}:
                score += weight if item_direction == "BULLISH" else -weight
                evidence.append(f"{label}={item_direction}({weight})")
            else:
                evidence.append(f"{label}=WAIT")
        consensus_direction = (
            "BULLISH" if score >= 2
            else "BEARISH" if score <= -2
            else "WAIT"
        )
        kor_consensus = {
            "pattern_id": "KOR_STRUCTURAL_CONSENSUS",
            "priority": 85,
            "valid": consensus_direction in {"BULLISH", "BEARISH"},
            "direction": consensus_direction,
            "score": score,
            "evidence": evidence,
            "reason": (
                f"KOR 구조 합의 점수 {score:+d} "
                f"(CLASSIC×3 + TREND_30M×2 + PIVOT×1) | "
                + ", ".join(evidence)
            ),
        }
        structural_selected = (
            dict(kor_consensus)
            if consensus_direction in {"BULLISH", "BEARISH"}
            else None
        )
        patterns.append(kor_consensus)

    bias = str(pivot.get("trend_bias") or "WAIT").upper()
    if bias not in {"BULLISH", "BEARISH"}:
        bias = str(slope.get("direction") or "WAIT").upper()

    selected = None
    if rapid.get("confirmed") and rapid.get("direction") in {"BULLISH", "BEARISH"}:
        rapid_direction = str(rapid.get("direction") or "WAIT").upper()
        if market == "USA" and bias in {"BULLISH", "BEARISH"} and rapid_direction != bias:
            # A one-minute countertrend shock is diagnostic only. It cannot
            # reverse the confirmed multi-bar structure by itself.
            selected = structural_selected
        else:
            selected = dict(rapid)
    else:
        selected = structural_selected

    # USA direction comes from the 100-minute 10m structure. One-minute rapid
    # moves and the older 1m/5m patterns stay visible as diagnostics only.
    if market == "USA":
        selected = trend_10m or {
            "pattern_id": "TREND_10M", "direction": "WAIT",
            "reason": "완료 10분봉 구조 대기",
        }
    candidate = str((selected or {}).get("direction") or "WAIT").upper()
    candidate = candidate if candidate in {"BULLISH", "BEARISH"} else "WAIT"
    selected_pattern = str((selected or {}).get("pattern_id") or "NO_TRADE")
    reason = str((selected or {}).get("reason") or (
        pivot.get("reason") or classic.get("reason") or slope.get("reason") or "확정 구조 신호 없음"
    ))
    state_out = dict(previous)
    event = False
    coordinator_status = "NO_CANDIDATE"
    pending_direction = ""
    pending_count = 0
    daily_change_count = 0
    exception_flip_used = False
    trade_cycle_event = False
    trade_cycle_kind = ""
    change_slot = None
    used_change_slots = []
    if market == "USA":
        date_key = str(direction_change_window_key or session_date or "")
        saved_date = str(state_out.get("direction_change_window_key") or "")
        daily_change_count = int(_number(state_out.get("direction_change_count"), 0) or 0)
        if date_key and saved_date != date_key:
            daily_change_count = 0
            state_out.update({
                "direction_change_window_key": date_key,
                "direction_change_count": 0,
                "exception_flip_used": False,
                "pending_10m_direction": "",
                "pending_10m_count": 0,
            })
        exception_flip_used = bool(state_out.get("exception_flip_used"))
        pending_direction = str(state_out.get("pending_10m_direction") or "").upper()
        pending_count = int(_number(state_out.get("pending_10m_count"), 0) or 0)
        latest_10m_ts = _number((trend_10m or {}).get("latest_10m_timestamp"), 0.0) or 0.0
        processed_10m_ts = _number(state_out.get("last_10m_processed_timestamp"), 0.0) or 0.0
        new_10m_bar = latest_10m_ts > 0.0 and latest_10m_ts > processed_10m_ts
        if new_10m_bar:
            state_out["last_10m_processed_timestamp"] = latest_10m_ts
            if candidate not in {"BULLISH", "BEARISH"}:
                pending_direction, pending_count = "", 0
            elif not last_direction:
                last_direction = candidate
                state_out.update({
                    "last_accepted_direction": candidate,
                    "last_signal_timestamp": latest_10m_ts,
                    "last_candidate_key": f"USA:TREND_10M:{candidate}:{int(latest_10m_ts)}",
                    "last_signal_pattern": "TREND_10M",
                })
                event = True
                coordinator_status = "INITIAL_DIRECTION_ACCEPTED"
                pending_direction, pending_count = "", 0
            elif candidate == last_direction:
                coordinator_status = "SAME_DIRECTION_HOLD"
                pending_direction, pending_count = "", 0
            else:
                if candidate == pending_direction:
                    pending_count += 1
                else:
                    pending_direction, pending_count = candidate, 1
                rapid_direction = str(rapid.get("direction") or "").upper()
                rapid_rebound_exception = bool(
                    daily_change_count >= 2
                    and daily_change_count < 3
                    and not exception_flip_used
                    and bool(change_window_active)
                    and bool(regular_session)
                    and last_direction == "BEARISH"
                    and candidate == "BULLISH"
                    and rapid.get("confirmed")
                    and rapid_direction == "BULLISH"
                )
                normal_flip_allowed = daily_change_count < 2
                if pending_count >= 2 and normal_flip_allowed and bool(change_window_active):
                    last_direction = candidate
                    daily_change_count += 1
                    state_out.update({
                        "last_accepted_direction": candidate,
                        "last_signal_timestamp": latest_10m_ts,
                        "last_candidate_key": f"USA:TREND_10M:{candidate}:{int(latest_10m_ts)}",
                        "last_signal_pattern": "TREND_10M",
                        "direction_change_count": daily_change_count,
                    })
                    event = True
                    coordinator_status = "REVERSAL_CONFIRMED"
                    pending_direction, pending_count = "", 0
                elif pending_count >= 2 and rapid_rebound_exception:
                    last_direction = candidate
                    daily_change_count += 1
                    exception_flip_used = True
                    state_out.update({
                        "last_accepted_direction": candidate,
                        "last_signal_timestamp": latest_10m_ts,
                        "last_candidate_key": f"USA:TREND_10M:{candidate}:{int(latest_10m_ts)}",
                        "last_signal_pattern": "TREND_10M_RAPID_REBOUND_EXCEPTION",
                        "direction_change_count": daily_change_count,
                        "exception_flip_used": True,
                    })
                    event = True
                    coordinator_status = "RTH_RAPID_REBOUND_EXCEPTION"
                    pending_direction, pending_count = "", 0
                elif pending_count >= 2:
                    coordinator_status = (
                        "CHANGE_WINDOW_PAUSE" if not bool(change_window_active)
                        else "DAILY_CHANGE_LIMIT"
                    )
                else:
                    coordinator_status = "REVERSAL_CONFIRMATION_WAIT"
        else:
            coordinator_status = (
                "REVERSAL_CONFIRMATION_WAIT" if pending_count else "SAME_10M_BAR_HOLD"
            )
        state_out.update({
            "pending_10m_direction": pending_direction,
            "pending_10m_count": pending_count,
            "direction_change_count": daily_change_count,
            "exception_flip_used": exception_flip_used,
        })
        if coordinator_status == "REVERSAL_CONFIRMATION_WAIT":
            reason = (
                f"{reason} | 반대 방향 10분봉 확인 {pending_count}/2; 기존 방향 유지"
            )
        elif coordinator_status == "DAILY_CHANGE_LIMIT":
            exception_text = (
                " | 정규장 급반등 예외 이미 사용" if exception_flip_used
                else " | 정규장 급반등+10분 구조 확인 시 1회 추가 가능"
            )
            reason = f"{reason} | 방향 변경 한도(2회) 도달; 기존 방향 유지{exception_text}"
        elif coordinator_status == "CHANGE_WINDOW_PAUSE":
            reason = f"{reason} | 23시간 집계 구간 종료(한국시간 10:00~11:00); 방향 변경 대기"
        elif coordinator_status == "RTH_RAPID_REBOUND_EXCEPTION":
            reason = f"{reason} | 정규장 급반등 예외 방향 변경 허용(당일 추가 1회)"
    elif market == "KOR":
        # KOR gets three scheduled direction opportunities per KST trading day:
        # opening session, around 11:30, and around 14:30. Each slot can publish
        # one normal direction event. One confirmed rapid move may add an
        # independent extra cycle without consuming any of the three normal slots.
        date_key = str(direction_change_window_key or session_date or "")
        saved_date = str(state_out.get("direction_change_window_key") or "")
        if date_key and saved_date != date_key:
            state_out.update({
                "direction_change_window_key": date_key,
                "direction_change_count": 0,
                "direction_change_slots_used": [],
                "exception_flip_used": False,
            })
        used_change_slots = [
            int(value) for value in state_out.get("direction_change_slots_used", [])
            if str(value).isdigit() and int(value) in {1, 2, 3}
        ]
        used_change_slots = sorted(set(used_change_slots))
        exception_flip_used = bool(state_out.get("exception_flip_used"))
        trade_window_active = False
        if now_ts is not None:
            # now_ts is an absolute epoch; Korean local time is UTC+9.
            from datetime import datetime, timedelta, timezone
            local_now = datetime.fromtimestamp(float(now_ts), timezone(timedelta(hours=9)))
            minute_of_day = local_now.hour * 60 + local_now.minute
            try:
                opening_minute = max(0, min(23 * 60 + 59, int(kor_entry_start_minutes)))
            except (TypeError, ValueError, OverflowError):
                opening_minute = 9 * 60
            try:
                closing_minute = max(0, min(23 * 60 + 59, int(kor_entry_end_minutes)))
            except (TypeError, ValueError, OverflowError):
                closing_minute = 15 * 60 + 20
            trade_window_active = opening_minute <= minute_of_day < closing_minute
            if opening_minute <= minute_of_day < min(11 * 60 + 30, closing_minute):
                change_slot = 1
            elif max(opening_minute, 11 * 60 + 30) <= minute_of_day < min(14 * 60 + 30, closing_minute):
                change_slot = 2
            elif max(opening_minute, 14 * 60 + 30) <= minute_of_day < closing_minute:
                change_slot = 3
        pending_direction = str(state_out.get("kor_pending_direction") or "").upper()
        pending_count = int(_number(state_out.get("kor_pending_count"), 0) or 0)
        pending_timestamp = _number(state_out.get("kor_pending_timestamp"), 0.0) or 0.0
        if candidate in {"BULLISH", "BEARISH"}:
            candidate_key = f"KOR:{selected_pattern}:{candidate}:{int(latest_ts)}"
            previous_key = str(previous.get("last_candidate_key") or "")
            rapid_for_candidate = bool(
                rapid.get("confirmed")
                and str(rapid.get("direction") or "").upper() == candidate
            )
            slot_available = change_slot is not None and change_slot not in used_change_slots
            last_signal_ts = _number(previous.get("last_signal_timestamp"), 0.0) or 0.0
            elapsed = latest_ts - last_signal_ts if last_signal_ts > 0 else float("inf")

            if not last_direction:
                state_out.update({
                    "last_accepted_direction": candidate,
                    "last_signal_timestamp": latest_ts,
                    "last_candidate_key": candidate_key,
                    "last_signal_pattern": selected_pattern,
                })
                last_direction = candidate
                event = True
                coordinator_status = "INITIAL_DIRECTION_ACCEPTED"
                pending_direction, pending_count, pending_timestamp = "", 0, 0.0
                if slot_available:
                    used_change_slots.append(change_slot)
                    trade_cycle_event = True
                    trade_cycle_kind = "NORMAL_SLOT"
            elif candidate == last_direction:
                pending_direction, pending_count, pending_timestamp = "", 0, 0.0
                if (
                    rapid_for_candidate and not exception_flip_used
                    and bool(regular_session) and bool(trade_window_active)
                    and elapsed >= profile["rapid_min_gap_sec"]
                    and previous_key != candidate_key
                ):
                    state_out.update({
                        "last_signal_timestamp": latest_ts,
                        "last_candidate_key": candidate_key,
                        "last_signal_pattern": f"RAPID_MOVE_EXTRA_{selected_pattern}",
                        "exception_flip_used": True,
                    })
                    exception_flip_used = True
                    event = True
                    trade_cycle_event = True
                    trade_cycle_kind = "RAPID_EXTRA"
                    coordinator_status = "KOR_RAPID_MOVE_EXTRA"
                elif slot_available:
                    used_change_slots.append(change_slot)
                    state_out.update({
                        "last_signal_timestamp": latest_ts,
                        "last_candidate_key": candidate_key,
                        "last_signal_pattern": f"SCHEDULED_TRADE_CYCLE_{change_slot}",
                    })
                    trade_cycle_event = True
                    trade_cycle_kind = "NORMAL_SLOT"
                    event = True
                    coordinator_status = "SCHEDULED_TRADE_CYCLE"
                else:
                    coordinator_status = "SAME_DIRECTION_HOLD"
            else:
                if rapid_for_candidate and elapsed >= profile["rapid_min_gap_sec"]:
                    state_out.update({
                        "last_accepted_direction": candidate,
                        "last_signal_timestamp": latest_ts,
                        "last_candidate_key": candidate_key,
                        "last_signal_pattern": f"RAPID_MOVE_{selected_pattern}",
                    })
                    last_direction = candidate
                    event = True
                    pending_direction, pending_count, pending_timestamp = "", 0, 0.0
                    if bool(regular_session) and bool(trade_window_active) and not exception_flip_used:
                        exception_flip_used = True
                        state_out["exception_flip_used"] = True
                        trade_cycle_event = True
                        trade_cycle_kind = "RAPID_EXTRA"
                        coordinator_status = "KOR_RAPID_MOVE_EXTRA"
                    elif slot_available:
                        used_change_slots.append(change_slot)
                        trade_cycle_event = True
                        trade_cycle_kind = "NORMAL_SLOT"
                        coordinator_status = "SCHEDULED_DIRECTION_CHANGE"
                    else:
                        coordinator_status = "DIRECTION_REVERSAL_CONFIRMED_NO_TRADE_SLOT"
                else:
                    if candidate == pending_direction and latest_ts > pending_timestamp:
                        pending_count += 1
                    else:
                        pending_direction, pending_count = candidate, 1
                    pending_timestamp = latest_ts
                if not event:
                    if pending_count >= 2 and elapsed >= profile["min_signal_gap_sec"]:
                        state_out.update({
                            "last_accepted_direction": candidate,
                            "last_signal_timestamp": latest_ts,
                            "last_candidate_key": candidate_key,
                            "last_signal_pattern": selected_pattern,
                        })
                        last_direction = candidate
                        event = True
                        pending_direction, pending_count, pending_timestamp = "", 0, 0.0
                        if (
                            rapid_for_candidate and not exception_flip_used
                            and bool(regular_session) and bool(trade_window_active)
                        ):
                            exception_flip_used = True
                            state_out["exception_flip_used"] = True
                            trade_cycle_event = True
                            trade_cycle_kind = "RAPID_EXTRA"
                            coordinator_status = "KOR_RAPID_MOVE_EXTRA"
                        elif slot_available:
                            used_change_slots.append(change_slot)
                            trade_cycle_event = True
                            trade_cycle_kind = "NORMAL_SLOT"
                            coordinator_status = "SCHEDULED_DIRECTION_CHANGE"
                        else:
                            coordinator_status = "DIRECTION_REVERSAL_CONFIRMED_NO_TRADE_SLOT"
                    else:
                        coordinator_status = "DIRECTION_REVERSAL_CONFIRMATION_WAIT"
        else:
            pending_direction, pending_count, pending_timestamp = "", 0, 0.0
            coordinator_status = "NO_CANDIDATE"

        state_out.update({
            "kor_pending_direction": pending_direction,
            "kor_pending_count": pending_count,
            "kor_pending_timestamp": pending_timestamp,
        })
        daily_change_count = len(set(used_change_slots))
        state_out.update({
            "direction_change_count": daily_change_count,
            "direction_change_slots_used": sorted(set(used_change_slots)),
            "exception_flip_used": exception_flip_used,
        })
        if coordinator_status == "DIRECTION_REVERSAL_CONFIRMATION_WAIT":
            reason = f"{reason} | 반대 방향 완료 1분봉 확인 {pending_count}/2; 공식 방향은 확인 후 갱신"
        elif coordinator_status == "DIRECTION_REVERSAL_CONFIRMED_NO_TRADE_SLOT":
            reason = f"{reason} | 반대 방향 2개 완료봉 확인으로 공식 방향 갱신; 매매는 다음 허용 시간대 대기"
        elif coordinator_status == "SCHEDULED_SLOT_USED":
            reason = f"{reason} | KOR 예정 매매 구간 {change_slot}/3회 이미 사용; 다음 시간대 대기"
        elif coordinator_status == "OUTSIDE_CHANGE_SLOTS":
            reason = f"{reason} | KOR 매매 허용 시간 외; 공식 방향만 갱신"
        elif coordinator_status == "SCHEDULED_TRADE_CYCLE":
            slot_label = {1: "장초반", 2: "11:30", 3: "14:30"}.get(change_slot, "정규 시간대")
            reason = f"{reason} | KOR {slot_label} 정규 매매 사이클 — 동일 방향이어도 매도·잔고 0 확인 후 재매수"
        elif coordinator_status == "SCHEDULED_DIRECTION_CHANGE":
            slot_label = {1: "장초반", 2: "11:30", 3: "14:30"}.get(change_slot, "정규 시간대")
            reason = f"{reason} | KOR {slot_label} 정규 매매 사이클 방향 전환"
        elif coordinator_status == "KOR_RAPID_MOVE_EXTRA":
            reason = f"{reason} | KOR 급등락 추가 매매 사이클 1회 사용"
    elif candidate in {"BULLISH", "BEARISH"}:
        if not last_direction or candidate != last_direction:
            rapid_selected = selected_pattern == "RAPID_MOVE"
            min_gap = profile["rapid_min_gap_sec"] if rapid_selected else profile["min_signal_gap_sec"]
            last_signal_ts = _number(previous.get("last_signal_timestamp"), 0.0) or 0.0
            elapsed = latest_ts - last_signal_ts if last_signal_ts > 0 else float("inf")
            candidate_key = f"{market}:{selected_pattern}:{candidate}:{int(latest_ts)}"
            if previous.get("last_candidate_key") != candidate_key and elapsed >= min_gap:
                state_out.update({
                    "last_accepted_direction": candidate,
                    "last_signal_timestamp": latest_ts,
                    "last_candidate_key": candidate_key,
                    "last_signal_pattern": selected_pattern,
                })
                last_direction = candidate
                event = True
                coordinator_status = "SIGNAL_ACCEPTED"
            else:
                coordinator_status = "MIN_INTERVAL_WAIT" if elapsed < min_gap else "DUPLICATE_WAIT"
        else:
            coordinator_status = "SAME_DIRECTION_HOLD"
    result.update({
        "status": "READY" if candidate in {"BULLISH", "BEARISH"} else "NO_TRADE",
        "candidate_direction": candidate,
        "direction": last_direction or "WAIT",
        "previous_direction": previous_direction,
        "current_price": one[-1]["close"],
        "bar_count": len(one),
        "selected_pattern": selected_pattern,
        "reason": reason,
        "patterns": patterns,
        "rapid_move": rapid,
        "trend_bias": (
            trend_10m.get("direction", "WAIT")
            if market == "USA" and isinstance(trend_10m, dict)
            else pivot.get("trend_bias", "WAIT")
        ),
        "completed_10m_bars": (
            int(_number(trend_10m.get("completed_10m_bars"), 0) or 0)
            if isinstance(trend_10m, dict) else 0
        ),
        "coordinator_status": coordinator_status,
        "pending_direction": pending_direction,
        "pending_confirmation_count": pending_count,
        "daily_direction_change_count": daily_change_count,
        "direction_change_limit": 2 if market == "USA" else (3 if market == "KOR" else None),
        "direction_change_slots_used": sorted(set(used_change_slots)),
        "direction_change_slot": change_slot,
        "exception_flip_used": exception_flip_used,
        "change_window_active": bool(change_window_active) if market == "USA" else None,
        "event": event,
        "trade_cycle_event": trade_cycle_event if market == "KOR" else False,
        "trade_cycle_kind": trade_cycle_kind if market == "KOR" else "",
        "trade_cycle_slot": change_slot if market == "KOR" and trade_cycle_kind == "NORMAL_SLOT" else None,
        "state": state_out,
        "shadow_only": False,
        "broker_order_submitted": False,
    })
    return result
