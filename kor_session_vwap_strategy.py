# -*- coding: utf-8 -*-
"""KOR-only opening-range + VWAP strategy helpers.

This module contains deterministic strategy calculations only. Broker calls,
position reconciliation, persistence, and order submission remain in server.py.
KIS supplies completed KST 1-minute bars; all structure and entry signals are evaluated on complete 3-minute candles aggregated from them.
"""
from datetime import datetime, time as dtime, timedelta

KOR_200 = "069500"
KOR_INVERSE = "114800"


def _number(value, default=None):
    try:
        if value is None:
            return default
        text = str(value).replace(",", "").strip()
        if not text:
            return default
        result = float(text)
        return result if result == result else default
    except (TypeError, ValueError, OverflowError):
        return default


def _kst_naive(now):
    if not isinstance(now, datetime):
        raise TypeError("now must be datetime")
    return now.replace(tzinfo=None) if now.tzinfo else now


def should_send_1115_position_review(now, reviewed_date="", session_date=None):
    """Send the KOR 11:15 morning-position review once per trading date, independent of AUTO."""
    current = _kst_naive(now)
    target_date = str(session_date or current.strftime("%Y-%m-%d"))
    return (
        current.time() >= dtime(11, 15)
        and str(reviewed_date or "") != target_date
    )


def should_send_1130_position_review(now, reviewed_date="", session_date=None):
    """Backward-compatible name; the morning review now runs at 11:15 KST."""
    return should_send_1115_position_review(now, reviewed_date, session_date)


def build_1115_position_review_message(
    position,
    market,
    live_price=None,
    holdings=None,
    auto_enabled=False,
    exit_reason="",
):
    """Build the daily KOR 11:15 morning-position review, including the no-position case."""
    lines = [
        "🟡 [KOR 11:15 오전 포지션 점검]",
        f"• 자동매매: {'ON' if auto_enabled else 'OFF'} "
        "(점검 알림은 자동매매 설정과 무관하게 발송)",
    ]
    managed = position if isinstance(position, dict) else None
    phase = str((managed or {}).get("phase") or "")
    is_morning_position = bool(managed and phase == "MORNING_LONG")

    if is_morning_position:
        ticker = str(managed.get("ticker") or "")
        ticker_name = {
            KOR_200: "KODEX 200(069500)",
            KOR_INVERSE: "KODEX 인버스(114800)",
        }.get(ticker, ticker or "종목 미확인")
        qty = _number(managed.get("qty"), 0.0) or 0.0
        entry_price = _number(managed.get("entry_price"), 0.0) or 0.0
        current_price = _number(live_price, 0.0) or 0.0
        lines.append(f"• 오전 보유 포지션: {ticker_name} {qty:,.0f}주")
        if entry_price > 0:
            lines.append(f"• 평균 매입가: {entry_price:,.0f}원")
        if current_price > 0:
            lines.append(f"• 현재가: {current_price:,.0f}원")
            if entry_price > 0:
                return_pct = (current_price / entry_price - 1.0) * 100.0
                lines.append(f"• 평가 수익률: {return_pct:+.3f}%")
            else:
                lines.append("• 평가 수익률: 매입가 정보 없음")
            reason = str(exit_reason or "").strip().upper()
            if reason:
                reason_label = {
                    "HARD_STOP": "손절",
                    "TAKE_PROFIT": "익절",
                    "VWAP_LOSS": "VWAP 이탈",
                    "VWAP_RECLAIM": "VWAP 회복",
                    "EOD_15_15": "장마감",
                    "OVERNIGHT_SAFETY_EXIT": "익일 보유 안전청산",
                }.get(reason, reason)
                if auto_enabled:
                    lines.append(
                        f"• 판단: {reason_label} 조건 발생 — 청산 주문 처리/체결 확인"
                    )
                else:
                    lines.append(
                        f"• 판단: {reason_label} 청산 신호 발생 — AUTO OFF, 실제 매도 주문 미실행"
                    )
            else:
                lines.append(
                    "• 판단: 손절·익절·VWAP 이탈 조건 미충족 — 계속 보유"
                )
        else:
            lines.append("• 현재가: 조회 실패")
            lines.append("• 판단: 현재가 확인 불가 — 평가 및 추가 청산 판단 보류")
        snapshot = market if isinstance(market, dict) else {}
        vwap = _number(snapshot.get("vwap"), None)
        last_close = _number(snapshot.get("last_close"), None)
        if bool(snapshot.get("ready")) and vwap is not None and last_close is not None:
            relation = "VWAP 상단" if last_close >= vwap else "VWAP 하단"
            lines.append(f"• 시장 확인: KODEX 200 {relation} 유지")
        else:
            lines.append("• 시장 확인: VWAP/완료봉 자료 미확인")
    else:
        lines.append("• 오전 전략 포지션: 없음")
        if managed:
            ticker = str(managed.get("ticker") or "")
            ticker_name = {
                KOR_200: "KODEX 200(069500)",
                KOR_INVERSE: "KODEX 인버스(114800)",
            }.get(ticker, ticker or "종목 미확인")
            qty = _number(managed.get("qty"), 0.0) or 0.0
            lines.append(
                f"• 현재 시스템 관리 포지션: {ticker_name} {qty:,.0f}주 "
                f"({phase or '상태 미확인'})"
            )

        if holdings is None:
            lines.append("• 계좌 보유 현황: 잔고 조회 실패 — 보유수량 미확인")
        else:
            holding_items = []
            for code, name in (
                (KOR_200, "KODEX 200(069500)"),
                (KOR_INVERSE, "KODEX 인버스(114800)"),
            ):
                info = holdings.get(code) or {}
                qty = _number(info.get("qty"), 0.0) or 0.0
                if qty <= 0:
                    continue
                avg_price = _number(info.get("avg_price"), 0.0) or 0.0
                item = f"{name} {qty:,.0f}주"
                if avg_price > 0:
                    item += f" (평균 {avg_price:,.0f}원)"
                holding_items.append(item)
            lines.append(
                "• 계좌 보유 현황: " + (" / ".join(holding_items) if holding_items else "KODEX 200·인버스 보유 없음")
            )
        lines.append("• 판단: 오전 전략 보유 포지션이 없어 오전 포지션 유지/청산 판단 대상 없음")

    lines.append(
        "• 이후 관리: 손절·익절·VWAP 조건 계속 감시, "
        "15:15에는 시스템 관리 중인 잔여 포지션 전체 장마감 청산"
    )
    return "\n".join(lines)


def build_1130_position_review_message(
    position,
    market,
    live_price=None,
    holdings=None,
    auto_enabled=False,
    exit_reason="",
):
    """Backward-compatible name; the morning review message is labelled 11:15."""
    return build_1115_position_review_message(
        position, market, live_price, holdings, auto_enabled, exit_reason
    )


def default_state(session_date=""):
    return {
        "version": 1, "session_date": str(session_date or ""),
        "timeframe_strategy": "3m",
        "minute_bars": [], "history_gap": False, "preopen_context": None,
        "morning_used": False, "afternoon_used": False, "position": None,
        "overnight_position": False, "flow_history": [],
        "flow_last_poll_ts": 0.0, "flow_status": "NOT_COLLECTED",
        "daily_range_avg_pct": None, "daily_range_date": "",
        "report_1030_date": "", "morning_review_date": "",
        "morning_review_report_date": "", "last_signal_key": "",
        "last_exit_signal_key": "", "morning_signal_notified": False,
        "afternoon_signal_notified": False,
        "morning_signal_last_notified_key": "",
        "afternoon_signal_last_notified_key": "",
        "afternoon_breakdown_key": "",
        "afternoon_retest_key": "", "afternoon_retest_failed_key": "",
        "afternoon_signal_consumed_key": "",
        "afternoon_last_processed_key": "",
        "three_minute_bos_latched_direction": "NEUTRAL",
        "three_minute_bos_latched_bar_key": "",
        "last_save_ts": 0.0,
        "state_load_error": False,
    }


