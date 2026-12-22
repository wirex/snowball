"""SOXL structure-confirmed direction strategy using completed candles."""
from __future__ import annotations

from math import isfinite

from usa_rapid_move import evaluate_usa_rapid_move

VERSION = "12.22.14"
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
RAPID_STRUCTURE_MOMENTUM_MIN_PCT = 0.10
RAPID_STRUCTURE_CONTINUATION_MIN_PCT = 0.10
RAPID_STRUCTURE_CANDIDATE_KEY = "rapid_structure_candidate"
MICRO_STRUCTURE_LOOKBACK_BARS = 3
MICRO_STRUCTURE_BREAKOUT_MIN_PCT = 0.10


def _completed_one_minute_rows(bars_1m, now_ts):
    """Return unique completed 1m closes; never use a forming or stale bar."""
    by_timestamp = {}
    for row in bars_1m if isinstance(bars_1m, list) else []:
        if not isinstance(row, dict):
            continue
        stamp = _num(row, "timestamp")
        close = _num(row, "close")
        if stamp is None or close is None or stamp <= 0 or close <= 0:
            continue
        if stamp + 60.0 > now_ts:
            continue
        by_timestamp[stamp] = {"timestamp": stamp, "close": close}
    return [by_timestamp[key] for key in sorted(by_timestamp)]


def _one_minute_momentum(rows, now_ts=None):
    """Require fresh, contiguous latest-1m and rolling-3m moves to agree."""
    if len(rows) < 4:
        return {
            "direction": "WAIT",
            "latest_change_pct": None,
            "three_minute_change_pct": None,
            "ready": False,
            "age_sec": None,
        }
    recent = rows[-4:]
    gaps = [
        recent[index]["timestamp"] - recent[index - 1]["timestamp"]
        for index in range(1, len(recent))
    ]
    if any(gap <= 0 or gap > 90.0 for gap in gaps):
        return {
            "direction": "WAIT",
            "latest_change_pct": None,
            "three_minute_change_pct": None,
            "ready": False,
            "age_sec": None,
        }
    age_sec = (
        max(0.0, float(now_ts) - (recent[-1]["timestamp"] + 60.0))
        if now_ts is not None else 0.0
    )
    if age_sec > 180.0:
        return {
            "direction": "WAIT",
            "latest_change_pct": None,
            "three_minute_change_pct": None,
            "ready": False,
            "age_sec": age_sec,
        }
    previous_close = recent[-2]["close"]
    base_close = recent[0]["close"]
    current_close = recent[-1]["close"]
    latest_change_pct = (
        (current_close / previous_close - 1.0) * 100.0
        if previous_close > 0 else None
    )
    three_minute_change_pct = (
        (current_close / base_close - 1.0) * 100.0
        if base_close > 0 else None
    )
    direction = "WAIT"
    if (
        latest_change_pct is not None
        and three_minute_change_pct is not None
        and latest_change_pct > 0.0
        and three_minute_change_pct >= RAPID_STRUCTURE_MOMENTUM_MIN_PCT
    ):
        direction = "BULLISH"
    elif (
        latest_change_pct is not None
        and three_minute_change_pct is not None
        and latest_change_pct < 0.0
        and three_minute_change_pct <= -RAPID_STRUCTURE_MOMENTUM_MIN_PCT
    ):
        direction = "BEARISH"
    return {
        "direction": direction,
        "latest_change_pct": latest_change_pct,
        "three_minute_change_pct": three_minute_change_pct,
        "ready": True,
        "age_sec": age_sec,
    }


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



