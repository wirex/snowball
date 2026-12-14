# -*- coding: utf-8 -*-
"""Market Regime Detector V1 and independent A/B/C/D strategy evaluators.

Pure, deterministic calculations only. This module never accesses a broker,
changes a position, sends a notification, or writes persistent state.
"""
from __future__ import annotations

import math
from datetime import datetime
from zoneinfo import ZoneInfo

VERSION = "12.15.01"
REGIME_DETECTOR_ID = "MARKET_REGIME_DETECTOR_V1"
STRATEGY_A_ID = "A_TREND_FOLLOWING_V1"
STRATEGY_B_ID = "B_VOLATILITY_EXPANSION_V1"
STRATEGY_C_ID = "C_VOLUME_BREAKOUT_V1"
STRATEGY_D_ID = "D_NO_TRADE_V1"

# D thresholds are calibrated from prior completed bars only.
RAPID_LOOKBACK_BARS = 25000
RAPID_RETURN_PERCENTILE = 90.0
SIDEWAYS_GAP_PERCENTILE = 10.0
SIDEWAYS_ADX_MAX = 15.0
RAPID_ACTIVE_BARS = 3  # Trigger minute plus the following two completed minutes.
MIN_RAPID_CALIBRATION_RETURNS = 600
FULL_CALIBRATION_MIN_RETURNS = 22500
FULL_CALIBRATION_MIN_EMA_GAPS = 3500
FULL_CALIBRATION_MIN_SESSIONS = 60
MIN_SIDEWAYS_CALIBRATION_GAPS = 100
MAX_LATEST_BAR_AGE_SECONDS = 180.0
MAX_CALIBRATION_STALENESS_SECONDS = 5 * 24 * 60 * 60

# A/B/C strategy parameters. Every signal uses completed 5-minute candles.
TREND_ADX_MIN = 8.0
TREND_PRICE_CONFIRM_BARS = 1
VOLATILITY_ATR_EXPANSION = 1.20
VOLATILITY_RANGE_LOOKBACK = 5
BREAKOUT_RANGE_LOOKBACK = 3
BREAKOUT_VOLUME_MULTIPLE = 1.20
STRATEGY_SWITCH_CONFIRM_BARS = 2

_KST = ZoneInfo("Asia/Seoul")


def _number(value, default=None):
    try:
        if value is None or value == "":
            return default
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _percentile(values, percentile):
    clean = sorted(value for value in values if _number(value) is not None)
    if not clean:
        return None
    rank = (max(0.0, min(100.0, float(percentile))) / 100.0) * (len(clean) - 1)
    lower = int(math.floor(rank))
    upper = int(math.ceil(rank))
    if lower == upper:
        return float(clean[lower])
    weight = rank - lower
    return float(clean[lower]) * (1.0 - weight) + float(clean[upper]) * weight


def _normalize_bars(bars, market, now_ts=None):
    """Normalize completed 1m OHLCV candles and remove invalid/duplicate rows."""
    now_value = _number(now_ts)
    by_timestamp = {}
    for item in list(bars or []):
        if not isinstance(item, dict):
            continue
        stamp = _number(item.get("timestamp"))
        close = _number(item.get("close"))
        if stamp is None or close is None or stamp <= 0 or close <= 0:
            continue
        # A 1m candle is accepted only after its full interval has elapsed.
        if now_value is not None and stamp + 60.0 > now_value:
            continue
        if str(market).upper() == "KOR":
            local = datetime.fromtimestamp(stamp, _KST)
            clock = local.hour * 60 + local.minute
            # The isolated 15:30 auction print is not a normal 1m candle.
            if not (9 * 60 <= clock < 15 * 60 + 20):
                continue
        open_price = _number(item.get("open"), close)
        high = _number(item.get("high"), max(open_price, close))
        low = _number(item.get("low"), min(open_price, close))
        volume = _number(item.get("volume"), 0.0)
        if high < max(open_price, close) or low > min(open_price, close):
            continue
        by_timestamp[stamp] = {
            "timestamp": stamp,
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": max(0.0, volume or 0.0),
        }
    return [by_timestamp[key] for key in sorted(by_timestamp)][-RAPID_LOOKBACK_BARS:]


