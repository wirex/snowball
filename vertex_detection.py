"""SOXL Vertex Detection helpers.

V3 uses completed SOXL 1-minute candles only. Inverse pivots are confirmed
with a four-candle left side (candidate included), at least three completed
right-side candles, and the existing 0.3% close-reversal filter. Legacy V1
helpers remain inactive compatibility code; V3 is the live USA authority.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from trade_signal_contract import make_strategy_signal


LEFT_BARS = 2
RIGHT_BARS = 1
MIN_BARS = 6
MIN_REVERSAL_PCT = 0.3
PIVOT_EARLY_EXIT_ATR_MULTIPLIER = 0.1
STRATEGY_ID = "VERTEX_DETECTION_V1"


def _finite(value, default=None):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number):
        return default
    return number


def _clean_bars(bars):
    selected = {}
    for item in list(bars or []):
        if not isinstance(item, dict):
            continue
        stamp = _finite(item.get("timestamp"))
        close = _finite(item.get("close"))
        high = _finite(item.get("high"), close)
        if stamp is None or close is None or close <= 0:
            continue
        if high is None or high <= 0:
            continue
        low = _finite(item.get("low"), close)
        if low is None or low <= 0:
            low = close
        selected[stamp] = {
            "timestamp": stamp,
            "high": max(high, close),
            "low": min(low, close),
            "close": close,
        }
    return [selected[key] for key in sorted(selected)]


def confirmed_inverse_pivot_highs(
    candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS,
    min_reversal_pct=MIN_REVERSAL_PCT,
):
    """Find alternating swing highs confirmed by a close-based reversal.

    A candidate high is not a pivot merely because one candle has a locally
    higher wick. It becomes a confirmed vertex only after a completed close
    retraces at least min_reversal_pct from that high. After confirmation,
    another high cannot be considered until price first rebounds the same
    percentage from the intervening trough. This percentage ZigZag filter
    suppresses clusters of minor highs during a steady decline.
    """
    rows = _clean_bars(candles)
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))
    reversal_pct = max(0.0, _finite(min_reversal_pct, MIN_REVERSAL_PCT))
    reversal = reversal_pct / 100.0
    pivots = []
    candidate_high = None
    trough_close = None
    trough_index = None
    rebound_high = None
    seeking_high = True

    for index, row in enumerate(rows):
        close = row["close"]
        if seeking_high:
            left_window = rows[index - left:index + 1] if index >= left else []
            left_high_confirmed = bool(
                left_window
                and row["high"] >= max(item["high"] for item in left_window)
            )
            if left_high_confirmed and (
                candidate_high is None or row["high"] >= candidate_high["price"]
            ):
                candidate_high = {
                    "index": index,
                    "timestamp": row["timestamp"],
                    "price": row["high"],
                }
            if (
                candidate_high is not None
                and index - candidate_high["index"] >= right
                and close <= candidate_high["price"] * (1.0 - reversal)
            ):
                pivots.append(dict(candidate_high))
                seeking_high = False
                trough_close = close
                trough_index = index
                rebound_high = None
                candidate_high = None
        else:
            if close < trough_close:
                trough_close = close
                trough_index = index
                rebound_high = None
            elif index > trough_index:
                if rebound_high is None or row["high"] > rebound_high["price"]:
                    rebound_high = {
                        "index": index,
                        "timestamp": row["timestamp"],
                        "price": row["high"],
                    }
            if close >= trough_close * (1.0 + reversal):
                seeking_high = True
                candidate_high = dict(rebound_high) if rebound_high else {
                    "index": index,
                    "timestamp": row["timestamp"],
                    "price": row["high"],
                }
                trough_close = None
                trough_index = None
                rebound_high = None

    return pivots


def format_daily_pivot_low_sequence(pivots, session_date):
    """Format KST-session pivot lows as compact P1..Pn labels."""
    target_date = str(session_date or "").strip()
    if not target_date:
        return ""
    kst = timezone(timedelta(hours=9))
    daily = []
    seen = set()
    for pivot in list(pivots or []):
        if not isinstance(pivot, dict):
            continue
        timestamp = _finite(pivot.get("timestamp"))
        if timestamp is None:
            continue
        try:
            local_date = datetime.fromtimestamp(
                timestamp, tz=timezone.utc
            ).astimezone(kst).date().isoformat()
        except (OverflowError, OSError, ValueError):
            continue
        if local_date != target_date:
            continue
        identity = _pivot_identity(pivot)
        if identity and identity not in seen:
            seen.add(identity)
            daily.append(pivot)
    count = len(daily)
    if not count:
        return ""
    labels = [f"P{index}" for index in range(1, count + 1)]
    if count > 8:
        labels = labels[:3] + ["…"] + labels[-3:]
    return " → ".join(labels)


def confirmed_inverse_pivot_lows(
    candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS
):
    """Find strict local lows after the configured right-side bars complete."""
    rows = _clean_bars(candles)
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))
    pivots = []
    stop = len(rows) - right
    for index in range(left, max(left, stop)):
        low = rows[index]["low"]
        left_values = [rows[pos]["low"] for pos in range(index - left, index)]
        right_values = [rows[pos]["low"] for pos in range(index + 1, index + right + 1)]
        if left_values and right_values and low < min(left_values) and low < min(right_values):
            pivots.append({
                "index": index,
                "timestamp": rows[index]["timestamp"],
                "price": low,
            })
    return pivots


def confirmed_pivot_highs(candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS):
    """Find standard local swing highs after the configured right-side bars complete."""
    rows = _clean_bars(candles)
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))
    pivots = []
    stop = len(rows) - right
    for index in range(left, max(left, stop)):
        high = rows[index]["high"]
        left_values = [rows[pos]["high"] for pos in range(index - left, index)]
        right_values = [rows[pos]["high"] for pos in range(index + 1, index + right + 1)]
        if left_values and right_values and high > max(left_values) and high > max(right_values):
            pivots.append({
                "index": index,
                "timestamp": rows[index]["timestamp"],
                "price": high,
            })
    return pivots


def confirmed_pivot_lows(candles, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS):
    """Find standard local swing lows; retain the legacy function as an alias."""
    return confirmed_inverse_pivot_lows(
        candles, left_bars=left_bars, right_bars=right_bars
    )


def _average_true_range(rows, period=14):
    """Return a simple ATR from completed OHLC bars, or None when unavailable."""
    rows = list(rows or [])
    if len(rows) < 2:
        return None
    ranges = []
    start = max(1, len(rows) - max(2, int(period)))
    for index in range(start, len(rows)):
        row = rows[index]
        previous_close = _finite(rows[index - 1].get("close"), None)
        high = _finite(row.get("high"), None)
        low = _finite(row.get("low"), None)
        if previous_close is None or high is None or low is None:
            continue
        ranges.append(max(high - low, abs(high - previous_close), abs(low - previous_close)))
    return sum(ranges) / len(ranges) if ranges else None


def _pivot_identity(pivot):
    if not isinstance(pivot, dict):
        return ""
    timestamp = _finite(pivot.get("timestamp"), None)
    price = _finite(pivot.get("price"), None)
    index = _finite(pivot.get("index"), -1)
    if timestamp is None or price is None or price <= 0:
        return ""
    return f"{int(timestamp)}:{int(index)}:{price:.8f}"


def _pivot_key(previous_pivot, latest_pivot):
    previous_identity = _pivot_identity(previous_pivot)
    latest_identity = _pivot_identity(latest_pivot)
    if not previous_identity or not latest_identity:
        return ""
    return f"VERTEX:{previous_identity}>{latest_identity}"


def _pivot_label(pivot):
    if not isinstance(pivot, dict):
        return "-"
    try:
        index = int(float(pivot.get("index", -1)))
        timestamp = float(pivot["timestamp"])
        price = float(pivot["price"])
        clock = datetime.fromtimestamp(
            timestamp, tz=timezone.utc
        ).astimezone(timezone(timedelta(hours=9))).strftime("%H:%M:%S")
        return f"#{index}@{clock} {price:.4f}"
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return "-"


def analyze_vertex_detection(
    candles,
    current_price,
    *,
    previous_direction="",
    previous_pivot_high=None,
    previous_pivot_low=None,
    last_entry_direction="",
    left_bars=LEFT_BARS,
    right_bars=RIGHT_BARS,
    min_reversal_pct=MIN_REVERSAL_PCT,
):
    """Track inverse-pivot highs and reverse only on confirmed opposite structure breaks.

    Historical pivots seed the initial direction. After initialization, a new
    pivot high updates the comparison baseline but cannot reverse direction by
    itself; two completed closes beyond the opposite support/resistance are
    required.
    """
    rows = _clean_bars(candles)
    price = _finite(current_price)
    saved_direction = str(previous_direction or "").upper().strip()
    if saved_direction not in {"BULLISH", "BEARISH"}:
        saved_direction = ""
    saved_entry_direction = str(last_entry_direction or "").upper().strip()
    if saved_entry_direction not in {"BULLISH", "BEARISH"}:
        saved_entry_direction = ""
    saved_pivot = (
        dict(previous_pivot_high)
        if isinstance(previous_pivot_high, dict) else None
    )
    saved_pivot_low = (
        dict(previous_pivot_low)
        if isinstance(previous_pivot_low, dict) else None
    )
    saved_timestamp = _finite((saved_pivot or {}).get("timestamp"), 0.0) or 0.0
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))

    result = {
        "ready": False,
        "direction": saved_direction or "WAIT",
        "previous_direction": saved_direction or "WAIT",
        "structure_pattern": "UNCONFIRMED",
        "current_price": price,
        "pivot_highs": [],
        "pivot_lows": [],
        "previous_pivot_high": saved_pivot,
        "latest_pivot_high": saved_pivot,
        "previous_pivot_low": saved_pivot_low,
        "latest_pivot_low": saved_pivot_low,
        "breakout_confirmed": False,
        "breakout_level": None,
        "trigger_type": "PIVOT",
        "pivot_early_exit_triggered": False,
        "pivot_early_exit_direction": "",
        "pivot_early_exit_type": "",
        "pivot_early_exit_level": None,
        "pivot_early_exit_atr": None,
        "pivot_early_exit_buffer": None,
        "pivot_early_exit_key": "",
        "pivot_early_exit_reason": "",
        "high_change": None,
        "high_change_pct": None,
        "pivot_key": "",
        "new_vertex": False,
        "direction_changed": False,
        "bootstrap": False,
        "entry_direction": "",
        "bullish_setup": False,
        "bearish_setup": False,
        "diagnostic": "VERTEX_DETECTION_V1=WAIT",
        "reason": "",
        "min_reversal_pct": round(max(0.0, _finite(min_reversal_pct, MIN_REVERSAL_PCT)), 4),
    }
    required_bars = max(MIN_BARS, left + right + 2)
    if len(rows) < required_bars:
        result["reason"] = f"완료 1분봉 부족({len(rows)}/{required_bars})"
        result["diagnostic"] = f"VERTEX_WAIT bars={len(rows)}/{required_bars}"
        result["ready"] = bool(saved_direction)
        return result
    if price is None or price <= 0:
        result["reason"] = "SOXL 현재가 없음"
        result["diagnostic"] = "VERTEX_WAIT price=N/A"
        result["ready"] = bool(saved_direction)
        return result

    pivots = confirmed_inverse_pivot_highs(
        rows, left_bars=left, right_bars=right,
        min_reversal_pct=min_reversal_pct,
    )
    low_pivots = confirmed_pivot_lows(
        rows, left_bars=left, right_bars=right
    )
    regular_high_pivots = confirmed_pivot_highs(
        rows, left_bars=left, right_bars=right
    )
    latest_low_pivot = low_pivots[-1] if low_pivots else saved_pivot_low
    latest_regular_high = regular_high_pivots[-1] if regular_high_pivots else None
    result["pivot_lows"] = low_pivots
    result["pivot_low_count"] = len(low_pivots)
    result["latest_pivot_low"] = dict(latest_low_pivot) if latest_low_pivot else None
    result["regular_pivot_highs"] = regular_high_pivots[-8:]
    result["regular_pivot_lows"] = low_pivots[-8:]
    result["latest_regular_pivot_high"] = dict(latest_regular_high) if latest_regular_high else None

    # Standard pivots are independent position-exit levels. They never change
    # the official inverse-pivot direction. Completed closes and an ATR buffer
    # filter marginal touches and wick-only breaks.
    atr_value = _average_true_range(rows, period=14)
    early_exit = None
    if atr_value is not None and atr_value > 0 and rows:
        buffer_value = atr_value * PIVOT_EARLY_EXIT_ATR_MULTIPLIER
        last_close = rows[-1]["close"]
        if saved_direction == "BULLISH" and latest_low_pivot:
            support = _finite(latest_low_pivot.get("price"), None)
            if support is not None and last_close < support - buffer_value:
                early_exit = {
                    "direction": "BULLISH", "kind": "PIVOT_LOW_BREAK",
                    "level": support, "atr": atr_value, "buffer": buffer_value,
                    "pivot": latest_low_pivot,
                    "key": f"PIVOT_EARLY_EXIT:BULLISH:{_pivot_identity(latest_low_pivot)}",
                    "reason": (
                        f"일반 피봇 저점 {support:.4f}에서 ATR 완충폭 "
                        f"{buffer_value:.4f} 포함 하향 이탈 — SOXL 조기 매도"
                    ),
                }
        elif saved_direction == "BEARISH" and latest_regular_high:
            resistance = _finite(latest_regular_high.get("price"), None)
            if resistance is not None and last_close > resistance + buffer_value:
                early_exit = {
                    "direction": "BEARISH", "kind": "PIVOT_HIGH_BREAK",
                    "level": resistance, "atr": atr_value, "buffer": buffer_value,
                    "pivot": latest_regular_high,
                    "key": f"PIVOT_EARLY_EXIT:BEARISH:{_pivot_identity(latest_regular_high)}",
                    "reason": (
                        f"일반 피봇 고점 {resistance:.4f}에서 ATR 완충폭 "
                        f"{buffer_value:.4f} 포함 상향 돌파 — SOXS 조기 매도"
                    ),
                }

    def apply_early_exit():
        if not early_exit:
            return
        result.update({
            "pivot_early_exit_triggered": True,
            "pivot_early_exit_direction": early_exit["direction"],
            "pivot_early_exit_type": early_exit["kind"],
            "pivot_early_exit_level": round(early_exit["level"], 8),
            "pivot_early_exit_atr": round(early_exit["atr"], 8),
            "pivot_early_exit_buffer": round(early_exit["buffer"], 8),
            "pivot_early_exit_key": early_exit["key"],
            "pivot_early_exit_reason": early_exit["reason"],
            "reason": early_exit["reason"] + f" | 공식 방향 {saved_direction} 유지",
            "diagnostic": (
                f"VERTEX_DETECTION_V1 | {early_exit['kind']} "
                f"| pivot={early_exit['level']:.4f} | ATR14={early_exit['atr']:.4f} "
                f"| buffer={early_exit['buffer']:.4f} | close={rows[-1]['close']:.4f} "
                f"| 조기청산=Y | 공식방향={saved_direction}"
            ),
        })
    result["bar_count"] = len(rows)
    result["last_bar_timestamp"] = rows[-1]["timestamp"]
    result["pivot_highs"] = pivots[-8:]
    result["pivot_high_count"] = len(pivots)

    if saved_pivot is None:
        if len(pivots) >= 2:
            previous_pivot, latest_pivot = pivots[-2:]
            previous_price = float(previous_pivot["price"])
            latest_price = float(latest_pivot["price"])
            change = latest_price - previous_price
            change_pct = (latest_price / previous_price - 1.0) * 100.0
            direction = (
                "BULLISH" if change > 0
                else "BEARISH" if change < 0 else "WAIT"
            )
            result.update({
                "ready": direction in {"BULLISH", "BEARISH"},
                "direction": direction,
                "previous_direction": saved_direction or "WAIT",
                "structure_pattern": (
                    "HIGHER_VERTEX" if change > 0
                    else "LOWER_VERTEX" if change < 0 else "EQUAL_VERTEX"
                ),
                "previous_pivot_high": dict(previous_pivot),
                "latest_pivot_high": dict(latest_pivot),
                "previous_pivot_low": saved_pivot_low,
                "latest_pivot_low": dict(latest_low_pivot) if latest_low_pivot else None,
                "high_change": round(change, 8),
                "high_change_pct": round(change_pct, 6),
                "pivot_key": _pivot_key(previous_pivot, latest_pivot),
                "bootstrap": True,
                "reason": (
                    "초기 역피봇 기준점 설정 — 과거 두 고점으로 현재 방향만 초기화"
                    if direction in {"BULLISH", "BEARISH"}
                    else "초기 역피봇 두 고점이 같음 — 새 역피봇 대기"
                ),
            })
            result["diagnostic"] = (
                "VERTEX_DETECTION_V1 | 초기화 "
                f"{_pivot_label(previous_pivot)} → {_pivot_label(latest_pivot)} "
                f"| 변화={change:+.4f} ({change_pct:+.4f}%) "
                f"| 방향={direction} | 신규 주문 신호=N"
            )
            return result

        if len(pivots) == 1:
            result.update({
                "latest_pivot_high": dict(pivots[-1]),
                "latest_pivot_low": dict(latest_low_pivot) if latest_low_pivot else None,
                "bootstrap": True,
                "reason": "첫 역피봇 고점 저장 — 다음 역피봇과 비교 대기",
                "diagnostic": (
                    f"VERTEX_WAIT first={_pivot_label(pivots[-1])} "
                    "| compare=NEXT_CONFIRMED_VERTEX"
                ),
            })
        else:
            result["reason"] = "확정 역피봇 고점 없음"
            result["diagnostic"] = "VERTEX_WAIT confirmed_high=0"
        return result

    # Two completed 1m closes beyond the last confirmed structure level
    # override a stale direction. Intrabar wicks do not trigger a reversal.
    recent_closes = [row["close"] for row in rows[-2:]]
    breakout_direction = ""
    breakout_level = None
    trigger_type = ""
    if saved_direction == "BEARISH" and saved_pivot is not None:
        resistance = _finite(saved_pivot.get("price"), None)
        if resistance is not None and len(recent_closes) == 2 and all(c > resistance for c in recent_closes):
            breakout_direction, breakout_level, trigger_type = "BULLISH", resistance, "RESISTANCE_BREAKOUT"
    elif saved_direction == "BULLISH" and saved_pivot_low is not None:
        support = _finite(saved_pivot_low.get("price"), None)
        if support is not None and len(recent_closes) == 2 and all(c < support for c in recent_closes):
            breakout_direction, breakout_level, trigger_type = "BEARISH", support, "SUPPORT_BREAKDOWN"

    if breakout_direction:
        # Keep one stable identity for the same structural break. Using the
        # latest candle timestamp here made a sustained breakout look like a
        # fresh signal every minute.
        breakout_anchor = (
            _pivot_identity(saved_pivot)
            if breakout_direction == "BULLISH"
            else _pivot_identity(saved_pivot_low)
        )
        pivot_key = (
            f"VERTEX_BREAKOUT:{'UP' if breakout_direction == 'BULLISH' else 'DOWN'}:"
            f"{breakout_anchor}:{breakout_level:.8f}"
        )
        result.update({
            "ready": True,
            "direction": breakout_direction,
            "previous_direction": saved_direction,
            "structure_pattern": trigger_type,
            "previous_pivot_high": dict(saved_pivot) if saved_pivot else None,
            "latest_pivot_high": dict(saved_pivot) if saved_pivot else None,
            "previous_pivot_low": dict(saved_pivot_low) if saved_pivot_low else None,
            "latest_pivot_low": dict(latest_low_pivot) if latest_low_pivot else None,
            "pivot_key": pivot_key,
            "new_vertex": True,
            "direction_changed": True,
            "breakout_confirmed": True,
            "breakout_level": breakout_level,
            "trigger_type": trigger_type,
            "entry_direction": breakout_direction,
            "bullish_setup": breakout_direction == "BULLISH",
            "bearish_setup": breakout_direction == "BEARISH",
            "reason": (
                f"2개 완료 1분봉 종가가 역피봇 고점 {breakout_level:.4f} 상향 돌파 — BULLISH"
                if breakout_direction == "BULLISH"
                else f"2개 완료 1분봉 종가가 역피봇 저점 {breakout_level:.4f} 하향 이탈 — BEARISH"
            ),
            "diagnostic": (
                f"VERTEX_DETECTION_V1 | {trigger_type} | 기준={breakout_level:.4f} "
                f"| 완료봉 종가={recent_closes[0]:.4f},{recent_closes[1]:.4f} "
                f"| 방향={breakout_direction} | 방향전환=Y"
            ),
        })
        return result

    new_pivots = [
        pivot for pivot in pivots
        if (_finite(pivot.get("timestamp"), 0.0) or 0.0) > saved_timestamp
    ]
    if not new_pivots:
        result.update({
            "ready": bool(saved_direction),
            "direction": saved_direction or "WAIT",
            "previous_direction": saved_direction or "WAIT",
            "latest_pivot_high": dict(saved_pivot),
            "previous_pivot_low": saved_pivot_low,
            "latest_pivot_low": dict(latest_low_pivot) if latest_low_pivot else None,
            "reason": "새 역피봇 미확정 — 마지막 방향 유지(구조 돌파 2봉 확인 대기)",
            "diagnostic": (
                f"VERTEX_DETECTION_V1 | 마지막 고점={_pivot_label(saved_pivot)} "
                f"| 방향={saved_direction or 'WAIT'} | 신규역피봇 대기"
            ),
        })
        apply_early_exit()
        return result

    # Process the earliest pending vertex; the runtime stores this baseline,
    # allowing the next minute to process the next vertex without skipping it.
    latest_pivot = new_pivots[0]
    previous_pivot = saved_pivot
    previous_price = _finite(previous_pivot.get("price"), None)
    latest_price = _finite(latest_pivot.get("price"), None)
    if previous_price is None or latest_price is None or previous_price <= 0:
        result["reason"] = "역피봇 고점 가격 데이터 오류"
        result["ready"] = bool(saved_direction)
        return result

    change = latest_price - previous_price
    change_pct = (latest_price / previous_price - 1.0) * 100.0
    if latest_price > previous_price:
        pattern = "HIGHER_VERTEX"
    elif latest_price < previous_price:
        pattern = "LOWER_VERTEX"
    else:
        pattern = "EQUAL_VERTEX"

    # A new inverse-pivot high is an observation, not an automatic reversal.
    # Once a direction is established, only the opposite two-completed-close
    # structure break above may reverse it: resistance for BEARISH -> BULLISH,
    # support for BULLISH -> BEARISH. This prevents a lower high from cancelling
    # a confirmed bullish resistance breakout while price remains above support.
    direction = saved_direction or (
        "BULLISH" if change > 0
        else "BEARISH" if change < 0 else "WAIT"
    )
    direction_changed = False
    if saved_direction == "BULLISH":
        reason = (
            "새 역피봇 고점 하락 관찰 — BULLISH 유지, 지지선 2봉 이탈 대기"
            if pattern == "LOWER_VERTEX"
            else "새 역피봇 고점 확인 — BULLISH 유지"
        )
    elif saved_direction == "BEARISH":
        reason = (
            "새 역피봇 고점 상승 관찰 — BEARISH 유지, 저항선 2봉 돌파 대기"
            if pattern == "HIGHER_VERTEX"
            else "새 역피봇 고점 확인 — BEARISH 유지"
        )
    else:
        reason = "저장된 방향 없음 — 역피봇 비교로 초기 방향 설정"

    # Startup bootstrap restores direction without replaying a historical trade.
    # The first new vertex in that direction may still create its first BUY.
    # Once the adapter records an accepted/adopted entry for this direction,
    # subsequent same-direction vertices are observer-only.
    entry_direction = (
        direction
        if direction in {"BULLISH", "BEARISH"}
        and saved_entry_direction != direction
        and not early_exit
        else ""
    )
    pivot_key = _pivot_key(previous_pivot, latest_pivot)
    result.update({
        "ready": direction in {"BULLISH", "BEARISH"},
        "direction": direction,
        "previous_direction": saved_direction or "WAIT",
        "structure_pattern": pattern,
        "previous_pivot_high": dict(previous_pivot),
        "latest_pivot_high": dict(latest_pivot),
        "previous_pivot_low": saved_pivot_low,
        "latest_pivot_low": dict(latest_low_pivot) if latest_low_pivot else None,
        "high_change": round(change, 8),
        "high_change_pct": round(change_pct, 6),
        "pivot_key": pivot_key,
        "new_vertex": True,
        "direction_changed": direction_changed,
        "entry_direction": entry_direction,
        "bullish_setup": bool(entry_direction == "BULLISH"),
        "bearish_setup": bool(entry_direction == "BEARISH"),
        "reason": reason,
        "diagnostic": (
            "VERTEX_DETECTION_V1 | "
            f"이전 역피봇={_pivot_label(previous_pivot)} → "
            f"새 역피봇={_pivot_label(latest_pivot)} "
            f"| 변화={change:+.4f} ({change_pct:+.4f}%) "
            f"| 방향={direction} "
            f"| 방향전환={'Y' if direction_changed else 'N'} "
            f"| 현재가={price:.4f}"
        ),
    })
    apply_early_exit()
    return result


def analyze_usa_vertex_detection(
    soxl_bars,
    *,
    soxl_price,
    source_key="",
    previous_direction="",
    previous_pivot_high=None,
    previous_pivot_low=None,
    last_entry_direction="",
    left_bars=LEFT_BARS,
    right_bars=RIGHT_BARS,
    min_reversal_pct=MIN_REVERSAL_PCT,
):
    """Build the shared platform-neutral trade signal from SOXL vertices."""
    vertex = analyze_vertex_detection(
        soxl_bars,
        soxl_price,
        previous_direction=previous_direction,
        previous_pivot_high=previous_pivot_high,
        previous_pivot_low=previous_pivot_low,
        last_entry_direction=last_entry_direction,
        left_bars=left_bars,
        right_bars=right_bars,
        min_reversal_pct=min_reversal_pct,
    )
    direction = str(vertex.get("direction") or "WAIT").upper()
    entry_direction = str(vertex.get("entry_direction") or "").upper()
    signal_key = str(vertex.get("pivot_key") or "") if entry_direction else ""

    def exit_spec(held_direction):
        opposite = "BEARISH" if held_direction == "BULLISH" else "BULLISH"
        early_exit = bool(
            vertex.get("pivot_early_exit_triggered")
            and str(vertex.get("pivot_early_exit_direction") or "").upper() == held_direction
        )
        reversal_exit = bool(vertex.get("direction_changed") and direction == opposite)
        triggered = early_exit or reversal_exit
        return {
            "triggered": triggered,
            "signal_direction": (
                held_direction if early_exit
                else entry_direction if reversal_exit else ""
            ),
            "signal_key": (
                str(vertex.get("pivot_early_exit_key") or "") if early_exit
                else signal_key if reversal_exit else ""
            ),
            "reason_code": (
                "PIVOT_EARLY_EXIT" if early_exit
                else "VERTEX_SUPPORT_BREAKDOWN"
                if reversal_exit and vertex.get("trigger_type") == "SUPPORT_BREAKDOWN"
                else "VERTEX_RESISTANCE_BREAKOUT"
                if reversal_exit and vertex.get("trigger_type") == "RESISTANCE_BREAKOUT"
                else ""
            ),
            "reason": (
                str(vertex.get("pivot_early_exit_reason") or "일반 피봇 ATR 이탈 — 보유 포지션 조기 청산")
                if early_exit
                else "확정 지지선 2개 완료봉 종가 하향 이탈"
                if reversal_exit and vertex.get("trigger_type") == "SUPPORT_BREAKDOWN"
                else "확정 저항선 2개 완료봉 종가 상향 돌파"
                if reversal_exit and vertex.get("trigger_type") == "RESISTANCE_BREAKOUT"
                else ""
            ),
        }

    previous = vertex.get("previous_pivot_high") or {}
    latest = vertex.get("latest_pivot_high") or {}
    strategy_reason = (
        f"SOXL {vertex.get('reason')}"
        if vertex.get("ready")
        else f"SOXL 역피봇 데이터 대기: {vertex.get('reason')}"
    )
    entry_reason = (
        "저항선 2개 완료봉 종가 상향 돌파 — SOXL BULLISH, SOXL 매수"
        if entry_direction == "BULLISH" and vertex.get("trigger_type") == "RESISTANCE_BREAKOUT"
        else "지지선 2개 완료봉 종가 하향 이탈 — SOXL BEARISH, SOXS 매수"
        if entry_direction == "BEARISH" and vertex.get("trigger_type") == "SUPPORT_BREAKDOWN"
        else "초기 방향 설정 — " + ("SOXL" if entry_direction == "BULLISH" else "SOXS") + " 매수"
        if entry_direction in {"BULLISH", "BEARISH"} else ""
    )
    trade_signal = make_strategy_signal(
        market="USA",
        strategy_id=STRATEGY_ID,
        source_key=source_key,
        status="READY" if vertex.get("ready") else "WAIT",
        entry={
            "direction": entry_direction,
            "ticker": "SOXL" if entry_direction == "BULLISH" else "SOXS",
            "signal_key": signal_key,
            "reason_code": (
                "VERTEX_RESISTANCE_BREAKOUT"
                if entry_direction == "BULLISH" and vertex.get("trigger_type") == "RESISTANCE_BREAKOUT"
                else "VERTEX_SUPPORT_BREAKDOWN"
                if entry_direction == "BEARISH" and vertex.get("trigger_type") == "SUPPORT_BREAKDOWN"
                else "VERTEX_INITIAL_DIRECTION"
                if entry_direction in {"BULLISH", "BEARISH"} else ""
            ),
            "reason": entry_reason,
        },
        exit_by_direction={
            "BULLISH": exit_spec("BULLISH"),
            "BEARISH": exit_spec("BEARISH"),
        },
        evidence={
            "summary": strategy_reason,
            "observations": [{
                "symbol": "SOXL",
                "structure": vertex.get("structure_pattern") or "UNCONFIRMED",
                "price": _finite(vertex.get("current_price")),
                "currency": "$",
                "previous_inverse_pivot_high": _finite(previous.get("price")),
                "latest_inverse_pivot_high": _finite(latest.get("price")),
            "latest_inverse_pivot_low": _finite((vertex.get("latest_pivot_low") or {}).get("price")),
            "breakout_confirmed": bool(vertex.get("breakout_confirmed")),
            "breakout_level": _finite(vertex.get("breakout_level")),
            }],
            "confirmation": str(vertex.get("diagnostic") or ""),
        },
        reason=strategy_reason,
    )
    return {
        "ready": bool(vertex.get("ready")),
        "market_direction": direction,
        "market_direction_reason": str(vertex.get("reason") or ""),
        "entry_direction": entry_direction,
        "exit_bullish_position": bool(
            (vertex.get("direction_changed") and direction == "BEARISH")
            or (vertex.get("pivot_early_exit_triggered") and vertex.get("pivot_early_exit_direction") == "BULLISH")
        ),
        "exit_bearish_position": bool(
            (vertex.get("direction_changed") and direction == "BULLISH")
            or (vertex.get("pivot_early_exit_triggered") and vertex.get("pivot_early_exit_direction") == "BEARISH")
        ),
        "setup_key": signal_key or str(vertex.get("pivot_key") or ""),
        "source_key": source_key,
        "vertex": vertex,
        "soxl": {
            "ready": bool(vertex.get("ready")),
            "structure_pattern": vertex.get("structure_pattern") or "UNCONFIRMED",
            "bullish_setup": bool(vertex.get("bullish_setup")),
            "bearish_setup": bool(vertex.get("bearish_setup")),
            "latest_hh": dict(latest) if direction == "BULLISH" and latest else None,
            "latest_lh": dict(latest) if direction == "BEARISH" and latest else None,
            "reason": str(vertex.get("reason") or ""),
            "diagnostic": str(vertex.get("diagnostic") or ""),
        },
        "reason": strategy_reason,
        "trade_signal": trade_signal,
    }


# Shared confirmed-pivot history helper used by V3.
STRUCTURE_HISTORY_MAX_PIVOTS = 2000

def _merge_confirmed_pivot_history(history, detected, *, max_items=STRUCTURE_HISTORY_MAX_PIVOTS):
    """Merge newly confirmed pivots into a timestamp-ordered, de-duplicated history."""
    merged = {}
    for pivot in list(history or []) + list(detected or []):
        if not isinstance(pivot, dict):
            continue
        timestamp = _finite(pivot.get("timestamp"), None)
        price = _finite(pivot.get("price"), None)
        index = _finite(pivot.get("index"), -1)
        if timestamp is None or price is None or price <= 0:
            continue
        # Timestamp + price remains stable when the SQLite rolling window shifts.
        key = f"{int(timestamp)}:{price:.8f}"
        merged.setdefault(key, {
            "timestamp": float(timestamp),
            "price": float(price),
            "index": int(index) if index is not None else -1,
        })
    ordered = sorted(merged.values(), key=lambda item: (item["timestamp"], item["price"]))
    return ordered[-max(1, int(max_items)):]


# Standard pivots are a second, symmetric reversal confirmation path inside V3.
V3_STANDARD_PIVOT_LEFT_BARS = 3
V3_STANDARD_PIVOT_RIGHT_BARS = 3
V3_PIVOT_REVERSAL_CONFIRMATION_BARS = 5
V3_PIVOT_REVERSAL_MAX_GAP_SECONDS = 90.0


def _find_standard_pivot_close_reversal(
    rows, pivots, *, direction, anchor_timestamp=0.0,
):
    """Find five consecutive completed closes away from a confirmed standard pivot.

    For BEARISH, a confirmed standard pivot high must be followed by five
    consecutive lower closes. For BULLISH, a standard pivot low must be
    followed by five consecutive higher closes. The pivot candle is the
    reference close; the five subsequent candles count toward the streak.
    Any equal/opposite close or missing-minute gap resets the streak.
    """
    rows = list(rows or [])
    target = str(direction or "").upper().strip()
    if target not in {"BULLISH", "BEARISH"}:
        return None
    anchor = max(0.0, _finite(anchor_timestamp, 0.0) or 0.0)
    expected_type = "STANDARD_PIVOT_LOW" if target == "BULLISH" else "STANDARD_PIVOT_HIGH"
    for pivot in list(pivots or []):
        if not isinstance(pivot, dict):
            continue
        index = int(_finite(pivot.get("index"), -1) or -1)
        timestamp = _finite(pivot.get("timestamp"), None)
        pivot_price = _finite(pivot.get("price"), None)
        if (
            index < 0 or index >= len(rows)
            or timestamp is None or timestamp <= anchor
            or pivot_price is None or pivot_price <= 0
        ):
            continue
        previous_close = _finite(rows[index].get("close"), None)
        previous_timestamp = _finite(rows[index].get("timestamp"), None)
        if previous_close is None or previous_timestamp is None:
            continue
        streak = 0
        streak_closes = []
        for row in rows[index + 1:]:
            close = _finite(row.get("close"), None)
            stamp = _finite(row.get("timestamp"), None)
            if close is None or stamp is None:
                streak = 0
                streak_closes = []
                continue
            gap = stamp - previous_timestamp
            if gap <= 0 or gap > V3_PIVOT_REVERSAL_MAX_GAP_SECONDS:
                streak = 0
                streak_closes = []
            moved_in_direction = (
                close > previous_close if target == "BULLISH"
                else close < previous_close
            )
            if moved_in_direction:
                streak += 1
                streak_closes.append(round(close, 8))
            else:
                streak = 0
                streak_closes = []
            previous_close = close
            previous_timestamp = stamp
            if streak >= V3_PIVOT_REVERSAL_CONFIRMATION_BARS:
                key = (
                    f"VERTEX_V3_{expected_type}_5_"
                    f"{_pivot_identity(pivot)}:{int(stamp)}:{target}"
                )
                return {
                    "direction": target,
                    "pivot_type": expected_type,
                    "pivot": dict(pivot),
                    "pivot_price": round(pivot_price, 8),
                    "consecutive_bars": streak,
                    "required_bars": V3_PIVOT_REVERSAL_CONFIRMATION_BARS,
                    "completed_closes": list(streak_closes[-V3_PIVOT_REVERSAL_CONFIRMATION_BARS:]),
                    "confirmation_timestamp": stamp,
                    "confirmation_close": round(close, 8),
                    "key": key,
                }
    return None


# Vertex Detection V3: rolling 7-completed-1m-bar pivot confirmation.
STRATEGY_ID_V3 = "VERTEX_DETECTION_V3"
V3_LEFT_SIDE_BARS = 4  # includes the candidate candle itself
V3_RIGHT_SIDE_BARS = 3
V3_LEFT_COMPARISON_BARS = V3_LEFT_SIDE_BARS - 1
V3_CONFIRMATION_WINDOW = V3_LEFT_SIDE_BARS + V3_RIGHT_SIDE_BARS


def analyze_vertex_detection_v3(
    candles,
    current_price,
    *,
    previous_direction="",
    previous_pivot_high=None,
    last_entry_direction="",
    pivot_high_history=None,
    pivot_reversal_anchor_timestamp=0.0,
):
    """Confirm inverse pivots and symmetric 5-close reversals from standard pivots.

    Existing inverse-pivot rules remain active. In addition, while BULLISH, a
    confirmed standard pivot high followed by five consecutive lower completed
    1m closes confirms BEARISH; while BEARISH, a standard pivot low followed by
    five consecutive higher completed closes confirms BULLISH.
    """
    rows = _clean_bars(candles)
    price = _finite(current_price)
    saved_direction = str(previous_direction or "").upper().strip()
    if saved_direction not in {"BULLISH", "BEARISH"}:
        saved_direction = ""
    saved_entry = str(last_entry_direction or "").upper().strip()
    if saved_entry not in {"BULLISH", "BEARISH"}:
        saved_entry = ""
    saved_high = dict(previous_pivot_high) if isinstance(previous_pivot_high, dict) else None
    reversal_anchor = max(0.0, _finite(pivot_reversal_anchor_timestamp, 0.0) or 0.0)

    result = {
        "algorithm": STRATEGY_ID_V3,
        "timeframe": "1M_4L_3R",
        "ready": False,
        "direction": saved_direction or "WAIT",
        "previous_direction": saved_direction or "WAIT",
        "structure_pattern": "UNCONFIRMED",
        "current_price": price,
        "bar_count": len(rows),
        "pivot_highs": [],
        "pivot_high_count": 0,
        "standard_pivot_highs": [],
        "standard_pivot_lows": [],
        "latest_standard_pivot_high": None,
        "latest_standard_pivot_low": None,
        "pivot_reversal": None,
        "pivot_reversal_confirmed": False,
        "pivot_reversal_anchor_timestamp": reversal_anchor,
        "previous_pivot_high": saved_high,
        "latest_pivot_high": saved_high,
        "new_vertex": False,
        "direction_changed": False,
        "bootstrap": not bool(saved_direction),
        "entry_direction": "",
        "breakout_confirmed": False,
        "breakout_level": None,
        "trigger_type": "PIVOT_WAIT",
        "pivot_key": "",
        "high_change": None,
        "high_change_pct": None,
        "reason": "",
        "diagnostic": "",
    }
    if len(rows) < V3_CONFIRMATION_WINDOW:
        result["reason"] = (
            f"완료 1분봉 부족({len(rows)}/{V3_CONFIRMATION_WINDOW}) "
            "| 좌측 4개(후보 포함) + 우측 3개 필요"
        )
        result["diagnostic"] = (
            f"VERTEX_V3_WAIT bars={len(rows)}/{V3_CONFIRMATION_WINDOW} "
            "left=4(including_candidate) right=3"
        )
        return result
    if price is None or price <= 0:
        result["reason"] = "SOXL 현재가 없음"
        result["diagnostic"] = "VERTEX_V3_WAIT price=N/A"
        return result

    # The helper's left_bars counts bars strictly before the candidate.
    # 3 prior + candidate + 3 later = 7 completed 1-minute candles.
    detected_highs = confirmed_inverse_pivot_highs(
        rows,
        left_bars=V3_LEFT_COMPARISON_BARS,
        right_bars=V3_RIGHT_SIDE_BARS,
        min_reversal_pct=MIN_REVERSAL_PCT,
    )
    highs = _merge_confirmed_pivot_history(pivot_high_history, detected_highs)
    standard_highs = confirmed_pivot_highs(
        rows, left_bars=V3_STANDARD_PIVOT_LEFT_BARS,
        right_bars=V3_STANDARD_PIVOT_RIGHT_BARS,
    )
    standard_lows = confirmed_pivot_lows(
        rows, left_bars=V3_STANDARD_PIVOT_LEFT_BARS,
        right_bars=V3_STANDARD_PIVOT_RIGHT_BARS,
    )
    result.update({
        "pivot_highs": highs,
        "standard_pivot_highs": standard_highs[-2000:],
        "standard_pivot_lows": standard_lows[-2000:],
        "latest_standard_pivot_high": dict(standard_highs[-1]) if standard_highs else None,
        "latest_standard_pivot_low": dict(standard_lows[-1]) if standard_lows else None,
        "pivot_high_count": len(highs),
        "last_bar_timestamp": rows[-1]["timestamp"],
        "last_completed_close": rows[-1]["close"],
        "inverse_pivot_confirmation_pct": MIN_REVERSAL_PCT,
    })

    previous_high_timestamp = _finite((saved_high or {}).get("timestamp"), 0.0) or 0.0
    new_highs = [
        item for item in highs
        if (_finite(item.get("timestamp"), 0.0) or 0.0) > previous_high_timestamp
    ]
    new_pivot = new_highs[0] if new_highs else None
    prior_high = saved_high
    latest_high = dict(new_pivot) if new_pivot else dict(saved_high) if saved_high else (
        dict(highs[-1]) if highs else None
    )
    direction = saved_direction or "WAIT"
    direction_changed = False
    bootstrap = not bool(saved_direction)
    new_vertex = bool(new_pivot)
    breakdown = False
    breakdown_level = None
    trigger_type = "PIVOT_WAIT"
    entry_direction = ""
    high_change = None
    high_change_pct = None

    latest_close = float(rows[-1]["close"])
    if not saved_direction and len(highs) >= 2:
        prior_high = dict(highs[-2])
        latest_high = dict(highs[-1])
        high_change = float(latest_high["price"]) - float(prior_high["price"])
        high_change_pct = high_change / float(prior_high["price"]) * 100.0
        if high_change > 0:
            direction = "BULLISH"
            trigger_type = "BOOTSTRAP_HIGHER_INVERSE_PIVOT"
            result["structure_pattern"] = "HIGHER_INVERSE_PIVOT"
        elif latest_close < float(prior_high["price"]):
            direction = "BEARISH"
            trigger_type = "BOOTSTRAP_INVERSE_PIVOT_CLOSE_BREAKDOWN"
            breakdown = True
            breakdown_level = float(prior_high["price"])
            result["structure_pattern"] = "INVERSE_PIVOT_CLOSE_BREAKDOWN"
        else:
            direction = "WAIT"
            trigger_type = "PIVOT_BASELINE_WAIT"
            result["structure_pattern"] = "LOWER_INVERSE_PIVOT_NOT_BROKEN"
        result["bootstrap"] = True
        new_vertex = True
        result["previous_pivot_high"] = prior_high
        result["latest_pivot_high"] = latest_high
        result["high_change"] = round(high_change, 8)
        result["high_change_pct"] = round(high_change_pct, 6)
        result["reason"] = (
            "초기 역피봇 고점 상승으로 BULLISH 기준 방향 설정"
            if direction == "BULLISH" else
            f"초기 기준 역피봇 {breakdown_level:.4f} 아래 완료 1분봉 종가 — BEARISH 기준 방향 설정"
            if direction == "BEARISH" else
            "초기 역피봇 고점 하락만으로는 BEARISH 확정하지 않음 — 기준선 종가 이탈 대기"
        )
    else:
        # Check the old, already-confirmed horizontal level before advancing
        # the baseline to a newly completed pivot. A single completed close
        # below the level is sufficient; the intrabar low is never consulted.
        if (
            saved_direction == "BULLISH"
            and prior_high is not None
            and latest_close < float(prior_high["price"])
        ):
            direction = "BEARISH"
            direction_changed = True
            breakdown = True
            breakdown_level = float(prior_high["price"])
            trigger_type = "INVERSE_PIVOT_CLOSE_BREAKDOWN"
            result["structure_pattern"] = "INVERSE_PIVOT_CLOSE_BREAKDOWN"
            result["reason"] = (
                f"완료 1분봉 종가 {latest_close:.4f}가 이전 역피봇 기준선 "
                f"{breakdown_level:.4f} 아래로 하향 통과 — BEARISH"
            )
            if new_pivot is not None:
                # Consume a pivot confirmed on the breakdown candle so the
                # same pivot cannot be replayed as a fresh reversal next cycle.
                latest_high = dict(new_pivot)
                result["latest_pivot_high"] = dict(new_pivot)
                result["high_change"] = round(
                    float(new_pivot["price"]) - float(prior_high["price"]), 8
                )
                result["high_change_pct"] = round(
                    (float(new_pivot["price"]) / float(prior_high["price"]) - 1.0) * 100.0,
                    6,
                )
        elif new_pivot is not None and prior_high is not None:
            high_change = float(new_pivot["price"]) - float(prior_high["price"])
            high_change_pct = high_change / float(prior_high["price"]) * 100.0
            if high_change > 0:
                direction = "BULLISH"
                direction_changed = bool(saved_direction == "BEARISH")
                trigger_type = "HIGHER_INVERSE_PIVOT"
                result["structure_pattern"] = "HIGHER_INVERSE_PIVOT"
                result["reason"] = (
                    f"새 역피봇 고점 {float(new_pivot['price']):.4f}이 이전 "
                    f"{float(prior_high['price']):.4f}보다 높음 — BULLISH"
                )
            else:
                direction = saved_direction or "WAIT"
                trigger_type = "LOWER_INVERSE_PIVOT_OBSERVATION"
                result["structure_pattern"] = "LOWER_INVERSE_PIVOT"
                result["reason"] = (
                    "새 역피봇 고점 하락 관찰 — 이것만으로 BEARISH 전환하지 않고 "
                    "이전 역피봇 기준선의 완료봉 종가 하향 이탈을 대기"
                    if direction == "BULLISH" else
                    "새 역피봇 고점 하락 관찰 — BEARISH 방향 유지"
                )
            latest_high = dict(new_pivot)
            result["previous_pivot_high"] = dict(prior_high)
            result["latest_pivot_high"] = dict(new_pivot)
            result["high_change"] = round(high_change, 8)
            result["high_change_pct"] = round(high_change_pct, 6)
        else:
            direction = saved_direction or "WAIT"
            result["reason"] = (
                "확정 역피봇 고점 없음 — 7개 완료 1분봉(좌4·우3) 검출 대기"
                if not highs else
                "새 역피봇 미확정 — 마지막 공식 방향 유지"
            )
            result["structure_pattern"] = "NO_NEW_INVERSE_PIVOT"
            if prior_high is None and highs:
                latest_high = dict(highs[-1])
                result["latest_pivot_high"] = dict(latest_high)
                result["previous_pivot_high"] = None


    # The standard-pivot reversal is an additional direction trigger, not an
    # alternative data source. It is evaluated only if the existing inverse
    # pivot rules did not already change direction on this completed bar.
    pivot_reversal = None
    if not direction_changed and saved_direction == "BULLISH" and direction == "BULLISH":
        pivot_reversal = _find_standard_pivot_close_reversal(
            rows, standard_highs, direction="BEARISH",
            anchor_timestamp=reversal_anchor,
        )
    elif not direction_changed and saved_direction == "BEARISH" and direction == "BEARISH":
        pivot_reversal = _find_standard_pivot_close_reversal(
            rows, standard_lows, direction="BULLISH",
            anchor_timestamp=reversal_anchor,
        )

    if pivot_reversal:
        target = pivot_reversal["direction"]
        direction = target
        direction_changed = True
        new_vertex = True
        entry_direction = target
        trigger_type = (
            "STANDARD_PIVOT_LOW_5_UP" if target == "BULLISH"
            else "STANDARD_PIVOT_HIGH_5_DOWN"
        )
        result["structure_pattern"] = (
            "STANDARD_PIVOT_LOW_5_UP" if target == "BULLISH"
            else "STANDARD_PIVOT_HIGH_5_DOWN"
        )
        result["reason"] = (
            f"정피봇 저점 {pivot_reversal['pivot_price']:.4f} 이후 "
            f"완료 1분봉 종가 {V3_PIVOT_REVERSAL_CONFIRMATION_BARS}개 연속 상승 — BULLISH"
            if target == "BULLISH" else
            f"정피봇 고점 {pivot_reversal['pivot_price']:.4f} 이후 "
            f"완료 1분봉 종가 {V3_PIVOT_REVERSAL_CONFIRMATION_BARS}개 연속 하락 — BEARISH"
        )
        result["pivot_reversal"] = dict(pivot_reversal)
        result["pivot_reversal_confirmed"] = True

    if pivot_reversal:
        result["pivot_key"] = pivot_reversal["key"]
    elif breakdown:
        new_vertex = True
        direction_changed = bool(saved_direction == "BULLISH")
        entry_direction = "BEARISH" if direction_changed else ""
        result["breakout_confirmed"] = True
        result["breakout_level"] = round(float(breakdown_level), 8)
        result["pivot_key"] = (
            f"VERTEX_V3_BREAKDOWN:{_pivot_identity(prior_high)}"
        )
    elif new_pivot is not None:
        result["pivot_key"] = _pivot_key(prior_high, new_pivot)
        if direction_changed:
            entry_direction = direction
        elif (
            direction == "BULLISH"
            and saved_direction == "BULLISH"
            and saved_entry != "BULLISH"
        ):
            # One first-entry opportunity after a restored/bootstrap direction;
            # same-direction subsequent pivots do not create duplicate buys.
            entry_direction = "BULLISH"

    result.update({
        "ready": direction in {"BULLISH", "BEARISH"},
        "direction": direction,
        "previous_direction": saved_direction or "WAIT",
        "direction_changed": direction_changed,
        "new_vertex": new_vertex,
        "bootstrap": bootstrap,
        "entry_direction": entry_direction,
        "trigger_type": trigger_type,
        "high_change": round(high_change, 8) if high_change is not None else None,
        "high_change_pct": round(high_change_pct, 6) if high_change_pct is not None else None,
        "pivot_key": result.get("pivot_key") or (
            _pivot_identity(latest_high) if latest_high else ""
        ),
        "pivot_reversal": dict(pivot_reversal) if pivot_reversal else None,
        "pivot_reversal_confirmed": bool(pivot_reversal),
        "pivot_reversal_anchor_timestamp": reversal_anchor,
    })
    if direction == "WAIT":
        result["entry_direction"] = ""
    previous_text = f"{float(prior_high['price']):.4f}" if prior_high else "N/A"
    latest_text = f"{float(latest_high['price']):.4f}" if latest_high else "N/A"
    result["diagnostic"] = (
        f"VERTEX_DETECTION_V3 | 1M 7-bar pivot (left=4 incl. candidate, right=3) "
        f"| inverse_high={previous_text}->{latest_text} "
        f"| close={latest_close:.4f} "
        f"| standard_highs={len(standard_highs)} standard_lows={len(standard_lows)} "
        f"| reversal={pivot_reversal['pivot_type'] if pivot_reversal else 'NONE'} "
        f"| trigger={trigger_type} | direction={direction}"
    )
    return result


def analyze_usa_vertex_detection_v3(
    soxl_bars, *, soxl_price, source_key="", previous_direction="",
    previous_pivot_high=None, last_entry_direction="",
    pivot_high_history=None, pivot_reversal_anchor_timestamp=0.0,
):
    """Create the USA trade signal for V3's completed 1m Vertex strategy."""
    vertex = analyze_vertex_detection_v3(
        soxl_bars,
        soxl_price,
        previous_direction=previous_direction,
        previous_pivot_high=previous_pivot_high,
        last_entry_direction=last_entry_direction,
        pivot_high_history=pivot_high_history,
        pivot_reversal_anchor_timestamp=pivot_reversal_anchor_timestamp,
    )
    direction = str(vertex.get("direction") or "WAIT").upper().strip()
    entry_direction = str(vertex.get("entry_direction") or "").upper().strip()
    previous_direction = str(vertex.get("previous_direction") or "WAIT").upper().strip()
    signal_key = str(vertex.get("pivot_key") or source_key) if entry_direction else str(vertex.get("pivot_key") or "")

    direction_changed = bool(vertex.get("direction_changed"))
    trigger_type = str(vertex.get("trigger_type") or "")
    bearish_reason_code = (
        "VERTEX_V3_STANDARD_PIVOT_5_DOWN"
        if trigger_type == "STANDARD_PIVOT_HIGH_5_DOWN"
        else "VERTEX_V3_INVERSE_PIVOT_CLOSE_BREAKDOWN"
    )
    bullish_reason_code = (
        "VERTEX_V3_STANDARD_PIVOT_5_UP"
        if trigger_type == "STANDARD_PIVOT_LOW_5_UP"
        else "VERTEX_V3_HIGHER_INVERSE_PIVOT"
    )
    exit_by_direction = {
        "BULLISH": {
            "triggered": bool(direction_changed and previous_direction == "BULLISH" and direction == "BEARISH"),
            "signal_direction": direction if direction_changed else "",
            "signal_key": signal_key,
            "reason_code": bearish_reason_code if direction_changed and direction == "BEARISH" else "",
            "reason": str(vertex.get("reason") or "") if direction_changed and direction == "BEARISH" else "",
        },
        "BEARISH": {
            "triggered": bool(direction_changed and previous_direction == "BEARISH" and direction == "BULLISH"),
            "signal_direction": direction if direction_changed else "",
            "signal_key": signal_key,
            "reason_code": bullish_reason_code if direction_changed and direction == "BULLISH" else "",
            "reason": str(vertex.get("reason") or "") if direction_changed and direction == "BULLISH" else "",
        },
    }
    ticker = "SOXL" if entry_direction == "BULLISH" else "SOXS" if entry_direction == "BEARISH" else ""
    reversal = vertex.get("pivot_reversal") if isinstance(vertex.get("pivot_reversal"), dict) else {}
    entry_reason = (
        f"정피봇 저점 {reversal.get('pivot_price', 0.0):.4f} 이후 완료 1분봉 종가 5개 연속 상승 — SOXL 매수"
        if entry_direction == "BULLISH" and trigger_type == "STANDARD_PIVOT_LOW_5_UP" else
        f"새 역피봇 고점 상승 확인 — SOXL 매수"
        if entry_direction == "BULLISH" else
        f"정피봇 고점 {reversal.get('pivot_price', 0.0):.4f} 이후 완료 1분봉 종가 5개 연속 하락 — SOXS 매수"
        if entry_direction == "BEARISH" and trigger_type == "STANDARD_PIVOT_HIGH_5_DOWN" else
        f"완료 1분봉 종가가 이전 역피봇 기준선 {_finite(vertex.get('breakout_level'), 0.0):.4f} 하향 통과 — SOXS 매수"
        if entry_direction == "BEARISH" else ""
    )
    reason = f"SOXL {vertex.get('reason') or '역피봇 대기'}"
    trade_signal = make_strategy_signal(
        market="USA",
        strategy_id=STRATEGY_ID_V3,
        source_key=source_key,
        status="READY" if vertex.get("ready") else "WAIT",
        entry={
            "direction": entry_direction,
            "ticker": ticker,
            "signal_key": signal_key if entry_direction else "",
            "reason_code": (
                bullish_reason_code if entry_direction == "BULLISH"
                else bearish_reason_code if entry_direction == "BEARISH"
                else ""
            ),
            "reason": entry_reason,
        },
        exit_by_direction=exit_by_direction,
        evidence={
            "summary": reason,
            "observations": [{
                "symbol": "SOXL",
                "structure": vertex.get("structure_pattern") or "UNCONFIRMED",
                "price": _finite(vertex.get("current_price")),
                "currency": "$",
                "previous_inverse_pivot": _finite((vertex.get("previous_pivot_high") or {}).get("price")),
                "latest_inverse_pivot": _finite((vertex.get("latest_pivot_high") or {}).get("price")),
                "standard_pivot_reversal": dict(reversal) if reversal else None,
            }],
            "confirmation": str(vertex.get("diagnostic") or ""),
        },
        reason=reason,
    )
    return {
        "ready": bool(vertex.get("ready")),
        "market_direction": direction,
        "market_direction_reason": str(vertex.get("reason") or ""),
        "last_confirmed_direction": direction if direction in {"BULLISH", "BEARISH"} else previous_direction,
        "entry_direction": entry_direction,
        "exit_bullish_position": bool(direction_changed and previous_direction == "BULLISH" and direction == "BEARISH"),
        "exit_bearish_position": bool(direction_changed and previous_direction == "BEARISH" and direction == "BULLISH"),
        "setup_key": signal_key,
        "source_key": source_key,
        "vertex": vertex,
        "soxl": {
            "ready": bool(vertex.get("ready")),
            "structure_pattern": vertex.get("structure_pattern") or "UNCONFIRMED",
            "reason": str(vertex.get("reason") or ""),
            "diagnostic": str(vertex.get("diagnostic") or ""),
        },
        "reason": reason,
        "trade_signal": trade_signal,
    }