def reset_for_session(state, session_date):
    """Reset daily counters while retaining a tracked overnight position for safety exit."""
    current = dict(state or default_state())
    new_date = str(session_date or "")
    if current.get("session_date") == new_date:
        current.setdefault("minute_bars", [])
        return current
    old_position = current.get("position")
    new_state = default_state(new_date)
    if isinstance(old_position, dict) and _number(old_position.get("qty"), 0) > 0:
        new_state["position"] = dict(old_position)
        new_state["overnight_position"] = True
    new_state["state_load_error"] = bool(current.get("state_load_error", False))
    return new_state


def _bar_key_and_time(row, current_date):
    raw_key = str(row.get("bar_key") or row.get("minute_key") or "").strip()
    digits = "".join(ch for ch in raw_key if ch.isdigit())
    if len(digits) >= 12:
        digits = digits[:12]
        try:
            dt = datetime.strptime(digits, "%Y%m%d%H%M")
            return dt.strftime("%Y%m%d%H%M"), dt
        except ValueError:
            pass
    date_text = "".join(ch for ch in str(
        row.get("stck_bsop_date") or row.get("date") or current_date
    ) if ch.isdigit())[:8]
    time_text = "".join(ch for ch in str(
        row.get("stck_cntg_hour") or row.get("time") or ""
    ) if ch.isdigit())
    if not date_text or len(date_text) != 8 or len(time_text) < 3:
        return None, None
    # KIS fields may be strings or numeric values; zero-pad lost leading zeros.
    hhmm = time_text.zfill(4)[:4] if len(time_text) <= 4 else time_text.zfill(6)[:4]
    try:
        dt = datetime.strptime(date_text + hhmm, "%Y%m%d%H%M")
        return dt.strftime("%Y%m%d%H%M"), dt
    except ValueError:
        return None, None


def update_minute_bars(state, rows, now):
    """Merge KIS rows into a unique, same-session, completed 1-minute bar buffer."""
    state = state if isinstance(state, dict) else default_state()
    now_naive = _kst_naive(now)
    today_key = now_naive.strftime("%Y%m%d")
    current_minute = now_naive.replace(second=0, microsecond=0)
    existing = {}
    for bar in state.get("minute_bars") or []:
        if isinstance(bar, dict) and str(bar.get("bar_key") or "").startswith(today_key):
            existing[str(bar.get("bar_key"))] = bar
    if hasattr(rows, "to_dict"):
        try:
            rows = rows.to_dict("records")
        except Exception:
            rows = []
    if not isinstance(rows, (list, tuple)):
        rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        key, dt = _bar_key_and_time(row, today_key)
        if not key or dt is None or dt.strftime("%Y%m%d") != today_key:
            continue
        # Never use the still-forming minute.
        if dt >= current_minute or dt.time() < dtime(9, 0) or dt.time() >= dtime(15, 30):
            continue
        close = _number(row.get("stck_prpr", row.get("close")))
        if close is None or close <= 0:
            continue
        open_price = _number(row.get("stck_oprc", row.get("open")), close)
        high = _number(row.get("stck_hgpr", row.get("high")), max(open_price, close))
        low = _number(row.get("stck_lwpr", row.get("low")), min(open_price, close))
        volume = _number(row.get("cntg_vol", row.get("volume")), 0.0)
        existing[key] = {
            "bar_key": key, "open": float(open_price),
            "high": float(max(high, open_price, close)),
            "low": float(min(low, open_price, close)),
            "close": float(close), "volume": float(max(0.0, volume or 0.0)),
        }
    merged = [existing[key] for key in sorted(existing)]
    state["minute_bars"] = merged[-450:]
    opening_bars = [
        bar for bar in merged if "0900" <= str(bar.get("bar_key", ""))[8:12] < "0910"
    ]
    if now_naive.time() >= dtime(9, 15) and len(opening_bars) < 8:
        state["history_gap"] = True
    return state


def _bar_datetime(bar):
    try:
        return datetime.strptime(str(bar.get("bar_key") or ""), "%Y%m%d%H%M")
    except (TypeError, ValueError):
        return None


def _vwap_for_bars(bars):
    pv = 0.0
    total_volume = 0.0
    for bar in bars:
        high = _number(bar.get("high"), 0.0) or 0.0
        low = _number(bar.get("low"), 0.0) or 0.0
        close = _number(bar.get("close"), 0.0) or 0.0
        volume = _number(bar.get("volume"), 0.0) or 0.0
        if close <= 0 or volume <= 0:
            continue
        pv += ((high + low + close) / 3.0) * volume
        total_volume += volume
    return pv / total_volume if total_volume > 0 else None


def _confirmed_swing_points(bars, left_bars=2, right_bars=2):
    """Find confirmed OHLC swing highs/lows; right-side bars must already be complete."""
    highs, lows = [], []
    rows = list(bars or [])
    left = max(1, int(left_bars))
    right = max(1, int(right_bars))
    if len(rows) < left + right + 1:
        return highs, lows
    for index in range(left, len(rows) - right):
        current = rows[index]
        high = _number(current.get("high"))
        low = _number(current.get("low"))
        if high is None or low is None:
            continue
        left_highs = [_number(item.get("high")) for item in rows[index-left:index]]
        right_highs = [_number(item.get("high")) for item in rows[index+1:index+right+1]]
        left_lows = [_number(item.get("low")) for item in rows[index-left:index]]
        right_lows = [_number(item.get("low")) for item in rows[index+1:index+right+1]]
        if all(value is not None for value in left_highs + right_highs):
            if high > max(left_highs) and high >= max(right_highs):
                highs.append({
                    "index": index, "price": high,
                    "bar_key": str(current.get("bar_key") or ""),
                })
        if all(value is not None for value in left_lows + right_lows):
            if low < min(left_lows) and low <= min(right_lows):
                lows.append({
                    "index": index, "price": low,
                    "bar_key": str(current.get("bar_key") or ""),
                })
    return highs, lows


def _are_consecutive_three_minute_bars(bars):
    """Return true only when adjacent completed 3m candles are exactly three minutes apart."""
    rows = list(bars or [])
    if len(rows) < 2:
        return False
    previous = _bar_datetime(rows[0])
    if previous is None:
        return False
    for row in rows[1:]:
        current = _bar_datetime(row)
        if current is None or current - previous != timedelta(minutes=3):
            return False
        previous = current
    return True


