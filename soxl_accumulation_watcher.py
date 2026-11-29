"""Daily, observation-only SOXL drawdown and staged-accumulation alert engine.

This module is intentionally independent from SnowBall's intraday EMA/BOS/order
engines. It consumes completed daily bars, produces watch/confirmation levels,
and never submits, modifies, or cancels an order.
"""
from __future__ import annotations

from datetime import date, datetime
from statistics import median

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


STAGE_NAMES = {
    0: "WAIT",
    1: "WATCH",
    2: "BUY1_READY",
    3: "BUY2_READY",
    4: "BUY3_READY",
}


def _number(value: Any, default: Optional[float] = None) -> Optional[float]:
    try:
        if value in (None, ""):
            return default
        result = float(str(value).replace(",", "").strip())
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


def _date_key(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y%m%d")
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits[:8] if len(digits) >= 8 else ""


def normalize_bars(rows: Iterable[dict]) -> List[dict]:
    """Normalize KIS daily/monthly rows or already normalized dictionaries."""
    by_date: Dict[str, dict] = {}
    for raw in rows or []:
        if not isinstance(raw, dict):
            continue
        lower = {str(key).lower(): value for key, value in raw.items()}
        key = _date_key(
            lower.get("date") or lower.get("xymd") or lower.get("stck_bsop_date")
        )
        close = _number(
            lower.get("close") or lower.get("clos") or lower.get("last")
            or lower.get("stck_clpr") or lower.get("stck_prpr")
        )
        if not key or close is None or close <= 0:
            continue
        open_price = _number(lower.get("open") or lower.get("stck_oprc"), close)
        high = _number(lower.get("high") or lower.get("stck_hgpr"), max(close, open_price or close))
        low = _number(lower.get("low") or lower.get("stck_lwpr"), min(close, open_price or close))
        volume = _number(lower.get("volume") or lower.get("tvol") or lower.get("evol"), 0.0)
        by_date[key] = {
            "date": key,
            "open": float(open_price or close),
            "high": max(float(high or close), close),
            "low": min(float(low or close), close),
            "close": float(close),
            "volume": max(0.0, float(volume or 0.0)),
        }
    return [by_date[key] for key in sorted(by_date)]


def _ema(values: Sequence[float], period: int) -> List[Optional[float]]:
    result: List[Optional[float]] = [None] * len(values)
    if len(values) < period or period <= 0:
        return result
    alpha = 2.0 / (period + 1.0)
    current = sum(values[:period]) / period
    result[period - 1] = current
    for index in range(period, len(values)):
        current = alpha * values[index] + (1.0 - alpha) * current
        result[index] = current
    return result


def _sma(values: Sequence[float], period: int) -> List[Optional[float]]:
    result: List[Optional[float]] = [None] * len(values)
    if period <= 0:
        return result
    running = 0.0
    for index, value in enumerate(values):
        running += value
        if index >= period:
            running -= values[index - period]
        if index >= period - 1:
            result[index] = running / period
    return result


def _rsi(values: Sequence[float], period: int = 14) -> List[Optional[float]]:
    result: List[Optional[float]] = [None] * len(values)
    if len(values) <= period:
        return result
    gains = [max(0.0, values[i] - values[i - 1]) for i in range(1, len(values))]
    losses = [max(0.0, values[i - 1] - values[i]) for i in range(1, len(values))]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    def value(gain: float, loss: float) -> float:
        if loss <= 1e-12:
            return 100.0 if gain > 1e-12 else 50.0
        rs = gain / loss
        return 100.0 - (100.0 / (1.0 + rs))

    result[period] = value(avg_gain, avg_loss)
    for index in range(period + 1, len(values)):
        gain = gains[index - 1]
        loss = losses[index - 1]
        avg_gain = ((period - 1) * avg_gain + gain) / period
        avg_loss = ((period - 1) * avg_loss + loss) / period
        result[index] = value(avg_gain, avg_loss)
    return result


def _atr_series(bars: Sequence[dict], period: int = 14) -> List[Optional[float]]:
    result: List[Optional[float]] = [None] * len(bars)
    if len(bars) <= period:
        return result
    true_ranges: List[float] = []
    for index, bar in enumerate(bars):
        high, low = bar["high"], bar["low"]
        prev_close = bars[index - 1]["close"] if index else bar["close"]
        true_ranges.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    current = sum(true_ranges[1:period + 1]) / period
    result[period] = current
    for index in range(period + 1, len(bars)):
        current = ((period - 1) * current + true_ranges[index]) / period
        result[index] = current
    return result


def _monthly_seasonality(monthly_bars: Sequence[dict]) -> Tuple[dict, List[dict]]:
    """Use observed monthly close-to-close returns; never hard-code a preferred month."""
    bars = normalize_bars(monthly_bars)
    returns_by_month: Dict[int, List[float]] = {month: [] for month in range(1, 13)}
    for index in range(1, len(bars)):
        previous = bars[index - 1]["close"]
        current = bars[index]["close"]
        month = int(bars[index]["date"][4:6])
        if previous > 0:
            returns_by_month[month].append((current / previous - 1.0) * 100.0)

    stats: Dict[str, dict] = {}
    for month in range(1, 13):
        samples = returns_by_month[month]
        if not samples:
            continue
        wins = sum(1 for item in samples if item > 0)
        stats[str(month)] = {
            "month": month,
            "samples": len(samples),
            "median_return_pct": float(median(samples)),
            "average_return_pct": float(sum(samples) / len(samples)),
            "win_rate_pct": float(100.0 * wins / len(samples)),
        }

    ranked = [
        dict(item)
        for item in stats.values()
        if item["samples"] >= 5
    ]
    ranked.sort(
        key=lambda item: (
            0.65 * item["median_return_pct"]
            + 0.35 * ((item["win_rate_pct"] - 50.0) / 2.0)
        ),
        reverse=True,
    )
    return stats, ranked


def _sector_confirmation(
    soxx_bars: Sequence[dict], target_direction: str = "BULLISH"
) -> dict:
    """Confirm SOXX in the direction of the ETF being accumulated."""
    direction = str(target_direction or "BULLISH").upper().strip()
    if direction not in ("BULLISH", "BEARISH"):
        direction = "BULLISH"
    bullish_target = direction == "BULLISH"
    bars = normalize_bars(soxx_bars)
    if len(bars) < 25:
        return {
            "ready": False, "ok": False, "score": 0,
            "direction": direction, "reason": "SOXX 일봉 데이터 부족",
        }
    closes = [bar["close"] for bar in bars]
    ema20 = _ema(closes, 20)
    latest = len(bars) - 1
    current_ema = ema20[latest]
    prior_ema = ema20[latest - 5]
    if current_ema is None or prior_ema is None:
        return {
            "ready": False, "ok": False, "score": 0,
            "direction": direction, "reason": "SOXX EMA20 계산 대기",
        }
    slope_up = current_ema > prior_ema
    slope_down = current_ema < prior_ema
    positive_3d = closes[-1] > closes[-4]
    negative_3d = closes[-1] < closes[-4]
    above_ema = closes[-1] > current_ema
    below_ema = closes[-1] < current_ema
    flags = (
        (above_ema, slope_up, positive_3d)
        if bullish_target else (below_ema, slope_down, negative_3d)
    )
    ok = all(bool(item) for item in flags)
    score = 2 * sum(bool(item) for item in flags)
    return {
        "ready": True,
        "ok": bool(ok),
        "score": int(score),
        "direction": direction,
        "close": closes[-1],
        "ema20": current_ema,
        "slope_up": bool(slope_up),
        "slope_down": bool(slope_down),
        "positive_3d": bool(positive_3d),
        "negative_3d": bool(negative_3d),
        "above_ema20": bool(above_ema),
        "below_ema20": bool(below_ema),
        "reason": (
            f"SOXX {direction} 추세 확인"
            if ok else f"SOXX {direction} 상위 추세 확인 대기"
        ),
    }


def _sox_index_confirmation(
    sox_bars: Sequence[dict], target_direction: str = "BULLISH"
) -> dict:
    """Score the completed PHLX SOX index in the selected ETF direction."""
    direction = str(target_direction or "BULLISH").upper().strip()
    if direction not in ("BULLISH", "BEARISH"):
        direction = "BULLISH"
    bullish_target = direction == "BULLISH"
    bars = normalize_bars(sox_bars)
    if len(bars) < 25:
        return {
            "ready": False, "ok": False, "direction": "DATA_WAIT",
            "target_direction": direction, "score": 0,
            "reason": f"PHLX SOX 일봉 데이터 부족 ({len(bars)}/25)",
        }

    closes = [bar["close"] for bar in bars]
    ema20 = _ema(closes, 20)
    latest = len(bars) - 1
    current_ema = ema20[latest]
    prior_ema = ema20[latest - 5]
    if current_ema is None or prior_ema is None or current_ema <= 0 or prior_ema <= 0:
        return {
            "ready": False, "ok": False, "direction": "DATA_WAIT",
            "target_direction": direction, "score": 0,
            "reason": "PHLX SOX EMA20 계산 대기",
        }

    close = float(closes[-1])
    above_ema20 = close > float(current_ema)
    below_ema20 = close < float(current_ema)
    ema20_rising = float(current_ema) > float(prior_ema)
    ema20_falling = float(current_ema) < float(prior_ema)
    change_3d_pct = (close / float(closes[-4]) - 1.0) * 100.0 if closes[-4] > 0 else 0.0
    positive_3d = change_3d_pct > 0.0
    negative_3d = change_3d_pct < 0.0

    favorable = (
        (above_ema20, ema20_rising, positive_3d)
        if bullish_target else (below_ema20, ema20_falling, negative_3d)
    )
    opposing = (
        (below_ema20, ema20_falling, negative_3d)
        if bullish_target else (above_ema20, ema20_rising, positive_3d)
    )
    points = sum(
        4 if good else -2 if bad else 0
        for good, bad in zip(favorable, opposing)
    )
    confirmed = all(bool(item) for item in favorable)
    actual_direction = (
        "BULLISH" if above_ema20 and ema20_rising and positive_3d
        else "BEARISH" if below_ema20 and ema20_falling and negative_3d
        else "NEUTRAL"
    )
    latest_bar = bars[-1]["date"]
    daily_change_pct = (
        (close / float(closes[-2]) - 1.0) * 100.0 if closes[-2] > 0 else 0.0
    )
    return {
        "ready": True,
        "ok": bool(confirmed),
        "direction": actual_direction,
        "target_direction": direction,
        "score": int(points),
        "close": close,
        "ema20": float(current_ema),
        "ema20_rising": bool(ema20_rising),
        "ema20_falling": bool(ema20_falling),
        "above_ema20": bool(above_ema20),
        "below_ema20": bool(below_ema20),
        "change_1d_pct": float(daily_change_pct),
        "change_3d_pct": float(change_3d_pct),
        "bar_date": latest_bar,
        "reason": (
            f"PHLX SOX {direction} 추세 확인" if confirmed
            else f"PHLX SOX {direction} 확인 대기"
        ),
    }


def _macro_confirmation(
    macro_rows: Sequence[dict], target_direction: str = "BULLISH"
) -> dict:
    """Score rates in the selected ETF direction; credit stress remains an entry block."""
    bullish_target = str(target_direction or "BULLISH").upper().strip() != "BEARISH"

    rows = sorted(
        [row for row in (macro_rows or []) if isinstance(row, dict)],
        key=lambda row: _date_key(row.get("date")),
    )

    def series(key: str) -> List[Tuple[str, float]]:
        values = []
        for row in rows:
            value = _number(row.get(key))
            date_key = _date_key(row.get("date"))
            if date_key and value is not None:
                values.append((date_key, float(value)))
        return values

    nominal = series("nominal_10y")
    real = series("real_10y")
    credit = series("hy_oas")

    def metrics(values: List[Tuple[str, float]]) -> dict:
        if len(values) < 21:
            return {"ready": False}
        latest = values[-1][1]
        delta_5d = latest - values[-6][1]
        delta_20d = latest - values[-21][1] if len(values) >= 21 else None
        peak_20d = max(value for _, value in values[-20:])
        below_peak = latest <= peak_20d - 0.10
        return {
            "ready": True,
            "date": values[-1][0],
            "latest": float(latest),
            "delta_5d": float(delta_5d),
            "delta_20d": float(delta_20d) if delta_20d is not None else None,
            "peak_20d": float(peak_20d),
            "below_20d_peak_by_10bp": bool(below_peak),
        }

    nominal_m = metrics(nominal)
    real_m = metrics(real)
    credit_m = metrics(credit)
    ready = bool(nominal_m.get("ready") and real_m.get("ready") and credit_m.get("ready"))

    score = 0
    if nominal_m.get("ready"):
        if nominal_m["delta_5d"] <= -0.10:
            score += 2 if bullish_target else -2
        elif nominal_m["delta_5d"] >= 0.10:
            score += -2 if bullish_target else 2
    if real_m.get("ready"):
        if real_m["delta_5d"] <= -0.10:
            score += 2 if bullish_target else -2
        elif real_m["delta_5d"] >= 0.10:
            score += -2 if bullish_target else 2

    credit_stress = False
    if credit_m.get("ready"):
        delta_5d = credit_m["delta_5d"]
        delta_20d = credit_m.get("delta_20d")
        credit_level = credit_m["latest"]
        if delta_5d <= -0.10:
            score += 2
        elif delta_5d >= 0.35 - 1e-9:
            score -= 4
        elif delta_5d >= 0.15 - 1e-9:
            score -= 2
        credit_stress = bool(
            delta_5d >= 0.35 - 1e-9
            or (delta_20d is not None and delta_20d >= 0.60 - 1e-9)
            or credit_level >= 5.00 - 1e-9
        )

    nominal_peak = bool(
        nominal_m.get("ready")
        and nominal_m["delta_5d"] <= -0.05
        and nominal_m["below_20d_peak_by_10bp"]
    )
    real_peak = bool(
        real_m.get("ready")
        and real_m["delta_5d"] <= -0.05
        and real_m["below_20d_peak_by_10bp"]
    )
    rates_peak_candidate = bool(nominal_peak and real_peak)
    rates_peak_confirmed = bool(
        rates_peak_candidate
        and nominal_m["delta_5d"] <= -0.10
        and real_m["delta_5d"] <= -0.10
    )

    if not ready:
        status = "DATA_WAIT"
    elif credit_stress:
        status = "CREDIT_STRESS"
    elif rates_peak_confirmed:
        status = "RATES_PEAK_CONFIRMED"
    elif rates_peak_candidate:
        status = "RATES_PEAK_CANDIDATE"
    elif score >= 4:
        status = "MACRO_SUPPORTIVE"
    elif score <= -2:
        status = "MACRO_HEADWIND"
    else:
        status = "MIXED"

    return {
        "ready": ready,
        "status": status,
        "score": int(score),
        "nominal_10y": nominal_m,
        "real_10y": real_m,
        "hy_oas": credit_m,
        "nominal_peak_candidate": nominal_peak,
        "real_peak_candidate": real_peak,
        "rates_peak_candidate": rates_peak_candidate,
        "rates_peak_confirmed": rates_peak_confirmed,
        "credit_stress": credit_stress,
        "risk_block": bool(credit_stress),
        "reason": (
            "하이일드 신용스프레드 급확대 — 신규 분할진입 보류"
            if credit_stress else
            "명목·실질 10년물 동반 하락 — 금리 정점 후보"
            if rates_peak_candidate else
            "거시 지표 데이터 부족 — 금리 확인 대기"
            if not ready else
            "금리·신용 여건 혼조"
        ),
    }


def _downside_scenario(anchor_price: Any, current_price: Any) -> dict:
    """Build non-probabilistic downside levels from the first WATCH reference close."""
    anchor = _number(anchor_price)
    current = _number(current_price)
    if anchor is None or current is None or anchor <= 0 or current <= 0:
        return {"ready": False, "level": 0, "label": "하방 시나리오 기준값 대기"}

    level2 = anchor * 0.90
    level3 = anchor * 0.75
    extreme_high = anchor * 0.34
    extreme_low = anchor * 0.24

    if current > anchor:
        level = 0
        label = "WATCH 기준가 회복"
        next_price = level2
    elif current <= extreme_low:
        level = 5
        label = "초극단 꼬리위험 구간"
        next_price = None
    elif current <= extreme_high:
        level = 4
        label = "극단적 폭락 위험 구간"
        next_price = extreme_low
    elif current <= level3:
        level = 3
        label = "심각한 하락 시나리오"
        next_price = extreme_high
    elif current <= level2:
        level = 2
        label = "2차 하락 시나리오"
        next_price = level3
    else:
        level = 1
        label = "1차 바닥 후보 감시 구간"
        next_price = level2

    return {
        "ready": True,
        "anchor_price": float(anchor),
        "current_price": float(current),
        "level": int(level),
        "label": label,
        "level2_price": float(level2),
        "level3_price": float(level3),
        "extreme_high_price": float(extreme_high),
        "extreme_low_price": float(extreme_low),
        "next_trigger_price": float(next_price) if next_price is not None else None,
        "next_trigger_drop_pct": (
            (float(next_price) / float(current) - 1.0) * 100.0
            if next_price is not None and current > 0 else None
        ),
        "interpretation": (
            "가격 경계는 WATCH 기준가에서 계산한 스트레스 시나리오이며 "
            "도달 예측이나 지지선·매수 신호가 아닙니다."
        ),
    }


class SOXLAccumulationWatcher:
    """Daily swing accumulation observer. It has no order or position interface."""

    MIN_DAILY_BARS = 220
    MIN_MONTHLY_BARS = 36
    WATCH_DRAWDOWN_PCT = 25.0
    BUY1_MIN_DRAWDOWN_PCT = 25.0
    RSI_OVERSOLD = 38.0
    MAX_ATR_RATIO_FOR_NEW_STAGE = 1.85
    MAX_SINGLE_DAY_DROP_FOR_NEW_STAGE_PCT = -15.0
    INVALIDATION_ATR_MULTIPLE = 1.25
    ALLOCATION_REFERENCE = {2: 25, 3: 35, 4: 40}
    CAPITULATION_VOLUME_RATIO = 2.0
    CAPITULATION_MIN_DROP_PCT = -3.0
    CAPITULATION_CLOSE_LOCATION_MAX = 0.40
    CAPITULATION_LOOKBACK_DAYS = 10

    def evaluate(
        self,
        daily_bars: Iterable[dict],
        soxx_daily_bars: Iterable[dict] = (),
        monthly_bars: Iterable[dict] = (),
        previous_state: Optional[dict] = None,
        sox_daily_bars: Iterable[dict] = (),
        macro_daily_rows: Iterable[dict] = (),
        target_direction: str = "BULLISH",
    ) -> dict:
        direction = str(target_direction or "BULLISH").upper().strip()
        if direction not in ("BULLISH", "BEARISH"):
            direction = "BULLISH"
        ticker = "SOXL" if direction == "BULLISH" else "SOXS"
        bars = normalize_bars(daily_bars)
        if len(bars) < self.MIN_DAILY_BARS:
            return {
                "ready": False,
                "status": "DATA_WAIT",
                "ticker": ticker,
                "target_direction": direction,
                "reason": f"{ticker} 일봉 워밍업 부족 ({len(bars)}/{self.MIN_DAILY_BARS})",
                "state": dict(previous_state or {}),
                "notify": False,
            }

        state = dict(previous_state or {})
        closes = [bar["close"] for bar in bars]
        highs = [bar["high"] for bar in bars]
        lows = [bar["low"] for bar in bars]
        latest_index = len(bars) - 1
        latest = bars[-1]
        close = closes[-1]
        bar_date = latest["date"]

        ema20_series = _ema(closes, 20)
        sma50_series = _sma(closes, 50)
        sma200_series = _sma(closes, 200)
        rsi_series = _rsi(closes, 14)
        atr_series = _atr_series(bars, 14)
        ema20 = ema20_series[-1]
        sma50 = sma50_series[-1]
        sma200 = sma200_series[-1]
        rsi = rsi_series[-1]
        atr = atr_series[-1]
        if any(value is None for value in (ema20, sma50, rsi, atr)) or atr <= 0:
            return {
                "ready": False,
                "status": "DATA_WAIT",
                "reason": "EMA/RSI/ATR 지표 워밍업 부족",
                "state": state,
                "notify": False,
            }

        high_252 = max(highs[-252:])
        low_252 = min(lows[-252:])
        low_20 = min(lows[-20:])
        high_60 = max(highs[-60:])
        drawdown_pct = (close / high_252 - 1.0) * 100.0 if high_252 > 0 else 0.0
        distance_from_52w_low_pct = (close / low_252 - 1.0) * 100.0 if low_252 > 0 else 0.0
        atr_pct = atr / close * 100.0
        atr_pct_history = [
            (atr_series[index] / closes[index] * 100.0)
            for index in range(max(14, latest_index - 60), latest_index + 1)
            if atr_series[index] is not None and closes[index] > 0
        ]
        atr_pct_median = float(median(atr_pct_history)) if atr_pct_history else atr_pct
        atr_ratio = atr_pct / atr_pct_median if atr_pct_median > 0 else 1.0
        one_day_return = (close / closes[-2] - 1.0) * 100.0
        rsi_prev = rsi_series[-2]
        rsi_prev2 = rsi_series[-3]
        rsi_rising_two_days = bool(
            rsi_prev is not None and rsi_prev2 is not None
            and rsi > rsi_prev > rsi_prev2
        )
        # Detect a high-volume selloff near the daily low, then watch for pressure to ease.
        prior_volumes = [
            float(bar.get("volume") or 0.0)
            for bar in bars[-21:-1]
            if float(bar.get("volume") or 0.0) > 0.0
        ]
        volume_baseline = float(median(prior_volumes)) if len(prior_volumes) >= 10 else None
        current_volume = float(latest.get("volume") or 0.0)
        volume_ratio = (
            current_volume / volume_baseline
            if volume_baseline is not None and volume_baseline > 0 and current_volume > 0
            else None
        )
        day_range = max(0.0, float(latest["high"]) - float(latest["low"]))
        close_location = (
            (close - float(latest["low"])) / day_range
            if day_range > 1e-12 else 0.5
        )
        close_location = max(0.0, min(1.0, close_location))
        capitulation_signal = bool(
            volume_ratio is not None
            and volume_ratio >= self.CAPITULATION_VOLUME_RATIO
            and one_day_return <= self.CAPITULATION_MIN_DROP_PCT
            and close_location <= self.CAPITULATION_CLOSE_LOCATION_MAX
        )
        if capitulation_signal:
            state.update({
                "capitulation_date": bar_date,
                "capitulation_low": float(latest["low"]),
                "capitulation_volume": current_volume,
                "pressure_easing_streak": 0,
                "pressure_easing_last_bar_date": bar_date,
            })

        capitulation_date = str(state.get("capitulation_date") or "")
        capitulation_index = next(
            (index for index, bar in enumerate(bars) if bar["date"] == capitulation_date),
            None,
        )
        capitulation_days_ago = (
            latest_index - capitulation_index if capitulation_index is not None else None
        )
        recent_capitulation = bool(
            capitulation_days_ago is not None
            and 0 <= capitulation_days_ago <= self.CAPITULATION_LOOKBACK_DAYS
        )
        capitulation_low = _number(state.get("capitulation_low"))
        capitulation_volume = _number(state.get("capitulation_volume"))
        pressure_flags = {
            "no_lower_low": bool(
                recent_capitulation and capitulation_days_ago >= 1
                and capitulation_low is not None and float(latest["low"]) >= capitulation_low
            ),
            "volume_cooling": bool(
                recent_capitulation and capitulation_days_ago >= 1
                and capitulation_volume is not None and current_volume > 0
                and current_volume <= capitulation_volume * 0.80
            ),
            "price_recovery": bool(recent_capitulation and capitulation_days_ago >= 1 and close > closes[-2]),
            "rsi_recovery": bool(recent_capitulation and capitulation_days_ago >= 1 and rsi_prev is not None and rsi > rsi_prev),
        }
        pressure_easing_score = sum(1 for flag in pressure_flags.values() if flag)
        pressure_streak = int(_number(state.get("pressure_easing_streak"), 0.0) or 0)
        last_pressure_bar = str(state.get("pressure_easing_last_bar_date") or "")
        if recent_capitulation and not capitulation_signal and last_pressure_bar != bar_date:
            if pressure_easing_score >= 3:
                pressure_streak = (
                    pressure_streak + 1
                    if last_pressure_bar == bars[-2]["date"] else 1
                )
            else:
                pressure_streak = 0
            state["pressure_easing_streak"] = pressure_streak
            state["pressure_easing_last_bar_date"] = bar_date
        elif not recent_capitulation:
            pressure_streak = 0
            state["pressure_easing_streak"] = 0

        pressure_easing_confirmed = bool(
            recent_capitulation and pressure_easing_score >= 3 and pressure_streak >= 2
        )
        if capitulation_signal:
            pressure_status = "CAPITULATION"
            pressure_label = "대량 매도·투매 후보 감지"
        elif pressure_easing_confirmed:
            pressure_status = "EASING_CONFIRMED"
            pressure_label = "매도 압력 완화 확인"
        elif recent_capitulation and pressure_easing_score >= 2:
            pressure_status = "EASING_WATCH"
            pressure_label = "매도 압력 완화 조짐"
        elif recent_capitulation:
            pressure_status = "SELL_PRESSURE_ACTIVE"
            pressure_label = "투매 이후 매도 압력 확인 중"
        else:
            pressure_status = "NO_RECENT_CAPITULATION"
            pressure_label = "최근 투매 신호 없음 또는 거래량 데이터 부족"

        no_fresh_low_two_days = bool(
            lows[-1] >= min(lows[-3:-1])
            and lows[-2] >= min(lows[-4:-2])
        )
        two_higher_closes = closes[-1] > closes[-2] > closes[-3]
        prior_three_high = max(highs[-4:-1])
        first_breakout = close > prior_three_high
        ema20_slope_up = bool(
            ema20_series[-6] is not None and ema20 > ema20_series[-6]
        )
        above_ema20_two_days = bool(
            closes[-1] > ema20 and closes[-2] > (ema20_series[-2] or 0.0)
        )
        above_ema20_three_days = bool(
            all(
                ema20_series[index] is not None and closes[index] > ema20_series[index]
                for index in range(latest_index - 2, latest_index + 1)
            )
        )
        sma50_slope_up = bool(
            sma50_series[-11] is not None and sma50 > sma50_series[-11]
        )
        above_sma50 = close > sma50
        sector = _sector_confirmation(soxx_daily_bars, target_direction=direction)
        sox = _sox_index_confirmation(sox_daily_bars, target_direction=direction)
        macro = _macro_confirmation(list(macro_daily_rows or []), target_direction=direction)
        risk_shock = bool(
            atr_ratio >= self.MAX_ATR_RATIO_FOR_NEW_STAGE
            or one_day_return <= self.MAX_SINGLE_DAY_DROP_FOR_NEW_STAGE_PCT
        )
        entry_risk_block = bool(risk_shock or macro.get("risk_block"))

        seasonal_stats, seasonal_ranked = _monthly_seasonality(monthly_bars)
        current_month = int(bar_date[4:6])
        current_season = seasonal_stats.get(str(current_month))
        if current_season and current_season["samples"] >= 5:
            if (
                current_season["median_return_pct"] >= 3.0
                and current_season["win_rate_pct"] >= 60.0
            ):
                seasonality_bias = 3
            elif (
                current_season["median_return_pct"] <= -3.0
                and current_season["win_rate_pct"] <= 40.0
            ):
                seasonality_bias = -3
            else:
                seasonality_bias = 0
        else:
            seasonality_bias = 0

        previous_stage = int(_number(state.get("stage"), 0.0) or 0)
        previous_pivot = _number(state.get("pivot_low"), low_20)
        invalidated = False
        if (
            previous_stage >= 2
            and previous_pivot is not None
            and close < previous_pivot - self.INVALIDATION_ATR_MULTIPLE * atr
        ):
            invalidated = True
            previous_stage = 1 if drawdown_pct <= -self.WATCH_DRAWDOWN_PCT else 0
            previous_pivot = low_20

        watch_condition = bool(
            drawdown_pct <= -self.WATCH_DRAWDOWN_PCT
            or (rsi <= 30.0 and drawdown_pct <= -15.0)
        )
        stage = max(0, min(previous_stage, 4))
        if watch_condition and stage == 0:
            stage = 1
            previous_pivot = low_20
        if not watch_condition and drawdown_pct > -15.0 and rsi > 50.0 and stage == 1:
            stage = 0
        stage_at_start_of_day = stage

        buy1_condition = bool(
            stage_at_start_of_day == 1
            and drawdown_pct <= -self.BUY1_MIN_DRAWDOWN_PCT
            and rsi <= 48.0
            and rsi_rising_two_days
            and no_fresh_low_two_days
            and two_higher_closes
            and first_breakout
        )
        if buy1_condition and not entry_risk_block:
            stage = 2

        buy2_condition = bool(
            stage_at_start_of_day == 2
            and above_ema20_two_days
            and above_ema20_three_days
            and ema20_slope_up
        )
        if buy2_condition and not entry_risk_block:
            stage = 3

        buy3_condition = bool(
            stage_at_start_of_day == 3
            and above_sma50
            and sma50_slope_up
            and sector["ready"]
            and sector["ok"]
            and sox["ready"]
            and sox["ok"]
        )
        if buy3_condition and not entry_risk_block:
            stage = 4

        # The first completed bar entering WATCH becomes the reference for a relative
        # downside stress ladder. These are scenario boundaries, not forecasts or buys.
        previous_scenario_level = _number(state.get("last_scenario_level"))
        if stage <= 0:
            state.pop("scenario_anchor_price", None)
            state.pop("scenario_anchor_date", None)
            downside_scenario = {"ready": False, "level": 0, "label": "WATCH 미발동"}
            scenario_changed = False
            state.pop("last_scenario_level", None)
        else:
            scenario_anchor = _number(state.get("scenario_anchor_price"))
            if scenario_anchor is None or scenario_anchor <= 0:
                scenario_anchor = float(close)
                state["scenario_anchor_price"] = scenario_anchor
                state["scenario_anchor_date"] = bar_date
            downside_scenario = _downside_scenario(scenario_anchor, close)
            scenario_changed = bool(
                previous_scenario_level is not None
                and int(previous_scenario_level) != int(downside_scenario.get("level") or 0)
            )
            state["last_scenario_level"] = int(downside_scenario.get("level") or 0)

        selling_pressure = {
            "status": pressure_status,
            "label": pressure_label,
            "volume_baseline": volume_baseline,
            "volume_ratio": volume_ratio,
            "close_location_pct": close_location * 100.0,
            "capitulation_detected": capitulation_signal,
            "capitulation_date": capitulation_date or None,
            "capitulation_days_ago": capitulation_days_ago,
            "capitulation_low": capitulation_low,
            "pressure_easing_score": int(pressure_easing_score),
            "pressure_easing_flags": pressure_flags,
            "pressure_easing_streak": int(pressure_streak),
            "pressure_easing_confirmed": pressure_easing_confirmed,
        }

        stage_changed = stage != int(_number(state.get("stage"), 0.0) or 0)
        last_alert_date = str(state.get("last_alert_date") or "")
        # Send one report for every newly completed SOXL daily bar, including WAIT.
        # Stage changes and invalidations remain immediately notifiable as well.
        daily_report_due = bar_date != last_alert_date
        notify = bool(stage_changed or invalidated or daily_report_due or scenario_changed)

        watch_zone_low = max(low_252, low_20 - 0.25 * atr)
        watch_zone_high = low_20 + 0.50 * atr
        buy1_price = prior_three_high
        buy2_price = float(ema20)
        buy3_price = float(sma50)

        state.update({
            "stage": stage,
            "pivot_low": float(previous_pivot if previous_pivot is not None else low_20),
            "last_bar_date": bar_date,
            "last_alert_date": bar_date if notify else last_alert_date,
        })

        future_months = []
        if seasonal_ranked:
            for offset in range(1, 13):
                month = ((current_month - 1 + offset) % 12) + 1
                record = next((item for item in seasonal_ranked if item["month"] == month), None)
                if record:
                    future_months.append(dict(record))
            future_months.sort(
                key=lambda item: (
                    0.65 * item["median_return_pct"]
                    + 0.35 * ((item["win_rate_pct"] - 50.0) / 2.0)
                ),
                reverse=True,
            )

        score_components = {
            "drawdown": 20 if drawdown_pct <= -50 else 15 if drawdown_pct <= -35 else 10 if drawdown_pct <= -25 else 0,
            "rsi_oversold": 15 if rsi <= 30 else 10 if rsi <= 38 else 5 if rsi <= 45 else 0,
            "rsi_recovery": 10 if rsi_rising_two_days and no_fresh_low_two_days else 0,
            "price_structure": 10 if two_higher_closes and first_breakout else 0,
            "ema20_slope": 8 if ema20_slope_up else 0,
            "ema20_reclaim": 8 if above_ema20_three_days else 0,
            "sma50_reclaim": 8 if above_sma50 and sma50_slope_up else 0,
            "sox_index": int(sox.get("score") or 0) if sox.get("ready") else 0,
            "soxx_confirmation": int(sector.get("score") or 0) if sector.get("ready") else 0,
            "macro_rates_credit": int(macro.get("score") or 0) if macro.get("ready") else 0,
            "seasonality": int(seasonality_bias),
        }
        score = max(0, min(100, sum(score_components.values())))

        return {
            "ready": True,
            "notify": bool(notify),
            "invalidated": invalidated,
            "bar_date": bar_date,
            "ticker": ticker,
            "target_direction": direction,
            "stage": stage,
            "status": STAGE_NAMES[stage],
            "score": score,
            "score_components": score_components,
            "score_complete": bool(sox.get("ready") and sector.get("ready") and macro.get("ready")),
            "close": close,
            "high_252": high_252,
            "low_252": low_252,
            "drawdown_pct": drawdown_pct,
            "distance_from_52w_low_pct": distance_from_52w_low_pct,
            "atr14": float(atr),
            "atr_pct": atr_pct,
            "atr_ratio": atr_ratio,
            "rsi14": float(rsi),
            "ema20": float(ema20),
            "sma50": float(sma50),
            "sma200": float(sma200) if sma200 is not None else None,
            "low_20": low_20,
            "watch_zone_low": watch_zone_low,
            "watch_zone_high": watch_zone_high,
            "buy1_trigger_price": buy1_price,
            "buy2_trigger_price": buy2_price,
            "buy3_trigger_price": buy3_price,
            "risk_shock": risk_shock,
            "entry_risk_block": entry_risk_block,
            "macro": macro,
            "downside_scenario": downside_scenario,
            "selling_pressure": selling_pressure,
            "sector": sector,
            "sox": sox,
            "seasonality_current": current_season,
            "seasonality_bias": seasonality_bias,
            "seasonality_samples": len(normalize_bars(monthly_bars)),
            "best_future_months": future_months[:3],
            "buy1_confirmation": {
                "drawdown_ok": drawdown_pct <= -self.BUY1_MIN_DRAWDOWN_PCT,
                "rsi_recovery": rsi_rising_two_days,
                "no_new_low": no_fresh_low_two_days,
                "higher_closes": two_higher_closes,
                "structure_break": first_breakout,
                "volatility_ok": not risk_shock,
                "macro_credit_ok": not bool(macro.get("credit_stress")),
                "entry_risk_ok": not entry_risk_block,
            },
            "buy2_confirmation": {
                "above_ema20": above_ema20_three_days,
                "ema20_slope_up": ema20_slope_up,
            },
            "buy3_confirmation": {
                "above_sma50": above_sma50,
                "sma50_slope_up": sma50_slope_up,
                "soxx_confirmed": bool(sector["ready"] and sector["ok"]),
                "sox_confirmed": bool(sox["ready"] and sox["ok"]),
            },
            "state": state,
        }


def format_soxl_accumulation_alert(result: dict) -> str:
    """Plain-language directional Telegram alert; observation only, never an order."""
    if not isinstance(result, dict):
        result = {}

    ticker = str(result.get("ticker") or "SOXL").upper()
    direction = str(
        result.get("target_direction")
        or ("BEARISH" if ticker == "SOXS" else "BULLISH")
    ).upper()
    if not result.get("ready"):
        return "\n".join([
            "🚀 SNOWBALL",
            "💎 DAILY SPLIT RADAR",
            f"📊 [{ticker} 분할매수 감시] 데이터 준비 대기",
        ])

    stage = int(result.get("stage", 0) or 0)
    price = float(result.get("close") or 0.0)
    status = str(result.get("status") or STAGE_NAMES.get(stage, "WAIT"))
    allocations = SOXLAccumulationWatcher.ALLOCATION_REFERENCE
    components = result.get("score_components") or {}
    lines = [
        "🚀 SNOWBALL",
        "💎 DAILY SPLIT RADAR",
        f"🧭 [{ticker} 분할매수 감시] {status} | {result.get('bar_date')}",
        f"• 기준 종가: USD {price:,.2f} | 매수 매력도 점수: {int(result.get('score') or 0)}/100",
        f"• 판단 방향: {direction} | {ticker} 자체 일봉 + PHLX SOX/SOXX + 미국 금리·신용스프레드 + 계절성 (매수 확률 아님)",
        (
            f"• 52주 고점 대비: {float(result.get('drawdown_pct') or 0):+.1f}% "
            f"| 52주 저점 대비: {float(result.get('distance_from_52w_low_pct') or 0):+.1f}%"
        ),
        (
            f"• RSI14: {float(result.get('rsi14') or 0):.1f} "
            f"| ATR14: USD {float(result.get('atr14') or 0):.2f} "
            f"({float(result.get('atr_pct') or 0):.1f}%)"
        ),
        (
            f"• 변동성 상태: {'과열 — 신규 분할진입 보류' if result.get('risk_shock') else '신규 진입 허용 범위'} "
            f"| ATR 상대비={float(result.get('atr_ratio') or 0):.2f}x"
        ),
        (
            f"• 신규진입 리스크 게이트: {'차단 — 변동성 또는 신용스프레드 위험' if result.get('entry_risk_block') else '통과'}"
        ),
        (
            f"• 관심 가격대: USD {float(result.get('watch_zone_low') or 0):,.2f}"
            f" ~ {float(result.get('watch_zone_high') or 0):,.2f}"
        ),
        (
            f"• 1차 목표: USD {float(result.get('buy1_trigger_price') or 0):,.2f} "
            f"| 목표까지 남은 금액: USD {max(0.0, float(result.get('buy1_trigger_price') or 0) - price):,.2f} "
            f"| 필요 상승률: +{max(0.0, ((float(result.get('buy1_trigger_price') or 0) / price - 1.0) * 100.0) if price > 0 and float(result.get('buy1_trigger_price') or 0) > 0 else 0.0):.1f}%"
            f"{' | 목표 도달' if float(result.get('buy1_trigger_price') or 0) > 0 and price >= float(result.get('buy1_trigger_price') or 0) else ''}"
        ),
        (
            f"• 2차 EMA20: USD {float(result.get('buy2_trigger_price') or 0):,.2f} "
            f"| 3차 SMA50: USD {float(result.get('buy3_trigger_price') or 0):,.2f}"
        ),
    ]

    downside = result.get("downside_scenario") or {}
    if downside.get("ready"):
        next_trigger = downside.get("next_trigger_price")
        next_text = (
            f"다음 경계 USD {float(next_trigger):,.2f}"
            if next_trigger is not None else "다음 사전 설정 경계 없음"
        )
        lines.append(
            f"• 하방 시나리오: {downside.get('label')} "
            f"| WATCH 기준가 USD {float(downside.get('anchor_price') or 0):,.2f} "
            f"| 현재 {int(downside.get('level') or 0)}단계"
        )
        lines.append(
            f"• 추가 하락 경계: 2차 USD {float(downside.get('level2_price') or 0):,.2f} "
            f"| 3차 USD {float(downside.get('level3_price') or 0):,.2f} "
            f"| 극단 구간 USD {float(downside.get('extreme_low_price') or 0):,.2f}"
            f"~{float(downside.get('extreme_high_price') or 0):,.2f}"
        )
        lines.append(f"• 다음 시나리오 경계: {next_text}")
        lines.append("• 주의: 하방 가격은 기준가 대비 스트레스 시나리오이며 예측·지지선·매수 신호가 아닙니다.")
    else:
        lines.append("• 하방 시나리오: WATCH 기준가 설정 대기")

    pressure = result.get("selling_pressure") or {}
    volume_ratio = pressure.get("volume_ratio")
    volume_text = f"{float(volume_ratio):.2f}배" if volume_ratio is not None else "거래량 기준 데이터 부족"
    lines.append(
        f"• 매도 압력 감시: {pressure.get('label') or '데이터 대기'} "
        f"| 거래량 평상시 대비 {volume_text} "
        f"| 투매 후 완화 확인 {int(pressure.get('pressure_easing_streak') or 0)}회 연속"
    )
    if pressure.get("status") in ("CAPITULATION", "EASING_WATCH", "EASING_CONFIRMED", "SELL_PRESSURE_ACTIVE"):
        flags = pressure.get("pressure_easing_flags") or {}
        flag_text = " | ".join([
            f"저점방어 {'O' if flags.get('no_lower_low') else 'X'}",
            f"거래량감소 {'O' if flags.get('volume_cooling') else 'X'}",
            f"종가상승 {'O' if flags.get('price_recovery') else 'X'}",
            f"RSI상승 {'O' if flags.get('rsi_recovery') else 'X'}",
        ])
        lines.append(
            f"• 매도 압력 완화 체크: {flag_text} "
            f"| 충족 {int(pressure.get('pressure_easing_score') or 0)}/4"
        )
    if pressure.get("capitulation_detected"):
        lines.append("• 매도 압력 판정: 거래량 급증 + 큰 폭 하락 + 종가가 당일 저가권 — 투매 후보이며 바닥 확정은 아닙니다.")
    elif pressure.get("pressure_easing_confirmed"):
        lines.append("• 매도 압력 판정: 저점 방어 + 거래량 감소 + 가격/RSI 회복 조건이 2거래일 확인되었습니다.")
    elif pressure.get("status") == "EASING_WATCH":
        lines.append("• 매도 압력 판정: 일부 완화 조짐. 확인 신호가 더 필요합니다.")
    elif pressure.get("status") == "SELL_PRESSURE_ACTIVE":
        lines.append("• 매도 압력 판정: 최근 투매 신호 이후 완화 조건이 충분하지 않습니다.")

    lines.append(
        "• 점수 내역: "
        f"하락폭 {int(components.get('drawdown') or 0)}/20 | "
        f"RSI {int(components.get('rsi_oversold') or 0)}/15 | "
        f"반등 {int(components.get('rsi_recovery') or 0)}/10 | "
        f"가격구조 {int(components.get('price_structure') or 0)}/10"
    )
    lines.append(
        "• 추세 점수: "
        f"EMA 기울기 {int(components.get('ema20_slope') or 0)}/8 | "
        f"EMA 회복 {int(components.get('ema20_reclaim') or 0)}/8 | "
        f"SMA50 {int(components.get('sma50_reclaim') or 0)}/8 | "
        f"SOX {int(components.get('sox_index') or 0):+d}/12 | "
        f"SOXX {int(components.get('soxx_confirmation') or 0)}/6 | "
        f"거시 {int(components.get('macro_rates_credit') or 0):+d} | "
        f"계절성 {int(components.get('seasonality') or 0):+d}"
    )


    macro = result.get("macro") or {}
    if macro.get("ready"):
        nominal = macro.get("nominal_10y") or {}
        real = macro.get("real_10y") or {}
        credit = macro.get("hy_oas") or {}
        lines.append(
            f"• 미국 10년물 명목금리(DGS10): {float(nominal.get('latest') or 0):.2f}% "
            f"| 5일 {float(nominal.get('delta_5d') or 0):+.2f}%p "
            f"| 기준 {nominal.get('date') or '-'} "
            f"| {'정점 후보' if macro.get('nominal_peak_candidate') else '정점 미확인'}"
        )
        lines.append(
            f"• 미국 10년물 실질금리(TIPS): {float(real.get('latest') or 0):.2f}% "
            f"| 5일 {float(real.get('delta_5d') or 0):+.2f}%p "
            f"| 기준 {real.get('date') or '-'} "
            f"| {'정점 후보' if macro.get('real_peak_candidate') else '정점 미확인'}"
        )
        lines.append(
            f"• 하이일드 신용스프레드(OAS): {float(credit.get('latest') or 0):.2f}% "
            f"| 5일 {float(credit.get('delta_5d') or 0):+.2f}%p "
            f"| 기준 {credit.get('date') or '-'} "
            f"| {'신용위험 확대 — 신규 진입 차단' if macro.get('credit_stress') else '급격한 신용위험 확대 없음'}"
        )
        lines.append(
            f"• 거시 판정: {macro.get('status')} "
            f"| 금리 정점 {'확인' if macro.get('rates_peak_confirmed') else '후보' if macro.get('rates_peak_candidate') else '미확인'} "
            f"| 거시 점수 {int(macro.get('score') or 0):+d}"
        )
    else:
        lines.append("• 거시 지표: FRED 데이터 미확인 — 금리·신용 점수 미반영, 기존 기술적 감시 유지")

    if macro.get("credit_stress"):
        lines.append("⚠️ [거시 위험 차단] 금리 하락과 별개로 하이일드 신용스프레드가 급확대되어 BUY1/2/3 신규 단계 진행을 보류합니다.")

    if result.get("entry_risk_block"):
        lines.append("• 판정: 신규 분할매수 보류. 기존 단계 확인과 관찰은 유지하지만 변동성/신용위험 해소 전에는 다음 단계로 진행하지 않습니다.")
    elif stage == 1:
        lines.append("• 판정: 급락·과매도 관심 구간. 아직 매수 신호가 아니며 저점 이탈 중인지 관찰합니다.")
    elif stage == 2:
        lines.append(
            f"• 판정: 1차 분할매수 검토 신호 ({allocations[2]}% of planned SOXL budget). "
            "RSI 회복 + 저점 방어 + 직전 3일 고점 돌파 확인"
        )
    elif stage == 3:
        lines.append(
            f"• 판정: 2차 분할매수 검토 신호 ({allocations[3]}% of planned SOXL budget). "
            "3일 이상 EMA20 위 종가 + EMA20 기울기 상승 확인"
        )
    elif stage == 4:
        lines.append(
            f"• 판정: 3차 분할매수 검토 신호 ({allocations[4]}% of planned SOXL budget). "
            "SMA50 회복·상승 + PHLX SOX 지수 + SOXX ETF 동반 추세 확인"
        )
    else:
        lines.append("• 판정: 신규 분할매수 조건 미충족. 현금 대기.")

    sox = result.get("sox") or {}
    if sox.get("ready"):
        lines.append(
            f"• 필라델피아 반도체 지수(SOX): {sox.get('direction')} "
            f"| 종가 {float(sox.get('close') or 0):,.2f} "
            f"| EMA20 {'상승' if sox.get('ema20_rising') else '하락/정체'} "
            f"| 3일 {float(sox.get('change_3d_pct') or 0):+.2f}% "
            f"| 점수 {int(sox.get('score') or 0):+d}/12"
        )
    else:
        lines.append(
            "• 필라델피아 반도체 지수(SOX): 데이터 미확인 — 지수 점수 미반영, BUY3 확인 대기"
        )

    sector = result.get("sector") or {}
    if sector.get("ready"):
        lines.append(
            f"• SOXX ETF 확인: {('상승' if direction == 'BULLISH' else '하락')} "
            f"{'추세 확인' if sector.get('ok') else '추세 미확인'} "
            f"| 종가 USD {float(sector.get('close') or 0):,.2f} "
            f"| 추세 점수 {int(sector.get('score') or 0)}/6"
        )
    season = result.get("seasonality_current") or {}
    if season and int(season.get("samples") or 0) >= 5:
        lines.append(
            f"• {int(season.get('month'))}월 계절성: 중앙값 "
            f"{float(season.get('median_return_pct') or 0):+.1f}% "
            f"| 상승 마감 {float(season.get('win_rate_pct') or 0):.0f}% "
            f"| 표본 {int(season.get('samples') or 0)}년"
        )
    else:
        lines.append("• 계절성: 월별 표본 부족 — 매수 판단에 반영하지 않음")

    best = result.get("best_future_months") or []
    if best:
        month_text = ", ".join(
            f"{int(item['month'])}월(중앙값 {float(item['median_return_pct']):+.1f}%, 상승 {float(item['win_rate_pct']):.0f}%)"
            for item in best
        )
        lines.append(f"• 앞으로 12개월 유리한 과거 계절성 후보: {month_text}")

    if result.get("invalidated"):
        lines.append("⚠️ 기존 반등 구조 무효화: 기준 저점 - 1.25 ATR 재이탈. 이전 분할 단계는 취소하고 다시 관찰합니다.")

    lines.append("• 주문 상태: 자동매수 없음 — 알림 전용 알고리즘")
    return "\n".join(lines)
