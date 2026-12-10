"""Inverse Pivot Edge V1: SOXX direction from successive confirmed pivot highs.

Only completed SOXX 1-minute candles are used. A higher confirmed inverse-pivot
high means BULLISH; a lower confirmed inverse-pivot high means BEARISH. A new
pivot at the same price carries the previous direction without creating a
trade signal. Pivot lows, HH/HL/LH/LL combinations, BOS, and VIXY are not used.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from trade_signal_contract import make_strategy_signal


LEFT_BARS = 2
RIGHT_BARS = 1
MIN_BARS = 6
STRATEGY_ID = "INVERSE_PIVOT_EDGE_V1"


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
        selected[stamp] = {
            "timestamp": stamp,
            "high": max(high, close),
            "close": close,
        }
    return [selected[key] for key in sorted(selected)]


def _confirmed_inverse_pivot_highs(rows, *, left_bars=LEFT_BARS, right_bars=RIGHT_BARS):
    """Find strict local highs only after all right-side confirmation bars close."""
    pivots = []
    stop = len(rows) - right_bars
    for index in range(left_bars, max(left_bars, stop)):
        high = rows[index]["high"]
        left = [rows[pos]["high"] for pos in range(index - left_bars, index)]
        right = [
            rows[pos]["high"]
            for pos in range(index + 1, index + right_bars + 1)
        ]
        if left and right and high > max(left) and high > max(right):
            pivots.append({
                "index": index,
                "timestamp": rows[index]["timestamp"],
                "price": high,
            })
    return pivots


def _pivot_identity(pivot):
    if not isinstance(pivot, dict):
        return ""
    try:
        return (
            f"{int(float(pivot['timestamp']))}:"
            f"{int(float(pivot.get('index', -1)))}:"
            f"{float(pivot['price']):.8f}"
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return ""


def _pivot_key(previous_pivot, latest_pivot):
    previous_identity = _pivot_identity(previous_pivot)
    latest_identity = _pivot_identity(latest_pivot)
    if not previous_identity or not latest_identity:
        return ""
    return f"INVERSE_PIVOT_HIGH:{previous_identity}>{latest_identity}"


def _pivot_label(pivot):
    if not isinstance(pivot, dict):
        return "-"
    try:
        index = int(float(pivot.get("index", -1)))
        stamp = float(pivot["timestamp"])
        price = float(pivot["price"])
        clock = datetime.fromtimestamp(
            stamp, tz=timezone.utc
        ).astimezone(timezone(timedelta(hours=9))).strftime("%H:%M:%S")
        return f"#{index}@{clock} USD {price:.4f}"
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return "-"


def analyze_inverse_pivot_edge(
    candles,
    current_price,
    *,
    previous_direction="",
    previous_pivot_high=None,
    left_bars=LEFT_BARS,
    right_bars=RIGHT_BARS,
):
    """Compare the newest confirmed pivot high with its immediately prior high.

    previous_pivot_high allows a new session to compare its first confirmed
    high with the last confirmed high saved by the previous process/session.
    """
    rows = _clean_bars(candles)
    price = _finite(current_price)
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))
    saved_direction = str(previous_direction or "").upper().strip()
    if saved_direction not in {"BULLISH", "BEARISH"}:
        saved_direction = ""
    saved_pivot = (
        dict(previous_pivot_high)
        if isinstance(previous_pivot_high, dict) else None
    )
    saved_identity = _pivot_identity(saved_pivot)

    result = {
        "ready": False,
        "direction": saved_direction or "WAIT",
        "structure_pattern": "UNCONFIRMED",
        "current_price": price,
        "pivot_highs": [],
        "previous_pivot_high": saved_pivot,
        "latest_pivot_high": None,
        "high_change": None,
        "high_change_pct": None,
        "pivot_key": "",
        "new_pivot": False,
        "new_pivot_signal": False,
        "direction_changed": False,
        "bullish_setup": False,
        "bearish_setup": False,
        "diagnostic": "INVERSE_PIVOT_EDGE_V1=WAIT",
        "reason": "",
    }
    required_bars = max(MIN_BARS, left + right + 2)
    if len(rows) < required_bars:
        result["reason"] = f"완료 1분봉 부족({len(rows)}/{required_bars})"
        result["diagnostic"] = f"INVERSE_PIVOT_WAIT bars={len(rows)}/{required_bars}"
        result["ready"] = bool(saved_direction)
        return result
    if price is None or price <= 0:
        result["reason"] = "SOXX 현재가 없음"
        result["diagnostic"] = "INVERSE_PIVOT_WAIT price=N/A"
        result["ready"] = bool(saved_direction)
        return result

    pivots = _confirmed_inverse_pivot_highs(
        rows, left_bars=left, right_bars=right
    )
    result["bar_count"] = len(rows)
    result["last_bar_timestamp"] = rows[-1]["timestamp"]
    result["pivot_highs"] = pivots[-6:]
    result["pivot_high_count"] = len(pivots)
    if not pivots:
        result["reason"] = "확정 역피봇 고점 없음"
        result["diagnostic"] = "INVERSE_PIVOT_WAIT high=0"
        result["ready"] = bool(saved_direction)
        return result

    latest = pivots[-1]
    latest_stamp = _finite(latest.get("timestamp"), 0.0) or 0.0
    saved_stamp = _finite((saved_pivot or {}).get("timestamp"), 0.0) or 0.0
    is_new_pivot = bool(
        not saved_pivot or latest_stamp > saved_stamp
    )

    # Compare the latest pivot with the immediately prior confirmed high.
    previous = None
    if len(pivots) >= 2:
        prior_in_window = pivots[-2]
        prior_stamp = _finite(prior_in_window.get("timestamp"), 0.0) or 0.0
        previous = (
            prior_in_window
            if not saved_pivot or prior_stamp > saved_stamp
            else saved_pivot
        )
    elif saved_pivot:
        previous = saved_pivot

    if previous is None:
        result.update({
            "latest_pivot_high": dict(latest),
            "new_pivot": is_new_pivot,
            "reason": "역피봇 고점 2개 비교 대기",
            "diagnostic": (
                f"INVERSE_PIVOT_WAIT first_high={_pivot_label(latest)} "
                "| previous_high=N/A"
            ),
            "ready": bool(saved_direction),
        })
        return result

    previous_price = _finite(previous.get("price"))
    latest_price = _finite(latest.get("price"))
    if previous_price is None or latest_price is None or previous_price <= 0:
        result["reason"] = "역피봇 고점 가격 데이터 오류"
        result["ready"] = bool(saved_direction)
        return result

    change = latest_price - previous_price
    change_pct = (latest_price / previous_price - 1.0) * 100.0
    higher = latest_price > previous_price
    lower = latest_price < previous_price
    equal = not higher and not lower

    if not is_new_pivot:
        direction = saved_direction or (
            "BULLISH" if higher else "BEARISH" if lower else "WAIT"
        )
        reason = "이미 처리한 역피봇 고점 — 기존 방향 유지"
    elif higher:
        direction = "BULLISH"
        reason = "새 역피봇 고점 상승 — 직전보다 높은 고점 확정"
    elif lower:
        direction = "BEARISH"
        reason = "새 역피봇 고점 하락 — 직전보다 낮은 고점 확정"
    else:
        direction = saved_direction or "WAIT"
        reason = "새 역피봇 고점 동일 — 기존 방향 유지"

    key = _pivot_key(previous, latest)
    new_signal = bool(is_new_pivot and not equal and direction in {"BULLISH", "BEARISH"})
    result.update({
        "ready": direction in {"BULLISH", "BEARISH"},
        "direction": direction,
        "structure_pattern": (
            "HIGHER_INVERSE_PIVOT" if higher
            else "LOWER_INVERSE_PIVOT" if lower
            else "EQUAL_INVERSE_PIVOT"
        ),
        "previous_pivot_high": dict(previous),
        "latest_pivot_high": dict(latest),
        "high_change": round(change, 8),
        "high_change_pct": round(change_pct, 6),
        "pivot_key": key,
        "new_pivot": is_new_pivot,
        "new_pivot_signal": new_signal,
        "direction_changed": bool(new_signal and direction != saved_direction),
        "bullish_setup": bool(new_signal and direction == "BULLISH"),
        "bearish_setup": bool(new_signal and direction == "BEARISH"),
        "reason": reason,
        "diagnostic": (
            "INVERSE_PIVOT_EDGE_V1 | "
            f"이전 고점={_pivot_label(previous)} → 새 고점={_pivot_label(latest)} "
            f"| 변화={change:+.4f} ({change_pct:+.4f}%) "
            f"| 방향={direction} | 신규역피봇={'Y' if is_new_pivot else 'N'} "
            f"| 신호={'Y' if new_signal else 'N'} | 현재가={price:.4f}"
        ),
    })
    return result


def analyze_inverse_pivot_trade(
    soxx_bars,
    *,
    soxx_price,
    source_key="",
    previous_direction="",
    previous_pivot_high=None,
    left_bars=LEFT_BARS,
    right_bars=RIGHT_BARS,
):
    """Build the shared trade-signal contract for an inverse-pivot event."""
    pivot = analyze_inverse_pivot_edge(
        soxx_bars,
        soxx_price,
        previous_direction=previous_direction,
        previous_pivot_high=previous_pivot_high,
        left_bars=left_bars,
        right_bars=right_bars,
    )
    direction = str(pivot.get("direction") or "WAIT").upper()
    entry_direction = direction if pivot.get("new_pivot_signal") else ""
    exit_bullish = bool(
        pivot.get("new_pivot_signal") and direction == "BEARISH"
    )
    exit_bearish = bool(
        pivot.get("new_pivot_signal") and direction == "BULLISH"
    )
    signal_key = str(pivot.get("pivot_key") or "") if entry_direction else ""

    def exit_spec(held_direction):
        opposite = "BEARISH" if held_direction == "BULLISH" else "BULLISH"
        triggered = bool(
            entry_direction
            and entry_direction == opposite
            and held_direction in {"BULLISH", "BEARISH"}
        )
        return {
            "triggered": triggered,
            "signal_direction": entry_direction if triggered else "",
            "signal_key": signal_key if triggered else "",
            "reason_code": (
                "INVERSE_PIVOT_HIGH_FELL"
                if triggered and entry_direction == "BEARISH"
                else "INVERSE_PIVOT_HIGH_ROSE" if triggered else ""
            ),
            "reason": (
                "새 역피봇 고점이 직전보다 낮아짐"
                if triggered and entry_direction == "BEARISH"
                else "새 역피봇 고점이 직전보다 높아짐" if triggered else ""
            ),
        }

    previous = pivot.get("previous_pivot_high") or {}
    latest = pivot.get("latest_pivot_high") or {}
    strategy_reason = (
        f"SOXX {pivot.get('reason')}"
        if pivot.get("ready")
        else f"SOXX 역피봇 데이터 대기: {pivot.get('reason')}"
    )
    entry_reason = (
        "역피봇 고점 상승 — SOXX BULLISH, SOXL 매수"
        if entry_direction == "BULLISH"
        else "역피봇 고점 하락 — SOXX BEARISH, SOXS 매수"
        if entry_direction == "BEARISH" else ""
    )
    entry_code = (
        "INVERSE_PIVOT_HIGH_RISE"
        if entry_direction == "BULLISH"
        else "INVERSE_PIVOT_HIGH_FALL"
        if entry_direction == "BEARISH" else ""
    )
    exit_specs = {
        "BULLISH": exit_spec("BULLISH"),
        "BEARISH": exit_spec("BEARISH"),
    }
    trade_signal = make_strategy_signal(
        market="USA",
        strategy_id=STRATEGY_ID,
        source_key=source_key,
        status="READY" if pivot.get("ready") else "WAIT",
        entry={
            "direction": entry_direction,
            "ticker": "SOXL" if entry_direction == "BULLISH" else "SOXS",
            "signal_key": signal_key,
            "reason_code": entry_code,
            "reason": entry_reason,
        },
        exit_by_direction=exit_specs,
        evidence={
            "summary": strategy_reason,
            "observations": [{
                "symbol": "SOXX",
                "structure": pivot.get("structure_pattern") or "UNCONFIRMED",
                "price": _finite(pivot.get("current_price")),
                "currency": "$",
                "previous_inverse_pivot_high": _finite(previous.get("price")),
                "latest_inverse_pivot_high": _finite(latest.get("price")),
            }],
            "confirmation": str(pivot.get("diagnostic") or ""),
        },
        reason=strategy_reason,
    )
    return {
        "ready": bool(pivot.get("ready")),
        "market_direction": direction,
        "market_direction_reason": str(pivot.get("reason") or ""),
        "entry_direction": entry_direction,
        "exit_bullish_position": exit_bullish,
        "exit_bearish_position": exit_bearish,
        "setup_key": signal_key,
        "exit_bullish_key": exit_specs["BULLISH"]["signal_key"],
        "exit_bearish_key": exit_specs["BEARISH"]["signal_key"],
        "inverse_pivot": pivot,
        "reason": strategy_reason,
        "trade_signal": trade_signal,
    }
