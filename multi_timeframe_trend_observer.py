"""Read-only 15m/30m trend context observer for USA SOXL."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from math import isfinite

VERSION = "12.24.11"
ENGINE_ID = "30M_15M_TREND_CONTEXT_V1"
TIMEFRAMES = (15, 30)
FAST_EMA_PERIOD = 5
SLOW_EMA_PERIOD = 20
SLOPE_LOOKBACK_BARS = 3
MIN_COMPLETED_BARS = SLOW_EMA_PERIOD + SLOPE_LOOKBACK_BARS + 1
PIVOT_LEFT_BARS = 2
PIVOT_RIGHT_BARS = 2
MAX_BAR_AGE_SECONDS = {15: 45 * 60.0, 30: 90 * 60.0}
KST = timezone(timedelta(hours=9))


def _number(value, default=None):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if isfinite(result) else default


def _clean_one_minute_bars(rows, now_ts):
    selected = {}
    for raw in rows if isinstance(rows, list) else []:
        if not isinstance(raw, dict):
            continue
        stamp = _number(raw.get("timestamp"))
        close = _number(raw.get("close"))
        if stamp is None or stamp <= 0 or close is None or close <= 0:
            continue
        stamp_int = int(stamp)
        if abs(stamp - stamp_int) > 1e-6 or stamp_int % 60:
            continue
        if stamp_int + 60.0 > now_ts + 1e-6:
            continue
        open_price = _number(raw.get("open"), close)
        high = _number(raw.get("high"), max(open_price, close) if open_price else close)
        low = _number(raw.get("low"), min(open_price, close) if open_price else close)
        if (
            open_price is None or high is None or low is None
            or min(open_price, high, low) <= 0
            or high < max(open_price, close)
            or low > min(open_price, close)
            or high < low
        ):
            continue
        selected[stamp_int] = {
            "timestamp": float(stamp_int),
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": max(0.0, _number(raw.get("volume"), 0.0) or 0.0),
            "source_exchange": str(raw.get("_source_exchange") or "").upper().strip(),
            "source_session": str(raw.get("_source_session") or "").upper().strip(),
            "source_timezone": str(raw.get("_source_timezone") or "").strip(),
        }
    return [selected[key] for key in sorted(selected)]


def aggregate_completed_timeframe_bars(bars_1m, interval_minutes, now_ts):
    """Build real complete candles only; never fill missing 1m observations."""
    interval = int(interval_minutes)
    if interval not in TIMEFRAMES:
        raise ValueError("interval_minutes must be 15 or 30")
    interval_seconds = interval * 60
    groups = {}
    for bar in _clean_one_minute_bars(bars_1m, float(now_ts)):
        stamp = int(bar["timestamp"])
        bucket_start = (stamp // interval_seconds) * interval_seconds
        offset = int((stamp - bucket_start) // 60)
        group_key = (
            bucket_start,
            bar["source_exchange"],
            bar["source_session"],
            bar["source_timezone"],
        )
        minute_map = groups.setdefault(group_key, {})
        minute_map[offset] = bar

    expected_offsets = set(range(interval))
    result = []
    for group_key, minute_map in groups.items():
        bucket_start = group_key[0]
        if bucket_start + interval_seconds > float(now_ts) + 1e-6:
            continue
        if set(minute_map) != expected_offsets:
            continue
        ordered = [minute_map[index] for index in range(interval)]
        result.append({
            "timestamp": float(bucket_start),
            "open": ordered[0]["open"],
            "high": max(item["high"] for item in ordered),
            "low": min(item["low"] for item in ordered),
            "close": ordered[-1]["close"],
            "volume": sum(item["volume"] for item in ordered),
            "source_exchange": group_key[1],
            "source_session": group_key[2],
            "source_timezone": group_key[3],
            "source_1m_count": len(ordered),
        })
    result.sort(key=lambda item: item["timestamp"])
    return result[-240:]


def _ema_series(values, period):
    if len(values) < period:
        return [None] * len(values)
    output = [None] * len(values)
    seed_index = period - 1
    output[seed_index] = sum(values[:period]) / period
    alpha = 2.0 / (period + 1.0)
    for index in range(period, len(values)):
        output[index] = (
            values[index] * alpha
            + output[index - 1] * (1.0 - alpha)
        )
    return output


def _confirmed_structure(bars):
    highs = []
    lows = []
    left = PIVOT_LEFT_BARS
    right = PIVOT_RIGHT_BARS
    for index in range(left, len(bars) - right):
        current = bars[index]
        left_rows = bars[index - left:index]
        right_rows = bars[index + 1:index + right + 1]
        if all(current["high"] >= item["high"] for item in left_rows) and all(
            current["high"] > item["high"] for item in right_rows
        ):
            highs.append({"timestamp": current["timestamp"], "price": current["high"]})
        if all(current["low"] <= item["low"] for item in left_rows) and all(
            current["low"] < item["low"] for item in right_rows
        ):
            lows.append({"timestamp": current["timestamp"], "price": current["low"]})

    high_trend = "WAIT"
    low_trend = "WAIT"
    if len(highs) >= 2:
        high_trend = "HH" if highs[-1]["price"] > highs[-2]["price"] else (
            "LH" if highs[-1]["price"] < highs[-2]["price"] else "EQ"
        )
    if len(lows) >= 2:
        low_trend = "HL" if lows[-1]["price"] > lows[-2]["price"] else (
            "LL" if lows[-1]["price"] < lows[-2]["price"] else "EQ"
        )

    if high_trend == "HH" and low_trend == "HL":
        direction = "BULLISH"
    elif high_trend == "LH" and low_trend == "LL":
        direction = "BEARISH"
    elif high_trend == "WAIT" or low_trend == "WAIT":
        direction = "WAIT"
    else:
        direction = "MIXED"
    return {
        "direction": direction,
        "high_trend": high_trend,
        "low_trend": low_trend,
        "high_pivots": highs[-3:],
        "low_pivots": lows[-3:],
    }


def _evaluate_timeframe(bars, interval_minutes, now_ts):
    seconds = interval_minutes * 60.0
    count = len(bars)
    latest = bars[-1] if bars else {}
    latest_ts = _number(latest.get("timestamp"), 0.0) or 0.0
    age = max(0.0, float(now_ts) - (latest_ts + seconds)) if latest_ts else None
    base = {
        "timeframe": f"{interval_minutes}m",
        "interval_minutes": interval_minutes,
        "completed_bar_count": count,
        "latest_completed_bar_timestamp": latest_ts or None,
        "latest_completed_bar_close": _number(latest.get("close")),
        "latest_bar_age_sec": round(age, 2) if age is not None else None,
        "direction": "WAIT",
        "structure": _confirmed_structure(bars[-120:]) if bars else {
            "direction": "WAIT", "high_trend": "WAIT", "low_trend": "WAIT",
            "high_pivots": [], "low_pivots": [],
        },
    }
    if count < MIN_COMPLETED_BARS:
        base["reason"] = f"완료 {interval_minutes}분봉 부족({count}/{MIN_COMPLETED_BARS})"
        return base
    if age is None or age > MAX_BAR_AGE_SECONDS[interval_minutes]:
        base["reason"] = (
            f"완료 {interval_minutes}분봉 지연"
            if age is not None else f"완료 {interval_minutes}분봉 시각 없음"
        )
        return base

    recent = bars[-4:]
    if any(
        recent[index]["timestamp"] - recent[index - 1]["timestamp"] > seconds * 2.0
        for index in range(1, len(recent))
    ):
        base["reason"] = f"최근 완료 {interval_minutes}분봉에 데이터 공백"
        return base

    closes = [_number(item.get("close")) for item in bars]
    fast = _ema_series(closes, FAST_EMA_PERIOD)
    slow = _ema_series(closes, SLOW_EMA_PERIOD)
    latest_fast = fast[-1]
    latest_slow = slow[-1]
    prior_slow = slow[-1 - SLOPE_LOOKBACK_BARS]
    if any(value is None or value <= 0 for value in (latest_fast, latest_slow, prior_slow)):
        base["reason"] = f"{interval_minutes}분 EMA 계산 데이터 부족"
        return base

    spread_pct = (latest_fast / latest_slow - 1.0) * 100.0
    slope_pct = (latest_slow / prior_slow - 1.0) * 100.0
    if spread_pct > 0 and slope_pct > 0:
        direction = "BULLISH"
    elif spread_pct < 0 and slope_pct < 0:
        direction = "BEARISH"
    else:
        direction = "MIXED"

    close = closes[-1]
    base.update({
        "ready": True,
        "direction": direction,
        "reason": (
            f"EMA5 {'>' if spread_pct > 0 else '<' if spread_pct < 0 else '='} "
            f"EMA20, EMA20 기울기 {slope_pct:+.4f}%"
        ),
        "ema5": latest_fast,
        "ema20": latest_slow,
        "ema_spread_pct": spread_pct,
        "ema20_slope_pct": slope_pct,
        "close_vs_ema5": "ABOVE" if close > latest_fast else (
            "BELOW" if close < latest_fast else "AT"
        ),
        "close_vs_ema20": "ABOVE" if close > latest_slow else (
            "BELOW" if close < latest_slow else "AT"
        ),
        "structure_direction": base["structure"]["direction"],
        "structure_highs": base["structure"]["high_trend"],
        "structure_lows": base["structure"]["low_trend"],
    })
    return base


def evaluate_multi_timeframe_trend(bars_1m, *, now_ts=None):
    """Return 15m/30m context only; this result is never a trade signal."""
    now_value = _number(now_ts)
    if now_value is None:
        now_value = datetime.now(timezone.utc).timestamp()
    timeframe_results = {}
    for interval in TIMEFRAMES:
        candles = aggregate_completed_timeframe_bars(bars_1m, interval, now_value)
        timeframe_results[f"{interval}m"] = _evaluate_timeframe(
            candles, interval, now_value,
        )

    short = timeframe_results["15m"]
    long = timeframe_results["30m"]
    short_direction = short["direction"]
    long_direction = long["direction"]
    if long_direction == "WAIT" or short_direction == "WAIT":
        context_state = "DATA_WAIT"
        context_label = "자료 부족·지연 — 추세 비교 대기"
    elif long_direction == "BULLISH" and short_direction == "BULLISH":
        context_state = "ALIGNED_BULLISH"
        context_label = "30분·15분 상승 방향 일치"
    elif long_direction == "BEARISH" and short_direction == "BEARISH":
        context_state = "ALIGNED_BEARISH"
        context_label = "30분·15분 하락 방향 일치"
    elif long_direction == "BULLISH" and short_direction == "BEARISH":
        context_state = "PULLBACK_OR_REVERSAL_WATCH"
        context_label = "30분 상승 중 15분 하락 — 눌림목 또는 전환 후보"
    elif long_direction == "BEARISH" and short_direction == "BULLISH":
        context_state = "COUNTERTREND_BOUNCE_WATCH"
        context_label = "30분 하락 중 15분 상승 — 단기 반등 또는 전환 후보"
    else:
        context_state = "MIXED"
        context_label = "추세 방향 혼재 — 관찰"
    latest_1m = _clean_one_minute_bars(bars_1m, now_value)
    return {
        "engine_id": ENGINE_ID,
        "version": VERSION,
        "status": "READY" if context_state != "DATA_WAIT" else "DATA_WAIT",
        "context_state": context_state,
        "context_label": context_label,
        "timeframes": timeframe_results,
        "latest_completed_1m_timestamp": latest_1m[-1]["timestamp"] if latest_1m else None,
        "observer_only": True,
        "signal_authority": "NONE",
        "orders_allowed": False,
        "reason": "완료 1분봉으로 만든 15분·30분 추세 참고 정보",
    }


def format_multi_timeframe_trend(evaluation, *, now_ts=None):
    evaluation = evaluation if isinstance(evaluation, dict) else {}
    now_value = _number(now_ts)
    if now_value is None:
        now_value = datetime.now(timezone.utc).timestamp()
    now_kst = datetime.fromtimestamp(now_value, KST).strftime("%Y-%m-%d %H:%M:%S")
    timeframes = evaluation.get("timeframes")
    timeframes = timeframes if isinstance(timeframes, dict) else {}
    lines = [f"🔎 [30M/15M TREND OBSERVER] SOXL | {now_kst} KST"]
    for key in ("30m", "15m"):
        item = timeframes.get(key) if isinstance(timeframes.get(key), dict) else {}
        direction = str(item.get("direction") or "WAIT").upper()
        structure = item.get("structure") if isinstance(item.get("structure"), dict) else {}
        age = item.get("latest_bar_age_sec")
        age_text = f"{age:.0f}s" if isinstance(age, (int, float)) else "N/A"
        if item.get("ready"):
            lines.append(
                f"• {key}: {direction} | EMA5={item['ema5']:.4f} "
                f"EMA20={item['ema20']:.4f} | EMA20기울기={item['ema20_slope_pct']:+.4f}% "
                f"| 구조={structure.get('high_trend', 'WAIT')}/{structure.get('low_trend', 'WAIT')} "
                f"| 완료봉={item['completed_bar_count']} | age={age_text}"
            )
        else:
            lines.append(
                f"• {key}: WAIT | 완료봉={item.get('completed_bar_count', 0)} "
                f"| age={age_text} | 사유={item.get('reason') or '데이터 대기'}"
            )
    lines.append(
        f"• 종합 관찰: {evaluation.get('context_state', 'DATA_WAIT')} "
        f"| {evaluation.get('context_label') or '자료 대기'}"
    )
    lines.append(
        "• 관찰 전용: 공식 방향·ETF 확인·텔레그램·워크시트·진입·청산·주문에 영향 없음"
    )
    return "\n".join(lines)
