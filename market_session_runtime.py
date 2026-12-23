"""SnowBall runtime extracted from server.py; shared globals preserve existing behavior."""
from __future__ import annotations

VERSION = "12.14.05"

from server_runtime_binding import bind_server_function

def _usa_regular_session_bounds_kst(now_kst=None):
    """Return the NY regular-session boundaries as KST instants."""
    return usa_regular_session_bounds_kst(_as_kst_datetime(now_kst))

def is_trading_day(mode="KOR", now_kst=None):
    """KST instant 기준으로 거래일을 판단하되 USA의 거래일 키만 NY 달력으로 해석한다."""
    try:
        now_kst = _as_kst_datetime(now_kst)
        mode = str(mode or "KOR").upper().strip()
        if mode == "USA":
            session = get_usa_session(now_kst)
            today_str = _usa_trade_date_for_session(now_kst, session)
            holidays = USA_HOLIDAYS
        else:
            today_str = now_kst.strftime("%Y-%m-%d")
            holidays = KOR_HOLIDAYS

        market_date = datetime.strptime(today_str, "%Y-%m-%d").date()
        if market_date.weekday() >= 5:
            return False, f"주말 ({market_date.strftime('%A')})"
        if today_str in holidays:
            return False, f"지정 공휴일 ({today_str})"
        return True, "정상 개장일"
    except Exception as exc:
        log_to_file(
            f"⚠️ [TRADING DAY] KST 기준 거래일 확인 실패: {type(exc).__name__}: {exc}"
        )
        return False, "거래일 확인 실패"

