"""Pre-entry loss-risk gate for USA SOXL/SOXS strategy signals.

The evaluator is deterministic and uses completed OHLC bars only. It never sends
orders. WAIT/BLOCK consumes the candidate signal; a new completed structure or
RAPID event is required for a later attempt.
"""
from __future__ import annotations

import math


def _number(value, default=None):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if math.isfinite(result) else default


def _ema(values, period):
    if not values:
        return []
    alpha = 2.0 / (float(period) + 1.0)
    result = []
    current = None
    for value in values:
        current = float(value) if current is None else alpha * float(value) + (1.0 - alpha) * current
        result.append(current)
    return result


def _median(values):
    rows = sorted(float(value) for value in values if _number(value) is not None)
    if not rows:
        return None
    middle = len(rows) // 2
    if len(rows) % 2:
        return rows[middle]
    return (rows[middle - 1] + rows[middle]) / 2.0


def _clean_bars(bars):
    by_timestamp = {}
    for row in list(bars or []):
        if not isinstance(row, dict):
            continue
        stamp = _number(row.get("timestamp"))
        open_price = _number(row.get("open"))
        high = _number(row.get("high"))
        low = _number(row.get("low"))
        close = _number(row.get("close"))
        if (
            stamp is None or stamp <= 0 or open_price is None or high is None
            or low is None or close is None
            or min(open_price, high, low, close) <= 0
            or high < max(open_price, close) or low > min(open_price, close) or high < low
        ):
            continue
        by_timestamp[int(stamp)] = {
            "timestamp": float(int(stamp)), "open": open_price,
            "high": high, "low": low, "close": close,
        }
    return [by_timestamp[key] for key in sorted(by_timestamp)]


