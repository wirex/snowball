"""Pure helpers for Snowball BOS direction and completed-bar price-shock confirmation."""

from datetime import datetime, timedelta
from math import isfinite
from typing import Any, Iterable, Sequence
from zoneinfo import ZoneInfo


_KST = ZoneInfo("Asia/Seoul")


_VALID_DIRECTIONS = {"BULLISH", "BEARISH"}
_ENTRY_STATUSES = {"CONFIRMED", "ACTIVE"}


def normalize_bos_direction(value: Any) -> str:
    direction = str(value or "").upper().strip()
    return direction if direction in _VALID_DIRECTIONS else "NEUTRAL"


def completed_5m_bar_close_key(bar_key: Any) -> str:
    """Return the close-minute key for a completed 5m candle keyed by its open minute."""
    digits = "".join(ch for ch in str(bar_key or "") if ch.isdigit())[:12]
    if len(digits) != 12:
        return ""
    try:
        return (datetime.strptime(digits, "%Y%m%d%H%M") + timedelta(minutes=4)).strftime(
            "%Y%m%d%H%M"
        )
    except ValueError:
        return ""


def _minute_key_datetime_kst(value: Any, source_timezone: Any = "Asia/Seoul"):
    """Interpret a source-local minute key, then return its instant in KST."""
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())[:12]
    if len(digits) != 12:
        return None
    try:
        source_naive = datetime.strptime(digits, "%Y%m%d%H%M")
        source_tz = (
            source_timezone
            if isinstance(source_timezone, ZoneInfo)
            else ZoneInfo(str(source_timezone or "Asia/Seoul"))
        )
        return source_naive.replace(tzinfo=source_tz).astimezone(_KST)
    except (TypeError, ValueError, OverflowError):
        return None


def minute_key_to_kst(
    value: Any,
    source_timezone: Any = "Asia/Seoul",
):
    """Return a source-local minute key as an aware KST datetime."""
    return _minute_key_datetime_kst(value, source_timezone)