def _aggregate_completed_5m(bars):
    """Aggregate only exact groups of five consecutive completed 1m candles."""
    buckets = {}
    for bar in bars:
        stamp = float(bar["timestamp"])
        bucket = int(stamp // 300.0)
        buckets.setdefault(bucket, []).append(bar)
    result = []
    expected_offsets = [0, 60, 120, 180, 240]
    for bucket in sorted(buckets):
        rows = sorted(buckets[bucket], key=lambda item: item["timestamp"])
        bucket_start = bucket * 300.0
        offsets = [int(round(float(row["timestamp"]) - bucket_start)) for row in rows]
        if offsets != expected_offsets:
            continue
        result.append({
            "timestamp": bucket_start,
            "open": float(rows[0]["open"]),
            "high": max(float(row["high"]) for row in rows),
            "low": min(float(row["low"]) for row in rows),
            "close": float(rows[-1]["close"]),
            "volume": sum(float(row.get("volume") or 0.0) for row in rows),
        })
    return result


def _ema(values, period):
    output = [None] * len(values)
    if len(values) < period:
        return output
    seed = sum(float(value) for value in values[:period]) / float(period)
    output[period - 1] = seed
    alpha = 2.0 / (float(period) + 1.0)
    previous = seed
    for index in range(period, len(values)):
        previous = alpha * float(values[index]) + (1.0 - alpha) * previous
        output[index] = previous
    return output


def _atr_adx(bars, period=14):
    count = len(bars)
    tr = [None] * count
    plus_dm = [0.0] * count
    minus_dm = [0.0] * count
    for index, bar in enumerate(bars):
        high = float(bar["high"])
        low = float(bar["low"])
        if index == 0:
            tr[index] = max(0.0, high - low)
            continue
        previous = bars[index - 1]
        previous_close = float(previous["close"])
        tr[index] = max(
            high - low,
            abs(high - previous_close),
            abs(low - previous_close),
        )
        up_move = high - float(previous["high"])
        down_move = float(previous["low"]) - low
        if up_move > down_move and up_move > 0:
            plus_dm[index] = up_move
        elif down_move > up_move and down_move > 0:
            minus_dm[index] = down_move

    atr = [None] * count
    if count >= period:
        first = sum(float(value or 0.0) for value in tr[:period]) / float(period)
        atr[period - 1] = first
        previous_atr = first
        for index in range(period, count):
            previous_atr = (
                previous_atr * (period - 1) + float(tr[index] or 0.0)
            ) / float(period)
            atr[index] = previous_atr

    adx = [None] * count
    dx = [None] * count
    if count > period * 2:
        smooth_tr = sum(float(value or 0.0) for value in tr[1:period + 1])
        smooth_plus = sum(plus_dm[1:period + 1])
        smooth_minus = sum(minus_dm[1:period + 1])
        for index in range(period, count):
            if index > period:
                smooth_tr = smooth_tr - smooth_tr / period + float(tr[index] or 0.0)
                smooth_plus = smooth_plus - smooth_plus / period + plus_dm[index]
                smooth_minus = smooth_minus - smooth_minus / period + minus_dm[index]
            if smooth_tr <= 0:
                continue
            plus_di = 100.0 * smooth_plus / smooth_tr
            minus_di = 100.0 * smooth_minus / smooth_tr
            denominator = plus_di + minus_di
            if denominator > 0:
                dx[index] = 100.0 * abs(plus_di - minus_di) / denominator
        first_adx_index = period * 2 - 1
        seed_values = [
            float(value) for value in dx[period:first_adx_index + 1]
            if value is not None
        ]
        if len(seed_values) == period:
            previous_adx = sum(seed_values) / float(period)
            adx[first_adx_index] = previous_adx
            for index in range(first_adx_index + 1, count):
                if dx[index] is None:
                    continue
                previous_adx = (
                    previous_adx * (period - 1) + float(dx[index])
                ) / float(period)
                adx[index] = previous_adx
    return atr, adx


def _returns(bars, lookback_minutes):
    results = []
    for index in range(lookback_minutes, len(bars)):
        current = bars[index]
        reference = bars[index - lookback_minutes]
        expected_delta = float(lookback_minutes) * 60.0
        if abs((float(current["timestamp"]) - float(reference["timestamp"])) - expected_delta) > 0.5:
            continue
        reference_close = float(reference["close"])
        if reference_close <= 0:
            continue
        results.append((
            index,
            (float(current["close"]) / reference_close - 1.0) * 100.0,
        ))
    return results


def evaluate_strategy_a_trend_following(bars_5m, ema_fast=None, ema_slow=None, adx=None):
    """A: join an established directional trend; do not chase a flat market."""
    bars = list(bars_5m or [])
    closes = [float(item["close"]) for item in bars]
    ema_fast = ema_fast if ema_fast is not None else _ema(closes, 12)
    ema_slow = ema_slow if ema_slow is not None else _ema(closes, 26)
    _, calculated_adx = _atr_adx(bars, 14)
    adx = adx if adx is not None else calculated_adx
    if len(bars) < 32 or ema_fast[-1] is None or ema_slow[-1] is None or adx[-1] is None:
        return {"ready": False, "direction": "", "reason": "A 추세지표 워밍업 대기"}
    latest = len(bars) - 1
    fast_now = float(ema_fast[latest])
    fast_prior = float(ema_fast[latest - 3]) if ema_fast[latest - 3] is not None else fast_now
    slow_now = float(ema_slow[latest])
    strength = float(adx[latest])
    confirm_count = max(1, min(int(TREND_PRICE_CONFIRM_BARS), latest + 1))
    confirm_indexes = range(latest - confirm_count + 1, latest + 1)
    last_closes = [float(bars[index]["close"]) for index in confirm_indexes]
    # Publish the directional regime as soon as EMA12/26 and ADX agree.
    # Keep the faster EMA-slope and price-location checks as separate entry
    # confirmation so a valid BEARISH/BULLISH trend is not hidden during a pullback.
    bull_regime = strength >= TREND_ADX_MIN and fast_now > slow_now
    bear_regime = strength >= TREND_ADX_MIN and fast_now < slow_now
    regime_direction = "BULLISH" if bull_regime else "BEARISH" if bear_regime else ""
    bull_slope_confirmed = fast_now > fast_prior
    bear_slope_confirmed = fast_now < fast_prior
    bull_entry = (
        regime_direction == "BULLISH" and bull_slope_confirmed
        and all(
            value > float(ema_fast[index])
            for value, index in zip(last_closes, confirm_indexes)
        )
    )
    bear_entry = (
        regime_direction == "BEARISH" and bear_slope_confirmed
        and all(
            value < float(ema_fast[index])
            for value, index in zip(last_closes, confirm_indexes)
        )
    )
    entry_ready = bull_entry or bear_entry
    if entry_ready:
        reason = "EMA12/26·ADX 추세와 EMA 기울기·가격 재진입 확인"
    elif regime_direction and not (bull_slope_confirmed if regime_direction == "BULLISH" else bear_slope_confirmed):
        reason = "EMA12/26·ADX 방향 확인 — EMA 기울기 재확인 대기"
    elif regime_direction:
        reason = "EMA12/26·ADX 추세 확인 — 가격 진입 조건 대기"
    else:
        reason = "A 추세 레짐 조건 미충족"
    return {
        "ready": bool(entry_ready), "regime_active": bool(regime_direction),
        "direction": regime_direction, "regime_direction": regime_direction,
        "reason": reason,
        "adx14": round(strength, 4),
        "ema12": round(fast_now, 6), "ema26": round(slow_now, 6),
    }


def evaluate_strategy_b_volatility_expansion(bars_5m, atr=None):
    """B: enter a range break only when ATR is expanding versus prior bars."""
    bars = list(bars_5m or [])
    if atr is None:
        atr, _ = _atr_adx(bars, 14)
    if len(bars) < 35 or atr[-1] is None:
        return {"ready": False, "direction": "", "reason": "B ATR 워밍업 대기"}
    prior_atr = [float(value) for value in atr[-21:-1] if value is not None]
    if len(prior_atr) < 15:
        return {"ready": False, "direction": "", "reason": "B ATR 기준구간 부족"}
    atr_baseline = sum(prior_atr) / float(len(prior_atr))
    current_atr = float(atr[-1])
    if atr_baseline <= 0 or current_atr < atr_baseline * VOLATILITY_ATR_EXPANSION:
        return {"ready": False, "regime_active": False, "direction": "", "reason": "B 변동성 확장 기준 미달"}
    lookback = max(2, int(VOLATILITY_RANGE_LOOKBACK))
    if len(bars) < lookback + 15:
        return {"ready": False, "direction": "", "reason": "B 변동성 범위구간 부족"}
    prior = bars[-(lookback + 1):-1]
    prior_high = max(float(item["high"]) for item in prior)
    prior_low = min(float(item["low"]) for item in prior)
    last = bars[-1]
    close = float(last["close"])
    direction = "BULLISH" if close > prior_high and close > float(last["open"]) else (
        "BEARISH" if close < prior_low and close < float(last["open"]) else ""
    )
    return {
        "ready": bool(direction), "regime_active": True, "direction": direction,
        "reason": f"ATR 확장과 직전 {lookback}개 완료 5분봉 범위 이탈" if direction else "B 변동성 레짐 확인 — 범위 이탈 진입 대기",
        "atr14": round(current_atr, 6),
        "atr_baseline20": round(atr_baseline, 6),
        "atr_expansion_ratio": round(current_atr / atr_baseline, 4),
        "prior_range_high": prior_high, "prior_range_low": prior_low,
    }


def evaluate_strategy_c_volume_breakout(bars_5m):
    """C: break the prior 3-bar range with volume at least 1.20x its prior-20 mean."""
    bars = list(bars_5m or [])
    lookback = max(2, int(BREAKOUT_RANGE_LOOKBACK))
    if len(bars) < max(lookback + 1, 21):
        return {"ready": False, "direction": "", "reason": "C 직전 20개 거래량 기준구간 부족"}
    prior_range = bars[-(lookback + 1):-1]
    prior_volumes = [
        float(item.get("volume") or 0.0)
        for item in bars[-21:-1]
    ]
    current_volume = float(bars[-1].get("volume") or 0.0)
    average_volume = sum(prior_volumes) / float(len(prior_volumes))
    if average_volume <= 0 or current_volume <= 0:
        return {"ready": False, "direction": "", "reason": "C 거래량 데이터 부족"}
    volume_ratio = current_volume / average_volume
    prior_high = max(float(item["high"]) for item in prior_range)
    prior_low = min(float(item["low"]) for item in prior_range)
    last = bars[-1]
    close = float(last["close"])
    direction = "BULLISH" if (
        close > prior_high and close > float(last["open"])
        and volume_ratio >= BREAKOUT_VOLUME_MULTIPLE
    ) else "BEARISH" if (
        close < prior_low and close < float(last["open"])
        and volume_ratio >= BREAKOUT_VOLUME_MULTIPLE
    ) else ""
    return {
        "ready": bool(direction), "regime_active": bool(direction), "direction": direction,
        "reason": f"직전 {lookback}개 완료 5분봉 돌파 + 평균 거래량 {BREAKOUT_VOLUME_MULTIPLE:.2f}배 확인" if direction else "C 거래량 확인 돌파 조건 미충족",
        "volume_ratio": round(volume_ratio, 4),
        "average_volume20": round(average_volume, 2),
        "current_volume": current_volume,
        "prior_range_high": prior_high, "prior_range_low": prior_low,
        "range_lookback_bars": lookback,
    }


def evaluate_strategy_d_no_trade(reason, *, risk_block=False, risk_type="", diagnostics=None):
    """D: no new entry; risk exits/stop management remain independent."""
    return {
        "ready": False,
        "direction": "",
        "strategy_id": STRATEGY_D_ID,
        "risk_block": bool(risk_block),
        "risk_type": str(risk_type or "NO_SETUP"),
        "reason": str(reason or "A/B/C 적합 신호 없음"),
        "diagnostics": dict(diagnostics or {}),
        "new_entries_allowed": False,
        "existing_position_risk_management": True,
    }


def _empty_result(market, status, reason, bars_count=0):
    return {
        "version": VERSION,
        "detector_id": REGIME_DETECTOR_ID,
        "market": str(market).upper(),
        "ready": False,
        "status": status,
        "regime": "DATA_WAIT" if status == "DATA_WAIT" else "NO_TRADE",
        "selected_strategy": "D",
        "strategy_id": STRATEGY_D_ID,
        "direction": "WAIT",
        "final_trade_signal": "WAIT",
        "signal_authority": "OFFICIAL",
        "entry_allowed": False,
        "risk_block": True,
        "risk_type": "DATA_WAIT",
        "reason": reason,
        "completed_1m_bars": int(bars_count),
        "completed_5m_bars": 0,
        "calibration_ready": False,
        "calibration_block": True,
        "calibration": {"status": status, "rapid_1m_samples": 0, "rapid_3m_samples": 0},
        "strategies": {},
        "rapid": {"active": False},
        "sideways": {"active": False},
        "state": {},
    }


def _apply_strategy_hysteresis(candidate, source_key, previous_state, confirm_bars):
    previous = dict(previous_state or {}) if isinstance(previous_state, dict) else {}
    confirmed_strategy = str(previous.get("confirmed_strategy") or "D").upper()
    confirmed_direction = str(previous.get("confirmed_direction") or "").upper()
    if confirmed_strategy not in {"A", "B", "C"}:
        confirmed_strategy, confirmed_direction = "D", ""
    signature = (
        str(candidate.get("strategy") or "D").upper(),
        str(candidate.get("direction") or "").upper(),
    )
    if signature[0] == "D":
        return "D", "", "", {
            "confirmed_strategy": "D", "confirmed_direction": "",
            "pending_signature": "", "pending_count": 0,
            "last_source_key": str(source_key),
        }
    confirmed_signature = (confirmed_strategy, confirmed_direction)
    if signature == confirmed_signature:
        return confirmed_strategy, confirmed_direction, "", {
            "confirmed_strategy": confirmed_strategy,
            "confirmed_direction": confirmed_direction,
            "pending_signature": "", "pending_count": 0,
            "last_source_key": str(source_key),
        }

    pending_signature = str(previous.get("pending_signature") or "")
    pending_count = max(0, int(_number(previous.get("pending_count"), 0) or 0))
    last_source_key = str(previous.get("last_source_key") or "")
    candidate_signature = f"{signature[0]}:{signature[1]}"
    if pending_signature != candidate_signature:
        pending_signature = candidate_signature
        pending_count = 0
    if source_key != last_source_key:
        pending_count += 1
    if pending_count >= max(1, int(confirm_bars)):
        next_state = {
            "confirmed_strategy": signature[0],
            "confirmed_direction": signature[1],
            "pending_signature": "", "pending_count": 0,
            "last_source_key": str(source_key),
        }
        return signature[0], signature[1], "", next_state
    next_state = {
        "confirmed_strategy": confirmed_strategy,
        "confirmed_direction": confirmed_direction,
        "pending_signature": pending_signature,
        "pending_count": pending_count,
        "last_source_key": str(source_key),
    }
    return "D", "", f"전략 전환 확인 대기({pending_count}/{max(1, int(confirm_bars))})", next_state


def evaluate_market_regime_abcd(
    bars,
    market,
    now_ts=None,
    previous_state=None,
    confirm_bars=STRATEGY_SWITCH_CONFIRM_BARS,
    minimum_full_calibration_bars=None,
    minimum_full_calibration_gaps=None,
    calibration_bars=None,
    minimum_full_calibration_sessions=None,
    maximum_calibration_age_seconds=None,
):
    """Evaluate D risk gates first, then select C, B, A, or D no-trade.

    D rapid/sideways blocks are immediate. A/B/C switches require distinct
    completed 5m bars. The returned state is process-local runtime state only.
    """
    market_value = str(market or "").upper().strip()
    if market_value not in {"KOR", "USA"}:
        return _empty_result(market_value or "UNKNOWN", "DATA_WAIT", "market must be KOR or USA")
    # Live KIS bars alone drive the current A/B/C setup and signal timing.
    one_minute = _normalize_bars(bars, market_value, now_ts=now_ts)
    if now_ts is not None and one_minute:
        latest_age = float(now_ts) - float(one_minute[-1]["timestamp"]) - 60.0
        if latest_age > MAX_LATEST_BAR_AGE_SECONDS:
            stale = _empty_result(
                market_value, "STALE_DATA",
                f"최신 완료 1분봉 지연({latest_age:.0f}s) — 신규 진입 보류",
                len(one_minute),
            )
            stale["risk_type"] = "STALE_DATA"
            return stale

    # Historical calibration has its own storage and must never be appended
    # to live signal bars. None is a compatibility fallback for pure callers;
    # the runtime passes the dedicated store contents explicitly.
    calibration_input = bars if calibration_bars is None else calibration_bars
    calibration_one_minute = _normalize_bars(
        calibration_input, market_value, now_ts=now_ts,
    )
    calibration_history = calibration_one_minute[:-1]
    one_returns = _returns(calibration_history, 1)
    three_returns = _returns(calibration_history, 3)
    if (
        len(one_returns) < MIN_RAPID_CALIBRATION_RETURNS
        or len(three_returns) < MIN_RAPID_CALIBRATION_RETURNS
    ):
        result = _empty_result(
            market_value, "DATA_WAIT",
            "급변 임계값 학습용 보정 전용 1분/3분 표본 부족 "
            f"(1m={len(one_returns)}, 3m={len(three_returns)})",
            len(one_minute),
        )
        result["calibration"] = {
            "status": "PROVISIONAL",
            "rapid_1m_samples": len(one_returns),
            "rapid_3m_samples": len(three_returns),
            "ema_gap_samples": 0,
            "session_count": len({
                datetime.fromtimestamp(
                    float(item["timestamp"]),
                    _KST if market_value == "KOR" else ZoneInfo("America/New_York"),
                ).strftime("%Y%m%d")
                for item in calibration_one_minute
            }),
            "minimum_sessions": FULL_CALIBRATION_MIN_SESSIONS,
        }
        return result

    rapid_1m_threshold = max(
        0.05,
        _percentile([abs(value) for _, value in one_returns], RAPID_RETURN_PERCENTILE) or 0.0,
    )
    rapid_3m_threshold = max(
        0.08,
        _percentile([abs(value) for _, value in three_returns], RAPID_RETURN_PERCENTILE) or 0.0,
    )
    full_calibration_min = max(1, int(
        minimum_full_calibration_bars
        if minimum_full_calibration_bars is not None
        else FULL_CALIBRATION_MIN_RETURNS
    ))
    full_calibration_gap_min = max(1, int(
        minimum_full_calibration_gaps
        if minimum_full_calibration_gaps is not None
        else FULL_CALIBRATION_MIN_EMA_GAPS
    ))
    full_calibration_session_min = max(1, int(
        minimum_full_calibration_sessions
        if minimum_full_calibration_sessions is not None
        else FULL_CALIBRATION_MIN_SESSIONS
    ))
    max_calibration_age = max(60.0, float(
        maximum_calibration_age_seconds
        if maximum_calibration_age_seconds is not None
        else MAX_CALIBRATION_STALENESS_SECONDS
    ))
    session_zone = _KST if market_value == "KOR" else ZoneInfo("America/New_York")
    calibration_sessions = sorted({
        datetime.fromtimestamp(float(item["timestamp"]), session_zone).strftime("%Y%m%d")
        for item in calibration_one_minute
    })
    latest_calibration_age = (
        max(0.0, float(now_ts) - (float(calibration_one_minute[-1]["timestamp"]) + 60.0))
        if now_ts is not None and calibration_one_minute else None
    )
    calibration_fresh = bool(
        latest_calibration_age is not None
        and latest_calibration_age <= max_calibration_age
    )
    calibration_source_counts = {}
    for item in calibration_bars if isinstance(calibration_bars, list) else []:
        source = str(item.get("_calibration_source") or "LIVE_OR_UNTAGGED").upper()
        calibration_source_counts[source] = calibration_source_counts.get(source, 0) + 1

    rapid_events = []
    current_start = max(1, len(one_minute) - RAPID_ACTIVE_BARS)
    for index in range(current_start, len(one_minute)):
        current = one_minute[index]
        prior = one_minute[index - 1]
        if abs(float(current["timestamp"]) - float(prior["timestamp"]) - 60.0) <= 0.5:
            one_pct = (float(current["close"]) / float(prior["close"]) - 1.0) * 100.0
            if abs(one_pct) >= rapid_1m_threshold:
                rapid_events.append({
                    "timestamp": current["timestamp"], "horizon_minutes": 1,
                    "return_pct": one_pct, "threshold_pct": rapid_1m_threshold,
                })
        if index >= 3:
            prior3 = one_minute[index - 3]
            if abs(float(current["timestamp"]) - float(prior3["timestamp"]) - 180.0) <= 0.5:
                three_pct = (float(current["close"]) / float(prior3["close"]) - 1.0) * 100.0
                if abs(three_pct) >= rapid_3m_threshold:
                    rapid_events.append({
                        "timestamp": current["timestamp"], "horizon_minutes": 3,
                        "return_pct": three_pct, "threshold_pct": rapid_3m_threshold,
                    })

    bars_5m = _aggregate_completed_5m(one_minute)
    if len(bars_5m) < 2 * 14 + 25:
        result = _empty_result(
            market_value, "DATA_WAIT",
            f"실시간 완료 5분봉 지표 워밍업 부족({len(bars_5m)}/53)", len(one_minute),
        )
        result["completed_5m_bars"] = len(bars_5m)
        result["rapid"] = {
            "active": bool(rapid_events), "events": rapid_events,
            "threshold_1m_pct": round(rapid_1m_threshold, 5),
            "threshold_3m_pct": round(rapid_3m_threshold, 5),
        }
        return result

    # Current ADX/EMA and all A/B/C setups are computed from live KIS bars.
    closes = [float(item["close"]) for item in bars_5m]
    ema12 = _ema(closes, 12)
    ema26 = _ema(closes, 26)
    atr14, adx14 = _atr_adx(bars_5m, 14)
    latest_gap = (
        abs(float(ema12[-1]) - float(ema26[-1])) / closes[-1] * 100.0
        if ema12[-1] is not None and ema26[-1] is not None and closes[-1] > 0 else None
    )
    latest_adx = adx14[-1]

    # The strict-sideways P10 is learned only from the dedicated calibration
    # history; the current live gap/ADX are compared against that baseline.
    calibration_5m = _aggregate_completed_5m(calibration_history)
    calibration_closes = [float(item["close"]) for item in calibration_5m]
    calibration_ema12 = _ema(calibration_closes, 12)
    calibration_ema26 = _ema(calibration_closes, 26)
    calibration_ema_gaps = [
        abs(float(calibration_ema12[index]) - float(calibration_ema26[index]))
        / calibration_closes[index] * 100.0
        for index in range(len(calibration_5m) - 1)
        if calibration_ema12[index] is not None
        and calibration_ema26[index] is not None
        and calibration_closes[index] > 0
    ]
    sideways_threshold = _percentile(
        calibration_ema_gaps, SIDEWAYS_GAP_PERCENTILE,
    )
    sideways_ready = (
        len(calibration_ema_gaps) >= MIN_SIDEWAYS_CALIBRATION_GAPS
        and sideways_threshold is not None
        and latest_gap is not None
        and latest_adx is not None
    )
    sideways_active = bool(
        sideways_ready and float(latest_adx) < SIDEWAYS_ADX_MAX
        and float(latest_gap) < float(sideways_threshold)
    )
    full_calibration_ready = bool(
        len(one_returns) >= full_calibration_min
        and len(three_returns) >= full_calibration_min
        and len(calibration_ema_gaps) >= full_calibration_gap_min
        and len(calibration_sessions) >= full_calibration_session_min
        and calibration_fresh
    )
    calibration_wait_reasons = []
    if len(calibration_sessions) < full_calibration_session_min:
        calibration_wait_reasons.append(
            f"거래일 {len(calibration_sessions)}/{full_calibration_session_min}"
        )
    if len(one_returns) < full_calibration_min:
        calibration_wait_reasons.append(
            f"1m {len(one_returns)}/{full_calibration_min}"
        )
    if len(three_returns) < full_calibration_min:
        calibration_wait_reasons.append(
            f"3m {len(three_returns)}/{full_calibration_min}"
        )
    if len(calibration_ema_gaps) < full_calibration_gap_min:
        calibration_wait_reasons.append(
            f"EMA 간격 {len(calibration_ema_gaps)}/{full_calibration_gap_min}"
        )
    if not calibration_fresh:
        age_text = (
            f"{latest_calibration_age / 3600.0:.1f}h"
            if latest_calibration_age is not None else "N/A"
        )
        calibration_wait_reasons.append(
            f"최신 보정봉 지연 {age_text} (허용 {max_calibration_age / 3600.0:.0f}h)"
        )
    calibration_wait_reason = (
        "60거래일 보정 데이터 대기 (" + ", ".join(calibration_wait_reasons) + ")"
        if calibration_wait_reasons else ""
    )
    rapid_active = bool(rapid_events)

    strategy_a = evaluate_strategy_a_trend_following(bars_5m, ema12, ema26, adx14)
    strategy_b = evaluate_strategy_b_volatility_expansion(bars_5m, atr14)
    strategy_c = evaluate_strategy_c_volume_breakout(bars_5m)
    strategies = {"A": strategy_a, "B": strategy_b, "C": strategy_c}

    risk_reasons = []
    if rapid_active:
        risk_reasons.append("RAPID_MOVE")
    if sideways_active:
        risk_reasons.append("STRICT_SIDEWAYS")
    if not sideways_ready:
        risk_reasons.append("SIDEWAYS_CALIBRATION_WAIT")

    if rapid_active or sideways_active or not sideways_ready:
        risk_type = "+".join(risk_reasons) or "RISK_BLOCK"
        reason_parts = []
        if rapid_active:
            last_event = rapid_events[-1]
            reason_parts.append(
                f"급변 {last_event['horizon_minutes']}분 {last_event['return_pct']:+.3f}% "
                f"(임계 {last_event['threshold_pct']:.3f}%)"
            )
        if sideways_active:
            reason_parts.append(
                f"엄격 횡보 ADX={float(latest_adx):.2f}<15, "
                f"EMA gap={float(latest_gap):.4f}%<P10 {float(sideways_threshold):.4f}%"
            )
        if not sideways_ready:
            reason_parts.append("횡보 임계값 워밍업/학습 데이터 부족")
        candidate = {"strategy": "D", "direction": ""}
        regime = "RAPID_RISK" if rapid_active else "SIDEWAYS" if sideways_active else "DATA_WAIT"
        d_result = evaluate_strategy_d_no_trade(
            "; ".join(reason_parts), risk_block=True,
            risk_type=risk_type,
            diagnostics={
                "rapid_active": rapid_active,
                "sideways_active": sideways_active,
                "adx14": latest_adx,
                "ema_gap_pct": latest_gap,
                "ema_gap_p10_pct": sideways_threshold,
            },
        )
    elif strategy_c.get("regime_active"):
        candidate = {"strategy": "C", "direction": strategy_c.get("direction") or ""}
        regime = "VOLUME_CONFIRMED_BREAKOUT"
        d_result = None
    elif strategy_b.get("regime_active"):
        candidate = {"strategy": "B", "direction": strategy_b.get("direction") or ""}
        regime = "VOLATILITY_EXPANSION"
        d_result = None
    elif strategy_a.get("regime_active"):
        candidate = {"strategy": "A", "direction": strategy_a.get("direction") or ""}
        regime = "TRENDING"
        d_result = None
    else:
        candidate = {"strategy": "D", "direction": ""}
        regime = "NO_SETUP"
        d_result = evaluate_strategy_d_no_trade(
            "A/B/C 중 적합한 시장 레짐이 완료봉에서 확인되지 않음",
            risk_block=False,
            risk_type="NO_SETUP",
            diagnostics={
                "adx14": latest_adx,
                "ema_gap_pct": latest_gap,
                "ema_gap_p10_pct": sideways_threshold,
            },
        )

    source_key = f"{market_value}:{int(bars_5m[-1]['timestamp'])}"
    signal_ready = bool(
        candidate["strategy"] in {"A", "B", "C"}
        and strategies.get(candidate["strategy"], {}).get("ready")
        and candidate.get("direction") in {"BULLISH", "BEARISH"}
    )
    if candidate["strategy"] == "D":
        _selected, _confirmed_direction, transition_reason, next_state = _apply_strategy_hysteresis(
            candidate, source_key, previous_state, confirm_bars,
        )
        selected_strategy = "D"
        regime_direction = ""
        signal_confirmed = False
    elif signal_ready and not full_calibration_ready:
        # Do not accumulate or retain an entry confirmation before the full
        # 60-session calibration gate has opened. The first two eligible
        # completed 5m samples must occur after calibration is ready.
        next_state = {
            "confirmed_strategy": "D",
            "confirmed_direction": "",
            "pending_signature": "",
            "pending_count": 0,
            "last_source_key": source_key,
        }
        selected_strategy = candidate["strategy"]
        regime_direction = candidate["direction"]
        transition_reason = calibration_wait_reason or "60거래일 보정 데이터 대기"
        signal_confirmed = False
    elif signal_ready:
        confirmed_strategy, confirmed_direction, transition_reason, next_state = _apply_strategy_hysteresis(
            candidate, source_key, previous_state, confirm_bars,
        )
        selected_strategy = candidate["strategy"]
        regime_direction = candidate["direction"]
        signal_confirmed = bool(
            confirmed_strategy == candidate["strategy"]
            and confirmed_direction == candidate["direction"]
            and not transition_reason
        )
    else:
        # A/B regime assignment remains visible while its entry trigger is
        # pending. Clear any incomplete entry streak without dropping the
        # regime assignment or manufacturing a direction signal.
        previous = dict(previous_state or {}) if isinstance(previous_state, dict) else {}
        confirmed_strategy = str(previous.get("confirmed_strategy") or "D").upper()
        confirmed_direction = str(previous.get("confirmed_direction") or "").upper()
        if confirmed_strategy not in {"A", "B", "C"}:
            confirmed_strategy, confirmed_direction = "D", ""
        next_state = {
            "confirmed_strategy": confirmed_strategy,
            "confirmed_direction": confirmed_direction,
            "pending_signature": "",
            "pending_count": 0,
            "last_source_key": source_key,
        }
        selected_strategy = candidate["strategy"]
        regime_direction = candidate.get("direction") or ""
        transition_reason = str(strategies.get(selected_strategy, {}).get("reason") or "진입 조건 대기")
        signal_confirmed = False

    selected_id = {
        "A": STRATEGY_A_ID, "B": STRATEGY_B_ID,
        "C": STRATEGY_C_ID, "D": STRATEGY_D_ID,
    }[selected_strategy]
    selected_candidate = strategies.get(selected_strategy, {})
    entry_allowed = bool(
        selected_strategy in {"A", "B", "C"}
        and signal_ready and signal_confirmed
        and not rapid_active and not sideways_active
        and full_calibration_ready
    )
    final_trade_signal = (
        str(regime_direction).upper()
        if entry_allowed and str(regime_direction).upper() in {"BULLISH", "BEARISH"}
        else "WAIT"
    )
    if selected_strategy == "D" and isinstance(d_result, dict):
        reason = d_result.get("reason") or "D NO TRADE"
    elif entry_allowed:
        reason = str(selected_candidate.get("reason") or "완료 5분봉 2회 진입 신호 확인")
    elif signal_ready and transition_reason:
        reason = str(transition_reason)
    elif signal_ready and signal_confirmed and not full_calibration_ready:
        reason = calibration_wait_reason or "60거래일 보정 데이터 대기"
    else:
        reason = str(selected_candidate.get("reason") or "전략 진입 조건 대기")
    return {
        "version": VERSION,
        "detector_id": REGIME_DETECTOR_ID,
        "market": market_value,
        "ready": True,
        "status": "READY" if entry_allowed else "WAIT",
        "regime": regime,
        "candidate_strategy": candidate["strategy"],
        "candidate_direction": candidate["direction"],
        "selected_strategy": selected_strategy,
        "strategy_id": selected_id,
        "regime_direction": regime_direction,
        "direction": final_trade_signal,
        "final_trade_signal": final_trade_signal,
        "signal_authority": "OFFICIAL",
        "entry_signal_ready": signal_ready,
        "entry_signal_confirmed": signal_confirmed,
        "entry_allowed": entry_allowed,
        "calibration_ready": full_calibration_ready,
        "calibration_block": not full_calibration_ready,
        "calibration": {
            "status": "FULL" if full_calibration_ready else "PROVISIONAL",
            "rapid_1m_samples": len(one_returns),
            "rapid_3m_samples": len(three_returns),
            "ema_gap_samples": len(calibration_ema_gaps),
            "session_count": len(calibration_sessions),
            "minimum_sessions": full_calibration_session_min,
            "first_session": calibration_sessions[0] if calibration_sessions else "",
            "last_session": calibration_sessions[-1] if calibration_sessions else "",
            "latest_bar_age_seconds": (
                round(latest_calibration_age, 1)
                if latest_calibration_age is not None else None
            ),
            "minimum_rapid_samples": full_calibration_min,
            "minimum_ema_gap_samples": full_calibration_gap_min,
            "source_counts": calibration_source_counts,
        },
        "risk_block": bool(rapid_active or sideways_active or not sideways_ready),
        "risk_type": str((d_result or {}).get("risk_type") or ("" if selected_strategy in {"A", "B", "C"} else "NO_SETUP")),
        "reason": reason,
        "source_key": source_key,
        "latest_1m_timestamp": float(one_minute[-1]["timestamp"]),
        "latest_5m_timestamp": float(bars_5m[-1]["timestamp"]),
        "latest_close": float(bars_5m[-1]["close"]),
        "completed_1m_bars": len(one_minute),
        "completed_5m_bars": len(bars_5m),
        "rapid": {
            "active": rapid_active,
            "events": rapid_events,
            "hold_bars": RAPID_ACTIVE_BARS,
            "threshold_1m_pct": round(rapid_1m_threshold, 5),
            "threshold_3m_pct": round(rapid_3m_threshold, 5),
        },
        "sideways": {
            "active": sideways_active,
            "ready": sideways_ready,
            "adx14": round(float(latest_adx), 4) if latest_adx is not None else None,
            "adx_max": SIDEWAYS_ADX_MAX,
            "ema_gap_pct": round(float(latest_gap), 6) if latest_gap is not None else None,
            "ema_gap_p10_pct": round(float(sideways_threshold), 6) if sideways_threshold is not None else None,
            "percentile": SIDEWAYS_GAP_PERCENTILE,
        },
        "strategies": strategies,
        "d": d_result,
        "state": next_state,
        "strategy_switch_confirm_bars": max(1, int(confirm_bars)),
        "strategy_parameters": {
            "A_ADX14_MIN": TREND_ADX_MIN,
            "A_PRICE_CONFIRM_BARS": TREND_PRICE_CONFIRM_BARS,
            "B_ATR14_VS_PRIOR20_MEAN": VOLATILITY_ATR_EXPANSION,
            "B_RANGE_LOOKBACK_5M": VOLATILITY_RANGE_LOOKBACK,
            "C_RANGE_LOOKBACK_5M": BREAKOUT_RANGE_LOOKBACK,
            "C_VOLUME_VS_PRIOR20_MEAN": BREAKOUT_VOLUME_MULTIPLE,
        },
        "observation_only": False,
    }


def format_market_regime_abcd(result):
    """Compact file-log formatter; separate detected regime direction from entry permission."""
    if not isinstance(result, dict):
        return "[MARKET REGIME ABCD] DATA_WAIT | invalid result"
    rapid = result.get("rapid") if isinstance(result.get("rapid"), dict) else {}
    sideways = result.get("sideways") if isinstance(result.get("sideways"), dict) else {}
    calibration = result.get("calibration") if isinstance(result.get("calibration"), dict) else {}
    selected = str(result.get("selected_strategy") or "D").upper().strip()
    regime_direction = str(
        result.get("regime_direction") or result.get("candidate_direction") or ""
    ).upper().strip()
    if regime_direction not in {"BULLISH", "BEARISH"}:
        regime_direction = "WAIT"
    final_signal = str(result.get("final_trade_signal") or result.get("direction") or "WAIT").upper().strip()
    if final_signal not in {"BULLISH", "BEARISH"}:
        final_signal = "WAIT"
    return (
        f"[MARKET REGIME ABCD] {result.get('market', '-')} "
        f"| final_signal={final_signal} "
        f"| regime={result.get('regime', 'DATA_WAIT')} "
        f"| selected={selected} "
        f"| observed_direction={regime_direction} "
        f"| candidate={result.get('candidate_strategy', '-')}:{result.get('candidate_direction', '-')} "
        f"| signal_ready={bool(result.get('entry_signal_ready'))} "
        f"| signal_confirmed={bool(result.get('entry_signal_confirmed'))} "
        f"| entry_allowed={bool(result.get('entry_allowed'))} "
        f"| D_rapid={bool(rapid.get('active'))} D_sideways={bool(sideways.get('active'))} "
        f"| calibration={calibration.get('status', 'WAIT')} "
        f"| cal_sessions={calibration.get('session_count', 0)}/{calibration.get('minimum_sessions', FULL_CALIBRATION_MIN_SESSIONS)} "
        f"| cal_samples=1m:{calibration.get('rapid_1m_samples', 0)} 3m:{calibration.get('rapid_3m_samples', 0)} 5m:{calibration.get('ema_gap_samples', 0)} "
        f"| ADX={sideways.get('adx14', '-')} gap={sideways.get('ema_gap_pct', '-')}% "
        f"| authority=OFFICIAL | reason={str(result.get('reason') or '-')[:180]}"
    )