def evaluate_usa_entry_risk(bars, direction, *, now_ts=None, minimum_bars=30):
    direction = str(direction or "").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        return {"status": "BLOCK", "allowed": False, "risk_score": 100, "reasons": ["INVALID_DIRECTION"]}

    rows = _clean_bars(bars)
    if len(rows) < max(15, int(minimum_bars)):
        return {
            "status": "WAIT", "allowed": False, "risk_score": 100,
            "reasons": [f"INSUFFICIENT_COMPLETED_BARS:{len(rows)}"],
            "bars": len(rows),
        }

    latest = rows[-1]
    if now_ts is not None:
        now_value = _number(now_ts)
        if now_value is None:
            return {"status": "WAIT", "allowed": False, "risk_score": 100, "reasons": ["INVALID_CLOCK"]}
        age = max(0.0, now_value - (latest["timestamp"] + 60.0))
        if age > 180.0:
            return {
                "status": "WAIT", "allowed": False, "risk_score": 100,
                "reasons": [f"STALE_COMPLETED_BAR:{age:.0f}s"], "bar_age_sec": round(age, 1),
            }

    recent = rows[-6:]
    gaps = [
        recent[index]["timestamp"] - recent[index - 1]["timestamp"]
        for index in range(1, len(recent))
    ]
    if any(gap <= 0.0 or gap > 180.0 for gap in gaps):
        return {"status": "WAIT", "allowed": False, "risk_score": 100, "reasons": ["COMPLETED_BAR_GAP"]}

    true_ranges = []
    for index, bar in enumerate(rows):
        prev_close = rows[index - 1]["close"] if index else bar["close"]
        true_ranges.append(max(
            bar["high"] - bar["low"],
            abs(bar["high"] - prev_close),
            abs(bar["low"] - prev_close),
        ))
    atr = sum(true_ranges[-14:]) / min(14, len(true_ranges))
    if atr <= 0.0:
        return {"status": "WAIT", "allowed": False, "risk_score": 100, "reasons": ["INVALID_ATR"]}

    closes = [bar["close"] for bar in rows]
    ema9 = _ema(closes, 9)[-1]
    ema5 = _ema(closes, 5)[-1]
    ema13 = _ema(closes, 13)[-1]
    current = latest["close"]
    extension_atr = (
        (current - ema9) / atr if direction == "BULLISH"
        else (ema9 - current) / atr
    )
    move3_pct = (
        (current / rows[-4]["close"] - 1.0) * 100.0
        if len(rows) >= 4 and rows[-4]["close"] > 0 else 0.0
    )
    bar_range = max(0.0, latest["high"] - latest["low"])
    body = abs(latest["close"] - latest["open"])
    upper_wick = max(0.0, latest["high"] - max(latest["open"], latest["close"]))
    lower_wick = max(0.0, min(latest["open"], latest["close"]) - latest["low"])
    close_location = (
        (latest["close"] - latest["low"]) / bar_range if bar_range > 0 else 0.5
    )
    opposing_wick = upper_wick if direction == "BULLISH" else lower_wick
    close_rejection = close_location <= 0.40 if direction == "BULLISH" else close_location >= 0.60
    wick_rejection = bool(
        bar_range > 0.0 and opposing_wick >= max(body * 1.8, atr * 0.18)
        and close_rejection
    )

    median_range = _median(true_ranges[-21:-1])
    volatility_ratio = bar_range / median_range if median_range and median_range > 0 else 1.0

    stop_reference = (
        min(bar["low"] for bar in rows[-7:-1])
        if direction == "BULLISH"
        else max(bar["high"] for bar in rows[-7:-1])
    )
    stop_distance_atr = (
        (current - stop_reference) / atr
        if direction == "BULLISH"
        else (stop_reference - current) / atr
    )

    same_direction_move = move3_pct if direction == "BULLISH" else -move3_pct
    opposing_move = -same_direction_move

    risk_score = 0
    reasons = []
    if extension_atr >= 2.2:
        risk_score += 40
        reasons.append(f"PRICE_EXTENDED:{extension_atr:.2f}ATR")
    elif extension_atr >= 1.6:
        risk_score += 25
        reasons.append(f"PRICE_STRETCHED:{extension_atr:.2f}ATR")

    if wick_rejection:
        risk_score += 35
        reasons.append("ENTRY_CANDLE_REJECTION")

    if opposing_move >= 0.40:
        risk_score += 30
        reasons.append(f"SHORT_MOMENTUM_OPPOSES:{opposing_move:.2f}%")
    elif same_direction_move >= 1.80:
        risk_score += 25
        reasons.append(f"CHASE_EXTENSION:{same_direction_move:.2f}%")

    if volatility_ratio >= 2.6:
        risk_score += 25
        reasons.append(f"VOLATILITY_SPIKE:{volatility_ratio:.2f}x")

    if stop_distance_atr > 2.2:
        risk_score += 25
        reasons.append(f"STOP_DISTANCE_TOO_WIDE:{stop_distance_atr:.2f}ATR")

    trend_conflict = (
        direction == "BULLISH" and ema5 < ema13 and ema5 < _ema(closes, 5)[-2]
    ) or (
        direction == "BEARISH" and ema5 > ema13 and ema5 > _ema(closes, 5)[-2]
    )
    if trend_conflict:
        risk_score += 20
        reasons.append("SHORT_TREND_CONFLICT")

    if risk_score >= 60:
        status = "BLOCK"
    elif risk_score >= 35:
        status = "WAIT"
    else:
        status = "ALLOW"

    return {
        "status": status,
        "allowed": status == "ALLOW",
        "risk_score": min(100, risk_score),
        "reasons": reasons or ["NO_MATERIAL_PRE_ENTRY_RISK"],
        "direction": direction,
        "bars": len(rows),
        "latest_timestamp": latest["timestamp"],
        "latest_close": current,
        "atr": atr,
        "atr_pct": atr / current * 100.0,
        "ema9": ema9,
        "ema5": ema5,
        "ema13": ema13,
        "extension_atr": round(extension_atr, 3),
        "move3_pct": round(move3_pct, 4),
        "wick_rejection": wick_rejection,
        "volatility_ratio": round(volatility_ratio, 3),
        "stop_distance_atr": round(stop_distance_atr, 3),
        "trend_conflict": bool(trend_conflict),
    }
