"""SOXX/VIXY-only HH/HL and LH/LL trade timing signals.

The caller supplies completed 1-minute candles and the latest valid quote.
This module is intentionally pure: it never fetches data or submits orders.
"""
from __future__ import annotations

import math

from trade_signal_contract import make_strategy_signal


LEFT_BARS = 2
RIGHT_BARS = 1
MIN_PIVOT_CHANGE_PCT = 0.05
ENTRY_BREAK_BUFFER_PCT = 0.03
EXIT_BREAK_BUFFER_PCT = 0.03
MIN_BARS = 12
STRATEGY_ID = "SOXX_VIXY_HH_HL_LH_LL_V1"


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
        "reason": "",
    }
    if len(rows) < max(MIN_BARS, left + right + 6):
        empty["reason"] = f"완료 1분봉 부족({len(rows)}개)"
        return empty
    if price is None or price <= 0:
        empty["reason"] = "현재가 없음"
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
        return result

    previous_high, latest_high = highs[-2:]
    previous_low, latest_low = lows[-2:]
    high_change = (latest_high["price"] / previous_high["price"] - 1.0) * 100.0
    low_change = (latest_low["price"] / previous_low["price"] - 1.0) * 100.0

    higher_high = high_change >= min_change
    lower_high = high_change <= -min_change
    higher_low = low_change >= min_change
    lower_low = low_change <= -min_change

    pattern = "MIXED"
    if higher_high and higher_low:
        pattern = "HH_HL"
    elif lower_high and lower_low:
        pattern = "LH_LL"

    bullish_setup = bool(
        pattern == "HH_HL"
        and previous_low["index"] < latest_high["index"] < latest_low["index"]
    )
    bearish_setup = bool(
        pattern == "LH_LL"
        and previous_high["index"] < latest_low["index"] < latest_high["index"]
    )

    result.update({
        "ready": bool(bullish_setup or bearish_setup),
        "structure_pattern": pattern,
        "high_change_pct": round(high_change, 4),
        "low_change_pct": round(low_change, 4),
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

    result["reason"] = (
        "HH/HL: HH 이후 HL 형성"
        if bullish_setup
        else "LH/LL: LL 이후 LH 형성"
        if bearish_setup
        else "스윙 방향 불일치 또는 피벗 순서 미완성"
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
    """Use SOXX structure and a fresh or recently cached VIXY structure.

    SOXX owns the breakout level. VIXY confirms the inverse market structure:
    VIXY LH/LL confirms bullish SOXL timing; VIXY HH/HL confirms bearish SOXS
    timing. When VIXY is cached, its structure may still confirm direction,
    but its old price cannot trigger a real-time VIXY price exit.
    """
    soxx = analyze_swing_structure(
        soxx_bars,
        soxx_price,
        left_bars=left_bars,
        right_bars=right_bars,
        entry_buffer_pct=entry_buffer_pct,
        exit_buffer_pct=exit_buffer_pct,
    )
    vixy = analyze_swing_structure(
        vixy_bars,
        vixy_price,
        left_bars=left_bars,
        right_bars=right_bars,
        entry_buffer_pct=entry_buffer_pct,
        exit_buffer_pct=exit_buffer_pct,
    )
    vixy_price_is_fresh = bool(vixy_price_is_fresh)
    vixy["price_exit_enabled"] = vixy_price_is_fresh
    if not vixy_price_is_fresh:
        # A cached VIXY close is useful for its last-known swing structure,
        # never as a live breakout/breakdown quote for position exits.
        vixy["break_above_hh"] = False
        vixy["break_below_ll"] = False

    vixy_market_direction = (
        "BULLISH" if vixy.get("bearish_setup")
        else "BEARISH" if vixy.get("bullish_setup")
        else ""
    )

    # Step 1: establish market direction from the two independent structures.
    # Step 2: wait for SOXX BOS before creating an entry signal.
    if soxx.get("bullish_setup") and vixy.get("bearish_setup"):
        market_direction = "BULLISH"
        market_direction_reason = "SOXX HH/HL + VIXY LH/LL"
    elif soxx.get("bearish_setup") and vixy.get("bullish_setup"):
        market_direction = "BEARISH"
        market_direction_reason = "SOXX LH/LL + VIXY HH/HL"
    else:
        market_direction = "WAIT"
        market_direction_reason = (
            f"구조 불일치/미확정: SOXX={soxx.get('structure_pattern')} "
            f"VIXY={vixy.get('structure_pattern')}"
        )

    entry_direction = ""
    if market_direction == "BULLISH" and soxx.get("bullish_breakout"):
        entry_direction = "BULLISH"
    elif market_direction == "BEARISH" and soxx.get("bearish_breakdown"):
        entry_direction = "BEARISH"

    # Exit early when SOXX loses the last HL / reclaims the last LH,
    # or when VIXY itself breaks in the adverse direction. A new LL/HH
    # does not need to be fully confirmed before the exit is requested.
    exit_bullish = bool(
        soxx.get("break_below_hl")
        or vixy.get("break_above_hh")
        or (
            soxx.get("bearish_setup")
            and (
                vixy.get("bullish_setup")
                or not vixy.get("ready")
            )
        )
    )
    exit_bearish = bool(
        soxx.get("break_above_lh")
        or vixy.get("break_below_ll")
        or (
            soxx.get("bullish_setup")
            and (
                vixy.get("bearish_setup")
                or not vixy.get("ready")
            )
        )
    )

    setup_key = ""
    if entry_direction:
        level = (
            soxx.get("latest_hh") if entry_direction == "BULLISH"
            else soxx.get("latest_ll")
        ) or {}
        pivot_ts = _finite(level.get("timestamp"), 0.0) or 0.0
        setup_key = (
            f"{entry_direction}:{soxx.get('structure_pattern')}:"
            f"{pivot_ts:.0f}:{_finite(level.get('price'), 0.0):.8f}:"
            f"VIXY:{vixy.get('structure_pattern')}"
        )

    def _exit_key(direction):
        primary = soxx.get("latest_hl") if direction == "BULLISH" else soxx.get("latest_lh")
        secondary = vixy.get("latest_hh") if direction == "BULLISH" else vixy.get("latest_ll")
        level = primary if isinstance(primary, dict) else secondary
        level = level if isinstance(level, dict) else {}
        return (
            f"{direction}:{soxx.get('structure_pattern')}:"
            f"{vixy.get('structure_pattern')}:"
            f"{_finite(level.get('timestamp'), 0.0) or 0.0:.0f}:"
            f"{_finite(level.get('price'), 0.0) or 0.0:.8f}"
        )

    strategy_reason = (
        f"SOXX {soxx.get('reason')} / VIXY {vixy.get('structure_pattern')}"
        if soxx.get("ready") and vixy.get("ready")
        else f"구조 데이터 대기: SOXX={soxx.get('reason')} VIXY={vixy.get('reason')}"
    )

    def _exit_spec(direction):
        triggered = exit_bullish if direction == "BULLISH" else exit_bearish
        code = ""
        detail = ""
        if direction == "BULLISH":
            if soxx.get("break_below_hl"):
                level = soxx.get("latest_hl") or {}
                code = "SOXX_HL_BREAK"
                detail = f"SOXX 최근 HL 지지선 하향 이탈 ${_finite(level.get('price'), 0.0):,.2f}"
            elif vixy.get("break_above_hh"):
                level = vixy.get("latest_hh") or {}
                code = "VIXY_HH_BREAK"
                detail = f"VIXY 최근 HH 상향 돌파 ${_finite(level.get('price'), 0.0):,.2f} — 변동성 상승"
            elif soxx.get("bearish_setup") and not vixy.get("ready"):
                code = "SOXX_OPPOSITE_STRUCTURE"
                detail = "SOXX LH/LL 하락 구조 전환 — VIXY 미수신/미확정"
            elif triggered:
                code = "PAIR_STRUCTURE_REVERSAL"
                detail = "SOXX LH/LL + VIXY HH/HL 하락 방향 구조 동시 확인"
        else:
            if soxx.get("break_above_lh"):
                level = soxx.get("latest_lh") or {}
                code = "SOXX_LH_BREAK"
                detail = (
                    f"SOXX 최근 LH 저항선 2개 연속 완료 1분봉 종가 상향 돌파 "
                    f"${_finite(level.get('price'), 0.0):,.2f}"
                )
            elif vixy.get("break_below_ll"):
                level = vixy.get("latest_ll") or {}
                code = "VIXY_LL_BREAK"
                detail = f"VIXY 최근 LL 하향 이탈 ${_finite(level.get('price'), 0.0):,.2f} — 변동성 하락"
            elif soxx.get("bullish_setup") and not vixy.get("ready"):
                code = "SOXX_OPPOSITE_STRUCTURE"
                detail = "SOXX HH/HL 상승 구조 전환 — VIXY 미수신/미확정"
            elif triggered:
                code = "PAIR_STRUCTURE_REVERSAL"
                detail = "SOXX HH/HL + VIXY LH/LL 상승 방향 구조 동시 확인"
        return {
            "triggered": bool(triggered),
            "signal_key": _exit_key(direction),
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
        "SOXX HH/HL 돌파 + VIXY LH/LL 확인"
        if entry_direction == "BULLISH"
        else "SOXX LH/LL 이탈 + VIXY HH/HL 확인"
        if entry_direction == "BEARISH"
        else ""
    )
    entry_code = (
        "SOXX_HH_BREAK_VIXY_LH_LL"
        if entry_direction == "BULLISH"
        else "SOXX_LL_BREAK_VIXY_HH_HL"
        if entry_direction == "BEARISH"
        else ""
    )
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
        exit_by_direction={
            "BULLISH": _exit_spec("BULLISH"),
            "BEARISH": _exit_spec("BEARISH"),
        },
        evidence={
            "summary": strategy_reason,
            "observations": [
                _observation("SOXX", soxx),
                _observation("VIXY", vixy),
            ],
            "confirmation": "",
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
        "exit_bullish_key": _exit_key("BULLISH"),
        "exit_bearish_key": _exit_key("BEARISH"),
        "vixy_market_direction": vixy_market_direction,
        "vixy_price_is_fresh": vixy_price_is_fresh,
        "soxx": soxx,
        "vixy": vixy,
        "reason": strategy_reason,
        "trade_signal": trade_signal,
    }
