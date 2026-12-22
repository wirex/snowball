"""SOXL structure-confirmed direction strategy using completed candles."""
from __future__ import annotations

from math import isfinite

VERSION = "12.22.10"
STRATEGY_ID = "PIVOT_BREAKOUT_V2"
TIMEFRAME_SECONDS = 180
PIVOT_LEFT = 2
PIVOT_RIGHT = 2
PIVOT_MIN_REVERSAL_PCT = 0.005
BULLISH_BREAKOUT_PCT = 0.004
BEARISH_BREAKDOWN_PCT = 0.004
# 50/30/20 are diagnostic score weights. Structure remains a hard direction gate.
STRUCTURE_WEIGHT = 0.50
TREND_WEIGHT = 0.30
MOMENTUM_WEIGHT = 0.20
MIN_DIRECTION_SCORE = 60.0
TREND_FAST_PERIOD = 5
TREND_SLOW_PERIOD = 20
MOMENTUM_LOOKBACK = 3


def _num(row, key):
    try:
        value = float(row.get(key))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None
    return value if isfinite(value) else None


def _aggregate_completed_3m(bars_1m, now_ts):
    buckets = {}
    for row in bars_1m if isinstance(bars_1m, list) else []:
        if not isinstance(row, dict):
            continue
        stamp = _num(row, "timestamp")
        values = [_num(row, key) for key in ("open", "high", "low", "close")]
        if stamp is None or any(v is None or v <= 0 for v in values):
            continue
        bucket = int(stamp // TIMEFRAME_SECONDS) * TIMEFRAME_SECONDS
        if bucket + TIMEFRAME_SECONDS > now_ts:
            continue
        minute = int(stamp // 60) * 60
        buckets.setdefault(bucket, {})[minute] = row

    result = []
    for bucket in sorted(buckets):
        rows = buckets[bucket]
        expected = (bucket, bucket + 60, bucket + 120)
        if any(ts not in rows for ts in expected):
            continue
        first, middle, last = (rows[ts] for ts in expected)
        highs = [_num(item, "high") for item in (first, middle, last)]
        lows = [_num(item, "low") for item in (first, middle, last)]
        result.append({
            "timestamp": float(bucket),
            "open": _num(first, "open"),
            "high": max(highs),
            "low": min(lows),
            "close": _num(last, "close"),
            "volume": sum(_num(item, "volume") or 0.0 for item in (first, middle, last)),
        })
    return result


def _confirmed_pivots(bars, field, is_high):
    pivots = []
    for index in range(PIVOT_LEFT, len(bars) - PIVOT_RIGHT):
        value = bars[index][field]
        left = [row[field] for row in bars[index - PIVOT_LEFT:index]]
        right = [row[field] for row in bars[index + 1:index + PIVOT_RIGHT + 1]]
        if is_high:
            valid = all(value >= v for v in left) and all(value > v for v in right)
            reversal = (value / min(row["low"] for row in bars[index-PIVOT_LEFT:index])) - 1
        else:
            valid = all(value <= v for v in left) and all(value < v for v in right)
            reversal = (max(row["high"] for row in bars[index+1:index+PIVOT_RIGHT+1]) / value) - 1
        if valid and value > 0 and reversal >= PIVOT_MIN_REVERSAL_PCT:
            pivots.append(bars[index])
    return pivots



def _latest_confirmed_pivot_high(bars):
    """Compatibility helper used by focused pivot tests and diagnostics."""
    pivots = _confirmed_pivots(bars, "high", True)
    return pivots[-1] if pivots else None

def _trend_signal(bars_5m):
    closes = [_num(row, "close") for row in bars_5m if isinstance(row, dict)]
    closes = [value for value in closes if value is not None and value > 0]
    if len(closes) < TREND_SLOW_PERIOD:
        return "WAIT", None
    fast = sum(closes[-TREND_FAST_PERIOD:]) / TREND_FAST_PERIOD
    slow = sum(closes[-TREND_SLOW_PERIOD:]) / TREND_SLOW_PERIOD
    latest = closes[-1]
    if latest > fast and fast > slow:
        return "BULLISH", {"close": latest, "sma5": fast, "sma20": slow}
    if latest < fast and fast < slow:
        return "BEARISH", {"close": latest, "sma5": fast, "sma20": slow}
    return "WAIT", {"close": latest, "sma5": fast, "sma20": slow}


def evaluate_strategy(market, bars_1m, bars_5m, context):
    market = str(market or "").upper().strip()
    context = context if isinstance(context, dict) else {}
    state = dict(context.get("state") or {})
    if market != "USA":
        return {
            "status": "WAIT", "direction": "WAIT", "candidate_direction": "WAIT",
            "reason": "PIVOT_BREAKOUT_V2는 USA/SOXL 전용",
            "selected_pattern": STRATEGY_ID, "entry_allowed": False,
            "signal_event": False, "state": state,
        }
    try:
        now_ts = float(context.get("now_ts") or 0.0)
    except (TypeError, ValueError, OverflowError):
        now_ts = 0.0

    bars = _aggregate_completed_3m(bars_1m, now_ts)
    if len(bars) < 8:
        return {
            "status": "DATA_WAIT", "direction": "WAIT", "candidate_direction": "WAIT",
            "reason": f"완료 3분봉 부족({len(bars)}/8)",
            "selected_pattern": STRATEGY_ID, "entry_allowed": False,
            "signal_event": False, "state": state,
            "diagnostics": {"completed_3m_bars": len(bars)},
        }

    highs = _confirmed_pivots(bars, "high", True)
    lows = _confirmed_pivots(bars, "low", False)
    trend, trend_data = _trend_signal(bars_5m if isinstance(bars_5m, list) else [])
    latest = bars[-1]
    close = latest["close"]
    previous_direction = str(state.get("last_accepted_direction") or "WAIT").upper()
    if previous_direction not in {"BULLISH", "BEARISH"}:
        previous_direction = "WAIT"

    structure = "WAIT"
    structure_data = {}
    bullish_breakout = bearish_breakdown = False
    if len(highs) >= 2 and len(lows) >= 2:
        prior_high, last_high = highs[-2], highs[-1]
        prior_low, last_low = lows[-2], lows[-1]
        hh = last_high["high"] > prior_high["high"]
        hl = last_low["low"] > prior_low["low"]
        lh = last_high["high"] < prior_high["high"]
        ll = last_low["low"] < prior_low["low"]
        bullish_breakout = close >= last_high["high"] * (1 + BULLISH_BREAKOUT_PCT)
        bearish_breakdown = close <= last_low["low"] * (1 - BEARISH_BREAKDOWN_PCT)
        # A confirmed break of the latest opposing swing invalidates the
        # prior pivot sequence. Do not require a *new* LH+LL pair after price
        # has already broken below the latest confirmed swing low (or a new
        # HH+HL pair after a bullish BOS). The aligned completed 5m trend is
        # the directional confirmation; the pivot break is the structure gate.
        if bullish_breakout and trend == "BULLISH":
            structure = "BULLISH"
        elif bearish_breakdown and trend == "BEARISH":
            structure = "BEARISH"
        elif bullish_breakout and not bearish_breakdown:
            structure = "BULLISH"
        elif bearish_breakdown and not bullish_breakout:
            structure = "BEARISH"
        structure_data = {
            "prior_pivot_high": prior_high["high"], "latest_pivot_high": last_high["high"],
            "prior_pivot_low": prior_low["low"], "latest_pivot_low": last_low["low"],
            "hh": hh, "hl": hl, "lh": lh, "ll": ll,
            "bullish_breakout_level": last_high["high"] * (1 + BULLISH_BREAKOUT_PCT),
            "bearish_breakdown_level": last_low["low"] * (1 - BEARISH_BREAKDOWN_PCT),
            "structure_trigger": (
                "BOS_UP" if bullish_breakout
                else "BOS_DOWN" if bearish_breakdown
                else "WAIT"
            ),
        }

    momentum = "WAIT"
    momentum_pct = None
    if len(bars) > MOMENTUM_LOOKBACK:
        base = bars[-1-MOMENTUM_LOOKBACK]["close"]
        if base > 0:
            momentum_pct = close / base - 1
            if momentum_pct > 0:
                momentum = "BULLISH"
            elif momentum_pct < 0:
                momentum = "BEARISH"

    # Weighted diagnostic score: aligned inputs add their configured share.
    def score_for(direction):
        score = 0.0
        if structure == direction:
            score += STRUCTURE_WEIGHT * 100
        if trend == direction:
            score += TREND_WEIGHT * 100
        if momentum == direction:
            score += MOMENTUM_WEIGHT * 100
        return round(score, 2)

    bullish_score = score_for("BULLISH")
    bearish_score = score_for("BEARISH")
    candidate = "WAIT"
    reason = "구조·추세·모멘텀 정렬 대기"
    # Structure is mandatory. Neither trend nor momentum can override it.
    if structure == "BULLISH" and trend == "BULLISH" and bullish_score >= MIN_DIRECTION_SCORE:
        candidate = "BULLISH"
        reason = "기준 고점 BOS 돌파 및 5분 상승 추세 확인"
    elif structure == "BEARISH" and trend == "BEARISH" and bearish_score >= MIN_DIRECTION_SCORE:
        candidate = "BEARISH"
        reason = "기준 저점 BOS 이탈 및 5분 하락 추세 확인"
    elif structure == "WAIT":
        reason = "단순 저점 반등/단기 모멘텀은 방향 전환으로 인정하지 않음 — 구조 확인 대기"
    elif structure in {"BULLISH", "BEARISH"} and trend != structure:
        reason = f"{structure} 구조 후보이나 5분 추세({trend}) 불일치 — WAIT"

    event = bool(candidate in {"BULLISH", "BEARISH"} and candidate != previous_direction)
    if event:
        state["last_accepted_direction"] = candidate
        state["last_signal_timestamp"] = float(latest["timestamp"])
        state["last_signal_pattern"] = STRATEGY_ID
    # Keep the last confirmed official direction during ordinary pullbacks
    # and mixed 5m conditions. A reversal is accepted only when the opposite
    # BOS and its aligned completed-5m trend are both confirmed above.
    # Missing 5m history is not a trend confirmation and must remain WAIT.
    direction_hold_active = bool(
        candidate == "WAIT"
        and previous_direction in {"BULLISH", "BEARISH"}
        and trend_data is not None
    )
    if candidate in {"BULLISH", "BEARISH"}:
        direction = candidate
    elif direction_hold_active:
        direction = previous_direction
        reason = (
            f"{reason} | 반대 BOS 및 완료 5분 추세 확인 전까지 "
            f"기존 공식 방향 {previous_direction} 유지"
        )
    else:
        direction = "WAIT"
    state["last_processed_3m_timestamp"] = float(latest["timestamp"])

    # Observer-only reversal diagnostics. Structure is calculated from completed
    # 3m aggregates, short momentum from completed 1m bars, and trend from
    # completed 5m bars. These fields never participate in the direction gate.
    if len(highs) >= 2 and len(lows) >= 2:
        swing_parts = []
        if structure_data.get("hh"):
            swing_parts.append("HH")
        elif structure_data.get("lh"):
            swing_parts.append("LH")
        if structure_data.get("hl"):
            swing_parts.append("HL")
        elif structure_data.get("ll"):
            swing_parts.append("LL")
        swing_structure = "+".join(swing_parts) if swing_parts else "MIXED"
    else:
        swing_structure = "PIVOT_WAIT"

    completed_1m = []
    for row in bars_1m if isinstance(bars_1m, list) else []:
        if not isinstance(row, dict):
            continue
        stamp = _num(row, "timestamp")
        value = _num(row, "close")
        if stamp is not None and value is not None and value > 0 and stamp + 60 <= now_ts:
            completed_1m.append((stamp, value))
    completed_1m.sort(key=lambda item: item[0])
    one_minute_change_pct = None
    if len(completed_1m) >= 4:
        base_1m = completed_1m[-4][1]
        if base_1m > 0:
            one_minute_change_pct = (completed_1m[-1][1] / base_1m - 1.0) * 100.0

    bullish_level = structure_data.get("bullish_breakout_level")
    bearish_level = structure_data.get("bearish_breakdown_level")
    bullish_distance_pct = (
        (bullish_level / close - 1.0) * 100.0
        if isinstance(bullish_level, (int, float)) and close > 0 else None
    )
    bearish_distance_pct = (
        (bearish_level / close - 1.0) * 100.0
        if isinstance(bearish_level, (int, float)) and close > 0 else None
    )
    if candidate in {"BULLISH", "BEARISH"} and candidate != previous_direction:
        reversal_progress = f"REVERSAL_CONFIRMED_{candidate}"
    elif direction_hold_active and previous_direction == "BEARISH" and (
        one_minute_change_pct is not None and one_minute_change_pct > 0
    ):
        reversal_progress = "BEARISH_PULLBACK"
    elif direction_hold_active and previous_direction == "BULLISH" and (
        one_minute_change_pct is not None and one_minute_change_pct < 0
    ):
        reversal_progress = "BULLISH_PULLBACK"
    elif direction_hold_active:
        reversal_progress = f"{previous_direction}_HOLD"
    elif trend == "WAIT" or swing_structure == "PIVOT_WAIT":
        reversal_progress = "WAITING_FOR_STRUCTURE_AND_5M"
    else:
        reversal_progress = "WAITING_FOR_OPPOSITE_BOS"

    return {
        "status": "READY", "direction": direction, "candidate_direction": candidate,
        "previous_direction": previous_direction, "signal_event": event,
        "entry_allowed": event, "trade_cycle_event": False,
        "selected_pattern": STRATEGY_ID, "reason": reason,
        "source_key": f"USA:{STRATEGY_ID}:3m:{int(latest['timestamp'])}:{direction}",
        "state": state,
        "confidence": max(bullish_score, bearish_score),
        "diagnostics": {
            "timeframe": "3m", "pivot_left": PIVOT_LEFT, "pivot_right": PIVOT_RIGHT,
            "structure": structure, "structure_weight": STRUCTURE_WEIGHT * 100,
            "trend": trend, "trend_weight": TREND_WEIGHT * 100,
            "trend_data": trend_data, "momentum": momentum,
            "momentum_pct": momentum_pct, "momentum_weight": MOMENTUM_WEIGHT * 100,
            "bullish_score": bullish_score, "bearish_score": bearish_score,
            "minimum_direction_score": MIN_DIRECTION_SCORE,
            "official_direction_hold": direction_hold_active,
            "held_direction": direction if direction_hold_active else "",
            "reversal_confirmation_required": "OPPOSITE_BOS_AND_ALIGNED_5M_TREND",
            "swing_structure": swing_structure,
            "one_minute_change_pct": one_minute_change_pct,
            "reversal_progress": reversal_progress,
            "bullish_bos_distance_pct": bullish_distance_pct,
            "bearish_bos_distance_pct": bearish_distance_pct,
            "current_3m_close": close,
            "completed_5m_trend": trend,
            "completed_5m_sma5": (trend_data or {}).get("sma5"),
            "completed_5m_sma20": (trend_data or {}).get("sma20"),
            "completed_3m_bars": len(bars), "confirmed_pivot_highs": len(highs),
            "confirmed_pivot_lows": len(lows), **structure_data,
        },
    }