def minute_key_elapsed_minutes(
    start_key: Any,
    end_key: Any,
    source_timezone: Any = "Asia/Seoul",
):
    """Return elapsed whole minutes between two source keys after KST conversion."""
    start = _minute_key_datetime_kst(start_key, source_timezone)
    end = _minute_key_datetime_kst(end_key, source_timezone)
    if start is None or end is None:
        return None
    return int((end - start).total_seconds() // 60)


def is_minute_key_after(
    left_key: Any,
    right_key: Any,
    source_timezone: Any = "Asia/Seoul",
) -> bool:
    """Compare two source-local minute keys by converting both instants to KST."""
    elapsed = minute_key_elapsed_minutes(right_key, left_key, source_timezone)
    return bool(elapsed is not None and elapsed > 0)


def is_5m_bar_close_after_minute(
    bar_key: Any,
    minute_key: Any,
    source_timezone: Any = "Asia/Seoul",
) -> bool:
    """Compare a 5m close and a 1m confirmation after converting both to KST."""
    bar_open_kst = _minute_key_datetime_kst(bar_key, source_timezone)
    minute_kst = _minute_key_datetime_kst(minute_key, source_timezone)
    if bar_open_kst is None or minute_kst is None:
        return False
    return bar_open_kst + timedelta(minutes=4) > minute_kst


def resolve_effective_bos_direction(
    bos_direction: Any,
    bos_bar_key: Any,
    price_action_direction: Any,
    price_action_confirm_bar_key: Any,
) -> str:
    """Keep a 1m override until the caller accepts a genuinely fresh 5m BOS event.

    A later 5m candle by itself is not enough to release the override. The caller
    must validate a new close crossing after the 1m confirmation and then clear
    price_action_active before exposing the 5m direction.
    """
    bos = normalize_bos_direction(bos_direction)
    price_action = normalize_bos_direction(price_action_direction)
    if price_action in _VALID_DIRECTIONS:
        return price_action
    return bos


def evaluate_bos_break_quality(
    bars: Sequence[Any],
    direction: Any,
    break_level: Any,
    *,
    atr_period: int = 10,
    volume_lookback: int = 10,
    minimum_break_atr: float = 0.15,
    minimum_relative_volume: float = 1.20,
    strong_break_atr: float = 0.40,
    strong_relative_volume: float = 2.00,
    missing_volume_minimum_break_atr: float = 0.35,
) -> dict:
    """Grade a completed 5m BOS break before it can change final direction."""
    result = {
        "qualified": False, "immediate": False, "hold_required": True,
        "direction": normalize_bos_direction(direction), "break_level": None,
        "close": None, "atr": None, "break_distance": None, "break_atr": None,
        "relative_volume": None, "volume_available": False,
        "status": "WAIT", "reason": "돌파 품질 통계 대기",
    }
    target = normalize_bos_direction(direction)
    if target not in _VALID_DIRECTIONS:
        result["reason"] = "BOS 방향 미확정"
        return result
    try:
        level = float(break_level)
        period = max(2, min(50, int(atr_period)))
        volume_window = max(2, min(100, int(volume_lookback)))
        min_break = max(0.0, float(minimum_break_atr))
        min_rvol = max(0.0, float(minimum_relative_volume))
        strong_break = max(min_break, float(strong_break_atr))
        strong_rvol = max(min_rvol, float(strong_relative_volume))
        missing_volume_break = max(min_break, float(missing_volume_minimum_break_atr))
    except (TypeError, ValueError, OverflowError):
        result["reason"] = "BOS 품질 설정값 검증 실패"
        return result
    if not isfinite(level) or level <= 0:
        result["reason"] = "BOS 돌파 기준선 없음"
        return result

    rows = []
    try:
        for raw in (bars if bars is not None else []):
            if not isinstance(raw, dict):
                continue
            high, low, close = float(raw.get("high")), float(raw.get("low")), float(raw.get("close"))
            raw_volume = raw.get("volume")
            try:
                volume = float(raw_volume) if raw_volume is not None else None
            except (TypeError, ValueError, OverflowError):
                volume = None
            if not all(isfinite(value) for value in (high, low, close)):
                continue
            if high <= 0 or low <= 0 or close <= 0 or high < low:
                continue
            if volume is not None and (not isfinite(volume) or volume <= 0):
                volume = None
            rows.append({"high": high, "low": low, "close": close, "volume": volume})
    except (TypeError, ValueError, OverflowError):
        rows = []
    if len(rows) < period + 2:
        result["reason"] = f"ATR 표본 부족({len(rows)}/{period + 2})"
        return result

    current, history = rows[-1], rows[:-1]
    true_ranges = []
    for index in range(1, len(history)):
        bar, previous_close = history[index], history[index - 1]["close"]
        true_ranges.append(max(
            bar["high"] - bar["low"],
            abs(bar["high"] - previous_close),
            abs(bar["low"] - previous_close),
        ))
    atr_sample = true_ranges[-period:]
    if len(atr_sample) < period:
        result["reason"] = f"ATR 계산 표본 부족({len(atr_sample)}/{period})"
        return result
    atr = sum(atr_sample) / len(atr_sample)
    if not isfinite(atr) or atr <= 0:
        result["reason"] = "ATR 기준값이 0 또는 잘못된 값"
        return result

    distance = current["close"] - level if target == "BULLISH" else level - current["close"]
    distance = max(0.0, distance)
    break_atr = distance / atr
    prior_volumes = [
        row["volume"] for row in history[-volume_window:]
        if row["volume"] is not None and row["volume"] > 0
    ]
    relative_volume = None
    if current["volume"] is not None and len(prior_volumes) >= min(5, volume_window):
        avg_volume = sum(prior_volumes) / len(prior_volumes)
        if avg_volume > 0:
            relative_volume = current["volume"] / avg_volume
    volume_available = relative_volume is not None and isfinite(relative_volume)
    result.update({
        "break_level": float(level), "close": float(current["close"]),
        "atr": float(atr), "break_distance": float(distance),
        "break_atr": float(break_atr),
        "relative_volume": float(relative_volume) if volume_available else None,
        "volume_available": bool(volume_available),
    })
    if break_atr < min_break:
        result.update({"status": "REJECTED",
                       "reason": f"돌파 거리 부족({break_atr:.2f} ATR < {min_break:.2f} ATR)"})
        return result
    if volume_available and relative_volume < min_rvol:
        result.update({"status": "REJECTED",
                       "reason": f"거래량 부족({relative_volume:.2f}x < {min_rvol:.2f}x)"})
        return result
    if not volume_available and break_atr < missing_volume_break:
        result.update({
            "status": "REJECTED",
            "reason": f"거래량 미확인 — 강화 돌파 거리 부족 ({break_atr:.2f} ATR < {missing_volume_break:.2f} ATR)",
        })
        return result

    immediate = bool(volume_available and break_atr >= strong_break and relative_volume >= strong_rvol)
    result.update({
        "qualified": True, "immediate": immediate, "hold_required": not immediate,
        "status": "STRONG_IMMEDIATE" if immediate else "QUALIFIED_PENDING_HOLD",
        "reason": (
            f"강한 돌파({break_atr:.2f} ATR, 거래량 {relative_volume:.2f}x) — 즉시 확정"
            if immediate else
            (f"거래량 미확인 — {break_atr:.2f} ATR 강화 돌파, 다음 완료 5분봉 유지 확인"
             if not volume_available else
             f"돌파 품질 통과({break_atr:.2f} ATR, 거래량 {relative_volume:.2f}x) — 다음 완료 5분봉 유지 확인")
        ),
    })
    return result


def evaluate_bos_structure(
    pivots_high: Sequence[tuple[int, float]],
    pivots_low: Sequence[tuple[int, float]],
    previous_close: float,
    latest_close: float,
    buffer_pct: float = 0.0,
    prior_direction: Any = "NEUTRAL",
    allow_missed_cross: bool = True,
) -> dict:
    """Confirm a 5m close-only break of the level between an ordered LH/HL pair.

    A break in the saved direction is BOS (continuation); a break against it is
    CHoCH (reversal). If the process missed the exact crossing candle, an opposite
    saved direction may still reverse once the latest completed close is beyond
    the level. A same-direction saved state prevents repeated events.
    """
    result = {
        "direction": "NEUTRAL",
        "event": "NONE",
        "event_type": "NONE",
        "prior_direction": "NEUTRAL",
        "structure_bias": "MIXED",
        "prior_swing_high": None,
        "swing_high": None,
        "prior_swing_low": None,
        "swing_low": None,
        "higher_high": False,
        "lower_high": False,
        "higher_low": False,
        "lower_low": False,
        "bearish_break_level": None,
        "bullish_break_level": None,
        "break_level": None,
        "reason": "스윙 구조 돌파 대기",
    }
    try:
        highs = sorted(
            ((int(i), float(price)) for i, price in pivots_high if float(price) > 0),
            key=lambda item: item[0],
        )
        lows = sorted(
            ((int(i), float(price)) for i, price in pivots_low if float(price) > 0),
            key=lambda item: item[0],
        )
        prev_close = float(previous_close)
        close = float(latest_close)
        buffer = max(0.0, min(2.0, float(buffer_pct)))
        prior_dir = normalize_bos_direction(prior_direction)
        result["prior_direction"] = prior_dir

        if len(highs) < 2 or len(lows) < 2 or min(prev_close, close) <= 0:
            result["reason"] = "확정 Pivot 또는 완료 종가 부족"
            return result

        prior_high, swing_high = highs[-2], highs[-1]
        prior_low, swing_low = lows[-2], lows[-1]
        higher_high = swing_high[1] > prior_high[1]
        lower_high = swing_high[1] < prior_high[1]
        higher_low = swing_low[1] > prior_low[1]
        lower_low = swing_low[1] < prior_low[1]

        result.update({
            "prior_swing_high": prior_high[1],
            "swing_high": swing_high[1],
            "prior_swing_low": prior_low[1],
            "swing_low": swing_low[1],
            "higher_high": bool(higher_high),
            "lower_high": bool(lower_high),
            "higher_low": bool(higher_low),
            "lower_low": bool(lower_low),
            "structure_bias": (
                "BULLISH" if higher_high and higher_low
                else "BEARISH" if lower_high and lower_low
                else "MIXED"
            ),
        })

        # Bearish structure: previous high -> intervening support -> lower high.
        bearish_supports = [
            pivot for pivot in lows
            if prior_high[0] < pivot[0] < swing_high[0]
        ]
        # Bullish structure: previous low -> intervening resistance -> higher low.
        bullish_resistances = [
            pivot for pivot in highs
            if prior_low[0] < pivot[0] < swing_low[0]
        ]
        bearish_level = bearish_supports[-1][1] if bearish_supports else None
        bullish_level = bullish_resistances[-1][1] if bullish_resistances else None

        result.update({
            "bearish_break_level": bearish_level,
            "bullish_break_level": bullish_level,
        })

        bearish_threshold = (
            bearish_level * (1.0 - buffer / 100.0)
            if bearish_level is not None else None
        )
        bullish_threshold = (
            bullish_level * (1.0 + buffer / 100.0)
            if bullish_level is not None else None
        )
        # A confirmed bearish trend is invalidated when a completed close reclaims
        # its latest confirmed Lower High. This is a CHoCH even when the fast V-reversal
        # has not yet formed a separate pivot-high between two confirmed lows.
        bearish_reclaim_threshold = (
            swing_high[1] * (1.0 + buffer / 100.0)
            if lower_high else None
        )
        bullish_reclaim_cross = bool(
            lower_high
            and bearish_reclaim_threshold is not None
            and close > bearish_reclaim_threshold
            and (prev_close <= bearish_reclaim_threshold or (allow_missed_cross and prior_dir != "BULLISH"))
        )

        # Crossing is based on completed CLOSE values, never wick touches.
        # If the last observed close already crossed while the persisted direction
        # is opposite, accept the reversal once instead of waiting for a second cross.
        bearish_cross = bool(
            lower_high
            and lower_low
            and bearish_threshold is not None
            and close < bearish_threshold
            and (prev_close >= bearish_threshold or (allow_missed_cross and prior_dir != "BEARISH"))
        )
        bullish_cross = bool(
            higher_high
            and higher_low
            and bullish_threshold is not None
            and close > bullish_threshold
            and (prev_close <= bullish_threshold or (allow_missed_cross and prior_dir != "BULLISH"))
        )

        if bearish_cross and bullish_cross:
            result["reason"] = "상·하방 구조 돌파가 동시에 계산되어 확정 보류"
            return result

        if bearish_cross:
            event_type = "CHoCH" if prior_dir == "BULLISH" else "BOS"
            result.update({
                "direction": "BEARISH",
                "event": f"BEARISH_{event_type.upper()}",
                "event_type": event_type.upper(),
                "break_level": bearish_level,
                "reason": (
                    f"{'CHoCH 추세 반전' if event_type == 'CHoCH' else 'BOS 구조 하향 돌파'}: "
                    f"Lower High {swing_high[1]:.4f} < {prior_high[1]:.4f} "
                    f"형성 후 중간 지지 {bearish_level:.4f} 완료봉 종가 이탈"
                ),
            })
        elif bullish_cross:
            event_type = "CHoCH" if prior_dir == "BEARISH" else "BOS"
            result.update({
                "direction": "BULLISH",
                "event": f"BULLISH_{event_type.upper()}",
                "event_type": event_type.upper(),
                "break_level": bullish_level,
                "reason": (
                    f"{'CHoCH 추세 반전' if event_type == 'CHoCH' else 'BOS 구조 상향 돌파'}: "
                    f"Higher Low {swing_low[1]:.4f} > {prior_low[1]:.4f} "
                    f"형성 후 중간 저항 {bullish_level:.4f} 완료봉 종가 돌파"
                ),
            })
        elif bullish_reclaim_cross:
            event_type = "CHoCH" if prior_dir == "BEARISH" else "BOS"
            result.update({
                "direction": "BULLISH",
                "event": f"BULLISH_{event_type.upper()}",
                "event_type": event_type.upper(),
                "break_level": swing_high[1],
                "reason": (
                    f"{'CHoCH 하락구조 무효화' if event_type == 'CHoCH' else 'BOS 하락저항 회복'}: "
                    f"마지막 Lower High {swing_high[1]:.4f} "
                    f"완료 5분봉 종가 상향 돌파 (확인 기준 {bearish_reclaim_threshold:.4f})"
                ),
            })
        elif lower_high and bearish_level is not None:
            result["reason"] = (
                f"Lower High 구조 형성 — 중간 지지 {bearish_level:.4f} 종가 이탈 대기"
            )
        elif higher_low and bullish_level is not None:
            result["reason"] = (
                f"Higher Low 구조 형성 — 중간 저항 {bullish_level:.4f} 종가 돌파 대기"
            )
        return result
    except (TypeError, ValueError, IndexError):
        result["reason"] = "BOS Pivot/종가 값 검증 실패"
        return result


def evaluate_price_action_shock(
    bars: Sequence[dict],
    prior_direction: Any = "NEUTRAL",
    last_event_key: str = "",
    min_1m_pct: float = 0.80,
    min_3m_pct: float = 1.00,
    min_relative_volume: float = 1.20,
    strong_1m_pct: float = 1.50,
    strong_3m_pct: float = 1.50,
    strong_relative_volume: float = 2.00,
    lookback_bars: int = 5,
    breakout_buffer_pct: float = 0.03,
    source_timezone: Any = "Asia/Seoul",
) -> dict:
    """Confirm a fast direction change from completed 1-minute price action.

    Normal impulses must break the prior N-minute high/low, satisfy aligned
    1m and 3m returns plus relative volume, and hold the break on the next
    completed 1m close. Exceptional impulses can confirm on their own close
    when both returns and relative volume are much stronger.

    This confirms direction only; callers must keep shock events out of the
    fresh 5m entry-trigger path so an impulse does not become a chase BUY.
    """
    empty = {
        "confirmed": False, "direction": "NEUTRAL", "event_key": "",
        "trigger_bar_key": "", "confirm_bar_key": "", "break_level": None,
        "price_close": None, "move_1m_pct": None, "move_3m_pct": None,
        "relative_volume": None, "confirmation": "", "reason": "",
    }

    def _number(value):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if number != number or abs(number) == float("inf"):
            return None
        return number

    def _minute_key(value):
        key = str(value or "").strip()
        digits = "".join(ch for ch in key if ch.isdigit())[:12]
        if len(digits) != 12:
            return "", None
        stamp_kst = _minute_key_datetime_kst(digits, source_timezone)
        return (digits, stamp_kst) if stamp_kst is not None else ("", None)

    def _minutes_between(left, right):
        _, left_dt = _minute_key(left)
        _, right_dt = _minute_key(right)
        if left_dt is None or right_dt is None:
            return None
        return int((right_dt - left_dt).total_seconds() // 60)

    try:
        lookback = max(3, min(20, int(lookback_bars or 5)))
        min1 = max(0.01, float(min_1m_pct))
        min3 = max(0.01, float(min_3m_pct))
        min_rvol = max(0.0, float(min_relative_volume))
        strong1 = max(min1, float(strong_1m_pct))
        strong3 = max(min3, float(strong_3m_pct))
        strong_rvol = max(min_rvol, float(strong_relative_volume))
        buffer = max(0.0, min(2.0, float(breakout_buffer_pct)))
        prior_dir = normalize_bos_direction(prior_direction)

        clean = []
        for item in bars or ():
            if not isinstance(item, dict):
                continue
            key, stamp = _minute_key(item.get("minute_key") or item.get("key"))
            close = _number(item.get("close"))
            high = _number(item.get("high"))
            low = _number(item.get("low"))
            volume = _number(item.get("volume"))
            if not key or stamp is None or close is None or close <= 0:
                continue
            clean.append({
                "minute_key": key,
                "_stamp": stamp,
                "close": close,
                "high": high if high is not None and high > 0 else close,
                "low": low if low is not None and low > 0 else close,
                "volume": volume if volume is not None and volume > 0 else None,
            })
        clean.sort(key=lambda row: row["_stamp"])
        dedup = {row["minute_key"]: row for row in clean}
        clean = [dedup[key] for key in sorted(dedup)]
        if len(clean) < lookback + 1:
            return empty

        def _assess(index):
            if index < max(lookback, 3):
                return None
            current = clean[index]
            previous = clean[index - 1]
            three_back = clean[index - 3]
            if _minutes_between(previous["minute_key"], current["minute_key"]) != 1:
                return None
            if _minutes_between(three_back["minute_key"], current["minute_key"]) != 3:
                return None
            if min(previous["close"], three_back["close"], current["close"]) <= 0:
                return None
            move_1m = (current["close"] / previous["close"] - 1.0) * 100.0
            move_3m = (current["close"] / three_back["close"] - 1.0) * 100.0
            if move_1m > 0 and move_3m > 0:
                direction = "BULLISH"
            elif move_1m < 0 and move_3m < 0:
                direction = "BEARISH"
            else:
                return None
            if abs(move_1m) < min1 or abs(move_3m) < min3:
                return None

            prior_bars = clean[index - lookback:index]
            if direction == "BULLISH":
                level = max(row["high"] for row in prior_bars)
                broke = current["close"] > level * (1.0 + buffer / 100.0)
            else:
                level = min(row["low"] for row in prior_bars)
                broke = current["close"] < level * (1.0 - buffer / 100.0)
            if not broke:
                return None

            valid_volumes = [
                row["volume"] for row in prior_bars
                if row["volume"] is not None and row["volume"] > 0
            ]
            avg_volume = sum(valid_volumes) / len(valid_volumes) if valid_volumes else None
            relative_volume = (
                current["volume"] / avg_volume
                if current["volume"] is not None and avg_volume and avg_volume > 0
                else None
            )
            if relative_volume is not None and relative_volume < min_rvol:
                return None

            exceptional = bool(
                relative_volume is not None
                and relative_volume >= strong_rvol
                and abs(move_1m) >= strong1
                and abs(move_3m) >= strong3
            )
            return {
                "direction": direction,
                "minute_key": current["minute_key"],
                "break_level": float(level),
                "price_close": current["close"],
                "move_1m_pct": move_1m,
                "move_3m_pct": move_3m,
                "relative_volume": relative_volume,
                "exceptional": exceptional,
            }

        # Exceptionally large, high-volume move: confirm on the just-completed bar.
        candidate = _assess(len(clean) - 1)
        confirmation = "IMMEDIATE" if candidate and candidate["exceptional"] else ""

        # Normal impulse: the previous completed bar broke the range and the
        # latest completed bar still closes beyond that break.
        if candidate is None or not candidate["exceptional"]:
            candidate = _assess(len(clean) - 2)
            confirmation = ""
            if candidate is not None:
                latest = clean[-1]
                if _minutes_between(candidate["minute_key"], latest["minute_key"]) == 1:
                    level = candidate["break_level"]
                    held = (
                        latest["close"] > level * (1.0 + buffer / 100.0)
                        if candidate["direction"] == "BULLISH"
                        else latest["close"] < level * (1.0 - buffer / 100.0)
                    )
                    if held:
                        confirmation = "NEXT_COMPLETED_1M"
                        candidate["confirm_close"] = latest["close"]
                    else:
                        candidate = None
                else:
                    candidate = None

        if candidate is None:
            return empty
        direction = candidate["direction"]
        if direction == prior_dir:
            return empty

        event_key = f"PRICE_ACTION_SHOCK:{direction}:{candidate['minute_key']}:{confirmation}"
        if event_key == str(last_event_key or ""):
            return empty

        relative_volume = candidate["relative_volume"]
        rvol_text = f"{relative_volume:.2f}x" if relative_volume is not None else "N/A"
        confirm_text = (
            "강한 충격봉 즉시확정"
            if confirmation == "IMMEDIATE"
            else "다음 완료 1분봉 돌파선 유지 확인"
        )
        label = "상방" if direction == "BULLISH" else "하방"
        return {
            **empty,
            "confirmed": True,
            "direction": direction,
            "event_key": event_key,
            "trigger_bar_key": candidate["minute_key"],
            "confirm_bar_key": (
                candidate["minute_key"]
                if confirmation == "IMMEDIATE" else clean[-1]["minute_key"]
            ),
            "break_level": candidate["break_level"],
            "price_close": candidate.get("confirm_close", candidate["price_close"]),
            "move_1m_pct": candidate["move_1m_pct"],
            "move_3m_pct": candidate["move_3m_pct"],
            "relative_volume": relative_volume,
            "confirmation": confirmation,
            "reason": (
                f"1분 가격충격 {label} 전환 | "
                f"1m={candidate['move_1m_pct']:+.2f}% "
                f"3m={candidate['move_3m_pct']:+.2f}% RVOL={rvol_text} | "
                f"직전 {lookback}분 범위 돌파 {candidate['break_level']:.4f} | "
                f"{confirm_text}"
            ),
        }
    except (TypeError, ValueError, IndexError, OverflowError):
        return empty

def is_bos_entry_allowed(status: Any, bos_direction: Any, entry_direction: Any) -> bool:
    """The entry direction must match an active, confirmed completed-bar BOS."""
    return bool(
        str(status or "").upper().strip() in _ENTRY_STATUSES
        and normalize_bos_direction(bos_direction) in _VALID_DIRECTIONS
        and normalize_bos_direction(bos_direction) == normalize_bos_direction(entry_direction)
    )


def is_bos_entry_trigger(
    status: Any,
    bos_direction: Any,
    entry_direction: Any,
    new_event: Any,
) -> bool:
    """A new order trigger requires a fresh BOS/CHoCH event, not a carried direction."""
    return bool(
        bool(new_event)
        and is_bos_entry_allowed(status, bos_direction, entry_direction)
    )


def evaluate_bos_secondary_entry_filter(
    direction: Any,
    close: Any,
    ema20: Any,
    ema50: Any,
    rsi2: Any,
    rsi2_previous: Any,
    minimum_score: int = 2,
) -> dict:
    """Score the KOR EMA20/EMA50/RSI2 checks relative to the BOS direction."""
    side = normalize_bos_direction(direction)
    minimum = max(1, min(3, int(minimum_score or 2)))
    result = {
        "allowed": False,
        "direction": side,
        "score": 0,
        "minimum_score": minimum,
        "price_ema20_ok": False,
        "ema20_50_ok": False,
        "rsi2_ok": False,
        "reason": "BOS 방향 또는 EMA/RSI 데이터 부족",
    }
    if side not in _VALID_DIRECTIONS:
        return result
    try:
        px = float(close)
        e20 = float(ema20)
        e50 = float(ema50)
        rsi = float(rsi2)
        rsi_prev = float(rsi2_previous)
        if min(px, e20, e50) <= 0:
            return result
        if not all(map(lambda value: value == value and abs(value) != float("inf"), (px, e20, e50, rsi, rsi_prev))):
            return result
    except (TypeError, ValueError, OverflowError):
        return result

    bullish = side == "BULLISH"
    price_ok = px >= e20 if bullish else px <= e20
    ema_ok = e20 >= e50 if bullish else e20 <= e50
    rsi_ok = (rsi >= 50.0 and rsi >= rsi_prev) if bullish else (rsi <= 50.0 and rsi <= rsi_prev)
    score = int(price_ok) + int(ema_ok) + int(rsi_ok)
    result.update({
        "allowed": score >= minimum,
        "score": score,
        "price_ema20_ok": bool(price_ok),
        "ema20_50_ok": bool(ema_ok),
        "rsi2_ok": bool(rsi_ok),
        "reason": (
            f"BOS {side} | 종가/EMA20={int(price_ok)} "
            f"EMA20/EMA50={int(ema_ok)} RSI2={int(rsi_ok)} "
            f"→ {score}/3 (기준 {minimum}/3)"
        ),
    })
    return result


def apply_bos_final_direction(result: dict, enabled: bool = True) -> dict:
    """Use 5m BOS as final authority, with pivot bias as a non-actionable fallback."""
    out = dict(result or {})
    candidate = normalize_bos_direction(
        out.get("EMA520_CANDIDATE_DIRECTION")
        or out.get("TREND_DIRECTION")
        or out.get("FINAL_SIGNAL_DIRECTION")
        or out.get("SIGNAL")
    )
    out["EMA520_CANDIDATE_DIRECTION"] = candidate
    bos_direction = normalize_bos_direction(out.get("SWING_BOS_5M_DIRECTION"))
    structure_bias = normalize_bos_direction(out.get("SWING_BOS_5M_STRUCTURE_BIAS"))
    status = str(out.get("SWING_BOS_5M_STATUS") or "WAIT").upper().strip()
    if enabled:
        if bos_direction in _VALID_DIRECTIONS:
            final_direction = bos_direction
            authority = "SWING_BOS_5M"
        elif structure_bias in _VALID_DIRECTIONS:
            # Lower-High/Lower-Low or Higher-High/Higher-Low can guide the
            # displayed bias before a support/resistance close-break is confirmed.
            # Entry remains blocked because there is no confirmed BOS direction.
            final_direction = structure_bias
            authority = "SWING_BOS_5M_STRUCTURE"
        else:
            final_direction = "NEUTRAL"
            authority = "SWING_BOS_5M"
    else:
        final_direction = candidate
        authority = "EMA520_QUANT_ROLLBACK"
    out["BOS_FINAL_DIRECTION"] = final_direction
    out["BOS_FINAL_DIRECTION_ENABLED"] = bool(enabled)
    out["BOS_DIRECTION_AUTHORITY"] = authority
    out["BOS_FINAL_DIRECTION_STATUS"] = status
    out["BOS_ENTRY_ALLOWED"] = bool(
        enabled
        and status in _ENTRY_STATUSES
        and bos_direction in _VALID_DIRECTIONS
    )
    if enabled:
        out["TREND_DIRECTION"] = final_direction
        out["FINAL_SIGNAL_DIRECTION"] = final_direction
        out["SIGNAL"] = final_direction
        out["SCORE"] = 1 if final_direction == "BULLISH" else -1 if final_direction == "BEARISH" else 0
    return out



def evaluate_three_vote_swing_direction(
    pivots_high: Sequence[tuple[int, float]],
    pivots_low: Sequence[tuple[int, float]],
    latest_close: float,
) -> dict:
    """Score the latest three confirmed swing highs plus the move from the latest pivot.

    The two adjacent comparisons among the three highs each cast one vote:
    higher high -> BULLISH, lower high -> BEARISH. The third vote uses the most
    recent confirmed pivot of either type: a close above that pivot is BULLISH,
    while a close below it is BEARISH. Equal values are neutral.
    """
    result = {
        "ready": False,
        "direction": "NEUTRAL",
        "bullish_votes": 0,
        "bearish_votes": 0,
        "neutral_votes": 0,
        "highs": [],
        "high_comparisons": [],
        "latest_pivot_type": "",
        "latest_pivot_price": None,
        "current_move_direction": "NEUTRAL",
        "reason": "확정 스윙 고점 3개와 저점 데이터 대기",
    }
    try:
        highs = sorted(
            ((int(index), float(price)) for index, price in pivots_high if float(price) > 0),
            key=lambda item: item[0],
        )
        lows = sorted(
            ((int(index), float(price)) for index, price in pivots_low if float(price) > 0),
            key=lambda item: item[0],
        )
        close = float(latest_close)
        if len(highs) < 3 or not lows or close <= 0:
            result["reason"] = (
                f"확정 고점 {len(highs)}/3 또는 저점 데이터 부족"
            )
            return result

        recent_highs = highs[-3:]
        bullish_votes = 0
        bearish_votes = 0
        neutral_votes = 0
        comparisons = []
        for number, (older, newer) in enumerate(
            zip(recent_highs[:-1], recent_highs[1:]), start=1
        ):
            if newer[1] > older[1]:
                vote = "BULLISH"
                bullish_votes += 1
                relation = "HH"
            elif newer[1] < older[1]:
                vote = "BEARISH"
                bearish_votes += 1
                relation = "LH"
            else:
                vote = "NEUTRAL"
                neutral_votes += 1
                relation = "EQUAL"
            comparisons.append({
                "comparison": number,
                "older_high": older[1],
                "newer_high": newer[1],
                "relation": relation,
                "vote": vote,
            })

        latest_high = highs[-1]
        latest_low = lows[-1]
        latest_pivot = (
            (latest_high[0], "HIGH", latest_high[1])
            if latest_high[0] > latest_low[0]
            else (latest_low[0], "LOW", latest_low[1])
        )
        if close > latest_pivot[2]:
            current_move_direction = "BULLISH"
            bullish_votes += 1
        elif close < latest_pivot[2]:
            current_move_direction = "BEARISH"
            bearish_votes += 1
        else:
            current_move_direction = "NEUTRAL"
            neutral_votes += 1

        if bullish_votes >= 2:
            direction = "BULLISH"
        elif bearish_votes >= 2:
            direction = "BEARISH"
        else:
            direction = "NEUTRAL"

        result.update({
            "ready": True,
            "direction": direction,
            "bullish_votes": bullish_votes,
            "bearish_votes": bearish_votes,
            "neutral_votes": neutral_votes,
            "highs": [price for _, price in recent_highs],
            "high_comparisons": comparisons,
            "latest_pivot_type": latest_pivot[1],
            "latest_pivot_price": latest_pivot[2],
            "current_move_direction": current_move_direction,
            "reason": (
                f"고점 비교 2표 + 최근 스윙 이후 현재 움직임 1표 "
                f"| 상승 {bullish_votes} / 하락 {bearish_votes}"
            ),
        })
        return result
    except (TypeError, ValueError, OverflowError):
        result["reason"] = "3표 스윙 구조 계산 오류"
        return result
