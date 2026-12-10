"""SOXX-only HH/HL and LH/LL trade timing signals.

The caller supplies completed 1-minute candles and the latest valid quote.
This module is intentionally pure: it never fetches data or submits orders.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from trade_signal_contract import make_strategy_signal


LEFT_BARS = 2
RIGHT_BARS = 1
MIN_PIVOT_CHANGE_PCT = 0.05
ENTRY_BREAK_BUFFER_PCT = 0.03
EXIT_BREAK_BUFFER_PCT = 0.03
MIN_BARS = 12
STRATEGY_ID = "SOXX_STRUCTURE_EDGE_V1"


def _finite(value, default=None):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number):
        return default
    return number


def _pivot_debug_label(pivot):
    """Format one confirmed pivot as index@KST-time/price for diagnostics."""
    if not isinstance(pivot, dict):
        return "-"
    index = _finite(pivot.get("index"), -1)
    stamp = _finite(pivot.get("timestamp"))
    price = _finite(pivot.get("price"))
    if index is None or price is None:
        return "-"
    try:
        time_text = datetime.fromtimestamp(
            stamp, tz=timezone.utc
        ).astimezone(timezone(timedelta(hours=9))).strftime("%H:%M:%S")
    except (OverflowError, OSError, TypeError, ValueError):
        time_text = f"{stamp:.0f}" if stamp is not None else "?"
    return f"{int(index)}@{time_text}/${price:.4f}"


def _clean_bars(bars):
    selected = {}
    for item in list(bars or []):
        if not isinstance(item, dict):
            continue
        stamp = _finite(item.get("timestamp"))
        close = _finite(item.get("close"))
        high = _finite(item.get("high"), close)
        low = _finite(item.get("low"), close)
        if stamp is None or close is None or close <= 0:
            continue
        if high is None or low is None or high <= 0 or low <= 0:
            continue
        selected[stamp] = {
            "timestamp": stamp,
            "high": max(high, close),
            "low": min(low, close),
            "close": close,
        }
    return [selected[key] for key in sorted(selected)]


def _pivots(rows, field, *, is_high, left_bars, right_bars):
    candidates = []
    stop = len(rows) - right_bars
    for index in range(left_bars, max(left_bars, stop)):
        price = rows[index][field]
        left = [rows[pos][field] for pos in range(index - left_bars, index)]
        right = [rows[pos][field] for pos in range(index + 1, index + right_bars + 1)]
        neighbors = left + right
        if not neighbors:
            continue
        extreme = price >= max(neighbors) if is_high else price <= min(neighbors)
        reversal = (
            price > max(left) and price > max(right)
            if is_high
            else price < min(left) and price < min(right)
        )
        if not (extreme and reversal):
            continue
        pivot = {
            "index": index,
            "timestamp": rows[index]["timestamp"],
            "price": price,
        }
        # Collapse adjacent same-side extrema into the more extreme pivot.
        if candidates and index - candidates[-1]["index"] <= max(left_bars, right_bars) * 2:
            previous = candidates[-1]
            more_extreme = (
                price >= previous["price"] if is_high
                else price <= previous["price"]
            )
            if more_extreme:
                candidates[-1] = pivot
        else:
            candidates.append(pivot)
    return candidates


def analyze_swing_structure(
    candles,
    current_price,
    *,
    left_bars=LEFT_BARS,
    right_bars=RIGHT_BARS,
    min_pivot_change_pct=MIN_PIVOT_CHANGE_PCT,
    entry_buffer_pct=ENTRY_BREAK_BUFFER_PCT,
    exit_buffer_pct=EXIT_BREAK_BUFFER_PCT,
):
    """Classify the last confirmed swings and detect breakouts/early exits.

    Bullish entry: HH is followed by HL, then price breaks above that HH.
    Bearish entry: LL is followed by LH, then price breaks below that LL.
    Bullish-position exit: first break below its confirmed HL support.
    Bearish-position exit: two consecutive completed 1m closes above its LH resistance.
    A live-quote-only LH reclaim is observation-only and never triggers an exit.
    """
    rows = _clean_bars(candles)
    price = _finite(current_price)
    left = max(1, int(_finite(left_bars, LEFT_BARS)))
    right = max(1, int(_finite(right_bars, RIGHT_BARS)))
    min_change = max(0.0, _finite(min_pivot_change_pct, MIN_PIVOT_CHANGE_PCT))
    entry_buffer = max(0.0, _finite(entry_buffer_pct, ENTRY_BREAK_BUFFER_PCT)) / 100.0
    exit_buffer = max(0.0, _finite(exit_buffer_pct, EXIT_BREAK_BUFFER_PCT)) / 100.0

    empty = {
        "ready": False,
        "structure_pattern": "UNCONFIRMED",
        "current_price": price,
        "high_pivots": [],
        "low_pivots": [],
        "latest_hh": None,
        "latest_hl": None,
        "latest_lh": None,
        "latest_ll": None,
        "bullish_setup": False,
        "bearish_setup": False,
        "bullish_breakout": False,
        "bearish_breakdown": False,
        "break_below_hl": False,
        "break_above_lh": False,
        "break_above_lh_intrabar": False,
        "break_above_lh_candidate": False,
        "break_above_lh_observation": False,
        "break_above_lh_close_count": 0,
        "break_above_hh": False,
        "break_below_ll": False,
        "pivot_order": {"bullish": False, "bearish": False},
        "diagnostic": "PIVOT=NOT_READY",
        "reason": "",
    }
    required_bars = max(MIN_BARS, left + right + 6)
    if len(rows) < required_bars:
        empty["reason"] = f"완료 1분봉 부족({len(rows)}개)"
        empty["diagnostic"] = f"PIVOT_WAIT bars={len(rows)}/{required_bars}"
        return empty
    if price is None or price <= 0:
        empty["reason"] = "현재가 없음"
        empty["diagnostic"] = "PIVOT_WAIT price=N/A"
        return empty

    highs = _pivots(
        rows, "high", is_high=True, left_bars=left, right_bars=right
    )
    lows = _pivots(
        rows, "low", is_high=False, left_bars=left, right_bars=right
    )
    result = {
        **empty,
        "bar_count": len(rows),
        "last_bar_timestamp": rows[-1]["timestamp"],
        "high_pivots": highs[-4:],
        "low_pivots": lows[-4:],
        "pivot_counts": {"high": len(highs), "low": len(lows)},
    }
    if len(highs) < 2 or len(lows) < 2:
        result["reason"] = (
            f"확정 스윙 부족(고점 {len(highs)}/2, 저점 {len(lows)}/2)"
        )
        result["diagnostic"] = (
            f"PIVOT_WAIT high={len(highs)}/2 low={len(lows)}/2"
        )
        return result

    previous_high, latest_high = highs[-2:]
    previous_low, latest_low = lows[-2:]
    high_change = (latest_high["price"] / previous_high["price"] - 1.0) * 100.0
    low_change = (latest_low["price"] / previous_low["price"] - 1.0) * 100.0

    higher_high = high_change >= min_change
    lower_high = high_change <= -min_change
    higher_low = low_change >= min_change
    lower_low = low_change <= -min_change
    high_structure = "HH" if higher_high else "LH" if lower_high else "UNCONFIRMED"
    low_structure = "HL" if higher_low else "LL" if lower_low else "UNCONFIRMED"

    pattern = "MIXED"
    if higher_high and higher_low:
        pattern = "HH_HL"
    elif lower_high and lower_low:
        pattern = "LH_LL"

    bullish_order = (
        previous_low["index"] < latest_high["index"] < latest_low["index"]
    )
    bearish_order = (
        previous_high["index"] < latest_low["index"] < latest_high["index"]
    )
    bullish_setup = bool(pattern == "HH_HL" and bullish_order)
    bearish_setup = bool(pattern == "LH_LL" and bearish_order)

    result.update({
        "ready": bool(bullish_setup or bearish_setup),
        "structure_pattern": pattern,
        "high_change_pct": round(high_change, 4),
        "low_change_pct": round(low_change, 4),
        "high_structure": high_structure,
        "low_structure": low_structure,
        "minimum_pivot_change_pct": round(min_change, 4),
        "pivot_order": {
            "bullish": bool(bullish_order),
            "bearish": bool(bearish_order),
            "bullish_sequence": [
                int(previous_low["index"]),
                int(latest_high["index"]),
                int(latest_low["index"]),
            ],
            "bearish_sequence": [
                int(previous_high["index"]),
                int(latest_low["index"]),
                int(latest_high["index"]),
            ],
        },
        "bullish_setup": bullish_setup,
        "bearish_setup": bearish_setup,
        "latest_hh": dict(latest_high) if pattern == "HH_HL" else None,
        "latest_hl": dict(latest_low) if pattern == "HH_HL" else None,
        "latest_lh": dict(latest_high) if pattern == "LH_LL" else None,
        "latest_ll": dict(latest_low) if pattern == "LH_LL" else None,
    })

    if bullish_setup:
        result["bullish_breakout"] = (
            price > latest_high["price"] * (1.0 + entry_buffer)
        )
        result["break_below_hl"] = (
            price < latest_low["price"] * (1.0 - exit_buffer)
        )
    if bearish_setup:
        result["bearish_breakdown"] = (
            price < latest_low["price"] * (1.0 - entry_buffer)
        )
        lh_exit_level = latest_high["price"] * (1.0 + exit_buffer)
        consecutive_close_count = 0
        for completed_bar in reversed(rows):
            if completed_bar["close"] > lh_exit_level:
                consecutive_close_count += 1
                if consecutive_close_count >= 2:
                    break
            else:
                break
        intrabar_reclaim = price > lh_exit_level
        result["break_above_lh_intrabar"] = bool(intrabar_reclaim)
        result["break_above_lh_close_count"] = min(2, consecutive_close_count)
        result["break_above_lh_candidate"] = bool(
            intrabar_reclaim and consecutive_close_count == 1
        )
        result["break_above_lh"] = bool(
            intrabar_reclaim and consecutive_close_count >= 2
        )
        result["break_above_lh_observation"] = bool(
            intrabar_reclaim and consecutive_close_count < 2
        )

    # These inverse-side breakouts are used only as the opposite ETF's
    # structure-based early-exit confirmation.
    if bullish_setup:
        result["break_above_hh"] = (
            price > latest_high["price"] * (1.0 + entry_buffer)
        )
    elif bearish_setup:
        result["break_below_ll"] = (
            price < latest_low["price"] * (1.0 - entry_buffer)
        )

    threshold_text = f"{min_change:.4f}%"
    high_change_detail = (
        f"ΔH={high_change:+.4f}% "
        f"(HH≥+{threshold_text}, LH≤-{threshold_text} => "
        f"{'HH 확정' if high_structure == 'HH' else 'LH 확정' if high_structure == 'LH' else '미확정'})"
    )
    low_change_detail = (
        f"ΔL={low_change:+.4f}% "
        f"(HL≥+{threshold_text}, LL≤-{threshold_text} => "
        f"{'HL 확정' if low_structure == 'HL' else 'LL 확정' if low_structure == 'LL' else '미확정'})"
    )

    if bullish_setup:
        result["reason"] = "HH/HL 상승 구조 확정 (저점 → HH → HL 순서 확인)"
    elif bearish_setup:
        result["reason"] = "LH/LL 하락 구조 확정 (고점 → LL → LH 순서 확인)"
    elif pattern == "HH_HL" and not bullish_order:
        result["reason"] = "고점 HH와 저점 HL은 확인됐지만 피벗 발생 순서가 상승 구조와 맞지 않음"
    elif pattern == "LH_LL" and not bearish_order:
        result["reason"] = "고점 LH와 저점 LL은 확인됐지만 피벗 발생 순서가 하락 구조와 맞지 않음"
    elif high_structure != "UNCONFIRMED" and low_structure != "UNCONFIRMED":
        result["reason"] = (
            f"고점 {high_structure}·저점 {low_structure} 방향 불일치 "
            f"({high_change:+.4f}% / {low_change:+.4f}%)"
        )
    elif high_structure == "UNCONFIRMED" and low_structure != "UNCONFIRMED":
        expected_high = "HH" if low_structure == "HL" else "LH"
        result["reason"] = (
            f"저점 {low_structure}만 확정, 고점 {expected_high} 미확정 "
            f"({high_change:+.4f}%, 최소 변화율 {threshold_text})"
        )
    elif low_structure == "UNCONFIRMED" and high_structure != "UNCONFIRMED":
        expected_low = "HL" if high_structure == "HH" else "LL"
        result["reason"] = (
            f"고점 {high_structure}만 확정, 저점 {expected_low} 미확정 "
            f"({low_change:+.4f}%, 최소 변화율 {threshold_text})"
        )
    else:
        result["reason"] = (
            f"고점 HH/LH와 저점 HL/LL 모두 최소 변화율 {threshold_text} 미달 "
            f"({high_change:+.4f}% / {low_change:+.4f}%)"
        )

    high_detail = (
        f"{_pivot_debug_label(previous_high)}→"
        f"{_pivot_debug_label(latest_high)} | {high_change_detail}"
    )
    low_detail = (
        f"{_pivot_debug_label(previous_low)}→"
        f"{_pivot_debug_label(latest_low)} | {low_change_detail}"
    )
    if pattern == "LH_LL":
        order_detail = (
            f"ORDER_BEAR={'PASS' if bearish_order else 'FAIL'}"
            f"(PH={int(previous_high['index'])}<"
            f"LL={int(latest_low['index'])}<"
            f"LH={int(latest_high['index'])})"
        )
        bos_detail = (
            f"BOS_LL={'TRIGGER' if result['bearish_breakdown'] else 'WAIT'}"
            if bearish_setup else "BOS_LL=BLOCKED_BY_ORDER"
        )
    elif pattern == "HH_HL":
        order_detail = (
            f"ORDER_BULL={'PASS' if bullish_order else 'FAIL'}"
            f"(PL={int(previous_low['index'])}<"
            f"HH={int(latest_high['index'])}<"
            f"HL={int(latest_low['index'])})"
        )
        bos_detail = (
            f"BOS_HH={'TRIGGER' if result['bullish_breakout'] else 'WAIT'}"
            if bullish_setup else "BOS_HH=BLOCKED_BY_ORDER"
        )
    else:
        order_detail = "ORDER=NOT_APPLICABLE"
        bos_detail = "BOS=BLOCKED_BY_PATTERN"

    result["diagnostic"] = (
        f"SOXX_PIVOT {pattern} | H={high_detail} | L={low_detail} | "
        f"{order_detail} | SETUP={'PASS' if result['ready'] else 'WAIT'} | "
        f"{bos_detail} | PRICE=${price:.4f}"
    )
    return result


def analyze_usa_swing_trade_structure(
    soxx_bars,
    vixy_bars,
    *,
    soxx_price,
    vixy_price,
    left_bars=LEFT_BARS,
    right_bars=RIGHT_BARS,
    entry_buffer_pct=ENTRY_BREAK_BUFFER_PCT,
    exit_buffer_pct=EXIT_BREAK_BUFFER_PCT,
    source_key="",
    vixy_price_is_fresh=True,
):
    """Use SOXX HH/HL and LH/LL as the sole official USA direction source.

    SOXX BOS controls entries and SOXX structure controls protective exits.
    VIXY is optional diagnostic evidence only; its structure, freshness, or
    price never gates direction or trade actions.
    """
    soxx = analyze_swing_structure(
        soxx_bars, soxx_price,
        left_bars=left_bars, right_bars=right_bars,
        entry_buffer_pct=entry_buffer_pct, exit_buffer_pct=exit_buffer_pct,
    )
    vixy = analyze_swing_structure(
        vixy_bars, vixy_price,
        left_bars=left_bars, right_bars=right_bars,
        entry_buffer_pct=entry_buffer_pct, exit_buffer_pct=exit_buffer_pct,
    )
    vixy_price_is_fresh = bool(vixy_price_is_fresh)
    vixy["price_exit_enabled"] = vixy_price_is_fresh
    if not vixy_price_is_fresh:
        vixy["break_above_hh"] = False
        vixy["break_below_ll"] = False

    vixy_market_direction = (
        "BULLISH" if vixy.get("bearish_setup")
        else "BEARISH" if vixy.get("bullish_setup")
        else ""
    )

    if soxx.get("bullish_setup"):
        market_direction = "BULLISH"
        market_direction_reason = "SOXX HH/HL"
    elif soxx.get("bearish_setup"):
        market_direction = "BEARISH"
        market_direction_reason = "SOXX LH/LL"
    else:
        market_direction = "WAIT"
        market_direction_reason = (
            f"SOXX 구조 불일치/미확정: {soxx.get('structure_pattern')}"
        )

    entry_direction = ""
    if market_direction == "BULLISH" and soxx.get("bullish_breakout"):
        entry_direction = "BULLISH"
    elif market_direction == "BEARISH" and soxx.get("bearish_breakdown"):
        entry_direction = "BEARISH"

    # Position protection uses only SOXX structure and its swing levels.
    exit_bullish = bool(soxx.get("break_below_hl") or soxx.get("bearish_setup"))
    exit_bearish = bool(soxx.get("break_above_lh") or soxx.get("bullish_setup"))

    setup_key = ""
    if entry_direction:
        level = (
            soxx.get("latest_hh") if entry_direction == "BULLISH"
            else soxx.get("latest_ll")
        ) or {}
        pivot_ts = _finite(level.get("timestamp"), 0.0) or 0.0
        setup_key = (
            f"{entry_direction}:{soxx.get('structure_pattern')}:"
            f"{pivot_ts:.0f}:{_finite(level.get('price'), 0.0):.8f}"
        )

    def _structure_signal_key(direction, level):
        if direction not in {"BULLISH", "BEARISH"} or not isinstance(level, dict):
            return ""
        pivot_ts = _finite(level.get("timestamp"), None)
        pivot_price = _finite(level.get("price"), None)
        if (
            pivot_ts is None or pivot_price is None
            or pivot_ts <= 0.0 or pivot_price <= 0.0
        ):
            return ""
        return (
            f"{direction}:{soxx.get('structure_pattern')}:"
            f"{pivot_ts:.0f}:{pivot_price:.8f}"
        )

    strategy_reason = (
        f"SOXX {soxx.get('reason')}"
        if soxx.get("ready")
        else f"SOXX 구조 데이터 대기: {soxx.get('reason')}"
    )

    def _exit_spec(held_direction):
        triggered = (
            exit_bullish if held_direction == "BULLISH" else exit_bearish
        )
        code = ""
        detail = ""
        signal_direction = ""
        signal_level = None
        if held_direction == "BULLISH":
            if soxx.get("break_below_hl"):
                signal_direction = "BEARISH"
                signal_level = soxx.get("latest_hl")
                level = signal_level if isinstance(signal_level, dict) else {}
                code = "SOXX_HL_BREAK"
                detail = (
                    f"SOXX 최근 HL 지지선 하향 이탈 "
                    f"${_finite(level.get('price'), 0.0):,.2f}"
                )
            elif soxx.get("bearish_setup"):
                signal_direction = "BEARISH"
                signal_level = soxx.get("latest_ll")
                code = "SOXX_OPPOSITE_STRUCTURE"
                detail = "SOXX LH/LL 하락 구조 전환"
        else:
            if soxx.get("break_above_lh"):
                signal_direction = "BULLISH"
                signal_level = soxx.get("latest_lh")
                level = signal_level if isinstance(signal_level, dict) else {}
                code = "SOXX_LH_BREAK"
                detail = (
                    "SOXX 최근 LH 저항선 2개 연속 완료 1분봉 종가 상향 돌파 "
                    f"${_finite(level.get('price'), 0.0):,.2f}"
                )
            elif soxx.get("bullish_setup"):
                signal_direction = "BULLISH"
                signal_level = soxx.get("latest_hh")
                code = "SOXX_OPPOSITE_STRUCTURE"
                detail = "SOXX HH/HL 상승 구조 전환"
        return {
            "triggered": bool(triggered),
            "signal_direction": signal_direction,
            "signal_key": _structure_signal_key(signal_direction, signal_level),
            "reason_code": code,
            "reason": detail,
        }

    def _observation(symbol, result):
        levels = {}
        for key in ("latest_hh", "latest_hl", "latest_lh", "latest_ll"):
            value = result.get(key)
            if isinstance(value, dict) and _finite(value.get("price")) is not None:
                levels[key.replace("latest_", "").upper()] = _finite(value.get("price"))
        return {
            "symbol": symbol,
            "structure": result.get("structure_pattern") or "UNCONFIRMED",
            "price": _finite(result.get("current_price")),
            "currency": "$",
            "levels": levels,
        }

    entry_reason = (
        "SOXX HH/HL 상향 BOS 확인"
        if entry_direction == "BULLISH"
        else "SOXX LH/LL 하향 BOS 확인"
        if entry_direction == "BEARISH"
        else ""
    )
    entry_code = (
        "SOXX_HH_BREAK"
        if entry_direction == "BULLISH"
        else "SOXX_LL_BREAK"
        if entry_direction == "BEARISH"
        else ""
    )
    exit_specs = {
        "BULLISH": _exit_spec("BULLISH"),
        "BEARISH": _exit_spec("BEARISH"),
    }
    trade_signal = make_strategy_signal(
        market="USA",
        strategy_id=STRATEGY_ID,
        source_key=source_key,
        status="READY" if soxx.get("ready") else "WAIT",
        entry={
            "direction": entry_direction,
            "ticker": "SOXL" if entry_direction == "BULLISH" else "SOXS",
            "signal_key": setup_key,
            "reason_code": entry_code,
            "reason": entry_reason,
        },
        exit_by_direction=exit_specs,
        evidence={
            "summary": strategy_reason,
            # Only SOXX is published as official trade evidence.
            "observations": [_observation("SOXX", soxx)],
            "confirmation": str(soxx.get("diagnostic") or ""),
        },
        reason=strategy_reason,
    )

    return {
        "ready": bool(soxx.get("ready")),
        "market_direction": market_direction,
        "market_direction_reason": market_direction_reason,
        "entry_direction": entry_direction,
        "exit_bullish_position": exit_bullish,
        "exit_bearish_position": exit_bearish,
        "setup_key": setup_key,
        "exit_bullish_key": exit_specs["BULLISH"]["signal_key"],
        "exit_bearish_key": exit_specs["BEARISH"]["signal_key"],
        "vixy_market_direction": vixy_market_direction,
        "vixy_price_is_fresh": vixy_price_is_fresh,
        "soxx": soxx,
        "vixy": vixy,
        "reason": strategy_reason,
        "trade_signal": trade_signal,
    }