def get_usa_session(now_kst=None) -> str:
    """KST 현재시각으로 USA 세션을 판정한다. NY는 거래일/DST 식별에만 사용한다."""
    try:
        return usa_session_from_kst(_as_kst_datetime(now_kst))
    except Exception as exc:
        log_event_keepalive(
            "USA_SESSION_TIME_ERROR",
            f"⚠️ [USA SESSION] KST 세션 판정 실패: {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
        return "CLOSED"

def is_regular_auto_trade_session(mode, side="BUY", now_kst=None):
    """Check automatic-order calendar/session plus the SETTING worksheet time window.

    This is separate from the unconditional worksheet-time allow-list in the
    broker order executor: manual orders still obey worksheet hours, while
    this helper applies the additional automatic-order session/calendar gate.
    """
    market = str(mode or "").upper().strip()
    order_side = str(side or "").upper().strip()
    if market not in ("KOR", "USA") or order_side not in ("BUY", "SELL"):
        return False
    current_kst = _as_kst_datetime(now_kst)
    is_open, _reason = is_trading_day(market, now_kst=current_kst)
    if not is_open:
        return False

    if not is_trade_time_allowed(market, current_kst, LIVE_CONFIG, side=order_side):
        return False

    if market == "KOR":
        current_clock = current_kst.time().replace(tzinfo=None)
        return dtime(9, 0) <= current_clock < dtime(15, 30)

    # USA GAP/CLOSED is monitoring-only. Orders are possible only in a
    # supported KIS/NYSE session and within the configured worksheet window.
    session = get_usa_session(current_kst)
    return session in {"DAY", "PREMARKET", "REGULAR", "AFTER"}

def _usa_session_time_range_label(session) -> str:
    """미국 세션의 NY 시간과 KST 환산(서머타임/표준시)을 함께 표시한다."""
    session = str(session or "").upper().strip()
    labels = {
        "DAY": "KIS 주간주문 KST 10:00~17:00 (서머타임) / 10:00~18:00 (표준시); 표준시 10:00~11:00은 NY 거래소 휴지시간의 별도 KIS DAY 경로",
        "GAP": "NY 20:00~21:00 / KST 09:00~10:00 (서머타임) 또는 주말·휴장일 — 신규 주문 중단",
        "PREMARKET": (
            "NY 04:00~09:30 / KST 17:00~22:30 (서머타임) / "
            "18:00~23:30 (표준시)"
        ),
        "REGULAR": (
            "NY 09:30~16:00 / KST 22:30~05:00 익일 (서머타임) / "
            "23:30~06:00 익일 (표준시)"
        ),
        "AFTER": (
            "NY 16:00~20:00 / KST 05:00~09:00 익일 (서머타임) / "
            "06:00~10:00 익일 (표준시)"
        ),
    }
    return labels.get(session, "")

def notify_market_session_boundaries():
    """Log each session END/START notice separately; never write it to TRADING."""
    try:
        LIVE_CONFIG["_SESSION_BOUNDARY_TELEGRAM_V2"] = True
        now_kst = _as_kst_datetime()
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        now_kst_hm = now_kst.strftime("%H%M")

        # KOR regular session: 09:00~15:30 KST on Korean trading days.
        kor_open, _kor_reason = is_trading_day(mode="KOR")
        kor_session = (
            "REGULAR"
            if kor_open and "0900" <= now_kst_hm < "1530"
            else "CLOSED"
        )
        kor_date = now_kst.strftime("%Y-%m-%d")
        kor_snapshot = {
            "session": kor_session,
            "session_key": f"KOR:{kor_date}:{kor_session}",
            "label": "KOR 정규장",
            "range": "KST 09:00~15:30",
            "date": kor_date,
        }

        # USA sessions use the shared KIS DAY / New York session classifier.
        usa_session = get_usa_session(now_kst)
        if usa_session != "CLOSED":
            usa_open, _usa_reason = is_trading_day(mode="USA")
            if not usa_open:
                usa_session = "CLOSED"

        usa_labels = {
            "DAY": "USA DAY 주간거래",
            "PREMARKET": "USA PREMARKET 프리마켓",
            "REGULAR": "USA REGULAR 정규장",
            "AFTER": "USA AFTER 애프터마켓",
            "GAP": "USA GAP 거래 공백 (KIS DAY 미지원 시간/주말·휴장)",
            "CLOSED": "USA 장외/휴장",
        }
        usa_date = _usa_trade_date_for_session(now_ny, usa_session)
        usa_snapshot = {
            "session": usa_session,
            "session_key": f"USA:{usa_date}:{usa_session}",
            "label": usa_labels.get(usa_session, f"USA {usa_session}"),
            "range": _usa_session_time_range_label(usa_session) or "정규 거래시간 외",
            "date": usa_date,
        }

        snapshots = {"KOR": kor_snapshot, "USA": usa_snapshot}

        # Session status is operational information, not an order route.
        # Always publish both exchanges so AUTO DUAL restarts are unambiguous.
        suppress_kor_session_notice = False
        suppress_usa_session_notice = False

        notice_state = LIVE_CONFIG.get("_MARKET_SESSION_NOTICE_STATE")
        if not isinstance(notice_state, dict):
            notice_state = {}
        # Retire legacy per-channel worksheet retry state from older versions.
        # Session lifecycle notices are file-log-only.
        attempts = {}
        partial_transitions = {}

        clock_line = (
            f"• 감지 시각: {now_kst.strftime('%Y-%m-%d %H:%M:%S')} KST"
        )
        # Display the same worksheet-backed order windows used by the final
        # order gate. Exchange session labels above remain independent.
        trade_windows = get_trade_allowed_windows(LIVE_CONFIG)

        for market in ("KOR", "USA"):
            current = snapshots[market]
            trade_window = trade_windows.get(market, {})
            trade_window_label = str(
                trade_window.get("label") or "워크시트 시간표 확인 불가"
            )
            buy_window_active = is_trade_time_allowed(
                market, now_kst, LIVE_CONFIG, side="BUY"
            )
            sell_window_active = is_trade_time_allowed(
                market, now_kst, LIVE_CONFIG, side="SELL"
            )
            if buy_window_active:
                order_phase_label = "매수·매도 허용"
            elif sell_window_active:
                order_phase_label = "청산 전용 (신규 매수 차단)"
            else:
                order_phase_label = "허용 시간 외"
            liquidation_label = str(
                trade_window.get("liquidation_label") or "CLOSE+10분"
            )
            order_window_lines = [
                f"• 주문 허용 시간(SETTING): {trade_window_label}",
                f"• 청산 전용 시간(SETTING): {liquidation_label}",
                f"• 현재 시각의 주문 시간창 구분: {order_phase_label}",
            ]

            # Advance the hidden observer state for the non-selected market.
            if (
                (market == "KOR" and suppress_kor_session_notice)
                or (market == "USA" and suppress_usa_session_notice)
            ):
                notice_state[market] = current
                continue

            previous = notice_state.get(market)
            current_session = str(current.get("session") or "CLOSED").upper()
            current_key = str(current.get("session_key") or "")

            # Migrate a running legacy DAY notice key without false END/START messages.
            if (
                market == "USA"
                and current_session == "DAY"
                and isinstance(previous, dict)
                and str(previous.get("session") or "").upper() == "DAY"
            ):
                _expected_day_date = _usa_trade_date_for_session(now_ny, "DAY")
                _legacy_day_date = str(previous.get("date") or "").strip()
                if _legacy_day_date == now_kst.strftime("%Y-%m-%d"):
                    previous = dict(previous)
                    previous["date"] = _expected_day_date
                    previous["session_key"] = f"USA:{_expected_day_date}:DAY"
                    notice_state[market] = previous

            # If the server starts inside a session, send one ACTIVE message.
            if previous is None:
                if current_session == "CLOSED":
                    notice_state[market] = current
                    continue
                message_parts = [
                    (
                        "ACTIVE",
                        "\n".join([
                            f"🔵 [{market}] [SESSION] ACTIVE — "
                            f"{current.get('label')} 진행 중 (서버 시작 시 감지)",
                            f"• 세션 시간: {current.get('range')}",
                            *order_window_lines,
                            clock_line,
                        ]),
                    )
                ]
            else:
                previous_session = str(previous.get("session") or "CLOSED").upper()
                previous_key = str(previous.get("session_key") or "")
                if previous_session == current_session and previous_key == current_key:
                    continue
                if previous_session == "CLOSED" and current_session == "CLOSED":
                    notice_state[market] = current
                    continue

                message_parts = []

                # END and START are intentionally separate Telegram messages.
                if previous_session != "CLOSED":
                    message_parts.append((
                        "END",
                        "\n".join([
                            f"🔵 [{market}] [SESSION] END — "
                            f"{previous.get('label') or previous_session} 종료",
                            f"• 세션 시간: {previous.get('range') or '시간 정보 없음'}",
                            *order_window_lines,
                            clock_line,
                        ]),
                    ))

                if current_session != "CLOSED":
                    start_lines = [
                        f"🔵 [{market}] [SESSION] START — "
                        f"{current.get('label') or current_session} 시작",
                        f"• 세션 시간: {current.get('range') or '시간 정보 없음'}",
                    ]
                    start_lines.extend(order_window_lines)
                    if market == "USA" and current_session == "PREMARKET":
                        start_lines.append(f"• Snowball 버전: {VERSION}")
                    start_lines.append(clock_line)
                    message_parts.append(("START", "\n".join(start_lines)))

                if not message_parts:
                    notice_state[market] = current
                    continue

            # ACTIVE/START/END are operational lifecycle notices, not trade events.
            # Record them once in the dated runtime file log only. TRADING is reserved
            # for confirmed trade rows and the single process-start version banner.
            for part_id, message in message_parts:
                log_to_file(message)
                log_to_file(
                    f"✅ [SESSION NOTICE] {market} {part_id} FILE 기록 완료 "
                    f"| session={current_session} key={current_key}"
                )

            # File logging completes this transition. Clear legacy retry markers so
            # old SHEET failures cannot keep producing 30-second retry warnings.
            notice_state[market] = current
            partial_transitions.clear()
            attempts.clear()
            if market == "KOR" and current_session == "REGULAR":
                LIVE_CONFIG["_KOR_SESSION_NOTICE_KEY"] = current.get("date", "")
            log_to_file(
                f"✅ [SESSION NOTICE] {market} 세션 알림 완료 "
                f"| channels=FILE "
                f"| parts={','.join(sorted(part_id for part_id, _ in message_parts))} "
                f"| session={current_session} key={current_key}"
            )

        LIVE_CONFIG["_MARKET_SESSION_NOTICE_STATE"] = notice_state
        LIVE_CONFIG["_MARKET_SESSION_NOTICE_ATTEMPTS"] = attempts
        LIVE_CONFIG["_MARKET_SESSION_NOTICE_PARTIALS"] = partial_transitions

    except Exception as e:
        log_event_keepalive(
            "MARKET_SESSION_NOTICE_ERROR",
            f"⚠️ [SESSION NOTICE] 경계 감지 실패: {type(e).__name__}: {e}",
            interval_sec=60,
        )

def is_usa_open_warmup_active(now_ny=None) -> bool:
    """USA 개장 가드타임은 10.18.13에서 제거된 상태를 유지한다."""
    return False

def is_kor_open_warmup_active(now_kst=None) -> bool:
    """10.27.05: KOR opening guard removed; normal signal/order processing starts at 09:00."""
    return False

def is_market_opening_warmup_active(mode=None) -> bool:
    """지정 시장의 개장 10분 가드타임 여부를 반환한다."""
    try:
        resolved_mode = str(
            mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
        ).upper().strip()
        if resolved_mode == "USA":
            return is_usa_open_warmup_active()
        if resolved_mode == "KOR":
            return is_kor_open_warmup_active()
    except Exception:
        pass
    return False

def _get_trading_session_label(mode):
    """현재 시장의 세션을 사람이 읽기 쉬운 문자열로 반환."""
    try:
        mode = str(mode or CURRENT_MODE or "KOR").upper()
        if mode == "USA":
            return get_usa_session()
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        hm = now.strftime("%H%M")
        if "0900" <= hm < "1520":
            return "REGULAR"
        if "0830" <= hm < "0900":
            return "PREOPEN"
        if "1520" <= hm < "1530":
            return "CLOSE_AUCTION"
        return "CLOSED"
    except Exception:
        return "UNKNOWN"

def reset_daily_variables(mode=None):
    """Reset daily risk and whipsaw state for one market or both markets."""
    global TODAY_TRADE_COUNT, TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT
    global TODAY_NET_RETURN, TRADING_SHUTDOWN_TODAY, CONSECUTIVE_LOSS_COUNT
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_DICT, TODAY_CUMULATIVE_LOSS_PCT

    target_mode = str(mode or "").upper().strip()
    active_mode = str(
        LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE
    ).upper().strip()
    if target_mode and target_mode not in ("KOR", "USA"):
        log_to_file("⚠️ [DAILY RESET] 잘못된 시장 무시 | mode=" + target_mode)
        return False
    if target_mode and target_mode != active_mode:
        log_to_file(
            "🛡️ [DAILY RESET ISOLATION] " + target_mode
            + " 초기화 요청을 건너뜀 | 활성시장=" + active_mode
            + " | 활성시장 위험 상태 보존"
        )
        return False

    reset_modes = (target_mode,) if target_mode else ("KOR", "USA")
    with STATE_LOCK:
        TODAY_TRADE_COUNT = 0
        TODAY_LOSS_COUNT = 0
        TODAY_TOTAL_LOSS_COUNT = 0
        TODAY_NET_RETURN = 0.0
        TRADING_SHUTDOWN_TODAY = False
        CONSECUTIVE_LOSS_COUNT = 0
        STOP_LOSS_IN_PROGRESS = False
        STOP_LOSS_COOLDOWN_DICT = {}
        TODAY_CUMULATIVE_LOSS_PCT = 0.0
        for _mode in reset_modes:
            REENTRY_WAIT_STATE[_mode] = {
                "active": False, "blocked_direction": "", "ticker": "", "reason": ""
            }

        whipsaw_states = LIVE_CONFIG.get("_EMA520_WHIPSAW_GUARD_STATE") or {}
        for _mode in reset_modes:
            whipsaw_states = remove_market_state_bucket(whipsaw_states, _mode)
        LIVE_CONFIG["_EMA520_WHIPSAW_GUARD_STATE"] = whipsaw_states

        pending_map = LIVE_CONFIG.get("EMA520_WHIPSAW_LIQUIDATION_PENDING") or {}
        pending_remains = bool(pending_map)
        LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK"] = pending_remains
        if pending_remains:
            LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK_REASON"] = "EMA520_WHIPSAW_LIQUIDATION_PENDING"
        else:
            LIVE_CONFIG.pop("EMA520_WHIPSAW_BUY_BLOCK_REASON", None)

    suffix = " | market=" + (target_mode or "ALL")
    log_to_all(
        COL_SUMM,
        "🔄 [SYSTEM] 일일 매매 누적 데이터·리스크·EMA 휩소 카운터/중단 상태 초기화"
        + suffix
    )
    save_daily_risk_state(mode=target_mode or None, reason="DAILY_RESET")
    return True

def arm_reentry_wait(mode: str, blocked_direction: str, ticker: str = "", reason: str = "SELL"):
    """전량 매도 후 동일 방향 자동 재진입을 잠근다."""
    mode = str(mode or "").upper().strip()
    direction = _ai_norm_direction(blocked_direction)
    if mode not in ("KOR", "USA") or direction not in ("BULLISH", "BEARISH"):
        return
    REENTRY_WAIT_STATE[mode] = {
        "active": True,
        "blocked_direction": direction,
        "ticker": str(ticker or "").upper().strip(),
        "reason": str(reason or "SELL"),
    }
    log_to_file(
        f"🛡️ [REENTRY WAIT] {mode} 매도 후 동일 방향 재진입 잠금 "
        f"| blocked={direction} | ticker={ticker or '-'} | reason={reason}"
    )
    save_daily_risk_state(mode=mode, reason="REENTRY_WAIT")

def clear_reentry_wait(mode: str, reason: str = "NEW_SIGNAL"):
    """새로운 반대방향 확정 신호가 나오면 재진입 잠금을 해제한다."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return
    if not (REENTRY_WAIT_STATE.get(mode) or {}).get("active"):
        return
    REENTRY_WAIT_STATE[mode] = {
        "active": False, "blocked_direction": "", "ticker": "", "reason": ""
    }
    log_to_file(
        f"🔓 [REENTRY ARM] {mode} 새로운 방향 확정 → 재진입 잠금 해제 | reason={reason}"
    )
    save_daily_risk_state(mode=mode, reason="REENTRY_RELEASE")

def record_full_sell_pnl(ticker, avg_p=0.0, cur_p=0.0, ret_pct=None, source="SELL") -> bool:
    """실제 체결가격/평균매입가만으로 전량 매도 손익을 기록하고 Equity 손실한도를 갱신한다."""
    global CONSECUTIVE_LOSS_COUNT, TRADING_SHUTDOWN_TODAY
    global TODAY_CUMULATIVE_LOSS_PCT, TODAY_NET_RETURN, TODAY_LOSS_COUNT
    ticker=str(ticker or "").upper().strip()
    avg_p=float(avg_p or 0)
    r=get_current_order_result()
    actual_ticker=str(r.get("ticker") or "").upper().strip()
    actual_side=str(r.get("side") or "").upper().strip()
    fill=float(r.get("avg_fill_price",0) or 0) if actual_ticker==ticker and actual_side=="SELL" else 0.0
    full=bool(r.get("fully_filled",False)) if actual_ticker==ticker and actual_side=="SELL" else False
    if fill<=0 or avg_p<=0:
        log_to_file(f"⚠️ [PNL_UNAVAILABLE] {ticker} {source} 실제 체결가격/평균매입가 확인 불가 → 추정손익 계산 안 함")
        try: update_daily_equity_risk(mode=("USA" if ticker in (USA_LEV,USA_INV) else "KOR"),force=True,reason="TRADE")
        except Exception: pass
        return TRADING_SHUTDOWN_TODAY
    ret=((fill-avg_p)/avg_p)*100.0
    if full:
        with STATE_LOCK:
            TODAY_NET_RETURN += ret
            if ret>=0: CONSECUTIVE_LOSS_COUNT=0
            else: CONSECUTIVE_LOSS_COUNT+=1; TODAY_LOSS_COUNT+=1
            log_to_file(f"📊 [{source}] {ticker} 실제 체결손익 {ret:+.2f}% | 체결가={fill:.4f} 평단={avg_p:.4f} | 연속손실={CONSECUTIVE_LOSS_COUNT}")
    mode="USA" if ticker in (USA_LEV,USA_INV) else "KOR"
    save_daily_risk_state(mode=mode, reason="FULL_SELL_PNL")
    equity=update_daily_equity_risk(mode=mode,force=True,reason="TRADE")
    return bool(equity.get("shutdown",TRADING_SHUTDOWN_TODAY))

def _reset_engine_session_for_mode(mode: str, reason: str):
    """해당 시장만 주기적으로 NEUTRAL 리셋하고 다른 시장 저장상태는 유지한다."""
    mode = str(mode or "KOR").upper().strip()
    if mode not in ("KOR", "USA"):
        return

    LIVE_CONFIG["_ENGINE_RESET_DATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_ENGINE_RESET_DATE"), mode, _session_date(mode)
    )
    _clear_directional_display_memory(mode)

    LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
    LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = "NEUTRAL"
    LIVE_CONFIG["_PRIMARY_TREND_STATE"] = remove_market_state_bucket(
        LIVE_CONFIG.get("_PRIMARY_TREND_STATE"), mode
    )
    LIVE_CONFIG["AI_TREND_DIRECTION"] = "NEUTRAL"
    _set_ai_final_direction("NEUTRAL")
    LIVE_CONFIG["PENDING_SIGNAL"] = None
    LIVE_CONFIG["PENDING_COUNT"] = 0
    LIVE_CONFIG["PENDING_BAR_KEY"] = None
    LIVE_CONFIG["ST_FLIP_TS"] = 0.0
    LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = None
    LIVE_CONFIG["_LAST_FLAT_FILL"] = None
    LIVE_CONFIG["_STATE_RESTORED"] = False
    LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
    LIVE_CONFIG["_STATE_RESTORED_SESSION_DATE"] = ""
    LIVE_CONFIG["_STATE_RESTORED_TS"] = 0.0

    LIVE_CONFIG["_FINAL_DIRECTION_EVENT_STATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE"), mode, {}
    )
    LIVE_CONFIG["_CLOSE_CHANGE_ANCHOR_STATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_CLOSE_CHANGE_ANCHOR_STATE"),
        mode,
        {
            "price": None, "bar_key": "", "direction": "NEUTRAL",
            "session_date": _session_date(mode),
        },
    )
    LIVE_CONFIG["_PRICE_PATTERN_STATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_PRICE_PATTERN_STATE"),
        mode,
        {
            "candidate": None, "extreme_price": None, "candidate_bar": None,
            "watch_bars": 0, "last_bar_key": None, "direction": "NEUTRAL",
            "bias_direction": None, "bias_count": 0,
            "rapid_direction": None, "rapid_count": 0, "rapid_candidate": None,
        },
    )
    LIVE_CONFIG["_MAJOR_SWING_3M_STATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_MAJOR_SWING_3M_STATE"),
        mode,
        {
            "direction": "NEUTRAL", "last_bar_key": None, "last_confirmed_key": None,
            "session_date": "", "bars": {}, "structure_high_label": None,
            "structure_low_label": None, "structure_pending_direction": "",
            "structure_pending_break_level": None,
            "structure_pending_extreme_price": None,
            "structure_pending_confirm_i": -1, "structure_pending_key": "",
            "structure_break_key": None,
        },
    )
    LIVE_CONFIG["_MA10_DIRECTION_STATE"] = set_market_state_bucket(
        LIVE_CONFIG.get("_EMA520_CROSS_STATE"),
        mode,
        {
            "session_date": _session_date(mode), "direction": "NEUTRAL",
            "pending_direction": "", "pending_count": 0, "last_bar_key": "",
            "last_signal_bar_key": "", "last_trigger": "EMA520_SESSION_RESET",
        },
    )

    if mode == "USA":
        LIVE_CONFIG["_USA_FIXED_TREND_STATE"] = {}
        LIVE_CONFIG["_USA_ST_CANDIDATE"] = None
        LIVE_CONFIG["_USA_ST_CANDIDATE_BAR"] = None
        LIVE_CONFIG["_USA_ST_CANDIDATE_COUNT"] = 0
    if mode == "KOR":
        LIVE_CONFIG["_KOR_ST_CANDIDATE"] = None
        LIVE_CONFIG["_KOR_ST_CANDIDATE_BAR"] = None
        LIVE_CONFIG["_KOR_ST_CANDIDATE_COUNT"] = 0

    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
    LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
    LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
    LIVE_CONFIG["_ENGINE_SESSION"] = f"{mode}:{_session_date(mode)}"
    REENTRY_WAIT_STATE[mode] = {
        "active": False, "blocked_direction": "", "ticker": "", "reason": ""
    }

    try:
        save_engine_state(preserve_last_direction=False)
    except Exception:
        pass

    log_to_all(
        COL_SUMM,
        f"🔄 [SESSION] {mode} 장 초기화 ({reason}) → NEUTRAL | {_session_date(mode)}",
    )

def _run_in_market_runtime_mode(mode: str, callback):
    """Run a market reset/save without leaking shared scalar state to the other market."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return None
    active_mode = str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper().strip()
    if active_mode == mode:
        return callback()
    missing = object()
    snapshot = {key: LIVE_CONFIG.get(key, missing) for key in _MARKET_RUNTIME_SHARED_KEYS}
    LIVE_CONFIG["CURRENT_MODE"] = mode
    try:
        return callback()
    finally:
        for key, value in snapshot.items():
            if value is missing:
                LIVE_CONFIG.pop(key, None)
            else:
                LIVE_CONFIG[key] = value

def reset_engine_session(mode: str, reason: str):
    """Reset only the requested market and restore the currently active market runtime."""
    mode = str(mode or "KOR").upper().strip()
    if mode not in ("KOR", "USA"):
        return
    return _run_in_market_runtime_mode(
        mode,
        lambda: _reset_engine_session_for_mode(mode, reason),
    )

def reset_market_signal_state(mode: str, reason: str = "manual", notify: bool = True):
    """시장별 신호/보호 상태를 초기화한다. 다른 시장의 현재 상태는 복원한다."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return

    current_mode = str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper()
    snapshot = {}
    keys = (
        "CURRENT_MODE", "TREND_DIRECTION", "FINAL_SIGNAL_DIRECTION", "AI_TREND_DIRECTION", "AI_FINAL_DIRECTION",
        "PENDING_SIGNAL", "PENDING_COUNT", "PENDING_BAR_KEY", "ST_FLIP_TS",
        "LAST_CONFIRMED_SIGNAL", "_STATE_RESTORED", "_STATE_RESTORED_DIRECTION",
        "_STATE_RESTORED_SESSION_DATE", "_STATE_RESTORED_TS",
        "_LAST_FLAT_FILL", "_LAST_OBS_DECISION", "MARKET_CLOSE_DONE",
        "MARKET_CLOSE_NOTIFIED", "MARKET_CLOSE_IN_PROGRESS", "_ENGINE_SESSION",
    )
    for key in keys:
        if key in LIVE_CONFIG:
            snapshot[key] = LIVE_CONFIG[key]

    try:
        # reset_engine_session()은 저장할 시장을 CURRENT_MODE 기준으로 결정하므로
        # 대상 시장을 잠시 지정한 뒤 저장하고, 현재 시장 메모리는 즉시 복원한다.
        LIVE_CONFIG["CURRENT_MODE"] = mode
        reset_engine_session(mode, reason)

        # 10.01.01: /reset KOR|USA도 세션별 BUY SIGNAL 기준을 초기화한다.
        # 이미 전송된 BUY SIGNAL의 세션별 기록은 모두 제거하여
        # 다음 Quant 판정에서 현재 방향을 첫 신호로 다시 알릴 수 있게 한다.
        signal_notices = LIVE_CONFIG.get("_LAST_BUY_SIGNAL_NOTICE") or {}
        signal_notices = dict(signal_notices)
        prefix = f"{mode}:"
        for _key in list(signal_notices.keys()):
            if str(_key).startswith(prefix):
                signal_notices.pop(_key, None)
        LIVE_CONFIG["_LAST_BUY_SIGNAL_NOTICE"] = signal_notices

        if mode == "KOR":
            REENTRY_WAIT_STATE["KOR"] = {
                "active": False, "blocked_direction": "", "ticker": "", "reason": ""
            }
            LIVE_CONFIG["KOR_BEARISH_PROTECT_BROKEN"] = False
            save_engine_state()
        elif mode == "USA":
            REENTRY_WAIT_STATE["USA"] = {
                "active": False, "blocked_direction": "", "ticker": "", "reason": ""
            }
            LIVE_CONFIG["_USA_ST_CANDIDATE"] = None
            LIVE_CONFIG["_USA_ST_CANDIDATE_BAR"] = None
            LIVE_CONFIG["_USA_ST_CANDIDATE_COUNT"] = 0
            save_engine_state()
    finally:
        if current_mode != mode:
            for key, value in snapshot.items():
                LIVE_CONFIG[key] = value

    log_to_file(f"🔄 [RESET {mode}] {reason} → 신호/보호/타이밍 상태 초기화")
    if notify:
        send_telegram_message(
            f"🔄 /reset {mode.lower()} 완료\n\n"
            f"• {mode} 신호 방향: NEUTRAL\n"
            f"• {mode} 대기 신호: 초기화\n"
            f"• {mode} 가격패턴 후보: 초기화\n"
            f"• {mode} 보호/타이밍 상태: 초기화\n"
            "• 현재 시장의 메모리 상태: 유지\n"
            "• 당일 리스크 상태: 기존 값 유지"
        )

def maybe_rollover_engine_session(mode: str):
    """Reset daily risk once per market session; preserve the same-day snapshot on restart."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return False

    if mode == "KOR":
        now = _as_kst_datetime()
        if now.hour < 8 or (now.hour == 8 and now.minute < 30):
            return False
    else:
        now_kst = _as_kst_datetime()
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        day_end_hm = "1700" if bool(now_ny.dst()) else "1800"
        if now_kst.strftime("%H%M") < day_end_hm:
            return False

    today = _session_date(mode)
    key = f"{mode}:{today}"
    active_mode = str(
        LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE
    ).upper().strip()
    risk_state_error = bool(LIVE_CONFIG.get("DAILY_RISK_STATE_RESTORE_ERROR"))
    risk_snapshot_current = (
        False if risk_state_error else has_current_daily_risk_state(mode)
    )

    try:
        state = _load_engine_state_document()
        saved = (state.get("sessions") or {}).get(mode) or {}
    except Exception:
        saved = {}

    saved_date = str(saved.get("session_date") or "").strip()
    saved_sess = str(saved.get("ENGINE_SESSION") or "").strip()
    saved_reset_date = str(
        saved.get("ENGINE_RESET_DATE") or saved_date or today
    ).strip() or today

    reset_dates = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
    LIVE_CONFIG["_ENGINE_RESET_DATE"] = set_market_state_bucket(
        reset_dates, mode, saved_reset_date
    )

    def _sync_current_market_session_key():
        LIVE_CONFIG["_ENGINE_SESSION"] = key

    def _mark_current_market_session():
        LIVE_CONFIG["_ENGINE_SESSION"] = key
        LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
        LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
        LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False

    def _save_engine_marker():
        save_engine_state()

    reset_age_days = _engine_reset_age_days(mode, saved_reset_date, today)
    reset_due = _engine_reset_interval_due(mode, saved_reset_date, today)

    # A damaged risk snapshot must never be followed by an automatic daily reset
    # that would clear the in-memory fail-closed shutdown latch.
    if risk_state_error:
        _run_in_market_runtime_mode(mode, _mark_current_market_session)
        _run_in_market_runtime_mode(mode, _save_engine_marker)
        log_to_file(
            f"🛑 [DAILY RISK KEEP] {mode} 저장상태 오류 — 당일 위험상태 초기화 보류 "
            "| 신규 자동진입 차단 유지"
        )
        return False

    # Normal same-session path. The daily risk state is not reset a second time
    # merely because the process was restarted and its local loop flags restarted.
    if saved_date == today or saved_sess == key:
        if reset_due:
            reset_engine_session(
                mode,
                f"2일 경과 주기 초기화 | 마지막 초기화={saved_reset_date} | 현재={today}",
            )
            log_to_all(
                COL_SUMM,
                f"🔄 [ENGINE RESET] {mode} 방향/EMA/구조 상태 2일 주기 초기화 "
                f"| 마지막 초기화={saved_reset_date} | 현재={today}",
            )
            if active_mode == mode and risk_snapshot_current:
                restore_daily_risk_state(mode)
        else:
            _run_in_market_runtime_mode(mode, _sync_current_market_session_key)

        if active_mode == mode:
            save_daily_risk_state(
                mode=mode,
                reason="SAME_SESSION_RESUME" if risk_snapshot_current else "SAME_SESSION_MIGRATION",
            )
        _run_in_market_runtime_mode(mode, _save_engine_marker)
        return False

    # The dedicated daily-risk file may have been written just before a process
    # stopped, while trading_state.json still carries yesterday's engine marker.
    # In that case trust the same-day risk snapshot and only advance the marker.
    if risk_snapshot_current:
        _run_in_market_runtime_mode(mode, _mark_current_market_session)
        if reset_due:
            reset_engine_session(
                mode,
                f"2일 경과 주기 초기화 | 마지막 초기화={saved_reset_date} | 현재={today}",
            )
            log_to_all(
                COL_SUMM,
                f"🔄 [ENGINE RESET] {mode} 방향/EMA/구조 상태 2일 주기 초기화 "
                f"| 마지막 초기화={saved_reset_date} | 현재={today}",
            )
            if active_mode == mode:
                restore_daily_risk_state(mode)
        else:
            log_to_file(
                f"🛡️ [DAILY RISK KEEP] {mode} {today} 동일 세션 저장상태 확인 "
                "→ 재시작 중복 초기화 생략"
            )
        if active_mode == mode:
            save_daily_risk_state(mode=mode, reason="RESTART_RECOVERY")
        _run_in_market_runtime_mode(mode, _save_engine_marker)
        return False

    equity_maps = (
        "DAILY_EQUITY_BASELINE", "DAILY_EQUITY_CURRENT",
        "DAILY_EQUITY_LOSS_PCT", "DAILY_EQUITY_SESSION",
        "DAILY_EQUITY_LAST_SAMPLE_TS",
        "DAILY_EQUITY_BASELINE_REASON", "DAILY_EQUITY_BASELINE_TS",
        "_LAST_EQUITY_LOG_PCT",
    )
    for config_key in equity_maps:
        LIVE_CONFIG[config_key] = remove_market_state_bucket(
            LIVE_CONFIG.get(config_key), mode
        )

    _run_in_market_runtime_mode(mode, _mark_current_market_session)

    if reset_due:
        reset_engine_session(
            mode,
            f"2일 경과 주기 초기화 | 마지막 초기화={saved_reset_date} | 현재={today}",
        )
        log_to_all(
            COL_SUMM,
            f"🔄 [ENGINE RESET] {mode} 방향/EMA/구조 상태 2일 주기 초기화 "
            f"| 마지막 초기화={saved_reset_date} | 현재={today}",
        )
    else:
        age_text = (
            f"{reset_age_days}일 경과"
            if reset_age_days is not None else "초기화 기준일 확인 불가"
        )
        log_to_all(
            COL_SUMM,
            f"🧩 [ENGINE STATE KEEP] {mode} 이전 거래일 방향/EMA/구조 데이터 유지 "
            f"| {age_text} | 2일 경과 시 초기화",
        )

    reset_done = reset_daily_variables(mode=mode)
    if reset_done and active_mode == mode:
        save_daily_risk_state(mode=mode, reason="SESSION_ROLLOVER")
    _run_in_market_runtime_mode(mode, _save_engine_marker)
    return bool(reset_done)

def ensure_session_equity_baseline():
    """
    정규장 시작 기준 Equity를 시장별로 1회만 캡처한다.

    KOR:
      - 정규장 09:00 직전/직후 캡처
      - 서버가 늦게 시작한 경우 09:02 이후 첫 실행 시 현재 Equity를
        늦은 시작 기준으로 1회 캡처한다.
    USA:
      - 뉴욕시간 09:30 정규장 직전/직후 캡처
      - 서버가 늦게 시작한 경우 09:32 이후 첫 실행 시 현재 Equity를
        늦은 시작 기준으로 1회 캡처한다.

    ★ 절대 장중 재시작 때 기존 기준값을 다시 캡처하지 않는다.
    """
    # AUTO OFF keeps account/equity monitoring disconnected from KIS.
    if is_observation_mode():
        return False
    try:
        kor_now = _as_kst_datetime()
        kor_session = f"KOR:{_session_date('KOR')}"
        kor_baseline = float(
            (LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get("KOR", 0) or 0
        )
        kor_saved_session = str(
            (LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}).get("KOR", "") or ""
        )

        if (str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper() == "KOR"
                and kor_baseline <= 0 and kor_saved_session != kor_session):
            kor_sec = (
                kor_now.hour * 3600
                + kor_now.minute * 60
                + kor_now.second
            )
            open_sec = 9 * 3600
            capture_start = 8 * 3600 + 59 * 60 + 30
            kor_close_sec = 15 * 3600 + 30 * 60

            # If the open-time query was throttled, continue trying (with retry cooldown)
            # during regular hours and label a delayed successful capture honestly.
            if capture_start <= kor_sec <= kor_close_sec:
                reason = (
                    "KOR_OPEN_SESSION"
                    if kor_sec <= open_sec + 120
                    else "KOR_LATE_START"
                )
                capture_daily_equity_baseline(
                    "KOR",
                    force=True,
                    reason=reason,
                )

        usa_now_kst = _as_kst_datetime()
        usa_now_ny = usa_now_kst.astimezone(ZoneInfo("America/New_York"))
        usa_session = f"USA:{_session_date('USA')}"
        usa_baseline = float(
            (LIVE_CONFIG.get("DAILY_EQUITY_BASELINE") or {}).get("USA", 0) or 0
        )
        usa_saved_session = str(
            (LIVE_CONFIG.get("DAILY_EQUITY_SESSION") or {}).get("USA", "") or ""
        )

        if (str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper() == "USA"
                and usa_baseline <= 0 and usa_saved_session != usa_session):
            usa_open_kst, usa_close_kst = _usa_regular_session_bounds_kst(usa_now_kst)
            capture_start_kst = usa_open_kst - timedelta(seconds=30)

            # The regular-session baseline window is compared in KST.
            if capture_start_kst <= usa_now_kst <= usa_close_kst:
                reason = (
                    "USA_OPEN_SESSION"
                    if usa_now_kst <= usa_open_kst + timedelta(seconds=120)
                    else "USA_LATE_START"
                )
                capture_daily_equity_baseline(
                    "USA",
                    force=True,
                    reason=reason,
                )

    except Exception as e:
        log_to_file(f"⚠️ [EQUITY BASELINE] 세션 시작 기준 캡처 예외: {e}")

def _previous_usa_trading_date_for_kis_day(kst_day):
    """KIS DAY 구간은 직전 미국 거래일 데이터에 속한다.

    예: 월요일 KST DAY는 직전 금요일 미국 거래일을 이어받고,
    월요일 NY PREMARKET(한국 저녁)부터 월요일 새 거래일을 시작한다.
    주말과 USA_HOLIDAYS는 직전 거래일 탐색에서 건너뛴다.
    """
    try:
        if isinstance(kst_day, datetime):
            candidate = kst_day.date()
        elif hasattr(kst_day, "weekday") and hasattr(kst_day, "isoformat"):
            candidate = kst_day
        else:
            candidate = datetime.strptime(str(kst_day)[:10], "%Y-%m-%d").date()
        candidate = candidate - timedelta(days=1)
        holidays = {str(item).strip() for item in USA_HOLIDAYS}
        for _ in range(370):
            if candidate.weekday() < 5 and candidate.isoformat() not in holidays:
                return candidate
            candidate -= timedelta(days=1)
    except Exception:
        pass
    try:
        if isinstance(kst_day, datetime):
            fallback_day = kst_day.date()
        elif hasattr(kst_day, "weekday") and hasattr(kst_day, "isoformat"):
            fallback_day = kst_day
        else:
            fallback_day = datetime.strptime(str(kst_day)[:10], "%Y-%m-%d").date()
        return fallback_day - timedelta(days=1)
    except Exception:
        return datetime.now(ZoneInfo("Asia/Seoul")).date() - timedelta(days=1)

def _usa_trade_date_for_session(now_ny=None, session=None) -> str:
    """Return the shared KST/NY cycle key for the KIS daytime/overnight USA schedule."""
    try:
        now_kst = _as_kst_datetime(now_ny)
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        session = str(session or get_usa_session(now_kst)).upper().strip()
        if session == "DAY":
            # NY 21:00 starts the next U.S. trade date; this is the current KST date.
            return now_kst.date().isoformat()
        if session == "GAP":
            # Sunday NY 20:00 is the pre-open gap for Monday; weekday 20:00
            # is the post-AFTER gap for the current New York trade date.
            if now_ny.weekday() == 6:
                return now_kst.date().isoformat()
            return now_ny.date().isoformat()
        if session in {"REGULAR", "AFTER"} and now_kst.hour < 10:
            # After KST midnight, regular/after bars belong to the prior KST cycle.
            return (now_kst.date() - timedelta(days=1)).isoformat()
        return now_ny.date().isoformat()
    except Exception:
        return _as_kst_datetime().strftime("%Y-%m-%d")

def _session_date(mode: str) -> str:
    """Return the market-cycle date; USA uses NY exchange date derived from KST."""
    mode = str(mode or "").upper()
    now_kst = _as_kst_datetime()
    if mode == "USA":
        return _usa_trade_date_for_session(now_kst, get_usa_session(now_kst))
    return now_kst.strftime("%Y-%m-%d")

def _engine_reset_age_days(mode: str, reset_date: str, today: str = None):
    """Return calendar dates since a market's last full engine reset, or None if unknown."""
    try:
        reset_date = str(reset_date or "").strip()[:10]
        today = str(today or _session_date(mode) or "").strip()[:10]
        if not reset_date or not today:
            return None
        reset_day = datetime.strptime(reset_date, "%Y-%m-%d").date()
        current_day = datetime.strptime(today, "%Y-%m-%d").date()
        return max(0, (current_day - reset_day).days)
    except (TypeError, ValueError, OverflowError):
        return None

def _engine_reset_interval_due(mode: str, reset_date: str, today: str = None) -> bool:
    """A market's signal/EMA/structure state is fully reset every two calendar dates."""
    age_days = _engine_reset_age_days(mode, reset_date, today)
    return bool(
        age_days is not None
        and age_days >= ENGINE_SESSION_RESET_INTERVAL_DAYS
    )

def _session_date_for_timestamp(mode: str, when_kst: datetime) -> str:
    """Calculate the KOR/USA trading-cycle key for a supplied KST timestamp."""
    try:
        kst = ZoneInfo("Asia/Seoul")
        ny = ZoneInfo("America/New_York")
        if when_kst.tzinfo is None:
            when_kst = when_kst.replace(tzinfo=kst)
        else:
            when_kst = when_kst.astimezone(kst)
        if str(mode or "").upper().strip() == "USA":
            when_ny = when_kst.astimezone(ny)
            return _usa_trade_date_for_session(
                when_ny, get_usa_session(when_kst)
            )
        return when_kst.strftime("%Y-%m-%d")
    except Exception:
        return when_kst.strftime("%Y-%m-%d")

def resolve_session_mode():
    """Explicit KOR/USA selects one market; AUTO may run the dual-market workers."""
    # /mode kor|usa로 지정한 수동 모드를 최우선으로 사용한다.
    # Google Sheet 동기화가 CURRENT_MODE를 덮어써도 수동 명령이 유지되도록 한다.
    manual_override = str(LIVE_CONFIG.get("MANUAL_MODE_OVERRIDE") or "").strip().upper()
    if manual_override in ("KOR", "USA", "NONE"):
        return manual_override, manual_override

    raw = str(
        LIVE_CONFIG.get("RAW_CURRENT_MODE")
        or LIVE_CONFIG.get("MarketType")
        or "AUTO"
    ).strip().upper()
    if raw == "WAIT":
        raw = "NONE"
    if raw in ("TREND", "SIDEWAYS", "", "AUTO"):
        raw = "AUTO"
    if raw in ("KOR", "USA", "NONE"):
        return raw, raw

    now_kst = _as_kst_datetime()

    # 11.26.14: DUAL AUTO routing applies only when CURRENT_MODE=AUTO.
    # Explicit KOR/USA selections return above and never fall through to AUTO.
    if bool(LIVE_CONFIG.get("DUAL_MARKET_MONITOR_ENABLED", True)):
        usa_session = get_usa_session(now_kst)
        primary_mode = resolve_dual_market_auto_mode(usa_session)
        LIVE_CONFIG["_DUAL_MARKET_ACTIVE_USA"] = primary_mode == "USA"
        return "AUTO", primary_mode

    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    kst_wd = now_kst.weekday()
    kst_t = now_kst.strftime("%H%M")
    # 9.30.12: KOR AUTO 전환 시간은 KST 07:00~15:30.
    # 10.09.08: KOR 휴장일에는 USA가 거래일인 경우 USA 표시/엔진으로 전환한다.
    # 두 시장 모두 휴장이면 기존 적용 상태를 유지하며 임의로 다른 시장을 선택하지 않는다.
    if kst_wd < 5 and "0700" <= kst_t < "1530":
        kor_open, kor_reason = is_trading_day(mode="KOR")
        if kor_open:
            return "AUTO", "KOR"

        usa_open, usa_reason = is_trading_day(mode="USA")
        if usa_open:
            log_event_keepalive(
                "AUTO_KOR_HOLIDAY_TO_USA",
                f"🇺🇸 [AUTO] 국장 휴장({kor_reason}) → 미장 표시로 전환"
            )
            return "AUTO", "USA"

        # 미장도 휴장인 날은 현재 적용 중인 시장을 강제로 바꾸지 않는다.
        # CURRENT_RESOLVED_MARKET_TYPE is the engine identifier (EMA20_5M),
        # not the active market. Preserve the currently resolved KOR/USA market on holidays.
        current_resolved = str(
            LIVE_CONFIG.get("CURRENT_MODE")
            or CURRENT_MODE
            or "NONE"
        ).upper().strip()
        if current_resolved in ("KOR", "USA", "NONE"):
            return "AUTO", current_resolved
        return "AUTO", "NONE"

    if get_usa_session(now_kst) in ("DAY", "PREMARKET", "REGULAR", "AFTER", "GAP"):
        return "AUTO", "USA"
    return "AUTO", "NONE"

def update_hybrid_market_mode():
    """시장 모드 자동 전환 (AUTO / KOR / USA / NONE)"""
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV

    try:
        raw_mode, target_mode = resolve_session_mode()

        LIVE_CONFIG["CURRENT_MODE"] = target_mode
        LIVE_CONFIG["RAW_CURRENT_MODE"] = raw_mode

        if target_mode == "USA":
            CURRENT_LEV, CURRENT_INV = USA_LEV, USA_INV
            sync_resolved_engine_display("USA")
        elif target_mode == "KOR":
            CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV
            sync_resolved_engine_display("KOR")

        if target_mode != CURRENT_MODE:
            old_mode = CURRENT_MODE
            CURRENT_MODE = target_mode

            # Keep each market's processed event keys, but require a fresh baseline
            # after switching modes so yesterday/other-market direction cannot leak.
            _final_direction_event_states = LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE") or {}
            if not isinstance(_final_direction_event_states, dict):
                _final_direction_event_states = {}
            _mode_direction_event_state = _final_direction_event_states.get(target_mode)
            _mode_direction_event_state = (
                dict(_mode_direction_event_state)
                if isinstance(_mode_direction_event_state, dict) else {}
            )
            _mode_direction_event_state.update({
                "session_date": str(_session_date(target_mode) or ""),
                "direction": "NEUTRAL",
                "direction_source": "MODE_SWITCH_RESET",
            })
            _final_direction_event_states[target_mode] = _mode_direction_event_state
            LIVE_CONFIG["_FINAL_DIRECTION_EVENT_STATE"] = _final_direction_event_states

            # =====================================================
            # KOR
            # =====================================================
            if target_mode == "KOR":
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["PENDING_SIGNAL"] = None
                LIVE_CONFIG["PENDING_COUNT"] = 0
                LIVE_CONFIG["PENDING_BAR_KEY"] = None
                _set_ai_final_direction("NEUTRAL")
                LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = "NEUTRAL"
                LIVE_CONFIG["LAST_AI_SWITCH_TS"] = 0.0

                msg = (
                    f"🇰🇷 [MODE] {old_mode} → "
                    f"KOR 정규장 (KST 09:00~15:30)"
                )

                log_to_all(COL_SUMM, msg)
                send_telegram_message(msg)

            # =====================================================
            # USA
            # =====================================================
            elif target_mode == "USA":
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["PENDING_SIGNAL"] = None
                LIVE_CONFIG["PENDING_COUNT"] = 0
                LIVE_CONFIG["PENDING_BAR_KEY"] = None
                _set_ai_final_direction("NEUTRAL")
                LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = "NEUTRAL"
                LIVE_CONFIG["LAST_AI_SWITCH_TS"] = 0.0

                usa_session = get_usa_session()
                LIVE_CONFIG["USA_SESSION"] = usa_session
                session_label = {
                    "DAY": "USA KIS 주간거래 (KST 10:00~17:00 DST / 10:00~18:00 ST)",
                    "GAP": "USA 세션 공백 (DST 09:00~10:00 / 주말·휴장일, 주문 중단)",
                    "PREMARKET": f"USA 프리마켓 ({_usa_session_time_range_label('PREMARKET')})",
                    "REGULAR": f"USA 정규장 ({_usa_session_time_range_label('REGULAR')})",
                    "AFTER": f"USA 애프터마켓 ({_usa_session_time_range_label('AFTER')})",
                    "CLOSED": "USA 장외",
                }.get(usa_session, "USA 장외")

                # 9.22.54: USA 전환 로그에서 이전 CURRENT_MODE(KOR)를 붙이지 않는다.
                # 실제로 어떤 미국 세션이 시작/전환되었는지만 표시한다.
                session_label_short = {
                    "DAY": "USA 주간거래",
                    "GAP": "USA 세션 공백",
                    "PREMARKET": "USA 프리마켓",
                    "REGULAR": "USA 정규장",
                    "AFTER": "USA 애프터마켓",
                    "CLOSED": "USA 장외/휴장",
                }.get(usa_session, "USA 장외/휴장")

                session_time_label = _usa_session_time_range_label(usa_session)

                if usa_session == "CLOSED":
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_PENDING"] = ""
                    LIVE_CONFIG["_USA_SESSION_SIGNAL_PENDING"] = ""
                    LIVE_CONFIG["_USA_SESSION_START_REPLAY_DIRECTION"] = ""

                # 11.05.01: Explicit session notices are sent by the independent
                # observer; retain LAST_USA_SESSION for existing signal-continuity logic.
                LIVE_CONFIG["LAST_USA_SESSION"] = usa_session

            # =====================================================
            # NONE
            # =====================================================
            elif target_mode == "NONE":
                sync_resolved_engine_display("NONE")
                msg = (
                    f"☕ [MODE] {old_mode} → "
                    f"NONE (거래시장 없음 | MarketType=NONE)"
                )

                log_to_file(msg)
                log_to_sheet_col(COL_SUMM, msg)

        else:
            # 9.24.06: CURRENT_MODE가 USA로 유지되는 동안에도
            # DAY → PREMARKET → REGULAR → AFTER 세션 전환을 추적한다.
            if target_mode == "USA":
                usa_session = get_usa_session()
                prev_usa_session = str(LIVE_CONFIG.get("LAST_USA_SESSION") or "").upper()
                if usa_session != prev_usa_session:
                    if usa_session == "CLOSED":
                        LIVE_CONFIG["_USA_SESSION_START_REPLAY_PENDING"] = ""
                        LIVE_CONFIG["_USA_SESSION_SIGNAL_PENDING"] = ""
                        LIVE_CONFIG["_USA_SESSION_START_REPLAY_DIRECTION"] = ""

                    # 11.05.01: The independent session observer sends distinct END/START
                    # messages. This state remains for premarket-to-regular status reporting.
                    LIVE_CONFIG["LAST_USA_SESSION"] = usa_session

                    # 10.09.01: PREMARKET→REGULAR 전환 시 현재 Quant 방향/매매 모드를 한 번 보고한다.
                    # 상태 보고 전용이며, 중복 주문이나 신규 신호를 만들지 않는다.
                    if usa_session == "REGULAR" and prev_usa_session == "PREMARKET":
                        current_direction = str(
                            LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
                            or LIVE_CONFIG.get("TREND_DIRECTION")
                            or "NEUTRAL"
                        ).upper().strip()
                        if current_direction not in ("BULLISH", "BEARISH"):
                            current_direction = "NEUTRAL"
                        current_target = (
                            USA_LEV if current_direction == "BULLISH"
                            else USA_INV if current_direction == "BEARISH"
                            else "대기"
                        )
                        try:
                            _soxl = fetch_current_price("SOXL", mode="USA")
                            _soxs = fetch_current_price("SOXS", mode="USA")
                            _price_line = (
                                f"💵 SOXL={float(_soxl):.2f} | SOXS={float(_soxs):.2f}"
                                if _soxl and _soxs and float(_soxl) > 0 and float(_soxs) > 0
                                else "💵 SOXL/SOXS 현재가 조회 실패"
                            )
                        except Exception:
                            _price_line = "💵 SOXL/SOXS 현재가 조회 실패"
                        _auto_status = (
                            "👁️ 관망 모드 — 실제 주문 없음"
                            if is_observation_mode()
                            else "🤖 자동매매 ON — Quant 신호와 기존 시간/리스크 게이트에 따라 처리"
                        )
                        _direction_label = {
                            "BULLISH": "BULLISH (상승)",
                            "BEARISH": "BEARISH (하락)",
                            "NEUTRAL": "NEUTRAL (대기)",
                        }[current_direction]
                        _open_status_msg = (
                            "📊 [REGULAR OPEN STATUS] USA 정규장 진입 상태\n"
                            f"• 현재 Quant 방향: {_direction_label}\n"
                            f"• 대상: {current_target}\n"
                            f"{_price_line}\n"
                            f"• 매매 모드: {_auto_status}\n"
                            "• 상태 보고이며, 이 메시지로 주문하지 않습니다."
                        )
                        log_to_all(COL_SUMM, _open_status_msg)
                        send_telegram_message(_open_status_msg)
                        log_to_file(
                            f"📨 [REGULAR OPEN STATUS] direction={current_direction} "
                            f"target={current_target} observation={is_observation_mode()}"
                        )
                LIVE_CONFIG["USA_SESSION"] = usa_session
            log_mode_keepalive(CURRENT_MODE, raw_mode)

    except Exception as e:
        _mode_error_msg = f"❌ [MODE] update_hybrid_market_mode 오류: {e}"
        log_to_file(_mode_error_msg)
        log_to_sheet_col(COL_SUMM, _mode_error_msg)


def install_market_session_runtime(namespace):
    """Install market_session_runtime functions into the shared server namespace."""
    names = (
        "_usa_regular_session_bounds_kst",
        "is_trading_day",
        "get_usa_session",
        "is_regular_auto_trade_session",
        "_usa_session_time_range_label",
        "notify_market_session_boundaries",
        "is_usa_open_warmup_active",
        "is_kor_open_warmup_active",
        "is_market_opening_warmup_active",
        "_get_trading_session_label",
        "reset_daily_variables",
        "arm_reentry_wait",
        "clear_reentry_wait",
        "record_full_sell_pnl",
        "_reset_engine_session_for_mode",
        "_run_in_market_runtime_mode",
        "reset_engine_session",
        "reset_market_signal_state",
        "maybe_rollover_engine_session",
        "ensure_session_equity_baseline",
        "_previous_usa_trading_date_for_kis_day",
        "_usa_trade_date_for_session",
        "_session_date",
        "_engine_reset_age_days",
        "_engine_reset_interval_due",
        "_session_date_for_timestamp",
        "resolve_session_mode",
        "update_hybrid_market_mode",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