def _aggregate_completed_3m_bars(minute_bars):
    """Aggregate exact 3-minute buckets from all three completed 1m source bars.

    The bar_key records the final minute of the 3m candle, not its opening minute,
    so the timestamp always identifies the moment at which the signal became usable.
    """
    grouped = {}
    for bar in minute_bars or []:
        dt = _bar_datetime(bar) if isinstance(bar, dict) else None
        if dt is None:
            continue
        bucket = dt.replace(minute=(dt.minute // 3) * 3, second=0, microsecond=0)
        grouped.setdefault(bucket, []).append((dt, bar))

    result = []
    for bucket in sorted(grouped):
        rows = sorted(grouped[bucket], key=lambda item: item[0])
        expected = [bucket + timedelta(minutes=offset) for offset in range(3)]
        if [item[0] for item in rows] != expected:
            continue
        source_bars = [item[1] for item in rows]
        opens = [_number(item.get("open")) for item in source_bars]
        highs = [_number(item.get("high")) for item in source_bars]
        lows = [_number(item.get("low")) for item in source_bars]
        closes = [_number(item.get("close")) for item in source_bars]
        if any(value is None for value in opens + highs + lows + closes):
            continue
        result.append({
            "bar_key": (bucket + timedelta(minutes=2)).strftime("%Y%m%d%H%M"),
            "open": float(opens[0]),
            "high": float(max(highs)),
            "low": float(min(lows)),
            "close": float(closes[-1]),
            "volume": float(sum(_number(item.get("volume"), 0.0) or 0.0 for item in source_bars)),
        })
    return result


def _classify_3m_structure_trend(bars):
    """Return BULLISH only for confirmed HH+HL and BEARISH only for confirmed LH+LL.

    Structure uses the latest 30 completed 3m candles and two completed candles
    on each side of a swing point; no developing candle can confirm a pivot.
    """
    rows = list(bars or [])[-30:]
    if len(rows) < 10:
        return "NEUTRAL"
    highs, lows = _confirmed_swing_points(rows, left_bars=2, right_bars=2)
    if len(highs) < 2 or len(lows) < 2:
        return "NEUTRAL"
    previous_high, latest_high = highs[-2], highs[-1]
    previous_low, latest_low = lows[-2], lows[-1]
    if latest_high["price"] > previous_high["price"] and latest_low["price"] > previous_low["price"]:
        return "BULLISH"
    if latest_high["price"] < previous_high["price"] and latest_low["price"] < previous_low["price"]:
        return "BEARISH"
    return "NEUTRAL"


def _detect_3m_bos(bars, lookback_bars=30):
    """Detect a close-through of the latest confirmed 3m swing level on a completed 3m bar."""
    rows = list(bars or [])[-max(10, int(lookback_bars)):]
    result = {
        "ready": False, "event": False, "direction": "NEUTRAL",
        "bar_key": "", "pivot_bar_key": "", "level": None,
    }
    if len(rows) < 10 or not _are_consecutive_three_minute_bars(rows):
        return result
    highs, lows = _confirmed_swing_points(rows, left_bars=2, right_bars=2)
    if not highs or not lows:
        return result
    previous_close = _number(rows[-2].get("close"))
    latest_close = _number(rows[-1].get("close"))
    if previous_close is None or latest_close is None:
        return result
    result["ready"] = True
    result["bar_key"] = str(rows[-1].get("bar_key") or "")
    latest_high = highs[-1]
    latest_low = lows[-1]
    if previous_close <= latest_high["price"] < latest_close:
        result.update({
            "event": True, "direction": "BULLISH",
            "pivot_bar_key": latest_high["bar_key"],
            "level": latest_high["price"],
        })
    elif previous_close >= latest_low["price"] > latest_close:
        result.update({
            "event": True, "direction": "BEARISH",
            "pivot_bar_key": latest_low["bar_key"],
            "level": latest_low["price"],
        })
    return result


def classify_preopen_context(preopen_context):
    """Combine KODEX200 auction and multiple K200F horizons into a non-actionable bias."""
    context = preopen_context if isinstance(preopen_context, dict) else {}
    gap_pct = _number(context.get("index_gap_pct"))
    gap_direction = (
        "BULLISH" if gap_pct is not None and gap_pct >= 0.30
        else "BEARISH" if gap_pct is not None and gap_pct <= -0.30
        else "NEUTRAL" if gap_pct is not None
        else "UNKNOWN"
    )
    futures_day_pct = _number(context.get("futures_pct"))
    futures_overnight_pct = _number(context.get("futures_overnight_pct"))
    futures_change_5m_pct = _number(context.get("futures_preopen_change_5m_pct"))
    futures_change_10m_pct = _number(context.get("futures_preopen_change_10m_pct"))
    horizon_specs = (
        ("5M_MOMENTUM", futures_change_5m_pct, 0.12, 1.50),
        ("10M_MOMENTUM", futures_change_10m_pct, 0.18, 1.25),
        ("DAY_FUTURES", futures_day_pct, 0.25, 1.00),
        ("OVERNIGHT_CM", futures_overnight_pct, 0.25, 1.00),
    )
    votes = []
    futures_vote_score = 0.0
    for source, value, threshold, weight in horizon_specs:
        if value is None:
            continue
        direction = (
            "BULLISH" if value >= threshold
            else "BEARISH" if value <= -threshold
            else "NEUTRAL"
        )
        votes.append({
            "source": source, "value_pct": value,
            "threshold_pct": threshold, "weight": weight,
            "direction": direction,
        })
        if direction == "BULLISH":
            futures_vote_score += weight
        elif direction == "BEARISH":
            futures_vote_score -= weight
    has_directional_vote = any(
        item["direction"] in ("BULLISH", "BEARISH") for item in votes
    )
    if futures_vote_score >= 1.0:
        futures_direction = "BULLISH"
    elif futures_vote_score <= -1.0:
        futures_direction = "BEARISH"
    elif has_directional_vote:
        futures_direction = "NEUTRAL"
    else:
        futures_direction = "NEUTRAL" if votes else "UNKNOWN"

    selected = next(
        (item for item in horizon_specs if item[1] is not None and abs(item[1]) >= item[2]),
        next((item for item in horizon_specs if item[1] is not None), None),
    )
    futures_source, futures_pct = (
        (selected[0], selected[1]) if selected else ("UNKNOWN", None)
    )

    if gap_direction in ("BULLISH", "BEARISH") and futures_direction in ("BULLISH", "BEARISH"):
        if gap_direction == futures_direction:
            bias_direction, bias_strength, bias_status, bias_score = gap_direction, "STRONG", "ALIGNED", 2
        else:
            bias_direction, bias_strength, bias_status, bias_score = "NEUTRAL", "CONFLICT", "CONFLICT", 0
    elif gap_direction in ("BULLISH", "BEARISH"):
        bias_direction = gap_direction
        bias_strength, bias_status = "MODERATE", "SINGLE_SOURCE"
        bias_score = 1 if gap_direction == "BULLISH" else -1
    elif futures_direction in ("BULLISH", "BEARISH"):
        bias_direction = futures_direction
        bias_strength, bias_status = "MODERATE", "SINGLE_SOURCE"
        bias_score = 1 if futures_direction == "BULLISH" else -1
    elif gap_direction == "NEUTRAL" or futures_direction == "NEUTRAL":
        bias_direction, bias_strength, bias_status, bias_score = "NEUTRAL", "WEAK", "NO_CLEAR_DIRECTION", 0
    else:
        bias_direction, bias_strength, bias_status, bias_score = "UNKNOWN", "UNKNOWN", "UNAVAILABLE", 0

    bias_sources = []
    if gap_direction in ("BULLISH", "BEARISH"):
        bias_sources.append("KODEX200_AUCTION")
    if futures_direction in ("BULLISH", "BEARISH"):
        bias_sources.append("K200F_MULTI_HORIZON")
    return {
        "preopen_gap_pct": gap_pct,
        "preopen_gap_direction": gap_direction,
        "preopen_futures_pct": futures_pct,
        "preopen_futures_source": futures_source,
        "preopen_futures_direction": futures_direction,
        "preopen_futures_vote_score": round(futures_vote_score, 2),
        "preopen_futures_votes": votes,
        "preopen_bias_direction": bias_direction,
        "preopen_bias_strength": bias_strength,
        "preopen_bias_status": bias_status,
        "preopen_bias_score": bias_score,
        "preopen_bias_sources": bias_sources,
        "preopen_context_conflict": bias_status == "CONFLICT",
        "preopen_countertrend_long_block": (
            gap_direction == "BEARISH" or futures_direction == "BEARISH" or bias_status == "CONFLICT"
        ),
        "preopen_countertrend_inverse_block": (
            gap_direction == "BULLISH" or futures_direction == "BULLISH" or bias_status == "CONFLICT"
        ),
    }


def market_snapshot(state, now):
    now_naive = _kst_naive(now)
    today_key = now_naive.strftime("%Y%m%d")
    bars = [
        bar for bar in (state.get("minute_bars") or [])
        if isinstance(bar, dict) and str(bar.get("bar_key") or "").startswith(today_key)
    ]
    bars.sort(key=lambda item: str(item.get("bar_key") or ""))
    preopen_context = state.get("preopen_context")
    preopen_context = preopen_context if isinstance(preopen_context, dict) else {}
    preopen_direction = classify_preopen_context(preopen_context)
    preopen_gap_pct = preopen_direction["preopen_gap_pct"]
    preopen_gap_direction = preopen_direction["preopen_gap_direction"]
    preopen_futures_pct = preopen_direction["preopen_futures_pct"]
    preopen_futures_source = preopen_direction["preopen_futures_source"]
    preopen_futures_direction = preopen_direction["preopen_futures_direction"]
    preopen_futures_vote_score = preopen_direction["preopen_futures_vote_score"]
    preopen_futures_votes = preopen_direction["preopen_futures_votes"]
    preopen_bias_direction = preopen_direction["preopen_bias_direction"]
    preopen_bias_strength = preopen_direction["preopen_bias_strength"]
    preopen_bias_status = preopen_direction["preopen_bias_status"]
    preopen_bias_score = preopen_direction["preopen_bias_score"]
    preopen_bias_sources = preopen_direction["preopen_bias_sources"]
    preopen_countertrend_long_block = preopen_direction["preopen_countertrend_long_block"]
    preopen_countertrend_inverse_block = preopen_direction["preopen_countertrend_inverse_block"]
    preopen_context_conflict = preopen_direction["preopen_context_conflict"]
    futures_change_5m_pct = _number(preopen_context.get("futures_preopen_change_5m_pct"))
    futures_change_10m_pct = _number(preopen_context.get("futures_preopen_change_10m_pct"))
    opening_bars = [
        bar for bar in bars if "0900" <= str(bar.get("bar_key", ""))[8:12] < "0910"
    ]
    regular_bars = [
        bar for bar in bars if "0900" <= str(bar.get("bar_key", ""))[8:12] < "1530"
    ]
    vwap = _vwap_for_bars(regular_bars)
    last = regular_bars[-1] if regular_bars else None
    previous = regular_bars[-2] if len(regular_bars) >= 2 else None
    or_high = max((_number(bar.get("high"), 0.0) or 0.0) for bar in opening_bars) if opening_bars else None
    or_low = min((_number(bar.get("low"), 0.0) or 0.0) for bar in opening_bars) if opening_bars else None
    opening_ready = len(opening_bars) >= 8 and or_high is not None and or_low is not None and or_low > 0
    last_dt = _bar_datetime(last) if last else None
    age_sec = (now_naive - last_dt).total_seconds() if last_dt else None
    ready = bool(
        opening_ready and vwap is not None and vwap > 0 and last
        and age_sec is not None and age_sec <= 150.0
        and not bool(state.get("history_gap", False))
    )
    three_minute_bars = _aggregate_completed_3m_bars(regular_bars)
    three_minute_trend = _classify_3m_structure_trend(three_minute_bars)
    three_minute_bos = _detect_3m_bos(three_minute_bars, lookback_bars=30)
    # Latch each new completed 3m BOS once. The current BOS event is a one-bar
    # event; keeping its direction lets the later VWAP retest use the same
    # structural authority without requiring BOS and retest to occur together.
    bos_event_key = str(three_minute_bos.get("bar_key") or "")
    bos_event_direction = str(three_minute_bos.get("direction") or "NEUTRAL").upper()
    prior_bos_key = str(state.get("three_minute_bos_latched_bar_key") or "")
    if (
        bool(three_minute_bos.get("ready"))
        and bool(three_minute_bos.get("event"))
        and bos_event_direction in ("BULLISH", "BEARISH")
        and bos_event_key
        and bos_event_key != prior_bos_key
    ):
        state["three_minute_bos_latched_direction"] = bos_event_direction
        state["three_minute_bos_latched_bar_key"] = bos_event_key
    latched_bos_direction = str(
        state.get("three_minute_bos_latched_direction") or "NEUTRAL"
    ).upper()
    three_minute_direction_aligned = bool(
        three_minute_trend in ("BULLISH", "BEARISH")
        and latched_bos_direction == three_minute_trend
    )
    three_minute_trade_direction = (
        latched_bos_direction if three_minute_direction_aligned else "NEUTRAL"
    )
    preopen_regular_direction_conflict = bool(
        preopen_bias_direction in ("BULLISH", "BEARISH")
        and three_minute_trend in ("BULLISH", "BEARISH")
        and preopen_bias_direction != three_minute_trend
    )
    if three_minute_direction_aligned:
        market_direction = latched_bos_direction
        market_direction_source = "REGULAR_3M_BOS"
        market_direction_status = "REGULAR_BOS_CONFIRMED"
    elif three_minute_trend in ("BULLISH", "BEARISH"):
        market_direction = three_minute_trend
        market_direction_source = "REGULAR_3M_STRUCTURE"
        market_direction_status = (
            "REGULAR_PREOPEN_CONFLICT_WAIT_BOS"
            if preopen_regular_direction_conflict
            else "REGULAR_STRUCTURE_WAIT_BOS"
        )
    elif preopen_bias_direction in ("BULLISH", "BEARISH"):
        market_direction = preopen_bias_direction
        market_direction_source = "PREOPEN_CONTEXT"
        market_direction_status = "PREOPEN_BIAS_WAIT_REGULAR_CONFIRMATION"
    else:
        market_direction = "NEUTRAL"
        market_direction_source = "PREOPEN_CONTEXT" if preopen_bias_status == "CONFLICT" else "NONE"
        market_direction_status = (
            "PREOPEN_CONTEXT_CONFLICT" if preopen_bias_status == "CONFLICT"
            else "WAIT_DIRECTION_DATA"
        )
    market_direction_actionable = bool(three_minute_direction_aligned)
    last_three_minute = three_minute_bars[-1] if three_minute_bars else None
    last_three_minute_key = str(last_three_minute.get("bar_key") or "") if last_three_minute else ""
    bars_to_last_three_minute = [
        bar for bar in regular_bars if str(bar.get("bar_key") or "") <= last_three_minute_key
    ] if last_three_minute_key else []
    last_three_minute_vwap = _vwap_for_bars(bars_to_last_three_minute)
    return {
        "ready": ready, "history_gap": bool(state.get("history_gap", False)),
        "preopen_context": preopen_context,
        "preopen_gap_pct": preopen_gap_pct,
        "preopen_gap_direction": preopen_gap_direction,
        "preopen_futures_pct": preopen_futures_pct,
        "preopen_futures_direction": preopen_futures_direction,
        "preopen_futures_source": preopen_futures_source,
        "preopen_futures_change_5m_pct": futures_change_5m_pct,
        "preopen_futures_change_10m_pct": futures_change_10m_pct,
        "preopen_countertrend_long_block": preopen_countertrend_long_block,
        "preopen_countertrend_inverse_block": preopen_countertrend_inverse_block,
        "preopen_context_conflict": preopen_context_conflict,
        "preopen_futures_vote_score": preopen_futures_vote_score,
        "preopen_futures_votes": preopen_futures_votes,
        "preopen_bias_direction": preopen_bias_direction,
        "preopen_bias_strength": preopen_bias_strength,
        "preopen_bias_status": preopen_bias_status,
        "preopen_bias_score": preopen_bias_score,
        "preopen_bias_sources": preopen_bias_sources,
        "preopen_regular_direction_conflict": preopen_regular_direction_conflict,
        "market_direction": market_direction,
        "market_direction_source": market_direction_source,
        "market_direction_status": market_direction_status,
        "market_direction_actionable": market_direction_actionable,
        "bars": regular_bars, "opening_bars": opening_bars,
        "opening_ready": opening_ready, "opening_range_high": or_high,
        "opening_range_low": or_low,
        "opening_range_pct": ((or_high - or_low) / or_low * 100.0) if opening_ready else None,
        "vwap": vwap, "last": last, "previous": previous,
        "last_close": _number(last.get("close")) if last else None,
        "last_high": _number(last.get("high")) if last else None,
        "last_low": _number(last.get("low")) if last else None,
        "last_bar_key": str(last.get("bar_key") or "") if last else "",
        "last_bar_age_sec": age_sec, "bar_count": len(regular_bars),
        "opening_bar_count": len(opening_bars),
        "three_minute_bars": three_minute_bars,
        "last_three_minute_bar": last_three_minute,
        "last_three_minute_bar_key": last_three_minute_key,
        "last_three_minute_vwap": last_three_minute_vwap,
        "three_minute_trend_direction": three_minute_trend,
        "three_minute_trend_ready": three_minute_trend in ("BULLISH", "BEARISH"),
        "three_minute_bos": three_minute_bos,
        "three_minute_bos_direction": three_minute_bos["direction"],
        "three_minute_bos_latched_direction": latched_bos_direction,
        "three_minute_bos_latched_bar_key": str(state.get("three_minute_bos_latched_bar_key") or ""),
        "three_minute_direction_aligned": three_minute_direction_aligned,
        "three_minute_trade_direction": three_minute_trade_direction,
        "three_minute_direction_wait_reason": (
            f"BOS={latched_bos_direction}, HH/HL·LH/LL 구조={three_minute_trend} — 방향 불일치"
            if not three_minute_direction_aligned else ""
        ),
    }


def _flow_age(flow, now_ts):
    try:
        return max(0.0, float(now_ts) - float(flow.get("timestamp") or 0.0))
    except (TypeError, ValueError):
        return 1e12


def flow_confirms_morning_long(flow, now_ts, max_age_sec=420.0):
    if not isinstance(flow, dict) or _flow_age(flow, now_ts) > max_age_sec:
        return False
    futures = _number(flow.get("futures_foreign_net_qty"))
    spot_foreign = _number(flow.get("spot_foreign_net_qty"))
    program = _number(flow.get("program_net_buy_amt"))
    foreign_futures_buy = futures is not None and futures > 0
    spot_or_program_buy = (
        (bool(flow.get("spot_ok")) and spot_foreign is not None and spot_foreign > 0)
        or (bool(flow.get("program_ok")) and program is not None and program > 0)
    )
    return bool(flow.get("futures_ok") and foreign_futures_buy and spot_or_program_buy)


def evaluate_morning_entry(state, market, flow, now, avg_daily_range_pct,
                           min_daily_range_pct=0.60, flow_max_age_sec=420.0):
    """Trade after the first-hour observation using completed 3m HH+HL and 3m BOS."""
    now_naive = _kst_naive(now)
    # 09:00–10:00 is observation-only. First actionable morning entry is 10:00.
    if not (dtime(10, 0) <= now_naive.time() < dtime(11, 0)):
        return None
    if state.get("position") or state.get("history_gap") or not market.get("ready"):
        return None
    avg_range = _number(avg_daily_range_pct)
    if avg_range is None or avg_range < float(min_daily_range_pct):
        return None
    if not flow_confirms_morning_long(flow, now.timestamp(), flow_max_age_sec):
        return None

    # Structure and breakout trigger now use the same completed 3m timeframe.
    if str(market.get("three_minute_trend_direction") or "").upper() != "BULLISH":
        return None
    snapshot_trade_direction = market.get("three_minute_trade_direction")
    if snapshot_trade_direction is not None and str(snapshot_trade_direction).upper() != "BULLISH":
        return None
    bos = market.get("three_minute_bos") or {}
    if not (
        isinstance(bos, dict)
        and bool(bos.get("ready"))
        and bool(bos.get("event"))
        and str(bos.get("direction") or "").upper() == "BULLISH"
    ):
        return None

    key = str(bos.get("bar_key") or market.get("last_three_minute_bar_key") or "")
    try:
        bos_bar_time = datetime.strptime(key, "%Y%m%d%H%M").time()
    except (TypeError, ValueError):
        return None
    # bar_key is the 3m candle closing minute; the 09:57-09:59 candle
    # remains in the observation hour and cannot trigger a morning entry.
    if bos_bar_time < dtime(10, 0):
        return None

    last_three_minute = market.get("last_three_minute_bar")
    vwap = _number(market.get("last_three_minute_vwap", market.get("vwap")))
    close = (
        _number(last_three_minute.get("close"))
        if isinstance(last_three_minute, dict) else None
    )
    if close is None or vwap is None or vwap <= 0 or close <= vwap:
        return None
    opening_high = _number(market.get("opening_range_high"))
    # A bearish KODEX200 gap OR bearish K200F overnight/pre-open move needs
    # the first-10m high to be reclaimed before a countertrend KODEX200 long.
    if bool(market.get("preopen_countertrend_long_block")) and (
        opening_high is None or close <= opening_high
    ):
        return None
    if not key or key == str(state.get("last_signal_key") or ""):
        return None
    preopen_gap = _number(market.get("preopen_gap_pct"))
    preopen_futures_pct = _number(market.get("preopen_futures_pct"))
    preopen_note = (
        f" | KODEX200 장전갭={preopen_gap:+.3f}%"
        if preopen_gap is not None else " | KODEX200 장전갭 미확인"
    )
    preopen_note += (
        f" | K200F 대표값={preopen_futures_pct:+.3f}% ({market.get('preopen_futures_source') or '선물'})"
        if preopen_futures_pct is not None else " | K200F 미확인"
    )
    preopen_note += (
        f" | 장전종합={market.get('preopen_bias_direction', 'UNKNOWN')}"
        f"({market.get('preopen_bias_strength', 'UNKNOWN')})"
    )
    return {
        "action": "BUY", "ticker": KOR_200, "phase": "MORNING_LONG",
        "direction": "BULLISH", "bar_key": key,
        "reason": (
            "첫 1시간 추세 관찰 완료 + 3분봉 HH/HL 상승구조 확인 + "
            f"3분봉 신규 Bullish BOS({float(bos.get('level')):,.2f}) + "
            "VWAP 상단 + 외국인 선물 및 현물/프로그램 수급 확인"
            f"{preopen_note} | 5일 평균 일중범위={avg_range:.2f}%"
        ),
    }


def _update_afternoon_retest_state(state, market, tolerance_pct=0.08):
    if state.get("timeframe_strategy") != "3m":
        # Remove old 1m markers so they are not mixed with 3m retest events.
        state["afternoon_breakdown_key"] = ""
        state["afternoon_retest_key"] = ""
        state["afternoon_retest_failed_key"] = ""
        state["afternoon_last_processed_key"] = ""
        state["timeframe_strategy"] = "3m"

    three_minute_bars = market.get("three_minute_bars") or []
    minute_bars = market.get("bars") or []
    if len(three_minute_bars) < 3 or not minute_bars:
        return
    tolerance = max(0.0, float(tolerance_pct)) / 100.0
    last_processed = str(state.get("afternoon_last_processed_key") or "")
    for index, bar in enumerate(three_minute_bars):
        key = str(bar.get("bar_key") or "")
        if not key or key <= last_processed:
            continue
        dt = _bar_datetime(bar)
        if dt is None or not (dtime(11, 0) <= dt.time() < dtime(14, 40)):
            state["afternoon_last_processed_key"] = key
            continue
        previous = three_minute_bars[index - 1] if index > 0 else None
        if not isinstance(previous, dict):
            state["afternoon_last_processed_key"] = key
            continue

        # Use 3m OHLC for the retest trigger and 1m source bars for accurate
        # cumulative session VWAP at each completed 3m candle close.
        bars_to_now = [
            item for item in minute_bars
            if str(item.get("bar_key") or "") <= key
        ]
        previous_key = str(previous.get("bar_key") or "")
        bars_to_previous = [
            item for item in minute_bars
            if str(item.get("bar_key") or "") <= previous_key
        ]
        vwap = _vwap_for_bars(bars_to_now)
        prev_vwap = _vwap_for_bars(bars_to_previous)
        close = _number(bar.get("close"))
        prev_close = _number(previous.get("close"))
        high = _number(bar.get("high"))
        if None in (vwap, prev_vwap, close, prev_close, high) or vwap <= 0:
            state["afternoon_last_processed_key"] = key
            continue
        if close >= vwap:
            state["afternoon_breakdown_key"] = ""
            state["afternoon_retest_key"] = ""
            state["afternoon_retest_failed_key"] = ""
        elif prev_close >= prev_vwap and close < vwap:
            state["afternoon_breakdown_key"] = key
            state["afternoon_retest_key"] = ""
            state["afternoon_retest_failed_key"] = ""
        elif state.get("afternoon_breakdown_key"):
            if not state.get("afternoon_retest_key"):
                if high >= vwap * (1.0 - tolerance):
                    state["afternoon_retest_key"] = key
            elif key > str(state.get("afternoon_retest_key")):
                if close < vwap and close < prev_close:
                    state["afternoon_retest_failed_key"] = key
        state["afternoon_last_processed_key"] = key


def evaluate_afternoon_entry(state, market, now, avg_daily_range_pct,
                             min_daily_range_pct=0.60, retest_tolerance_pct=0.08):
    now_naive = _kst_naive(now)
    _update_afternoon_retest_state(state, market, retest_tolerance_pct)
    if not (dtime(11, 30) <= now_naive.time() < dtime(14, 40)):
        return None
    if state.get("position") or state.get("history_gap") or not market.get("ready"):
        return None
    # Afternoon inverse entries require the same confirmed bearish 3m BOS +
    # LH/LL structure authority as the morning long uses for bullish direction.
    if str(market.get("three_minute_trade_direction") or "NEUTRAL").upper() != "BEARISH":
        return None
    avg_range = _number(avg_daily_range_pct)
    if avg_range is None or avg_range < float(min_daily_range_pct):
        return None
    failed_key = str(state.get("afternoon_retest_failed_key") or "")
    consumed_key = str(state.get("afternoon_signal_consumed_key") or "")
    if not failed_key or failed_key == consumed_key:
        return None
    last_key = str(market.get("last_three_minute_bar_key") or "")
    if not last_key or last_key < failed_key:
        return None

    if bool(market.get("preopen_countertrend_inverse_block")):
        opening_low = _number(market.get("opening_range_low"))
        last_three = market.get("last_three_minute_bar")
        last_three_close = _number(last_three.get("close")) if isinstance(last_three, dict) else None
        # A bullish KODEX200 gap OR bullish K200F overnight/pre-open move needs
        # a first-10m low break before a countertrend inverse entry.
        if opening_low is None or last_three_close is None or last_three_close >= opening_low:
            return None

    # Consume this exact breakdown/retest/failure sequence once. A new
    # breakdown must occur before another afternoon entry can be generated.
    state["afternoon_signal_consumed_key"] = failed_key
    state["afternoon_breakdown_key"] = ""
    state["afternoon_retest_key"] = ""
    state["afternoon_retest_failed_key"] = ""
    preopen_bias_note = (
        f"장전종합={market.get('preopen_bias_direction', 'UNKNOWN')}"
        f"({market.get('preopen_bias_strength', 'UNKNOWN')})"
    )
    return {
        "action": "BUY", "ticker": KOR_INVERSE, "phase": "AFTERNOON_INVERSE",
        "direction": "BEARISH", "bar_key": failed_key,
        "reason": (
            "3분봉 KODEX200 VWAP 하향 이탈 → 재시험 → 재하락 확인, "
            f"{preopen_bias_note} | 5일 평균 일중범위={avg_range:.2f}%"
        ),
    }


def build_entry_diagnostic(
    state, market, flow, now, avg_daily_range_pct,
    allow_new_entries=True, pending_active=False,
    min_daily_range_pct=0.60, flow_max_age_sec=420.0, entry=None,
):
    """Describe the first applicable KOR entry gate using completed 3-minute data."""
    state = state if isinstance(state, dict) else {}
    market = market if isinstance(market, dict) else {}
    now_naive = _kst_naive(now)
    now_ts = now_naive.timestamp()
    three_minute_bars = market.get("three_minute_bars") or []
    one_minute_bars = market.get("bars") or []
    latest = market.get("last_three_minute_bar")
    latest = latest if isinstance(latest, dict) else {}
    bar_key = str(market.get("last_three_minute_bar_key") or "")
    close = _number(latest.get("close"))
    vwap = _number(market.get("last_three_minute_vwap", market.get("vwap")))
    trend = str(market.get("three_minute_trend_direction") or "NEUTRAL").upper()
    bos = market.get("three_minute_bos") or {}
    bos = bos if isinstance(bos, dict) else {}
    bos_direction = str(bos.get("direction") or "NEUTRAL").upper()
    bos_ready = bool(bos.get("ready"))
    bos_event = bool(bos.get("event"))
    bos_latched_direction = str(
        market.get("three_minute_bos_latched_direction") or "NEUTRAL"
    ).upper()
    trade_direction = str(
        market.get("three_minute_trade_direction") or "NEUTRAL"
    ).upper()
    average_range = _number(avg_daily_range_pct)
    flow_ok = flow_confirms_morning_long(flow, now_ts, flow_max_age_sec)
    preopen_gap_pct = _number(market.get("preopen_gap_pct"))
    preopen_gap_direction = str(market.get("preopen_gap_direction") or "UNKNOWN").upper()
    preopen_futures_pct = _number(market.get("preopen_futures_pct"))
    preopen_futures_direction = str(market.get("preopen_futures_direction") or "UNKNOWN").upper()
    countertrend_long_block = bool(market.get("preopen_countertrend_long_block"))
    countertrend_inverse_block = bool(market.get("preopen_countertrend_inverse_block"))
    preopen_bias_direction = str(market.get("preopen_bias_direction") or "UNKNOWN").upper()
    preopen_bias_strength = str(market.get("preopen_bias_strength") or "UNKNOWN").upper()
    preopen_bias_status = str(market.get("preopen_bias_status") or "UNAVAILABLE").upper()

    if isinstance(entry, dict):
        status = "SIGNAL"
        reason = f"{entry.get('phase') or 'ENTRY'} 신호 생성 — {entry.get('ticker') or '종목 확인'} 매수 평가"
    elif isinstance(state.get("position"), dict):
        status = "BLOCKED"
        reason = "기존 KOR 전략 포지션 보유 — 추가 매수 금지, 보유분 관리"
    elif pending_active:
        status = "BLOCKED"
        reason = "미체결 진입 주문 확인 중 — 중복 주문 금지"
    elif bool(state.get("state_load_error")):
        status = "BLOCKED"
        reason = "전략 상태 파일 오류 — 신규 진입 안전 차단"
    elif not bool(allow_new_entries):
        status = "MONITOR_ONLY"
        reason = "듀얼 엔진 신규진입 비활성 — 기존 보유분만 청산 감시"
    elif bool(state.get("history_gap")) or bool(market.get("history_gap")):
        status = "BLOCKED"
        reason = "1분봉 이력 누락 — 3분봉 구조 및 신규 진입 차단"
    elif not bool(market.get("ready")):
        status = "BLOCKED"
        reason = "1분봉/VWAP/개장 기준 데이터 미완성 또는 오래됨"
    elif average_range is None:
        status = "WAIT"
        reason = "최근 5일 평균 일중범위 데이터 대기"
    elif average_range < float(min_daily_range_pct):
        status = "BLOCKED"
        reason = f"5일 평균 일중범위 {average_range:.2f}% < 기준 {float(min_daily_range_pct):.2f}%"
    elif now_naive.time() < dtime(10, 0):
        status = "WAIT"
        reason = "개장 첫 1시간 관찰 구간 — 10:00 이후 진입 평가"
    elif dtime(10, 0) <= now_naive.time() < dtime(11, 0):
        status = "WAIT"
        if not flow_ok:
            age = _flow_age(flow, now_ts) if isinstance(flow, dict) else None
            if age is None or age > float(flow_max_age_sec):
                reason = "외국인 선물/현물 수급 표본 미수신 또는 만료"
            elif not bool(flow.get("futures_ok")) or (_number(flow.get("futures_foreign_net_qty")) or 0) <= 0:
                reason = "외국인 KOSPI200 선물 순매수 미확인"
            else:
                reason = "외국인 현물 순매수 또는 명시적 프로그램 전체 순매수 미확인"
        elif countertrend_long_block and (
            market.get("opening_range_high") is None
            or close is None
            or close <= (_number(market.get("opening_range_high")) or float("inf"))
        ):
            reason = (
                "장전 하락 컨텍스트 반대 매수 대기 — "
                f"KODEX200={preopen_gap_pct if preopen_gap_pct is not None else 'N/A'}%, "
                f"K200F={preopen_futures_pct if preopen_futures_pct is not None else 'N/A'}% "
                "| 09:00~09:10 시초 고가 회복 확인"
            )
        elif trend != "BULLISH":
            reason = f"3분봉 HH+HL 상승구조 미확정 (현재 {trend})"
        elif not bos_ready:
            reason = "완료 3분봉 BOS 피벗/연속 데이터 준비 대기"
        elif not bos_event or bos_direction != "BULLISH":
            reason = f"신규 Bullish 3분봉 BOS 대기 (현재 이벤트={bos_direction if bos_event else 'NONE'})"
        elif close is None or vwap is None:
            reason = "BOS 신호봉 종가 또는 해당 시점 VWAP 데이터 부족"
        elif close <= vwap:
            reason = f"3분봉 종가 VWAP 하단 ({close:,.2f} ≤ {vwap:,.2f})"
        else:
            reason = "오전 진입 게이트 통과 — 중복 BOS/주문 상태 확인"
    elif now_naive.time() < dtime(11, 30):
        status = "WAIT"
        reason = "오전 진입 시간 종료 — 11:30 오후 인버스 감시 대기"
    elif now_naive.time() < dtime(14, 40):
        breakdown = str(state.get("afternoon_breakdown_key") or "")
        retest = str(state.get("afternoon_retest_key") or "")
        failed = str(state.get("afternoon_retest_failed_key") or "")
        consumed = str(state.get("afternoon_signal_consumed_key") or "")
        status = "WAIT"
        if countertrend_inverse_block and (
            market.get("opening_range_low") is None
            or close is None
            or close >= (_number(market.get("opening_range_low")) or 0.0)
        ):
            reason = (
                "장전 상승 컨텍스트 반대 인버스 대기 — "
                f"KODEX200={preopen_gap_pct if preopen_gap_pct is not None else 'N/A'}%, "
                f"K200F={preopen_futures_pct if preopen_futures_pct is not None else 'N/A'}% "
                "| 09:00~09:10 시초 저가 하향 이탈 확인"
            )
        elif trend != "BEARISH":
            reason = f"3분봉 LH+LL 하락 구조 미확정 (현재 {trend}) — 인버스 신규진입 대기"
        elif bos_latched_direction != "BEARISH" or trade_direction != "BEARISH":
            reason = (
                f"3분봉 Bearish BOS 확인 대기 "
                f"(최근 확정 BOS={bos_latched_direction}, 구조={trend}) — 인버스 신규진입 대기"
            )
        elif failed and failed == consumed:
            reason = "기존 VWAP 이탈·재시험 시퀀스 소진 — 새 VWAP 하향 이탈 대기"
        elif not breakdown:
            reason = "3분봉 KODEX200 VWAP 하향 이탈 대기"
        elif not retest:
            reason = f"VWAP 하향 이탈 확인 ({breakdown}) — VWAP 아래 재시험 대기"
        elif not failed:
            reason = f"VWAP 재시험 확인 ({retest}) — 재시험 후 3분봉 재하락 종가 대기"
        else:
            reason = f"재하락 신호 확인 ({failed}) — 신규 인버스 진입 평가"
    else:
        status = "CLOSED"
        reason = "오후 신규진입 시간 종료 (14:40 KST)"

    return {
        "status": status, "reason": reason, "bar_key": bar_key,
        "bars_1m": len(one_minute_bars), "bars_3m": len(three_minute_bars),
        "trend": trend, "bos_ready": bos_ready, "bos_event": bos_event,
        "bos_direction": bos_direction, "bos_level": _number(bos.get("level")),
        "close": close, "vwap": vwap, "average_range_pct": average_range,
        "preopen_gap_pct": preopen_gap_pct,
        "preopen_gap_direction": preopen_gap_direction,
        "preopen_futures_pct": preopen_futures_pct,
        "preopen_futures_direction": preopen_futures_direction,
        "preopen_countertrend_long_block": countertrend_long_block,
        "preopen_countertrend_inverse_block": countertrend_inverse_block,
        "preopen_bias_direction": preopen_bias_direction,
        "preopen_bias_strength": preopen_bias_strength,
        "preopen_bias_status": preopen_bias_status,
        "preopen_futures_vote_score": _number(market.get("preopen_futures_vote_score"), 0.0),
        "market_direction": str(market.get("market_direction") or "NEUTRAL"),
        "market_direction_source": str(market.get("market_direction_source") or "NONE"),
        "market_direction_status": str(market.get("market_direction_status") or "WAIT_DIRECTION_DATA"),
        "market_direction_actionable": bool(market.get("market_direction_actionable", False)),
        "preopen_regular_direction_conflict": bool(market.get("preopen_regular_direction_conflict", False)),
        "flow_ok": flow_ok,
    }


def evaluate_exit(position, market, current_price, now,
                  stop_loss_pct=0.40, take_profit_pct=0.65):
    if not isinstance(position, dict):
        return None
    ticker = str(position.get("ticker") or "").strip()
    entry = _number(position.get("entry_price"))
    price = _number(current_price)
    if ticker not in (KOR_200, KOR_INVERSE) or entry is None or entry <= 0 or price is None or price <= 0:
        return None
    now_naive = _kst_naive(now)
    phase = str(position.get("phase") or "")
    ret_pct = (price / entry - 1.0) * 100.0
    if now_naive.time() >= dtime(15, 15):
        return {"reason": "EOD_15_15", "return_pct": ret_pct}
    # 11:15 KST is a decision checkpoint, not an unconditional time exit.
    # Keep the morning position unless a regular risk/profit/VWAP exit rule fires.
    if ret_pct <= -abs(float(stop_loss_pct)):
        return {"reason": "HARD_STOP", "return_pct": ret_pct}
    if ret_pct >= abs(float(take_profit_pct)):
        return {"reason": "TAKE_PROFIT", "return_pct": ret_pct}
    vwap = _number(market.get("vwap"))
    index_close = _number(market.get("last_close"))
    if vwap is not None and index_close is not None:
        if ticker == KOR_200 and index_close < vwap:
            return {"reason": "VWAP_LOSS", "return_pct": ret_pct}
        if ticker == KOR_INVERSE and index_close > vwap:
            return {"reason": "VWAP_RECLAIM", "return_pct": ret_pct}
    return None


def analyze_usdkrw_series(points, now_ts, max_age_sec=300.0):
    clean = []
    for item in points or []:
        if not isinstance(item, dict):
            continue
        ts = _number(item.get("timestamp"))
        close = _number(item.get("close"))
        if ts is not None and close is not None and close > 0:
            clean.append((ts, close))
    clean.sort(key=lambda item: item[0])
    if not clean:
        return {"status": "DATA_WAIT", "down_stable": False, "up_stable": False, "last": None}
    latest_ts, latest = clean[-1]
    age = max(0.0, float(now_ts) - latest_ts)
    recent_15 = [item for item in clean if latest_ts - item[0] <= 15 * 60]
    recent_5 = [item for item in clean if latest_ts - item[0] <= 5 * 60]
    if age > float(max_age_sec) or len(recent_15) < 8 or len(recent_5) < 3:
        return {
            "status": "STALE_OR_INSUFFICIENT", "down_stable": False, "up_stable": False,
            "last": latest, "age_sec": age, "sample_count_15m": len(recent_15),
        }
    first = recent_15[0][1]
    change_15 = (latest / first - 1.0) * 100.0
    last_5_values = [item[1] for item in recent_5]
    last_5_range = (max(last_5_values) / min(last_5_values) - 1.0) * 100.0
    stable = last_5_range <= 0.08
    return {
        "status": "READY",
        "down_stable": bool(change_15 <= -0.02 and stable),
        "up_stable": bool(change_15 >= 0.02 and stable),
        "last": latest, "age_sec": age,
        "change_15m_pct": change_15, "range_5m_pct": last_5_range,
        "stable_5m": stable, "sample_count_15m": len(recent_15),
    }


def score_1030_recommendation(market, current_flow, previous_flow, fx):
    """Explainable 10:30 side recommendation; never guesses when evidence is missing."""
    bull = 0
    bear = 0
    reasons = []
    actors = []
    if isinstance(current_flow, dict):
        futures = _number(current_flow.get("futures_foreign_net_qty"))
        spot_foreign = _number(current_flow.get("spot_foreign_net_qty"))
        spot_inst = _number(current_flow.get("spot_institution_net_qty"))
        futures_institution = _number(current_flow.get("futures_institution_net_qty"))
        futures_individual = _number(current_flow.get("futures_individual_net_qty"))
        program = _number(current_flow.get("program_net_buy_amt"))
        prev_futures = _number((previous_flow or {}).get("futures_foreign_net_qty")) if isinstance(previous_flow, dict) else None
        if futures is not None:
            if prev_futures is not None and prev_futures < 0 <= futures:
                bull += 2
                reasons.append("외국인 코스피200 선물 순매도→순매수 전환")
                actors.append("외국인 선물 매수 전환")
            elif futures > 0:
                bull += 1
                reasons.append("외국인 코스피200 선물 순매수")
                actors.append("외국인 선물 순매수")
            elif futures < 0:
                bear += 2
                reasons.append("외국인 코스피200 선물 순매도")
                actors.append("외국인 선물 순매도")
        if futures_institution is not None:
            if futures_institution > 0:
                bull += 1
                reasons.append("코스피200 선물 기관 순매수")
                actors.append("기관 선물 순매수")
            elif futures_institution < 0:
                bear += 1
                reasons.append("코스피200 선물 기관 순매도")
                actors.append("기관 선물 순매도")
        if futures_individual is not None:
            actors.append(
                "개인 선물 순매수" if futures_individual > 0
                else "개인 선물 순매도" if futures_individual < 0
                else "개인 선물 중립"
            )
        if spot_foreign is not None:
            if spot_foreign > 0:
                bull += 1
                reasons.append("코스피 현물 외국인 순매수")
                actors.append("현물 외국인 매수")
            elif spot_foreign < 0:
                bear += 1
                reasons.append("코스피 현물 외국인 순매도")
                actors.append("현물 외국인 매도")
        if spot_inst is not None:
            if spot_inst > 0:
                bull += 1
                reasons.append("코스피 현물 기관 순매수")
                actors.append("기관 현물 매수")
            elif spot_inst < 0:
                bear += 1
                reasons.append("코스피 현물 기관 순매도")
                actors.append("기관 현물 매도")
        if program is not None:
            if program > 0:
                bull += 1
                reasons.append("프로그램 순매수")
                actors.append("프로그램 순매수")
            elif program < 0:
                bear += 1
                reasons.append("프로그램 순매도")
                actors.append("프로그램 순매도")
    if isinstance(fx, dict) and fx.get("status") == "READY":
        if fx.get("down_stable"):
            bull += 1
            reasons.append("원·달러 15분 하락 및 최근 5분 안정")
        elif fx.get("up_stable"):
            bear += 1
            reasons.append("원·달러 15분 상승 및 최근 5분 안정")
    if isinstance(market, dict) and market.get("ready"):
        close = _number(market.get("last_close"))
        vwap = _number(market.get("vwap"))
        or_high = _number(market.get("opening_range_high"))
        if close is not None and vwap is not None:
            if close > vwap:
                bull += 1
                reasons.append("KODEX200 VWAP 상단")
            elif close < vwap:
                bear += 1
                reasons.append("KODEX200 VWAP 하단")
        if close is not None and or_high is not None:
            if close > or_high:
                bull += 1
                reasons.append("시초 OR 고가 상단")
            else:
                bear += 1
    if bull >= 4 and bull - bear >= 2:
        direction, conclusion = "KODEX200", "KODEX 200 매수 우위"
    elif bear >= 4 and bear - bull >= 2:
        direction, conclusion = "KODEX_INVERSE", "KODEX 인버스 매수 우위"
    else:
        direction, conclusion = "WAIT", "관망 — 수급과 가격 방향이 충분히 일치하지 않음"
    fx_actor_note = (
        "원·달러 하락은 확인됐지만 실제 달러 매도 주체는 이 자료만으로 특정할 수 없음"
        if isinstance(fx, dict) and fx.get("down_stable")
        else "환율 매도 주체: 확인 불가"
    )
    if not reasons:
        reasons.append("유효한 수급·VWAP·환율 자료 부족")
    return {
        "direction": direction, "conclusion": conclusion,
        "bull_score": bull, "bear_score": bear, "actors": actors,
        "reasons": reasons, "fx_actor_note": fx_actor_note,
        "confidence": min(95, 50 + abs(bull - bear) * 8) if direction != "WAIT" else 0,
    }