def _micro_structure_signal(bars):
    """Detect a fresh 3-bar HH+HL / LH+LL micro breakout before pivot confirmation."""
    if not isinstance(bars, list) or len(bars) < MICRO_STRUCTURE_LOOKBACK_BARS:
        return {
            "direction": "WAIT", "pattern": "MICRO_WAIT", "trigger": "WAIT",
            "breakout_level": None, "breakout_pct": None,
        }
    first, middle, latest = bars[-3:]
    highs = [_num(row, "high") for row in (first, middle, latest)]
    lows = [_num(row, "low") for row in (first, middle, latest)]
    close = _num(latest, "close")
    if close is None or close <= 0 or any(value is None or value <= 0 for value in highs + lows):
        return {
            "direction": "WAIT", "pattern": "MICRO_WAIT", "trigger": "WAIT",
            "breakout_level": None, "breakout_pct": None,
        }

    higher_highs = highs[0] < highs[1] < highs[2]
    higher_lows = lows[0] < lows[1] < lows[2]
    lower_highs = highs[0] > highs[1] > highs[2]
    lower_lows = lows[0] > lows[1] > lows[2]
    bullish_level = highs[1]
    bearish_level = lows[1]
    bullish_breakout_pct = (close / bullish_level - 1.0) * 100.0
    bearish_breakdown_pct = (close / bearish_level - 1.0) * 100.0

    if (
        higher_highs and higher_lows
        and bullish_breakout_pct >= MICRO_STRUCTURE_BREAKOUT_MIN_PCT
    ):
        return {
            "direction": "BULLISH", "pattern": "HH+HL", "trigger": "MICRO_BOS_UP",
            "breakout_level": bullish_level,
            "breakout_pct": bullish_breakout_pct,
            "bar_timestamps": [row.get("timestamp") for row in (first, middle, latest)],
        }
    if (
        lower_highs and lower_lows
        and bearish_breakdown_pct <= -MICRO_STRUCTURE_BREAKOUT_MIN_PCT
    ):
        return {
            "direction": "BEARISH", "pattern": "LH+LL", "trigger": "MICRO_BOS_DOWN",
            "breakout_level": bearish_level,
            "breakout_pct": bearish_breakdown_pct,
            "bar_timestamps": [row.get("timestamp") for row in (first, middle, latest)],
        }
    return {
        "direction": "WAIT",
        "pattern": (
            "HH+HL" if higher_highs and higher_lows
            else "LH+LL" if lower_highs and lower_lows
            else "MIXED"
        ),
        "trigger": "WAIT",
        "breakout_level": None,
        "breakout_pct": (
            bullish_breakout_pct if higher_highs and higher_lows
            else bearish_breakdown_pct if lower_highs and lower_lows
            else None
        ),
        "bar_timestamps": [row.get("timestamp") for row in (first, middle, latest)],
    }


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

    # A complete paired pivot sequence is an actionable early structure
    # candidate even before the price crosses the final BOS threshold.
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
    pivot_structural_candidate_direction = {
        "HH+HL": "BULLISH",
        "LH+LL": "BEARISH",
    }.get(swing_structure, "WAIT")
    micro_structure = _micro_structure_signal(bars)
    micro_structure_direction = str(micro_structure.get("direction") or "WAIT")
    # Fresh three-bar micro structure outranks the slower, still-confirmed
    # pivot sequence. This is specifically designed for sharp V-shaped turns.
    structural_candidate_source = (
        "MICRO_3M" if micro_structure_direction in {"BULLISH", "BEARISH"}
        else "CONFIRMED_PIVOT"
    )
    structural_candidate_direction = (
        micro_structure_direction
        if micro_structure_direction in {"BULLISH", "BEARISH"}
        else pivot_structural_candidate_direction
    )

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

    one_minute_rows = _completed_one_minute_rows(bars_1m, now_ts)
    one_minute_metrics = _one_minute_momentum(one_minute_rows, now_ts=now_ts)
    one_minute_change_pct = one_minute_metrics["three_minute_change_pct"]
    latest_1m_change_pct = one_minute_metrics["latest_change_pct"]
    latest_1m = one_minute_rows[-1] if one_minute_rows else None
    try:
        rapid_move = evaluate_usa_rapid_move(bars_1m, now_ts=now_ts)
    except Exception as exc:
        rapid_move = {
            "ready": False, "confirmed": False, "category": "DATA_WAIT",
            "direction": "WAIT", "reason": f"급변 감지 오류({type(exc).__name__})",
        }
    rapid_category = str(rapid_move.get("category") or "DATA_WAIT").upper()
    rapid_direction = str(rapid_move.get("direction") or "WAIT").upper()
    rapid_confirmed = bool(rapid_move.get("confirmed"))
    rapid_mixed = rapid_category == "MIXED"
    rapid_conflict_direction = (
        micro_structure_direction
        if micro_structure_direction in {"BULLISH", "BEARISH"}
        else structure if structure in {"BULLISH", "BEARISH"}
        else structural_candidate_direction
    )
    rapid_structure_mismatch = bool(
        rapid_confirmed
        and rapid_direction in {"BULLISH", "BEARISH"}
        and rapid_conflict_direction in {"BULLISH", "BEARISH"}
        and rapid_direction != rapid_conflict_direction
    )

    # Weighted diagnostic score: BOS and 5m trend remain descriptive inputs.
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
    reason = "3분 구조·1분 모멘텀·5분 추세 확인 대기"
    rapid_exception_pending = False
    rapid_exception_confirmed = False
    rapid_exception_continuation_pct = None
    rapid_exception_resolved = False
    pre_bos_structure_pending = False
    pre_bos_structure_confirmed = False
    pre_bos_structure_continuation_pct = None
    micro_structure_pending = False
    micro_structure_confirmed = False
    micro_structure_continuation_pct = None
    pending = state.get(RAPID_STRUCTURE_CANDIDATE_KEY)
    pending = dict(pending) if isinstance(pending, dict) else None
    pending_type = (
        str(pending.get("candidate_type") or "BOS").upper()
        if pending is not None else ""
    )

    if rapid_mixed:
        state.pop(RAPID_STRUCTURE_CANDIDATE_KEY, None)
        rapid_exception_resolved = bool(pending)
        reason = "1~3분 급등·급락 기준 동시 충족 — 구조 후보와 충돌하여 WAIT"
    elif rapid_structure_mismatch:
        state.pop(RAPID_STRUCTURE_CANDIDATE_KEY, None)
        rapid_exception_resolved = bool(pending)
        reason = (
            f"급변 방향({rapid_direction})과 3분 구조 후보"
            f"({rapid_conflict_direction}) 불일치 — 방향·매매신호 WAIT"
        )
    elif pending is not None:
        pending_direction = str(pending.get("direction") or "WAIT").upper()
        pending_ts = _num(pending, "timestamp")
        pending_close = _num(pending, "close")
        pending_structure_ts = _num(pending, "structure_timestamp")
        latest_1m_ts = _num(latest_1m, "timestamp") if latest_1m else None
        latest_1m_close = _num(latest_1m, "close") if latest_1m else None
        if pending_type == "MICRO_STRUCTURE":
            setup_still_valid = bool(
                micro_structure_direction == pending_direction
                and micro_structure.get("pattern") == str(pending.get("micro_pattern") or "")
                and micro_structure.get("trigger") in {"MICRO_BOS_UP", "MICRO_BOS_DOWN"}
            )
        elif pending_type == "PRE_BOS_STRUCTURE":
            setup_still_valid = bool(
                pivot_structural_candidate_direction == pending_direction
                and swing_structure == str(pending.get("swing_structure") or "")
            )
        else:
            setup_still_valid = bool(
                structure == pending_direction
                and pending_structure_ts == float(latest["timestamp"])
            )

        if not setup_still_valid:
            state.pop(RAPID_STRUCTURE_CANDIDATE_KEY, None)
            rapid_exception_resolved = True
            reason = "3분 구조 후보가 무효화/변경되어 대기 중인 1분 확인 취소"
        elif (
            latest_1m_ts is not None
            and pending_ts is not None
            and latest_1m_ts > pending_ts
        ):
            delta_sec = latest_1m_ts - pending_ts
            if pending_close is not None and latest_1m_close is not None and pending_close > 0:
                continuation_pct = (latest_1m_close / pending_close - 1.0) * 100.0
            else:
                continuation_pct = None
            continuation_ok = bool(
                0.0 < delta_sec <= 90.0
                and continuation_pct is not None
                and (
                    continuation_pct >= RAPID_STRUCTURE_CONTINUATION_MIN_PCT
                    if pending_direction == "BULLISH"
                    else continuation_pct <= -RAPID_STRUCTURE_CONTINUATION_MIN_PCT
                )
                and one_minute_metrics["direction"] == pending_direction
            )
            state.pop(RAPID_STRUCTURE_CANDIDATE_KEY, None)
            rapid_exception_resolved = True
            if continuation_ok:
                candidate = pending_direction
                if pending_type == "MICRO_STRUCTURE":
                    micro_structure_confirmed = True
                    micro_structure_continuation_pct = continuation_pct
                    reason = (
                        f"최근 완료 3분 마이크로 {micro_structure.get('pattern')} "
                        f"({pending_direction}) + 1분 모멘텀 + 다음 1분봉 "
                        f"지속({continuation_pct:+.2f}%) 확인 — 과거 피봇보다 최신 구조 우선"
                    )
                elif pending_type == "PRE_BOS_STRUCTURE":
                    pre_bos_structure_confirmed = True
                    pre_bos_structure_continuation_pct = continuation_pct
                    reason = (
                        f"3분 {swing_structure} 선행구조 + 완료 1분 모멘텀 일치 + "
                        f"다음 완료 1분봉 추가 움직임({continuation_pct:+.2f}%) 확인 — "
                        "BOS 이전 구조 방향 확정"
                    )
                else:
                    rapid_exception_confirmed = True
                    rapid_exception_continuation_pct = continuation_pct
                    reason = (
                        f"3분 {structure} BOS + 완료 1분 모멘텀 일치 + "
                        f"다음 완료 1분봉 지속({continuation_pct:+.2f}%) 확인 — "
                        f"5분 추세({trend})보다 구조 우선"
                    )
            else:
                if pending_type == "MICRO_STRUCTURE":
                    micro_structure_continuation_pct = continuation_pct
                elif pending_type == "PRE_BOS_STRUCTURE":
                    pre_bos_structure_continuation_pct = continuation_pct
                else:
                    rapid_exception_continuation_pct = continuation_pct
                reason = (
                    "다음 완료 1분봉의 같은 방향 지속성 미충족 — 후보 취소 "
                    f"(delta={delta_sec:.0f}s, continuation={continuation_pct})"
                )
        elif (
            pending_ts is not None
            and now_ts - (pending_ts + 60.0) > 180.0
        ):
            state.pop(RAPID_STRUCTURE_CANDIDATE_KEY, None)
            rapid_exception_resolved = True
            reason = "다음 완료 1분봉 지연 — 구조 후보 만료"
        else:
            if pending_type == "MICRO_STRUCTURE":
                micro_structure_pending = True
                reason = (
                    f"최근 완료 3분 마이크로 {micro_structure.get('pattern')} "
                    f"({pending_direction}) 유지 — 다음 완료 1분봉 "
                    f"추가 움직임(최소 {RAPID_STRUCTURE_CONTINUATION_MIN_PCT:.2f}%) 대기"
                )
            elif pending_type == "PRE_BOS_STRUCTURE":
                pre_bos_structure_pending = True
                reason = (
                    f"3분 {swing_structure} 선행구조 확인 — 다음 완료 1분봉 "
                    f"{pending_direction} 추가 움직임(최소 "
                    f"{RAPID_STRUCTURE_CONTINUATION_MIN_PCT:.2f}%) 대기"
                )
            else:
                rapid_exception_pending = True
                reason = (
                    f"3분 {structure} BOS 후보 유지 — 다음 완료 1분봉 "
                    f"{pending_direction} 지속성(최소 "
                    f"{RAPID_STRUCTURE_CONTINUATION_MIN_PCT:.2f}%) 확인 대기"
                )

    elif structure in {"BULLISH", "BEARISH"} and trend == structure:
        candidate = structure
        reason = (
            "기준 고점 BOS 돌파 및 완료 5분 상승 추세 확인"
            if structure == "BULLISH"
            else "기준 저점 BOS 이탈 및 완료 5분 하락 추세 확인"
        )
    elif structure in {"BULLISH", "BEARISH"} and trend != structure:
        # A BOS opposite to the 5m trend still needs aligned 1m momentum
        # and one additional completed 1m close.
        if (
            previous_direction != structure
            and one_minute_metrics["direction"] == structure
            and latest_1m is not None
        ):
            state[RAPID_STRUCTURE_CANDIDATE_KEY] = {
                "candidate_type": "BOS",
                "direction": structure,
                "timestamp": float(latest_1m["timestamp"]),
                "close": float(latest_1m["close"]),
                "structure_timestamp": float(latest["timestamp"]),
                "previous_direction": previous_direction,
                "rapid_category": rapid_category,
                "rapid_direction": rapid_direction,
            }
            rapid_exception_pending = True
            reason = (
                f"3분 {structure} BOS + 완료 1분 모멘텀("
                f"{one_minute_change_pct:+.2f}%) 확인 — "
                "다음 완료 1분봉 지속성 대기"
            )
        elif previous_direction == structure:
            reason = (
                f"{structure} BOS는 기존 공식 방향과 동일하지만 "
                f"5분 추세({trend}) 불일치 — 신규 반대 신호 대기"
            )
        else:
            reason = (
                f"{structure} 3분 BOS와 5분 추세({trend}) 불일치 — "
                "완료 1분 모멘텀 확인 대기"
            )

    elif (
        structural_candidate_direction in {"BULLISH", "BEARISH"}
        and structural_candidate_direction != previous_direction
    ):
        # Prefer a fresh 3-bar micro breakout over delayed confirmed pivots.
        # Still require a matching 1m momentum sample and one more completed
        # 1m close before allowing the direction to flip.
        if one_minute_metrics["direction"] == structural_candidate_direction and latest_1m is not None:
            candidate_type = (
                "MICRO_STRUCTURE" if structural_candidate_source == "MICRO_3M"
                else "PRE_BOS_STRUCTURE"
            )
            state[RAPID_STRUCTURE_CANDIDATE_KEY] = {
                "candidate_type": candidate_type,
                "direction": structural_candidate_direction,
                "timestamp": float(latest_1m["timestamp"]),
                "close": float(latest_1m["close"]),
                "structure_timestamp": float(latest["timestamp"]),
                "swing_structure": swing_structure,
                "micro_pattern": micro_structure.get("pattern"),
                "previous_direction": previous_direction,
                "rapid_category": rapid_category,
                "rapid_direction": rapid_direction,
            }
            if candidate_type == "MICRO_STRUCTURE":
                micro_structure_pending = True
                reason = (
                    f"최근 완료 3분 마이크로 {micro_structure.get('pattern')} "
                    f"({structural_candidate_direction}) 돌파 + 1분 모멘텀 "
                    f"({one_minute_change_pct:+.2f}%) 확인 — 다음 1분봉 지속성 대기"
                )
            else:
                pre_bos_structure_pending = True
                reason = (
                    f"3분 {swing_structure} 선행구조({structural_candidate_direction}) + "
                    f"완료 1분 모멘텀({one_minute_change_pct:+.2f}%) 확인 — "
                    "BOS 이전 반전 후보, 다음 완료 1분봉 추가 움직임 대기"
                )
        else:
            reason = (
                f"최근 구조 후보 {structural_candidate_source}:"
                f"{micro_structure.get('pattern') if structural_candidate_source == 'MICRO_3M' else swing_structure} "
                f"({structural_candidate_direction}) 감지 — "
                "완료 1분 모멘텀 일치 확인 대기"
            )
    else:
        state.pop(RAPID_STRUCTURE_CANDIDATE_KEY, None)
        rapid_exception_resolved = bool(pending)
        if rapid_confirmed:
            reason = (
                f"급변 {rapid_direction} 감지 — 단순 저점 반등/단기 모멘텀은 "
                "방향 전환으로 인정하지 않으며, 명확한 3분 구조 후보 확인 전 WAIT"
            )
        else:
            reason = "단순 반등/하락 모멘텀만으로 방향 전환하지 않음 — 3분 구조 확인 대기"

    structural_candidate_active = bool(
        structural_candidate_direction in {"BULLISH", "BEARISH"}
        and structural_candidate_direction != previous_direction
        and candidate != structural_candidate_direction
    )
    counter_bos_candidate_active = bool(
        structure in {"BULLISH", "BEARISH"}
        and structure != previous_direction
        and candidate != structure
        and trend != structure
    )
    direction_wait_override = bool(
        rapid_mixed
        or rapid_structure_mismatch
        or structural_candidate_active
        or counter_bos_candidate_active
    )
    event = bool(candidate in {"BULLISH", "BEARISH"} and candidate != previous_direction)
    if event:
        state["last_accepted_direction"] = candidate
        state["last_signal_timestamp"] = float(latest["timestamp"])
        state["last_signal_pattern"] = STRATEGY_ID

    # Keep the confirmed direction in state, but publish WAIT (not BUY/SELL)
    # while a clean opposite 3m structure is awaiting 1m follow-through.
    direction_hold_active = bool(
        candidate == "WAIT"
        and previous_direction in {"BULLISH", "BEARISH"}
        and trend_data is not None
        and not direction_wait_override
    )
    if candidate in {"BULLISH", "BEARISH"}:
        direction = candidate
    elif direction_wait_override:
        direction = "WAIT"
        reason = (
            f"{reason} | 마지막 확정 방향 {previous_direction}은 보존, "
            "새 방향 확정 전 매매신호 WAIT"
        )
    elif direction_hold_active:
        direction = previous_direction
        reason = (
            f"{reason} | 신규 반전 구조 없음 — "
            f"마지막 확정 방향 {previous_direction} 유지"
        )
    else:
        direction = "WAIT"
    state["last_processed_3m_timestamp"] = float(latest["timestamp"])

    # The completed 3m swing sequence was derived before the candidate gates.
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
    elif structural_candidate_active:
        reversal_progress = f"{structural_candidate_direction}_STRUCTURE_CANDIDATE"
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
            "last_confirmed_direction": previous_direction,
            "pivot_structural_candidate_direction": pivot_structural_candidate_direction,
            "structural_candidate_direction": structural_candidate_direction,
            "structural_candidate_source": structural_candidate_source,
            "structural_candidate_active": structural_candidate_active,
            "counter_bos_candidate_active": counter_bos_candidate_active,
            "micro_structure": micro_structure.get("pattern"),
            "micro_structure_direction": micro_structure_direction,
            "micro_structure_trigger": micro_structure.get("trigger"),
            "micro_structure_breakout_level": micro_structure.get("breakout_level"),
            "micro_structure_breakout_pct": micro_structure.get("breakout_pct"),
            "micro_structure_pending": micro_structure_pending,
            "micro_structure_confirmed": micro_structure_confirmed,
            "micro_structure_continuation_pct": micro_structure_continuation_pct,
            "pre_bos_structure_pending": pre_bos_structure_pending,
            "pre_bos_structure_confirmed": pre_bos_structure_confirmed,
            "pre_bos_structure_continuation_pct": pre_bos_structure_continuation_pct,
            "direction_wait_override": direction_wait_override,
            "reversal_confirmation_required": (
                "NORMAL_3M_BOS_AND_ALIGNED_5M_TREND; "
                "COUNTERTREND_BOS_AND_ALIGNED_1M_MOMENTUM_AND_NEXT_1M_FOLLOWTHROUGH; "
                "PRE_BOS_HH_HL_OR_LH_LL_AND_ALIGNED_1M_MOMENTUM_AND_NEXT_1M_FOLLOWTHROUGH"
            ),
            "swing_structure": swing_structure,
            "one_minute_change_pct": one_minute_change_pct,
            "latest_1m_change_pct": latest_1m_change_pct,
            "one_minute_momentum_direction": one_minute_metrics["direction"],
            "rapid_move_category": rapid_category,
            "rapid_move_direction": rapid_direction,
            "rapid_move_confirmed": rapid_confirmed,
            "rapid_move_reason": str(rapid_move.get("reason") or ""),
            "rapid_structure_exception_pending": rapid_exception_pending,
            "rapid_structure_exception_confirmed": rapid_exception_confirmed,
            "rapid_structure_exception_resolved": rapid_exception_resolved,
            "rapid_structure_continuation_pct": rapid_exception_continuation_pct,
            "rapid_structure_momentum_min_pct": RAPID_STRUCTURE_MOMENTUM_MIN_PCT,
            "rapid_structure_continuation_min_pct": RAPID_STRUCTURE_CONTINUATION_MIN_PCT,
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