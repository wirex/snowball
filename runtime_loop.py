"""Main data loop extracted from server.py; installed with server globals."""
from __future__ import annotations

from server_runtime_binding import bind_server_function

def data_thread():
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV, OBSERVATION_MODE
    # 10.06.15: 장전 리포트를 개장 10분 전 1회로 통일하고 /ai와 동일한 실시간 AI 경로를 사용한다.
# 10.06.14: 서버 시작 시 당일 BACKTEST AUDIT 파일을 즉시 생성한다.
    # SIGNAL/SWITCH 이벤트가 아직 없어도 backtest_events_YYYYMMDD.jsonl이 존재하도록
    # BOOT 이벤트 1건을 먼저 기록해 일자별 실전 데이터 수집 여부를 명확히 한다.
    append_backtest_event(
        "BOOT",
        market="SYSTEM",
        engine="MARKET_ROUTED_BY_MODE",
        version=VERSION,
    )
    _boot_msg = f"🚀 [BOOT] Snowball Engine 시작 | VERSION={VERSION}"
    log_to_file(_boot_msg)
    log_to_sheet_col(COL_SUMM, f" {_boot_msg}")
    last_sheet_sync_time = 0
    state_applied_sessions = {}
    # 9.29.26: 서버 재시작 후 첫 유효 Quant 방향(BULLISH/BEARISH)을 1회 알림.
    # 이후 같은 방향 반복 알림은 기존 로직대로 억제한다.
    startup_signal_sent_sessions = {}
    startup_restore_attempt_ts = {}
    # Send exactly one initial direction per process, after EMA direction is confirmed.
    # A successful [매매] alert can serve as this first direction notice.
    startup_direction_notice_sent = False
    startup_direction_notice_last_attempt_ts = 0.0
    engine_process_started_ts = time.time()
    engine_startup_mode = None

    # 10.01.01: BUY SIGNAL은 '시장 세션'을 기준으로 1회씩 새로 시작한다.
    # 서버 재시작 자체는 세션 리셋으로 취급하지 않는다.
    #
    # KOR   : 거래일별 REGULAR
    # USA   : DAY/PREMARKET은 하나의 NONREGULAR 구간으로 묶고,
    #         REGULAR 시작 시 1회 리셋,
    #         AFTER 시작 시 다시 1회 리셋한다.
    #
    # QUANT/레거시 추세엔진 자체의 상태는 건드리지 않는다.
    buy_signal_seen_session = {}
    # SESSION_EMA reads the 1-minute source each minute, but direction advances only on a new completed 5-minute aggregate.
    last_quant_bar_cache_key = ""
    last_quant_result_cache = None
    last_smart_money_flow_quote_poll_ts = 0.0

    while True:
        try:
            now_ts = time.time()

            # 구글 시트 동기화 (60초 주기)
            if now_ts - last_sheet_sync_time > 60:
                try:
                    sync_sheet_settings()
                    last_sheet_sync_time = now_ts
                except Exception as sheet_e:
                    log_to_file(f"⚠️ [DATA_THREAD] 구글 시트 동기화 실패: {sheet_e}")

            # Session boundaries are tracked independently of the currently selected market mode.
            notify_market_session_boundaries()
            update_hybrid_market_mode()
            _, target_mode = resolve_session_mode()

            # =============================================================
            # 휴장일/장외 강제 테스트 모드
            # FORCE_TEST_MARKET=KOR/USA이면 실제 거래일/거래시간과 무관하게
            # 해당 시장 엔진까지 진행시킨다. 단, 주문 실행 여부는
            # OBSERVATION_MODE / BUY_DISABLED 등 기존 안전장치가 결정한다.
            # =============================================================
            force_test_market = str(FORCE_TEST_MARKET or "OFF").strip().upper()
            if force_test_market in ("KOR", "USA"):
                if target_mode != force_test_market:
                    log_event_keepalive(
                        "FORCE_TEST_MODE",
                        f"🧪 [FORCE TEST] {target_mode} → {force_test_market} 강제 실행 | 휴장/장외 테스트"
                    )
                target_mode = force_test_market
                LIVE_CONFIG["FORCE_TEST_MARKET_ACTIVE"] = True
            else:
                LIVE_CONFIG["FORCE_TEST_MARKET_ACTIVE"] = False

            CURRENT_MODE = target_mode
            LIVE_CONFIG["CURRENT_MODE"] = target_mode
            mode = target_mode
            if engine_startup_mode is None and mode in ("KOR", "USA"):
                engine_startup_mode = mode
            if mode == "USA":
                CURRENT_LEV, CURRENT_INV = USA_LEV, USA_INV
            elif mode == "KOR":
                CURRENT_LEV, CURRENT_INV = KOR_LEV, KOR_INV
            sync_resolved_engine_display(mode)

            if mode in ("KOR", "USA"):
                current_session_key = f"{mode}:{_session_date(mode)}"

                if state_applied_sessions.get(mode) != current_session_key:
                    # 저장 파일을 먼저 올린 뒤에만 장 시작 리셋을 판단한다.
                    # 반대로 하면 메모리의 빈 SESSION_OPEN_RESET_KEY 때문에
                    # 장중 재시작마다 확정 신호를 NEUTRAL로 덮어쓴다.
                    maybe_rollover_engine_session(mode)
                    apply_saved_engine_state(mode)
                    state_applied_sessions[mode] = current_session_key

                process_market_session_boundaries(mode)

            # 11.12.05: USA GAP is a Telegram quiet window only. Keep the runtime
            # calculations alive and emit one latest USA direction after DAY resumes.
            try:
                _usa_notice_session = get_usa_session()
                if _usa_notice_session == "GAP":
                    LIVE_CONFIG["_USA_GAP_TELEGRAM_QUIET_ACTIVE"] = True
                elif _usa_notice_session == "DAY" and mode != "USA":
                    _notify_usa_gap_recovery_direction()
            except Exception as _usa_gap_notice_error:
                log_to_file(
                    f"⚠️ [USA GAP RECOVERY] session watcher error: "
                    f"{type(_usa_gap_notice_error).__name__}: {_usa_gap_notice_error}"
                )

            with STATE_LOCK:
                is_running = IS_ENGINE_RUNNING
                is_shutdown = TRADING_SHUTDOWN_TODAY

            if mode == "KOR" and is_kor_open_warmup_active():
                # 개장 직후 10분은 매매/신호 알림을 억제하지만, 09:05 예정된 Local AI 판단은 허용한다.
                log_event_keepalive(
                    "KOR_OPEN_WARMUP_PREMARKET_SKIP",
                    "⏭️ [KOR OPEN WARMUP] 장전 리포트 생략 — KST 09:00부터 방향 판단 및 Local AI 관찰 분석",
                    interval_sec=60,
                )
            try:
                check_pre_market_time()
            except Exception as pre_e:
                log_to_file(
                    f"⚠️ [PREMARKET] 스케줄 예외: {type(pre_e).__name__}: {pre_e}"
                )

            if not is_running or is_shutdown:
                why = "셧다운" if is_shutdown else "엔진 정지"
                log_to_file(f"ℹ️ [LOOP] {why} | {_as_kst_datetime().strftime('%H:%M:%S')}")
                time.sleep(10)
                continue

            force_test_market = str(FORCE_TEST_MARKET or "OFF").strip().upper()
            force_test_active = force_test_market in ("KOR", "USA")

            # 휴장일 / NONE 체크
            if mode in ("KOR", "USA") and not force_test_active:
                is_open, reason = is_trading_day(mode=mode)
                if not is_open:
                    log_event_keepalive(
                        f"{mode}_MARKET_CLOSED",
                        f"🛑 [{mode} 장 휴장] {reason} — 60초마다 재확인",
                        interval_sec=3600
                    )
                    time.sleep(60)
                    continue

            if mode == "NONE":
                time.sleep(10)
                continue

            # 10.27.05: KOR 08:59 삼성전자 예상체결가를 AUTO 상태와 무관하게 저장해 09:00 방향 판단에 사용.
            if mode == "KOR":
                _capture_kor_preopen_gap_snapshot()
            # 11.28.06: Explicit KOR mode collects the overnight futures close,
            # 08:45 F-session futures, and the 08:59 KODEX200 auction gap.
            if mode == "KOR" and not force_test_active:
                _kor_preopen_now = _as_kst_datetime()
                if (
                    _kor_preopen_now.weekday() < 5
                    and dtime(8, 0) <= _kor_preopen_now.time().replace(tzinfo=None) < dtime(9, 0)
                    and _kor_preopen_now.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
                ):
                    _collect_kor_preopen_futures = collect_kor_premarket_futures_snapshot(
                        _kor_preopen_now
                    )
                    if _kor_preopen_now.strftime("%H%M") == "0859":
                        _capture_kor_preopen_gap_snapshot(_kor_preopen_now)
                    _kor_preopen_context = _build_kor_preopen_context(
                        _kor_preopen_now.strftime("%Y-%m-%d")
                    )
                    _kor_preopen_date = _kor_preopen_now.strftime("%Y-%m-%d")
                    _kor_preopen_state = _kor_vwap_state_load()
                    if _kor_preopen_state.get("session_date") != _kor_preopen_date:
                        _kor_preopen_state = kor_vwap_reset_for_session(
                            _kor_preopen_state, _kor_preopen_date
                        )
                    if _kor_preopen_context:
                        if _kor_preopen_state.get("preopen_context") != _kor_preopen_context:
                            _kor_preopen_state["preopen_context"] = dict(_kor_preopen_context)
                            with KOR_VWAP_STATE_LOCK:
                                KOR_VWAP_STATE = _kor_preopen_state
                            _kor_vwap_state_save(force=True)
                        _publish_kor_preopen_direction_context(
                            _kor_preopen_context, _kor_preopen_now
                        )
                    log_event_keepalive(
                        "KOR_MAIN_PREOPEN_MONITOR",
                        f"🕘 [KOR PREOPEN] 장전 컨텍스트 수집 "
                        f"| KST={_kor_preopen_now:%H:%M:%S} "
                        f"| K200F={_kor_preopen_context.get('futures_pct', _kor_preopen_context.get('futures_overnight_pct', 'N/A'))}% "
                        "| 장전 방향 후보 갱신 중 — 09:00 전 신규 주문 및 정규장 VWAP/BOS 계산 없음",
                        interval_sec=60,
                    )

            # 9.25.5: 시장 분석은 USA DAY/PREMARKET/REGULAR/AFTER에서 계속한다.
            # 실제 자동주문은 execute_decision()의 정규장 세션 게이트에서 별도로 차단한다.
            if not force_test_active and not check_market_time():
                now_kst = _as_kst_datetime()
                now_s = now_kst.strftime("%H:%M:%S")
                if mode == "KOR":
                    hm = now_kst.strftime("%H%M")
                    if "1520" <= hm < "1530":
                        log_event_keepalive("KOR_CLOSE_SETTLE", f"🛑 [KOR 마감] now={now_s} | 15:20 청산 구간")
                    elif hm < "0900":
                        log_event_keepalive("KOR_PREOPEN", f"🕘 [KOR 장전] now={now_s} | 09:00부터 MAJOR_SWING_3M 분석")
                    else:
                        log_event_keepalive("KOR_AFTER", f"🛑 [KOR 장마감 후] now={now_s} | 정규장 종료")
                elif mode == "USA":
                    ny_dt = now_kst.astimezone(ZoneInfo("America/New_York"))
                    ny = ny_dt.strftime("%H:%M")
                    if get_usa_session(now_kst) == "REGULAR" and _usa_kst_window(now_kst, "0930", "0940"):
                        log_event_keepalive(
                            "USA_OPEN_WARMUP",
                            f"⏳ [USA OPEN WARMUP] 개장 후 10분 내부 계산 중 | "
                            f"KST={datetime.now(ZoneInfo('Asia/Seoul')).strftime('%H:%M:%S')} | "
                            f"{_usa_ny_kst_time_label(ny_dt)} | "
                            f"Telegram/자동주문은 NY 09:40 / KST 22:40 (서머타임) · 23:40 (표준시)부터",
                            interval_sec=60,
                        )
                    else:
                        log_event_keepalive(
                            "USA_OUTSIDE",
                            f"🛑 [USA 장외] now KST={datetime.now(ZoneInfo('Asia/Seoul')).strftime('%H:%M:%S')} | "
                            f"{_usa_ny_kst_time_label(ny_dt)} | 지원 세션 "
                            f"(DAY/PREMARKET/REGULAR/AFTER) 외 시간"
                        )
                else:
                    log_event_keepalive(f"{mode}_OUTSIDE", f"🛑 [{mode} 장외] now={now_s}")
                time.sleep(10)
                continue
            # 10.13.06: KOR 개장 워밍업 키는 데이터 수집 실패와 무관하게 미리 기록한다.
            # 09:00부터 신호 판단을 수행하므로 개장 데이터 수집 상태만 날짜별로 기록한다.
            if mode == "KOR":
                _kor_open_warmup_pre_now = datetime.now(ZoneInfo("Asia/Seoul"))
                _kor_open_warmup_pre_date = _kor_open_warmup_pre_now.strftime("%Y-%m-%d")
                if is_kor_open_warmup_active(_kor_open_warmup_pre_now):
                    LIVE_CONFIG["_KOR_OPEN_WARMUP_SESSION_KEY"] = _kor_open_warmup_pre_date
                    LIVE_CONFIG["_KOR_OPEN_WARMUP_PENDING_DIRECTION"] = str(
                        LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION") or ""
                    ).upper().strip()

            # PREMARKET에서도 MAJOR_SWING_3M Quant 분석과 /auto ON 자동 BUY/SELL을 수행한다.
            if mode == "USA" and not force_test_active:
                usa_session = get_usa_session()
                LIVE_CONFIG["USA_SESSION"] = usa_session
                if usa_session == "PREMARKET":
                    log_event_keepalive(
                        "USA_PREMARKET_ACTIVE",
                        f"🟢 [USA 프리마켓] 분석 및 /auto ON 자동 BUY/SELL 허용 | "
                        f"{_usa_ny_kst_time_label(_as_kst_datetime())} | "
                        f"USA_FIXED_TREND_1M 통합 추세 계산"
                    )

            # KOR 실제 방향 전환 이후의 사후 성과만 관찰한다. 주문 판단에는 관여하지 않는다.
            if mode == "KOR":
                try:
                    _update_kor_switch_post_observations()
                except Exception as post_e:
                    log_to_file(f"⚠️ [SWITCH POST] 관측 호출 실패: {type(post_e).__name__}: {post_e}")

            now = _as_kst_datetime()
            if mode == "KOR" and now.hour < 9:
                log_event_keepalive("KOR_BEFORE_OPEN", f"🕘 [KOR 장전] now={now.strftime('%H:%M:%S')} | 09:00부터 MAJOR_SWING_3M")
                time.sleep(5)
                continue

            # 10.30.04/11.05.19: Keep SOXL and SOXS historical DAY/PRE/REG/AFTER samples independent
            # from the currently selected trading direction. This is data collection only.
            try:
                collect_usa_session_history()
            except Exception as _usa_collect_error:
                log_event_keepalive(
                    "USA_SESSION_HISTORY_COLLECT_ERROR",
                    f"⚠️ [USA SESSION HISTORY] 호출 실패: "
                    f"{type(_usa_collect_error).__name__}: {_usa_collect_error}",
                    interval_sec=120,
                )

            # 시세 수신 및 퀀트 분석
            fetch_mode = mode if mode in ("KOR", "USA") else "USA"
            _usa_soxx_orb_regular_active = False
            df_lev = fetch_market_dataframe(CURRENT_LEV, mode=fetch_mode)

            # KOR 10:30 futures/spot-flow/FX assessment is the sole daily direction source.
            # Legacy VWAP entries are retired; run the data/report path regardless of its old setting.
            if mode == "KOR":
                try:
                    run_kor_session_vwap_strategy_serialized(
                        df_lev, now_kst=_as_kst_datetime(), allow_new_entries=False
                    )
                except Exception as _kor_vwap_error:
                    log_event_keepalive(
                        "KOR_SESSION_VWAP_ERROR",
                        f"⚠️ [KOR VWAP] 전략 루프 예외: {type(_kor_vwap_error).__name__}: {_kor_vwap_error}",
                        interval_sec=60,
                    )
                time.sleep(10.0)
                continue

            # USA SOXX ORB is retired. Its existing real positions are migrated by
            # _daily_single_trade_adopt_legacy_position() after a fresh KIS balance check.
            # Legacy SOXX ORB no longer receives a management loop; the daily strategy
            # monitor owns any verified migrated SOXL/SOXS position through 3m BOS/EOD.

            if df_lev is None or df_lev.empty or len(df_lev) < 2:
                n = 0 if df_lev is None or df_lev.empty else len(df_lev)
                log_to_file(f"⚠️ [DATA] {mode} {CURRENT_LEV} 분봉 부족 (n={n})")
                time.sleep(5)
                continue

            # 11.20.23: Keep flow sampling alive even when flat / observation-only.
            # One SOXL KIS quote poll every 5s during USA DAY; the quote hook above
            # consumes its cumulative-volume delta. This is separate from EMA/QUANT.
            if mode == "USA" and get_usa_session() == "DAY":
                if now_ts - last_smart_money_flow_quote_poll_ts >= SMART_MONEY_FLOW_POLL_INTERVAL_SEC:
                    last_smart_money_flow_quote_poll_ts = now_ts
                    try:
                        fetch_current_price(USA_LEV, mode="USA")
                    except Exception as _flow_quote_error:
                        log_event_keepalive(
                            "SMART_MONEY_FLOW_QUOTE_POLL_ERROR",
                            f"⚠️ [SMART MONEY FLOW] SOXL 5초 시세 표본 조회 실패: "
                            f"{type(_flow_quote_error).__name__}: {_flow_quote_error}",
                            interval_sec=60,
                        )

            # 10.30.02: Detect rapid moves every data cycle, even without a fresh signal.
            update_rapid_move_guard(mode, df_lev)

            # 11.04.01: Intraminute early warning is observational only; no entry/exit path consumes it.
            if mode == "USA":
                try:
                    update_usa_early_reversal_warning(
                        CURRENT_LEV,
                        current_price=USA_LIVE_QUOTE.get(str(CURRENT_LEV).upper(), {}).get("price"),
                    )
                except Exception as _early_warning_error:
                    log_event_keepalive(
                        "USA_EARLY_WARNING_CALL_ERROR",
                        f"⚠️ [USA EARLY WARNING] {_early_warning_error}",
                        interval_sec=120,
                    )

            # 10.13.03: 개장 워밍업에서는 AI 재분석을 제외하고 Quant/가격 데이터 계산만 수행한다.
            usa_open_warmup_active = (
                mode == "USA" and is_usa_open_warmup_active()
            )
            _usa_open_warmup_now_ny = (
                _as_kst_datetime().astimezone(ZoneInfo("America/New_York")) if mode == "USA" else None
            )
            _usa_open_warmup_date_key = (
                _usa_open_warmup_now_ny.strftime("%Y-%m-%d")
                if _usa_open_warmup_now_ny is not None else ""
            )
            if usa_open_warmup_active and _usa_open_warmup_date_key:
                LIVE_CONFIG["_USA_OPEN_WARMUP_SESSION_KEY"] = _usa_open_warmup_date_key
                LIVE_CONFIG["_USA_OPEN_WARMUP_PENDING_DIRECTION"] = str(
                    LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION") or ""
                ).upper().strip()

            # 10.27.05: KOR opening guard disabled; leave session-date bookkeeping for restart safety.
            kor_open_warmup_active = (
                mode == "KOR" and is_kor_open_warmup_active()
            )
            _kor_open_warmup_now_kst = (
                datetime.now(ZoneInfo("Asia/Seoul")) if mode == "KOR" else None
            )
            _kor_open_warmup_date_key = (
                _kor_open_warmup_now_kst.strftime("%Y-%m-%d")
                if _kor_open_warmup_now_kst is not None else ""
            )
            if kor_open_warmup_active and _kor_open_warmup_date_key:
                LIVE_CONFIG["_KOR_OPEN_WARMUP_SESSION_KEY"] = _kor_open_warmup_date_key
                LIVE_CONFIG["_KOR_OPEN_WARMUP_PENDING_DIRECTION"] = str(
                    LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION") or ""
                ).upper().strip()


            # 9.23.01: "이전 신호"는 매 루프의 원시 Quant 방향이 아니라
            # 직전 루프에서 확정한 FINAL 방향을 기준으로 한다.
            # EARLY REVERSAL 후보는 완료봉 기준으로 별도 확인한다.
            prev_signal = str(LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION") or "").upper().strip()
            if prev_signal not in ("BULLISH", "BEARISH", "NEUTRAL"):
                prev_signal = str(LIVE_CONFIG.get("TREND_DIRECTION") or "NEUTRAL").upper().strip()
            if prev_signal not in ("BULLISH", "BEARISH", "NEUTRAL"):
                prev_signal = "NEUTRAL"

            _bos_source_df = df_lev
            _bos_source_symbol = str(CURRENT_LEV or "KOR_CURRENT_LEV").upper().strip()
            _bos_source_meta = {
                "available": bool(df_lev is not None and not df_lev.empty),
                "is_live": True,
                "context": "KIS_1M_SHARED_SOURCE",
                "data_age_minutes": None,
            }
            _quant_active_session = (
                str(LIVE_CONFIG.get("USA_SESSION") or get_usa_session()).upper().strip()
                if mode == "USA" else "REGULAR"
            )
            if _quant_active_session == "PRE":
                _quant_active_session = "PREMARKET"
            _quant_completed_bar_key = _latest_completed_1m_bar_cache_key(df_lev, mode)
            _quant_cache_key = (
                f"{mode}:{_quant_active_session}:{_session_date(mode)}:"
                f"{str(CURRENT_LEV or '').upper().strip()}:{_quant_completed_bar_key}"
                if _quant_completed_bar_key else ""
            )
            _quant_cache_enabled = MAIN_SIGNAL_SOURCE == "SESSION_EMA"
            _quant_recompute = bool(
                not _quant_cache_enabled
                or last_quant_result_cache is None
                or not _quant_cache_key
                or _quant_cache_key != last_quant_bar_cache_key
            )

            if _quant_recompute:
                quant_result = master_quant_engine(
                    df_lev,
                    bos_df=_bos_source_df,
                    bos_source_symbol=_bos_source_symbol,
                    bos_source_meta=_bos_source_meta,
                )
                if _quant_cache_enabled and _quant_cache_key:
                    last_quant_bar_cache_key = _quant_cache_key
                    last_quant_result_cache = dict(quant_result or {})
            else:
                # Reuse the last completed-bar result; never replay one-shot direction/BOS events.
                quant_result = dict(last_quant_result_cache)
                for _pulse_key in (
                    "EMA520_RAW_DIRECTION_CHANGED",
                    "EMA520_DIRECTION_CHANGED",
                    "EMA520_ACTIONABLE_DIRECTION_CHANGED",
                    "MAJOR_SWING_3M_FLIP_CONFIRMED",
                    "SWING_BOS_5M_NEW_EVENT",
                    "BOS_ENTRY_TRIGGERED",
                    "SWING_BOS_5M_DIRECTION_EVENT",
                    "SWING_BOS_5M_PRICE_ACTION_OVERRIDE",
                    "EMA_REVERSAL_WATCH_TRIGGERED_NOW",
                    "EMA_REVERSAL_WATCH_CLEARED_NOW",
                    "EMA_1M_COUNTERTREND_EXIT_TRIGGERED",
                ):
                    quant_result[_pulse_key] = False
                quant_result["QUANT_REUSED_COMPLETED_BAR_CACHE"] = True

            _quant_should_log = bool(
                not _quant_cache_enabled or (_quant_recompute and _quant_cache_key)
            )
            if _quant_cache_enabled and not _quant_cache_key:
                log_event_keepalive(
                    "QUANT_COMPLETED_BAR_KEY_UNAVAILABLE",
                    f"⚠️ [QUANT BAR KEY] {mode}/{_quant_active_session} 완료 1분봉 시각을 식별하지 못해 "
                    "안전상 Quant 재계산을 유지합니다.",
                    interval_sec=300,
                )

            # Keep prev_signal anchored to the prior FINAL direction.
            # EMA520_PREVIOUS_DIRECTION is internal EMA history; using it here can
            # resurrect a stale BEARISH/BULLISH value after a session reset or BOS override.
            _capture_quant_snapshot(quant_result, mode=mode)
            ema520_warmup_active = bool(quant_result.get("EMA520_WARMUP_ACTIVE", False))
            if ema520_warmup_active:
                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = False
                quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = str(
                    quant_result.get("REASON") or "EMA520 completed-bar warmup"
                )
            if bool(quant_result.get("MA10_ENGINE_ACTIVE", False)):
                _ma10_previous_direction = str(quant_result.get("MA10_PREVIOUS_DIRECTION") or "").upper().strip()
                # 10.23.05: For KOR and USA, the EMA520 state can already contain a reversal
                # candidate before Local AI approves it. FINAL_SIGNAL_DIRECTION remains the
                # authoritative previous direction for transition comparison.
                if mode == "KOR" and _ma10_previous_direction in ("NEUTRAL", "BULLISH", "BEARISH"):
                    if prev_signal not in ("BULLISH", "BEARISH") and _ma10_previous_direction in ("BULLISH", "BEARISH"):
                        # Only bootstrap from the EMA state when no confirmed final direction exists.
                        prev_signal = _ma10_previous_direction
                    elif _ma10_previous_direction != prev_signal:
                        _baseline_mismatch_key = f"{prev_signal}:{_ma10_previous_direction}"
                        if LIVE_CONFIG.get("_KOR_FINAL_DIRECTION_BASELINE_MISMATCH_KEY") != _baseline_mismatch_key:
                            log_to_file(
                                f"🧭 [KOR DIRECTION BASELINE] FINAL={prev_signal} "
                                f"| EMA internal previous={_ma10_previous_direction} "
                                "| keep FINAL baseline while Local AI reversal approval is pending"
                            )
                            LIVE_CONFIG["_KOR_FINAL_DIRECTION_BASELINE_MISMATCH_KEY"] = _baseline_mismatch_key
                elif mode == "USA" and _ma10_previous_direction in ("NEUTRAL", "BULLISH", "BEARISH") and _ma10_previous_direction != prev_signal:
                    # Preserve the prior USA behavior: compare against FINAL but do not overwrite it.
                    _baseline_mismatch_key = f"{prev_signal}:{_ma10_previous_direction}"
                    if LIVE_CONFIG.get("_USA_FINAL_DIRECTION_BASELINE_MISMATCH_KEY") != _baseline_mismatch_key:
                        log_to_file(
                            f"🧭 [USA DIRECTION BASELINE] FINAL={prev_signal} "
                            f"| EMA internal previous={_ma10_previous_direction} "
                            "| transition comparison uses FINAL while Local AI approval is pending"
                        )
                        LIVE_CONFIG["_USA_FINAL_DIRECTION_BASELINE_MISMATCH_KEY"] = _baseline_mismatch_key
            new_signal = quant_result.get("TREND_DIRECTION", "NEUTRAL")
            reason = quant_result.get("REASON", "사유 없음")
            # EMA-primary mode: a price-gap estimate is not an EMA direction change.
            # Do not permit this legacy opening override to create an initial position.
            _kor_gap_open_entry_ctx = None

            # 10.27.14: Do not let an unconfirmed/stale internal EMA direction overwrite FINAL KOR direction.
            # This specifically protects against an old internal BEARISH state being re-emitted while the
            # completed-bar engine is waiting for BULLISH confirmation (and applies symmetrically).
            _kor_direction_reconciliation_blocked = False
            _kor_gap_override_direction = (
                str(_kor_gap_open_entry_ctx.get("direction") or "").upper().strip()
                if isinstance(_kor_gap_open_entry_ctx, dict) else ""
            )
            if (
                mode == "KOR"
                and bool(quant_result.get("MA10_ENGINE_ACTIVE", False))
                and prev_signal in ("BULLISH", "BEARISH")
                and str(new_signal or "").upper().strip() in ("BULLISH", "BEARISH")
                and str(new_signal or "").upper().strip() != prev_signal
                and not bool(quant_result.get("EMA520_ACTIONABLE_DIRECTION_CHANGED", quant_result.get("EMA520_DIRECTION_CHANGED", False)))
                and not bool(quant_result.get("MAJOR_SWING_3M_FLIP_CONFIRMED", False))
                and _kor_gap_override_direction not in ("BULLISH", "BEARISH")
            ):
                _kor_target_direction = str(new_signal or "").upper().strip()
                _kor_pending_direction = str(
                    quant_result.get("EMA520_PENDING_DIRECTION") or "NEUTRAL"
                ).upper().strip()
                _kor_aligned_direction = str(
                    quant_result.get("EMA520_ALIGNED_DIRECTION") or "NEUTRAL"
                ).upper().strip()
                _kor_candidate_direction = str(
                    quant_result.get("EMA510_CANDIDATE_DIRECTION") or "NEUTRAL"
                ).upper().strip()
                _kor_wait_trigger = str(
                    quant_result.get("EMA520_TRIGGER")
                    or quant_result.get("MAJOR_SWING_3M_TRIGGER")
                    or ""
                ).upper().strip()
                _kor_trigger_waits_for_previous = bool(
                    prev_signal in _kor_wait_trigger
                    and any(
                        _token in _kor_wait_trigger
                        for _token in ("WAIT", "PENDING", "RECONCILE", "HOLD")
                    )
                )
                _kor_confirmation_still_supports_previous = bool(
                    _kor_pending_direction == prev_signal
                    or _kor_aligned_direction == prev_signal
                    or _kor_candidate_direction == prev_signal
                    or _kor_trigger_waits_for_previous
                )
                if _kor_confirmation_still_supports_previous:
                    _kor_direction_reconciliation_blocked = True
                    new_signal = prev_signal
                    quant_result["TREND_DIRECTION"] = prev_signal
                    quant_result["FINAL_SIGNAL_DIRECTION"] = prev_signal
                    quant_result["SIGNAL"] = prev_signal
                    quant_result["KOR_FINAL_DIRECTION_RECONCILIATION_BLOCKED"] = True
                    quant_result["KOR_FINAL_DIRECTION_RECONCILIATION_CANDIDATE"] = _kor_target_direction
                    quant_result["KOR_FINAL_DIRECTION_RECONCILIATION_REASON"] = (
                        "No fresh completed-bar direction change; pending/aligned EMA state still supports FINAL direction"
                    )
                    reason = (
                        f"{reason} | 🛡️ [KOR FINAL DIRECTION RECONCILIATION] "
                        f"{prev_signal} 유지; unconfirmed internal={_kor_target_direction} 보류 "
                        f"| trigger={_kor_wait_trigger or '-'} "
                        f"pending={_kor_pending_direction} aligned={_kor_aligned_direction} "
                        f"candidate={_kor_candidate_direction} | fresh_flip=N"
                    )
                    quant_result["REASON"] = reason
                    LIVE_CONFIG["TREND_DIRECTION"] = prev_signal
                    LIVE_CONFIG["PRICE_PATTERN_DIRECTION"] = prev_signal
                    _kor_reconciliation_bar = str(
                        quant_result.get("EMA520_BAR_KEY") or "NA"
                    )
                    _kor_reconciliation_log_key = (
                        f"{_kor_reconciliation_bar}:{prev_signal}:{_kor_target_direction}"
                    )
                    if LIVE_CONFIG.get("_KOR_FINAL_DIRECTION_RECONCILIATION_LAST_KEY") != _kor_reconciliation_log_key:
                        log_to_file(
                            f"🛡️ [KOR FINAL DIRECTION RECONCILIATION] {prev_signal} 유지 "
                            f"| stale/internal={_kor_target_direction} "
                            f"| trigger={_kor_wait_trigger or '-'} "
                            f"| pending={_kor_pending_direction} aligned={_kor_aligned_direction} "
                            f"candidate={_kor_candidate_direction} | bar={_kor_reconciliation_bar}"
                        )
                        LIVE_CONFIG["_KOR_FINAL_DIRECTION_RECONCILIATION_LAST_KEY"] = _kor_reconciliation_log_key
                    # Refresh the AI/audit snapshot after the final-direction reconciliation.
                    _capture_quant_snapshot(quant_result, mode=mode)

            # 10.18.11: Emit the current fixed-reference snapshot so threshold-triggered Local AI rechecks can be audited.
            _green_track_last_keys = LIVE_CONFIG.setdefault("_GREEN_POINT_TRACK_LAST_BAR", {})
            if bool(quant_result.get("EMA_CROSS_ENGINE_ACTIVE", False)):
                _green_track_bar_key = str(quant_result.get("EMA520_BAR_KEY") or "")
                _green_track_close = quant_result.get("EMA520_CLOSE")
                _green_track_point = quant_result.get("EMA20_VALUE")
                _green_track_trigger = str(quant_result.get("EMA520_TRIGGER") or quant_result.get("MAJOR_SWING_3M_TRIGGER") or "")
                _green_track_direction = str(new_signal or "NEUTRAL")
            elif mode == "USA":
                _green_track_bar_key = str(quant_result.get("POWER_COLOR_REGIME_BAR_KEY") or "")
                _green_track_close = quant_result.get("POWER_COLOR_REGIME_CLOSE")
                _green_track_point = quant_result.get("POWER_COLOR_REGIME_GREEN_POINT_PRICE")
                _green_track_trigger = str(quant_result.get("POWER_COLOR_REGIME_TRIGGER") or "")
                _green_track_direction = str(quant_result.get("POWER_COLOR_REGIME_DIRECTION") or new_signal or "NEUTRAL")
            else:
                _kor_trace_frame = drop_forming_bar(df_lev.copy(), mode="KOR") if df_lev is not None else None
                _kor_trace_row = _kor_trace_frame.iloc[-1] if _kor_trace_frame is not None and not _kor_trace_frame.empty else None
                _green_track_bar_key = ""
                _green_track_close = None
                if _kor_trace_row is not None:
                    if "minute_key" in _kor_trace_frame.columns:
                        _green_track_bar_key = str(_kor_trace_row.get("minute_key") or "")
                    elif "stck_bsop_date" in _kor_trace_frame.columns and "stck_cntg_hour" in _kor_trace_frame.columns:
                        _green_track_bar_key = str(_kor_trace_row.get("stck_bsop_date") or "") + str(_kor_trace_row.get("stck_cntg_hour") or "")[:4]
                    elif "datetime" in _kor_trace_frame.columns:
                        _green_track_bar_key = str(_kor_trace_row.get("datetime") or "")
                    if "stck_prpr" in _kor_trace_frame.columns:
                        _green_track_close = _kor_trace_row.get("stck_prpr")
                    elif "close" in _kor_trace_frame.columns:
                        _green_track_close = _kor_trace_row.get("close")
                _green_track_point = None
                _green_track_trigger = str(quant_result.get("EMA520_TRIGGER") or quant_result.get("MAJOR_SWING_3M_TRIGGER") or "")
                _green_track_direction = str(new_signal or "NEUTRAL")

            try:
                _green_track_close = (
                    float(_green_track_close) if _green_track_close is not None else None
                )
            except (TypeError, ValueError):
                _green_track_close = None
            try:
                _green_track_point = (
                    float(_green_track_point) if _green_track_point is not None else None
                )
            except (TypeError, ValueError):
                _green_track_point = None

            if (
                _green_track_bar_key
                and _green_track_last_keys.get(mode) != _green_track_bar_key
            ):
                _green_close_text = (
                    f"{_green_track_close:.4f}" if _green_track_close is not None else "NA"
                )
                _green_point_text = (
                    f"{_green_track_point:.4f}" if _green_track_point is not None else "NA"
                )
                if mode == "USA":
                    log_to_file(
                        f"🧭 [USA_FIXED_TREND_TRACK] USA bar={_green_track_bar_key} "
                        f"direction={_green_track_direction} close={_green_close_text} "
                        f"REFERENCE={_green_point_text} trigger={_green_track_trigger or '-'}"
                    )
                else:
                    log_to_file(
                        f"📈 [EMA520_TRACK] KOR bar={_green_track_bar_key} "
                        f"direction={_green_track_direction} close={_green_close_text} "
                        f"trigger={_green_track_trigger or '-'}"
                    )
                _green_track_last_keys[mode] = _green_track_bar_key

            # 10.18.11: The active direction changes only after a fresh Local AI answer; price movement alone only triggers re-analysis.
            if mode == "USA" and str(quant_result.get("ENGINE") or "") == "USA_FIXED_TREND_1M":
                if bool(quant_result.get("POWER_COLOR_REGIME_CHANGED", False)):
                    _power_color = str(quant_result.get("POWER_COLOR_REGIME_COLOR") or "WAIT")
                    _power_direction = str(quant_result.get("POWER_COLOR_REGIME_DIRECTION") or "NEUTRAL")
                    _power_close = quant_result.get("POWER_COLOR_REGIME_CLOSE")
                    _power_extreme = quant_result.get("POWER_COLOR_REGIME_EXTREME")
                    _power_line = quant_result.get("POWER_COLOR_REGIME_REVERSAL_LINE")
                    _power_green_point = quant_result.get("POWER_COLOR_REGIME_GREEN_POINT_PRICE")
                    _power_reference = quant_result.get("POWER_COLOR_REGIME_REFERENCE")
                    log_to_file(
                        f"📍 [USA_FIXED_TREND_1M] USA "
                        f"{quant_result.get('POWER_COLOR_REGIME_BAR_KEY') or '-'} "
                        f"| color={_power_color} direction={_power_direction} "
                        f"| close={float(_power_close or 0):.4f} "
                        f"| extreme={float(_power_extreme or 0):.4f} "
                        f"| initial_reference={float(_power_green_point or 0):.4f} "
                        f"| reference={float(_power_reference or 0):.4f} "
                        f"| reversal_line={float(_power_line or 0):.4f} "
                        f"| trigger={quant_result.get('POWER_COLOR_REGIME_TRIGGER') or '-'}"
                    )

            # 10.18.9: USA fixed-trend engine owns direction; legacy Deep Reversal must not override it. KOR logic is unchanged.
            if (
                mode == "USA"
                and not bool(quant_result.get("SESSION_EMA_ENGINE_ENABLED", False))
                and not bool(quant_result.get("MA10_ENGINE_ACTIVE", False))
                and str(quant_result.get("ENGINE") or "") != "USA_FIXED_TREND_1M"
            ):
                deep_signal, deep_reason = _detect_usa_deep_reversal(df_lev, new_signal)
                if deep_signal in ("BULLISH", "BEARISH") and deep_signal != str(new_signal).upper():
                    _deep_structure_block_reason = ""
                    _deep_completed_close = None
                    try:
                        _deep_close_col = "stck_prpr" if "stck_prpr" in df_lev.columns else "close"
                        if len(df_lev) >= 2 and _deep_close_col in df_lev.columns:
                            _deep_raw_close = pd.to_numeric(
                                pd.Series([df_lev.iloc[-2].get(_deep_close_col)]),
                                errors="coerce",
                            ).iloc[0]
                            if pd.notna(_deep_raw_close) and float(_deep_raw_close) > 0:
                                _deep_completed_close = float(_deep_raw_close)
                    except Exception as _deep_close_error:
                        log_to_file(
                            f"⚠️ [USA DEEP REVERSAL STRUCTURE GUARD] 완료봉 조회 실패: "
                            f"{type(_deep_close_error).__name__}: {_deep_close_error}"
                        )

                    try:
                        _deep_structure_buffer_pct = max(
                            0.0,
                            float(quant_result.get("MAJOR_SWING_3M_LINE_BREAK_BUFFER_PCT", 0.30) or 0.30),
                        )
                    except (TypeError, ValueError):
                        _deep_structure_buffer_pct = 0.30

                    if (
                        _deep_completed_close is not None
                        and deep_signal == "BEARISH"
                        and str(new_signal).upper() == "BULLISH"
                        and bool(quant_result.get("MAJOR_SWING_3M_USA_RISING_SUPPORT", False))
                    ):
                        try:
                            _deep_support = float(quant_result.get("MAJOR_SWING_3M_USA_LAST_SUPPORT_LOW"))
                        except (TypeError, ValueError):
                            _deep_support = None
                        if _deep_support is not None and _deep_support > 0:
                            _deep_support_break = _deep_support * (
                                1.0 - _deep_structure_buffer_pct / 100.0
                            )
                            if _deep_completed_close >= _deep_support_break:
                                _deep_structure_block_reason = (
                                    f"상승 지지선 유지: 종가 {_deep_completed_close:.4f} "
                                    f">= 지지 이탈 기준 {_deep_support_break:.4f}"
                                )

                    elif (
                        _deep_completed_close is not None
                        and deep_signal == "BULLISH"
                        and str(new_signal).upper() == "BEARISH"
                        and bool(quant_result.get("MAJOR_SWING_3M_USA_FALLING_RESISTANCE", False))
                    ):
                        try:
                            _deep_resistance = float(
                                quant_result.get("MAJOR_SWING_3M_USA_LAST_RESISTANCE_HIGH")
                            )
                        except (TypeError, ValueError):
                            _deep_resistance = None
                        if _deep_resistance is not None and _deep_resistance > 0:
                            _deep_resistance_break = _deep_resistance * (
                                1.0 + _deep_structure_buffer_pct / 100.0
                            )
                            if _deep_completed_close <= _deep_resistance_break:
                                _deep_structure_block_reason = (
                                    f"하락 저항선 유지: 종가 {_deep_completed_close:.4f} "
                                    f"<= 저항 돌파 기준 {_deep_resistance_break:.4f}"
                                )

                    _deep_score_match = re.search(r"조건=(\d+)/5", str(deep_reason))
                    _deep_score = int(_deep_score_match.group(1)) if _deep_score_match else 0
                    if _deep_structure_block_reason:
                        quant_result["USA_DEEP_REVERSAL"] = False
                        quant_result["USA_DEEP_REVERSAL_BLOCKED_BY_STRUCTURE"] = True
                        quant_result["USA_DEEP_REVERSAL_DIRECTION"] = deep_signal
                        quant_result["USA_DEEP_REVERSAL_SCORE"] = _deep_score
                        _deep_guard_note = (
                            f"🛡️ [USA DEEP REVERSAL STRUCTURE GUARD] "
                            f"{new_signal} 유지, 후보={deep_signal} 차단 | "
                            f"{_deep_structure_block_reason} | {deep_reason}"
                        )
                        reason = f"{reason} | {_deep_guard_note}"
                        quant_result["REASON"] = reason
                        log_to_file(_deep_guard_note)
                    else:
                        new_signal = deep_signal
                        quant_result["TREND_DIRECTION"] = deep_signal
                        quant_result["USA_DEEP_REVERSAL"] = True
                        quant_result["USA_DEEP_REVERSAL_BLOCKED_BY_STRUCTURE"] = False
                        quant_result["USA_DEEP_REVERSAL_DIRECTION"] = deep_signal
                        quant_result["USA_DEEP_REVERSAL_SCORE"] = _deep_score
                        quant_result["SIGNAL_ENGINE"] = "USA_DEEP_REVERSAL_1M"
                        quant_result["MAJOR_SWING_3M_FLIP_CONFIRMED"] = True
                        quant_result["MAJOR_SWING_3M_TRIGGER"] = "USA_DEEP_REVERSAL_1M"
                        quant_result["REASON"] = deep_reason
                        reason = deep_reason
                        log_to_file(deep_reason)
                else:
                    quant_result["USA_DEEP_REVERSAL"] = False
                    quant_result["USA_DEEP_REVERSAL_BLOCKED_BY_STRUCTURE"] = False
                    quant_result["USA_DEEP_REVERSAL_SCORE"] = 0

            # 10.07.02: KOR EARLY STRUCTURE REVERSAL
            # Deep Reversal보다 먼저 1분 완료봉의 pivot + BOS를 검사한다.
            # 단순 급등/급락이 아니라 구조 돌파가 있어야 방향을 선행 전환한다.
            if mode == "KOR" and not bool(quant_result.get("SESSION_EMA_ENGINE_ENABLED", False)) and not bool(quant_result.get("MA10_ENGINE_ACTIVE", False)):
                early_signal, early_reason = _detect_kor_early_structure_reversal(
                    df_lev,
                    new_signal,
                    previous_signal=prev_signal,
                )
                if early_signal in ("BULLISH", "BEARISH") and early_signal != str(new_signal).upper():
                    new_signal = early_signal
                    quant_result["TREND_DIRECTION"] = early_signal
                    quant_result["KOR_EARLY_STRUCTURE_REVERSAL"] = True
                    quant_result["KOR_EARLY_STRUCTURE_DIRECTION"] = early_signal
                    quant_result["SIGNAL_ENGINE"] = "KOR_EARLY_STRUCTURE_REVERSAL"
                    quant_result["MAJOR_SWING_3M_FLIP_CONFIRMED"] = True
                    quant_result["MAJOR_SWING_3M_TRIGGER"] = "KOR_EARLY_STRUCTURE"
                    quant_result["REASON"] = early_reason
                    reason = early_reason
                    log_to_file(early_reason)
                else:
                    quant_result["KOR_EARLY_STRUCTURE_REVERSAL"] = False

            # 10.06.09: KOR도 같은 보완 경로를 사용한다.
            # KOR의 일반 SWITCH HARD GATE를 우회하는 것이 아니라,
            # DEEP REVERSAL이 실제 확정된 경우에만 구조확정과 동등하게 취급한다.
            if (
                mode == "KOR"
                and not bool(quant_result.get("SESSION_EMA_ENGINE_ENABLED", False))
                and not bool(quant_result.get("MA10_ENGINE_ACTIVE", False))
            ):
                deep_signal, deep_reason = _detect_kor_deep_reversal(df_lev, new_signal)
                if deep_signal in ("BULLISH", "BEARISH") and deep_signal != str(new_signal).upper():
                    new_signal = deep_signal
                    quant_result["TREND_DIRECTION"] = deep_signal
                    quant_result["KOR_DEEP_REVERSAL"] = True
                    quant_result["KOR_DEEP_REVERSAL_DIRECTION"] = deep_signal
                    quant_result["SIGNAL_ENGINE"] = "KOR_DEEP_REVERSAL"
                    quant_result["MAJOR_SWING_3M_FLIP_CONFIRMED"] = True
                    quant_result["MAJOR_SWING_3M_TRIGGER"] = "KOR_DEEP_REVERSAL"
                    quant_result["REASON"] = deep_reason
                    reason = deep_reason
                    log_to_file(deep_reason)
                else:
                    quant_result["KOR_DEEP_REVERSAL"] = False


            # 10.27.18: A confirmed USA resistance breakout remains the directional baseline until price confirms failure.
            # Do not release it merely because the EMA engine still reports its pre-breakout BEARISH direction.
            # The evaluator marks a failure only after the configured number of completed bars closes below the invalidation line.
            usa_resistance_breakout = {"status": "DISABLED", "confirmed": False, "newly_confirmed": False}
            # EMA520 is the sole USA/KOR final-direction authority in the active strategy.
            # The legacy resistance-breakout hold must never rewrite EMA direction or force BULLISH.
            if mode == "USA" and MAIN_SIGNAL_SOURCE != "SESSION_EMA":
                usa_resistance_breakout = _evaluate_usa_resistance_breakout_1m(df_lev)

                _rb_fresh_confirm = bool(usa_resistance_breakout.get("newly_confirmed", False))
                _rb_active = bool(usa_resistance_breakout.get("confirmed", False))
                _rb_failed = bool(usa_resistance_breakout.get("failed", False))

                quant_result["USA_RESISTANCE_BREAKOUT_STATUS"] = str(
                    usa_resistance_breakout.get("status") or "WAIT"
                )
                quant_result["USA_RESISTANCE_BREAKOUT_ACTIVE"] = _rb_active
                # This flag is a one-cycle event and is used for the regular-session fast-pass.
                quant_result["USA_RESISTANCE_BREAKOUT_CONFIRMED"] = _rb_fresh_confirm
                quant_result["USA_RESISTANCE_BREAKOUT_RESISTANCE"] = usa_resistance_breakout.get("resistance")
                quant_result["USA_RESISTANCE_BREAKOUT_CLOSE"] = usa_resistance_breakout.get("close")
                quant_result["USA_RESISTANCE_BREAKOUT_BAR_KEY"] = usa_resistance_breakout.get("bar_key")

                if _rb_failed:
                    _failed_line = usa_resistance_breakout.get("failed_resistance")
                    _failed_invalidation = usa_resistance_breakout.get("failed_invalidation_line")
                    if _failed_line and _failed_invalidation:
                        log_to_file(
                            "↘️ [USA RESISTANCE BREAKOUT RELEASE] BULLISH 예외 해제; "
                            "별도의 하락 확인 전에는 BEARISH 전환 불허 "
                            f"| active_resistance={float(_failed_line):.4f} "
                            f"invalidation_line={float(_failed_invalidation):.4f}"
                        )
                    else:
                        log_to_file(
                            "↘️ [USA RESISTANCE BREAKOUT RELEASE] BULLISH 예외 해제; "
                            "별도의 하락 확인 전에는 BEARISH 전환 불허"
                        )

                # A failed breakout only removes the special BULLISH hold. It is not
                # itself proof of a bearish trend. Keep this guard active until the
                # completed EMA/close structure confirms downside, even if the EMA
                # engine's stored direction was already BEARISH before the breakout.
                _rb_guard_key = "_USA_RESISTANCE_FAILURE_BEARISH_GUARD"
                _rb_guard_session = str(_session_date("USA") or "")
                _rb_guard = LIVE_CONFIG.get(_rb_guard_key)
                if not isinstance(_rb_guard, dict):
                    _rb_guard = {}
                if str(_rb_guard.get("session_date") or "") != _rb_guard_session:
                    _rb_guard = {
                        "active": False,
                        "session_date": _rb_guard_session,
                        "hold_direction": "BULLISH",
                        "last_alignment_bar_key": "",
                        "bearish_alignment_count": 0,
                    }
                if _rb_failed:
                    _rb_guard.update({
                        "active": True,
                        "session_date": _rb_guard_session,
                        "hold_direction": "BULLISH",
                        "failed_bar_key": str(usa_resistance_breakout.get("bar_key") or ""),
                        "failed_resistance": _failed_line,
                        "failed_invalidation_line": _failed_invalidation,
                        "last_alignment_bar_key": "",
                        "bearish_alignment_count": 0,
                    })
                    LIVE_CONFIG[_rb_guard_key] = _rb_guard
                    if _failed_line and _failed_invalidation:
                        log_to_file(
                            f"🛡️ [USA RESISTANCE FAILURE GUARD] activated "
                            f"| resistance={float(_failed_line):.4f} invalidation={float(_failed_invalidation):.4f} "
                            "| wait for a separate confirmed bearish condition"
                        )
                    else:
                        log_to_file(
                            "🛡️ [USA RESISTANCE FAILURE GUARD] activated "
                            "| wait for a separate confirmed bearish condition"
                        )

                _rb_guard_active = bool(_rb_guard.get("active", False))
                quant_result["USA_RESISTANCE_FAILURE_BEARISH_GUARD_ACTIVE"] = _rb_guard_active
                quant_result["USA_RESISTANCE_FAILURE_BEARISH_GUARD_BLOCKED"] = False
                if _rb_guard_active:
                    try:
                        _guard_e5 = float(quant_result.get("EMA5_VALUE") or 0.0)
                        _guard_e20 = float(quant_result.get("EMA20_VALUE") or 0.0)
                        _guard_close = float(quant_result.get("EMA520_CLOSE") or 0.0)
                        _guard_short_slope = float(quant_result.get("EMA20_SLOPE_PCT") or 0.0)
                        _guard_long_slope = float(quant_result.get("EMA20_TREND_SLOPE_PCT") or 0.0)
                    except (TypeError, ValueError):
                        _guard_e5 = _guard_e20 = _guard_close = 0.0
                        _guard_short_slope = _guard_long_slope = 0.0
                    _guard_trend = str(quant_result.get("EMA20_TREND_DIRECTION") or "").upper().strip()
                    _guard_trigger = str(quant_result.get("EMA520_TRIGGER") or "").upper().strip()
                    _guard_bar_key = str(quant_result.get("EMA520_BAR_KEY") or "").strip()
                    _guard_bearish_alignment = bool(
                        _guard_e5 > 0 and _guard_e20 > 0 and _guard_close > 0
                        and _guard_e5 < _guard_e20 and _guard_close < _guard_e20
                        and _guard_short_slope < 0
                    )

                    # Count only distinct completed bars. Repeated polling of one bar
                    # cannot satisfy the confirmation requirement.
                    _last_alignment_bar_key = str(_rb_guard.get("last_alignment_bar_key") or "")
                    _alignment_count = max(0, int(_rb_guard.get("bearish_alignment_count", 0) or 0))
                    if _guard_bar_key and _guard_bar_key != _last_alignment_bar_key:
                        _alignment_count = _alignment_count + 1 if _guard_bearish_alignment else 0
                        _rb_guard["last_alignment_bar_key"] = _guard_bar_key
                        _rb_guard["bearish_alignment_count"] = _alignment_count
                    _required_bearish_bars = max(
                        2, int(LIVE_CONFIG.get("USA_RESISTANCE_FAIL_BEARISH_CONFIRM_BARS", 3) or 3)
                    )
                    try:
                        _guard_trend_min_slope = max(
                            0.01, float(LIVE_CONFIG.get("USA_EMA20_TREND_MIN_SLOPE_PCT", 0.05) or 0.05)
                        )
                    except (TypeError, ValueError):
                        _guard_trend_min_slope = 0.05
                    _guard_confirmed_ema20_bearish = bool(
                        quant_result.get("SESSION_EMA_READY", False)
                        and str(quant_result.get("EMA20_FINAL_DIRECTION") or "").upper() == "BEARISH"
                        and _guard_bearish_alignment
                    )
                    _guard_confirmed_cross = bool(
                        _guard_confirmed_ema20_bearish
                        or (
                            quant_result.get("EMA520_ACTIONABLE_DIRECTION_CHANGED", False)
                            and _guard_bearish_alignment
                        )
                    )
                    _guard_fast_confirmed = bool(
                        quant_result.get("USA_EMA520_BEARISH_FAST_CONFIRMED", False)
                        and _guard_bearish_alignment
                    )
                    _guard_sustained_downtrend = bool(
                        _guard_bearish_alignment
                        and _guard_trend == "BEARISH"
                        and _guard_long_slope <= -_guard_trend_min_slope
                    )
                    _guard_three_bar_alignment = bool(
                        _guard_bearish_alignment and _alignment_count >= _required_bearish_bars
                    )
                    _guard_allow_bearish = bool(
                        _guard_confirmed_ema20_bearish
                        or _guard_confirmed_cross
                        or _guard_fast_confirmed
                        or _guard_sustained_downtrend
                        or _guard_three_bar_alignment
                    )
                    quant_result["USA_RESISTANCE_FAILURE_BEARISH_GUARD_BEARISH_BARS"] = _alignment_count
                    quant_result["USA_RESISTANCE_FAILURE_BEARISH_GUARD_REQUIRED_BARS"] = _required_bearish_bars

                    if new_signal == "BEARISH" and _guard_allow_bearish:
                        _rb_guard["active"] = False
                        _rb_guard["confirmed_bearish_bar_key"] = _guard_bar_key
                        _rb_guard["confirmation_reason"] = (
                            "SWING20_LH_LL_CONFIRMED" if _guard_confirmed_ema20_bearish else
                            "EMA520_DIRECTION_CHANGED" if _guard_confirmed_cross else
                            "USA_EMA520_BEARISH_FAST_CONFIRMED" if _guard_fast_confirmed else
                            "EMA20_SUSTAINED_DOWNTREND" if _guard_sustained_downtrend else
                            f"EMA5_BELOW_EMA20_{_alignment_count}_COMPLETED_BARS"
                        )
                        LIVE_CONFIG[_rb_guard_key] = _rb_guard
                        quant_result["USA_RESISTANCE_FAILURE_BEARISH_GUARD_ACTIVE"] = False
                        log_to_file(
                            f"✅ [USA RESISTANCE FAILURE GUARD] BEARISH confirmed "
                            f"| reason={_rb_guard['confirmation_reason']} bar={_guard_bar_key} "
                            f"| close={_guard_close:.4f} EMA5={_guard_e5:.4f} EMA20={_guard_e20:.4f} "
                            f"| EMA20_slope={_guard_short_slope:+.3f}% "
                            f"| long_trend={_guard_trend} long_slope={_guard_long_slope:+.3f}%"
                        )
                    elif new_signal == "BEARISH":
                        _raw_bearish_trigger = _guard_trigger or "UNKNOWN"
                        _hold_direction = str(_rb_guard.get("hold_direction") or "BULLISH").upper().strip()
                        if _hold_direction not in ("BULLISH", "BEARISH"):
                            _hold_direction = "BULLISH"
                        new_signal = _hold_direction
                        quant_result["TREND_DIRECTION"] = _hold_direction
                        quant_result["FINAL_SIGNAL_DIRECTION"] = _hold_direction
                        quant_result["SIGNAL"] = _hold_direction
                        quant_result["SCORE"] = 1 if _hold_direction == "BULLISH" else -1
                        quant_result["SIGNAL_ENGINE"] = "USA_RESISTANCE_FAILURE_GUARD"
                        quant_result["MAJOR_SWING_3M_FLIP_CONFIRMED"] = False
                        quant_result["MAJOR_SWING_3M_TRIGGER"] = "USA_RESISTANCE_FAILURE_BEARISH_GUARD"
                        quant_result["USA_RESISTANCE_FAILURE_BEARISH_GUARD_BLOCKED"] = True
                        reason = (
                            f"{reason} | USA RESISTANCE FAILURE BEARISH GUARD: "
                            f"raw={_raw_bearish_trigger} blocked; require "
                            f"{_required_bearish_bars} completed bearish-aligned bars or a confirmed bearish reversal"
                        )
                        quant_result["REASON"] = reason
                        _guard_log_key = f"{_guard_bar_key}:{_raw_bearish_trigger}:{_alignment_count}"
                        if LIVE_CONFIG.get("_USA_RESISTANCE_FAILURE_GUARD_LOG_KEY") != _guard_log_key:
                            LIVE_CONFIG["_USA_RESISTANCE_FAILURE_GUARD_LOG_KEY"] = _guard_log_key
                            log_to_file(
                                f"🛡️ [USA RESISTANCE FAILURE BEARISH GUARD] "
                                f"raw=BEARISH held={_hold_direction} bar={_guard_bar_key} "
                                f"| close={_guard_close:.4f} EMA5={_guard_e5:.4f} EMA20={_guard_e20:.4f} "
                                f"| EMA20_slope={_guard_short_slope:+.3f}% long_trend={_guard_trend} "
                                f"long_slope={_guard_long_slope:+.3f}% aligned_bars={_alignment_count}/"
                                f"{_required_bearish_bars} trigger={_raw_bearish_trigger}"
                            )
                    LIVE_CONFIG[_rb_guard_key] = _rb_guard

                if _rb_active:
                    _rb_resistance = usa_resistance_breakout.get("resistance")
                    _rb_close = usa_resistance_breakout.get("close")
                    _rb_pct = usa_resistance_breakout.get("breakout_pct")

                    if _rb_fresh_confirm:
                        if _rb_close is not None and _rb_resistance is not None and _rb_pct is not None:
                            _rb_detail = (
                                f"USA 저항선 돌파 확인: close={float(_rb_close):.4f} "
                                f"> resistance={float(_rb_resistance):.4f} "
                                f"({float(_rb_pct):+.3f}%, 완료 1분봉 "
                                f"{int(usa_resistance_breakout.get('confirm_bars', 2))}회)"
                            )
                        else:
                            _rb_detail = str(usa_resistance_breakout.get("reason") or "완료 1분봉 저항 돌파 확인")

                        if new_signal != "BULLISH":
                            _rb_previous_direction = str(new_signal or "NEUTRAL")
                            new_signal = "BULLISH"
                            quant_result["TREND_DIRECTION"] = "BULLISH"
                            quant_result["SIGNAL_ENGINE"] = "USA_RESISTANCE_BREAKOUT_1M"
                            quant_result["MAJOR_SWING_3M_FLIP_CONFIRMED"] = True
                            quant_result["MAJOR_SWING_3M_TRIGGER"] = "USA_RESISTANCE_BREAKOUT"
                            reason = f"{reason} | USA RESISTANCE BREAKOUT: {_rb_previous_direction}→BULLISH | {_rb_detail}"
                            quant_result["REASON"] = reason
                            log_to_file(
                                f"🚀 [USA RESISTANCE BREAKOUT APPLY] "
                                f"{_rb_previous_direction}→BULLISH | {_rb_detail}"
                            )
                        else:
                            quant_result["REASON"] = f"{reason} | {_rb_detail}"
                            reason = quant_result["REASON"]

                    elif new_signal != "BULLISH":
                        # Keep the confirmed breakout direction on subsequent polling cycles.
                        # This is a hold, not a new reversal event: do not reassert flip-confirmation flags.
                        _rb_previous_direction = str(new_signal or "NEUTRAL")
                        new_signal = "BULLISH"
                        quant_result["TREND_DIRECTION"] = "BULLISH"
                        quant_result["SIGNAL_ENGINE"] = "USA_RESISTANCE_BREAKOUT_1M_ACTIVE"
                        _rb_hold_detail = (
                            f"USA RESISTANCE BREAKOUT ACTIVE HOLD: raw_ema={_rb_previous_direction}, "
                            "final=BULLISH until confirmed breakout failure"
                        )
                        reason = f"{reason} | {_rb_hold_detail}"
                        quant_result["REASON"] = reason

                        _rb_hold_log_key = str(usa_resistance_breakout.get("bar_key") or "")
                        if LIVE_CONFIG.get("_USA_RESISTANCE_BREAKOUT_HOLD_LOG_KEY") != _rb_hold_log_key:
                            LIVE_CONFIG["_USA_RESISTANCE_BREAKOUT_HOLD_LOG_KEY"] = _rb_hold_log_key
                            log_to_file(
                                f"🧷 [USA RESISTANCE BREAKOUT HOLD] raw_ema={_rb_previous_direction} "
                                "| 최종 BULLISH 유지; 실패 확정 전에는 EMA 이전 방향으로 되돌리지 않음"
                            )

            # 10.10.01: Legacy USA engines used a separate REGULAR 2-bar flip gate.
            # 10.18.4 Power Color uses a GREEN pivot break for instant RED; only GREEN entry needs two-bar confirmation,
            # so do not double-confirm its reversals. Other legacy USA engines retain their gate.
            if (
                mode == "USA"
                and MAIN_SIGNAL_SOURCE != "SESSION_EMA"
                and not bool(quant_result.get("MA10_ENGINE_ACTIVE", False))
                and str(quant_result.get("ENGINE") or "") != "USA_FIXED_TREND_1M"
            ):
                _usa_regular_session = str(
                    LIVE_CONFIG.get("USA_SESSION") or get_usa_session()
                ).upper().strip()
                _flip_state = LIVE_CONFIG.setdefault(
                    "_USA_REGULAR_FLIP_CONFIRM_STATE",
                    {"direction": "", "count": 0, "last_bar_key": ""},
                )
                if not isinstance(_flip_state, dict):
                    _flip_state = {
                        "direction": "", "count": 0, "last_bar_key": ""
                    }
                    LIVE_CONFIG["_USA_REGULAR_FLIP_CONFIRM_STATE"] = _flip_state

                if _usa_regular_session == "REGULAR":
                    # 10.13.01: USA DataFrame은 pd.DataFrame(buf)로 생성되어
                    # index가 0..179의 RangeIndex다. index[-2]를 쓰면 버퍼 길이가
                    # 고정된 뒤 완료봉 키가 계속 '178'로 같아져 확인 카운터가 0/2에 고착된다.
                    # 실제 미국 1분봉의 minute_key(YYYYMMDDHHMM)를 사용해 봉 진행을 추적한다.
                    if len(df_lev) >= 2 and "minute_key" in df_lev.columns:
                        _completed_bar_ref = df_lev["minute_key"].iloc[-2]
                    else:
                        _completed_bar_ref = (
                            df_lev.index[-2] if len(df_lev) >= 2 else df_lev.index[-1]
                        )
                    _completed_bar_key = str(_completed_bar_ref).strip()
                    _previous_seen_bar_key = str(_flip_state.get("last_bar_key") or "")
                    _candidate_direction = str(
                        _flip_state.get("direction") or ""
                    ).upper().strip()
                    _candidate_count = max(
                        0, int(_flip_state.get("count", 0) or 0)
                    )

                    if (
                        prev_signal in ("BULLISH", "BEARISH")
                        and new_signal in ("BULLISH", "BEARISH")
                        and new_signal != prev_signal
                    ):
                        _new_completed_bar = _completed_bar_key != _previous_seen_bar_key
                        if _new_completed_bar:
                            _consecutive_completed_bar = False
                            if _candidate_direction == new_signal and _candidate_count > 0:
                                try:
                                    # KIS minute_key는 NY 현지 시각이므로 두 봉을 KST로 변환해 간격을 계산한다.
                                    _bar_delta_minutes = minute_key_elapsed_minutes(
                                        _previous_seen_bar_key,
                                        _completed_bar_key,
                                        source_timezone="America/New_York",
                                    )
                                    _consecutive_completed_bar = (
                                        _bar_delta_minutes == 1
                                    )
                                except Exception:
                                    _consecutive_completed_bar = False

                            _candidate_count = (
                                _candidate_count + 1
                                if _candidate_direction == new_signal
                                and _candidate_count > 0
                                and _consecutive_completed_bar
                                else 1
                            )
                            _candidate_direction = new_signal
                            _flip_state.update({
                                "direction": _candidate_direction,
                                "count": _candidate_count,
                                "last_bar_key": _completed_bar_key,
                            })
                            _flip_state["_last_logged_bar_key"] = _completed_bar_key

                        elif _candidate_direction != new_signal:
                            # 같은 완료봉 안에서 반대 방향 후보가 바뀌면 확인 횟수를 누적하지 않는다.
                            _candidate_direction = new_signal
                            _candidate_count = 0
                            _flip_state.update({
                                "direction": _candidate_direction,
                                "count": 0,
                                "last_bar_key": _completed_bar_key,
                            })

                        _required_flip_count = max(
                            2,
                            int(LIVE_CONFIG.get("USA_REGULAR_SIGNAL_CONFIRM_COUNT", 2) or 2),
                        )
                        _deep_reversal_score = int(
                            quant_result.get("USA_DEEP_REVERSAL_SCORE", 0) or 0
                        )
                        _strong_deep_reversal = (
                            bool(quant_result.get("USA_DEEP_REVERSAL", False))
                            and _deep_reversal_score >= 4
                        )
                        _resistance_breakout_fastpass = bool(
                            quant_result.get("USA_RESISTANCE_BREAKOUT_CONFIRMED", False)
                            and new_signal == "BULLISH"
                        )

                        # 10.17.01: the current completed close must still be beyond the
                        # actual structure boundary during the REGULAR 2-bar confirmation.
                        # Otherwise a previously changed internal state can be confirmed after
                        # price has already fallen back inside the swing range.
                        _structure_flip_allowed = True
                        _structure_flip_message = ""
                        _regular_core_engine = str(
                            quant_result.get("ENGINE") or quant_result.get("RESOLVED_ENGINE") or ""
                        ).upper().strip()
                        _is_fast_hl_bull = (
                            new_signal == "BULLISH"
                            and str(quant_result.get("MAJOR_SWING_3M_TRIGGER") or "").upper().strip()
                            == "STRUCTURE_BULLISH_FAST_HL_REBOUND"
                        )
                        if (
                            not _strong_deep_reversal
                            and not _is_fast_hl_bull
                            and _regular_core_engine == "USA_FIXED_TREND_1M"
                            and prev_signal in ("BULLISH", "BEARISH")
                        ):
                            try:
                                _structure_close_raw = quant_result.get("USA_STRUCTURE_COMPLETED_CLOSE")
                                _structure_close = (
                                    float(_structure_close_raw)
                                    if _structure_close_raw is not None else None
                                )
                            except (TypeError, ValueError):
                                _structure_close = None

                            if prev_signal == "BEARISH" and new_signal == "BULLISH":
                                try:
                                    _structure_trigger_raw = quant_result.get("USA_STRUCTURE_BULLISH_TRIGGER_PRICE")
                                    _structure_trigger = (
                                        float(_structure_trigger_raw)
                                        if _structure_trigger_raw is not None else None
                                    )
                                except (TypeError, ValueError):
                                    _structure_trigger = None
                                if (
                                    _structure_close is None
                                    or _structure_trigger is None
                                    or _structure_close <= _structure_trigger
                                ):
                                    _structure_flip_allowed = False
                                    _structure_message_close = (
                                        f"{_structure_close:.4f}" if _structure_close is not None else "NA"
                                    )
                                    _structure_message_trigger = (
                                        f"{_structure_trigger:.4f}" if _structure_trigger is not None else "NA"
                                    )
                                    _structure_flip_message = (
                                        f"BULL 차단 | close={_structure_message_close} "
                                        f"<= latest_LH_trigger={_structure_message_trigger}"
                                    )
                            elif prev_signal == "BULLISH" and new_signal == "BEARISH":
                                try:
                                    _structure_trigger_raw = quant_result.get("USA_STRUCTURE_BEARISH_TRIGGER_PRICE")
                                    _structure_trigger = (
                                        float(_structure_trigger_raw)
                                        if _structure_trigger_raw is not None else None
                                    )
                                except (TypeError, ValueError):
                                    _structure_trigger = None
                                if (
                                    _structure_close is None
                                    or _structure_trigger is None
                                    or _structure_close >= _structure_trigger
                                ):
                                    _structure_flip_allowed = False
                                    _structure_message_close = (
                                        f"{_structure_close:.4f}" if _structure_close is not None else "NA"
                                    )
                                    _structure_message_trigger = (
                                        f"{_structure_trigger:.4f}" if _structure_trigger is not None else "NA"
                                    )
                                    _structure_flip_message = (
                                        f"BEAR 차단 | close={_structure_message_close} "
                                        f">= support_break_trigger={_structure_message_trigger}"
                                    )

                        if not _structure_flip_allowed:
                            _blocked_direction = new_signal
                            new_signal = prev_signal
                            quant_result["TREND_DIRECTION"] = prev_signal
                            quant_result["USA_REGULAR_FLIP_CONFIRM_PENDING"] = False
                            quant_result["USA_REGULAR_FLIP_CANDIDATE"] = _blocked_direction
                            quant_result["USA_REGULAR_FLIP_CONFIRM_COUNT"] = 0
                            quant_result["USA_REGULAR_FLIP_CONFIRM_REQUIRED"] = _required_flip_count
                            _flip_state.update({
                                "direction": "",
                                "count": 0,
                                "last_bar_key": _completed_bar_key,
                            })
                            LIVE_CONFIG["TREND_DIRECTION"] = prev_signal
                            LIVE_CONFIG["PRICE_PATTERN_DIRECTION"] = prev_signal

                            # Align the hidden swing state with the direction actually kept.
                            _all_swing_states = LIVE_CONFIG.get("_MAJOR_SWING_3M_STATE")
                            _usa_swing_state = (
                                _all_swing_states.get("USA")
                                if isinstance(_all_swing_states, dict) else None
                            )
                            if isinstance(_usa_swing_state, dict):
                                _usa_swing_state["direction"] = prev_signal
                                _usa_swing_state["swing_direction"] = prev_signal
                                _usa_swing_state["swing_pending_reversal_direction"] = ""
                                _usa_swing_state["swing_pending_reversal_count"] = 0
                                _usa_swing_state["swing_pending_reversal_key"] = ""
                                _usa_swing_state["swing_pending_reversal_trigger"] = ""
                                _usa_swing_state["swing_last_switch_trigger"] = ""

                            reason = (
                                f"{reason} | 🛡️ [USA REGULAR STRUCTURE GATE] "
                                f"{prev_signal} 유지 | {_structure_flip_message}"
                            )
                            quant_result["REASON"] = reason
                            if _new_completed_bar:
                                log_to_file(
                                    f"🛡️ [USA REGULAR STRUCTURE GATE BLOCK] "
                                    f"{prev_signal} 유지 | candidate={_blocked_direction} | "
                                    f"{_structure_flip_message} | completed_bar={_completed_bar_key}"
                                )

                        elif _strong_deep_reversal or _resistance_breakout_fastpass:
                            if _resistance_breakout_fastpass:
                                _fastpass_reason = (
                                    "완료 1분봉 저항 돌파 2회 확인 "
                                    f"| resistance={float(quant_result.get('USA_RESISTANCE_BREAKOUT_RESISTANCE') or 0):.4f} "
                                    f"| close={float(quant_result.get('USA_RESISTANCE_BREAKOUT_CLOSE') or 0):.4f}"
                                )
                            else:
                                _fastpass_reason = f"Deep Reversal score={_deep_reversal_score}/5"
                            log_to_file(
                                f"⚡ [USA REGULAR FLIP FAST-PASS] "
                                f"{prev_signal}→{new_signal} | {_fastpass_reason}"
                            )
                            _flip_state.update({
                                "direction": "",
                                "count": 0,
                                "last_bar_key": _completed_bar_key,
                            })
                            quant_result["USA_REGULAR_FLIP_CONFIRM_PENDING"] = False

                        elif _candidate_count < _required_flip_count:
                            _blocked_direction = new_signal
                            new_signal = prev_signal
                            quant_result["TREND_DIRECTION"] = prev_signal
                            quant_result["USA_REGULAR_FLIP_CONFIRM_PENDING"] = True
                            quant_result["USA_REGULAR_FLIP_CANDIDATE"] = _blocked_direction
                            quant_result["USA_REGULAR_FLIP_CONFIRM_COUNT"] = _candidate_count
                            quant_result["USA_REGULAR_FLIP_CONFIRM_REQUIRED"] = _required_flip_count
                            LIVE_CONFIG["TREND_DIRECTION"] = prev_signal
                            LIVE_CONFIG["PRICE_PATTERN_DIRECTION"] = prev_signal
                            reason = (
                                f"{reason} | 🛡️ [USA REGULAR FLIP CONFIRM] "
                                f"{prev_signal}→{_blocked_direction} 보류 | "
                                f"완료 1분봉 {_candidate_count}/{_required_flip_count} 확인"
                            )
                            quant_result["REASON"] = reason
                            if _new_completed_bar:
                                log_to_file(
                                    f"🛡️ [USA REGULAR FLIP CONFIRM] "
                                    f"{prev_signal}→{_blocked_direction} 보류 | "
                                    f"completed_bar={_completed_bar_key} "
                                    f"count={_candidate_count}/{_required_flip_count}"
                                )

                        else:
                            log_to_file(
                                f"✅ [USA REGULAR FLIP CONFIRMED] "
                                f"{prev_signal}→{new_signal} | "
                                f"완료 1분봉 {_candidate_count}/{_required_flip_count}"
                            )
                            _flip_state.update({
                                "direction": "",
                                "count": 0,
                                "last_bar_key": _completed_bar_key,
                            })
                            quant_result["USA_REGULAR_FLIP_CONFIRM_PENDING"] = False

                    else:
                        # 방향이 기존 추세와 같거나 NEUTRAL이면 반대 후보의 연속 확인을 끊는다.
                        _flip_state.update({
                            "direction": "",
                            "count": 0,
                            "last_bar_key": _completed_bar_key,
                        })
                        quant_result["USA_REGULAR_FLIP_CONFIRM_PENDING"] = False
                else:
                    # 다른 세션에서는 확인 상태만 비우고 기존 방향 전환 로직을 그대로 사용한다.
                    _flip_state.update({
                        "direction": "", "count": 0, "last_bar_key": ""
                    })

            # 10.23.07: Strong KOR EMA recovery accelerates candidate review, but never approves a trade itself.
            # Count distinct EMA520 completed-bar keys only; repeated 10-second polling cannot add confirmations.
            _kor_ema_recovery_priority = False
            _kor_ema_recovery_confirm_count = 0
            _kor_ema_recovery_required_bars = max(
                2, int(LIVE_CONFIG.get("KOR_EMA_RECOVERY_CONFIRM_BARS", 2) or 2)
            )
            _kor_recovery_session_date = datetime.now(
                ZoneInfo("Asia/Seoul")
            ).strftime("%Y-%m-%d")
            _kor_recovery_bar_key = str(
                quant_result.get("EMA520_BAR_KEY") or _green_track_bar_key or ""
            ).strip()
            _kor_recovery_state = LIVE_CONFIG.get("_KOR_EMA_RECOVERY_OVERRIDE_STATE") or {}
            if not isinstance(_kor_recovery_state, dict):
                _kor_recovery_state = {}

            _kor_recovery_candidate_active = bool(
                mode == "KOR"
                and not bool(quant_result.get("SESSION_EMA_ENGINE_ENABLED", False))
                and bool(LIVE_CONFIG.get("KOR_EMA_RECOVERY_REVIEW_ENABLED", True))
                and prev_signal == "BEARISH"
                and str(new_signal or "").upper().strip() == "BULLISH"
                and str(quant_result.get("MAJOR_SWING_3M_STRUCTURE") or "NEUTRAL").upper().strip() == "NEUTRAL"
            )
            _kor_recovery_conditions_ok = False
            if _kor_recovery_candidate_active:
                try:
                    _kor_recovery_ema5 = float(quant_result.get("EMA5_VALUE"))
                    _kor_recovery_ema20 = float(quant_result.get("EMA20_VALUE"))
                    _kor_recovery_close = float(quant_result.get("EMA520_CLOSE"))
                    _kor_recovery_slope = float(quant_result.get("EMA20_SLOPE_PCT"))
                    _kor_recovery_trend_slope = float(quant_result.get("EMA20_TREND_SLOPE_PCT"))
                    _kor_recovery_gap_pct = float(quant_result.get("EMA5_EMA20_GAP_PCT"))
                    _kor_recovery_close_gap_pct = float(quant_result.get("EMA520_CLOSE_VS_EMA20_PCT"))
                    _kor_recovery_conditions_ok = bool(
                        _kor_recovery_ema5 > _kor_recovery_ema20
                        and _kor_recovery_close > _kor_recovery_ema20
                        and _kor_recovery_slope > 0.0
                        and _kor_recovery_trend_slope > 0.0
                        and _kor_recovery_gap_pct > 0.0
                        and _kor_recovery_close_gap_pct > 0.0
                        and str(quant_result.get("EMA20_TREND_DIRECTION") or "").upper().strip() == "BULLISH"
                        and str(quant_result.get("EMA520_ALIGNED_DIRECTION") or "").upper().strip() == "BULLISH"
                        and bool(quant_result.get("MAJOR_SWING_ENTRY_FILTER_ALLOWED", False))
                    )
                except (TypeError, ValueError):
                    _kor_recovery_conditions_ok = False

                _same_recovery_chain = bool(
                    str(_kor_recovery_state.get("session_date") or "") == _kor_recovery_session_date
                    and str(_kor_recovery_state.get("previous_direction") or "") == prev_signal
                    and str(_kor_recovery_state.get("candidate_direction") or "") == "BULLISH"
                )
                if not _same_recovery_chain:
                    _kor_recovery_state = {
                        "session_date": _kor_recovery_session_date,
                        "previous_direction": prev_signal,
                        "candidate_direction": "BULLISH",
                        "last_bar_key": "",
                        "count": 0,
                    }

                _last_recovery_bar_key = str(_kor_recovery_state.get("last_bar_key") or "")
                try:
                    _last_recovery_count = max(0, int(_kor_recovery_state.get("count", 0) or 0))
                except (TypeError, ValueError):
                    _last_recovery_count = 0

                if not _kor_recovery_conditions_ok:
                    # A failed completed-bar condition breaks the consecutive recovery chain.
                    _kor_recovery_count = 0
                    _kor_recovery_state["last_bar_key"] = _kor_recovery_bar_key
                elif _kor_recovery_bar_key and _kor_recovery_bar_key != _last_recovery_bar_key:
                    _kor_recovery_count = _last_recovery_count + 1
                    _kor_recovery_state["last_bar_key"] = _kor_recovery_bar_key
                else:
                    # Same bar polled again: retain the count without incrementing it.
                    _kor_recovery_count = _last_recovery_count

                _kor_recovery_state["count"] = _kor_recovery_count
                LIVE_CONFIG["_KOR_EMA_RECOVERY_OVERRIDE_STATE"] = _kor_recovery_state
                _kor_ema_recovery_confirm_count = _kor_recovery_count
                _kor_ema_recovery_priority = bool(
                    _kor_recovery_conditions_ok
                    and _kor_ema_recovery_confirm_count >= _kor_ema_recovery_required_bars
                )
            else:
                LIVE_CONFIG["_KOR_EMA_RECOVERY_OVERRIDE_STATE"] = {}
                _kor_ema_recovery_confirm_count = 0

            quant_result["KOR_EMA_RECOVERY_REVIEW_PRIORITY"] = bool(_kor_ema_recovery_priority)
            quant_result["KOR_EMA_RECOVERY_CONFIRM_COUNT"] = int(_kor_ema_recovery_confirm_count)
            quant_result["KOR_EMA_RECOVERY_REQUIRED_BARS"] = int(_kor_ema_recovery_required_bars)
            quant_result["KOR_EMA_RECOVERY_BAR_KEY"] = _kor_recovery_bar_key

            # 10.16.09: KOR은 모든 엔진/보조 신호 이후에 고정 기준가 사전 필터를 적용한다.
            # USA는 10.16.10에서 피벗 지지/저항 구조 가드로 대체하고 Deep Reversal에도 같은 조건을 적용한다.
            # KOR 기준가는 마지막으로 허용된 방향 전환의 완료 1분봉 종가이며, 매 분마다 갱신하지 않는다.
            # 후보 전환 방향으로 기준 종가 대비 ±0.30% 움직여야 전환을 허용한다.
            # 형성 중인 df_lev[-1]은 사용하지 않고 최신 완료봉 df_lev[-2]만 사용한다.
            _close_prefilter_pct = max(
                0.0,
                float(
                    LIVE_CONFIG.get("MAJOR_SWING_CLOSE_CHANGE_PREFILTER_PCT", 0.30)
                    or 0.30
                ),
            )
            _close_prefilter_candidate = str(new_signal or "").upper().strip()
            _close_prefilter_previous = str(prev_signal or "").upper().strip()
            _close_prefilter_price = None
            _close_prefilter_anchor_price = None
            _close_prefilter_reference_price = None
            _close_prefilter_change_pct = None
            _close_prefilter_bar_key = ""
            _close_prefilter_blocked = False
            _close_prefilter_anchor_initialized = False
            _close_prefilter_session_date = _session_date(mode)

            try:
                _close_prefilter_price_col = (
                    "stck_prpr" if "stck_prpr" in df_lev.columns else "close"
                )
                if len(df_lev) >= 2 and _close_prefilter_price_col in df_lev.columns:
                    _close_prefilter_raw_price = pd.to_numeric(
                        pd.Series([df_lev.iloc[-2].get(_close_prefilter_price_col)]),
                        errors="coerce",
                    ).iloc[0]
                    if pd.notna(_close_prefilter_raw_price) and float(_close_prefilter_raw_price) > 0:
                        _close_prefilter_price = float(_close_prefilter_raw_price)
                if "minute_key" in df_lev.columns and len(df_lev) >= 2:
                    _close_prefilter_bar_key = str(df_lev["minute_key"].iloc[-2])
                elif len(df_lev.index) >= 2:
                    _close_prefilter_bar_key = str(df_lev.index[-2])
            except Exception as _close_prefilter_error:
                log_to_file(
                    f"⚠️ [CLOSE CHANGE PREFILTER] {mode} 기준 종가 조회 실패: "
                    f"{type(_close_prefilter_error).__name__}: {_close_prefilter_error}"
                )

            _close_anchor_states = LIVE_CONFIG.get("_CLOSE_CHANGE_ANCHOR_STATE") or {}
            _close_anchor_state = dict(_close_anchor_states.get(mode) or {})
            _close_anchor_direction = str(
                _close_anchor_state.get("direction") or "NEUTRAL"
            ).upper().strip()
            _close_anchor_session = str(
                _close_anchor_state.get("session_date") or ""
            ).strip()
            try:
                _close_anchor_price = float(_close_anchor_state.get("price"))
            except (TypeError, ValueError):
                _close_anchor_price = None

            _close_anchor_valid = bool(
                _close_anchor_price is not None
                and _close_anchor_price > 0
                and _close_anchor_direction in ("BULLISH", "BEARISH")
                and _close_anchor_session == _close_prefilter_session_date
            )

            # 이전 상태에 기준가가 없거나 저장 방향과 현재 확정 방향이 어긋났다면,
            # 현재 완료 종가를 기준가로 한 번 초기화하고 그 주기의 반대 전환 후보는 차단한다.
            if (
                _close_prefilter_previous in ("BULLISH", "BEARISH")
                and (
                    not _close_anchor_valid
                    or _close_anchor_direction != _close_prefilter_previous
                )
                and _close_prefilter_price is not None
            ):
                _close_anchor_state = {
                    "price": _close_prefilter_price,
                    "bar_key": _close_prefilter_bar_key,
                    "direction": _close_prefilter_previous,
                    "session_date": _close_prefilter_session_date,
                }
                _close_anchor_states[mode] = _close_anchor_state
                _close_anchor_valid = True
                _close_anchor_price = _close_prefilter_price
                _close_anchor_direction = _close_prefilter_previous
                _close_prefilter_anchor_initialized = True

            if (
                _close_anchor_valid
                and not _close_prefilter_anchor_initialized
                and _close_prefilter_price is not None
                and _close_anchor_price is not None
                and _close_anchor_price > 0
            ):
                _close_prefilter_change_pct = (
                    (_close_prefilter_price / _close_anchor_price) - 1.0
                ) * 100.0
                _close_prefilter_reference_price = _close_anchor_price

            # 10.16.10: USA는 아래 구조 기반 지지/저항 가드가 반대전환을 판정하므로
            # 기존 '마지막 허용 전환 종가 대비 ±0.30%' 고정 기준가 필터를 적용하지 않는다.
            # KOR의 기존 고정 기준가 필터는 유지한다.
            if (
                MAIN_SIGNAL_SOURCE != "SESSION_EMA"
                and mode != "USA"
                and not bool(quant_result.get("MA10_ENGINE_ACTIVE", False))
                and not bool(quant_result.get("GREEN_POINT_BREAK_TRIGGERED", False))
                and _close_prefilter_candidate in ("BULLISH", "BEARISH")
                and _close_prefilter_candidate != _close_prefilter_previous
            ):
                if _close_prefilter_previous in ("BULLISH", "BEARISH"):
                    if _close_prefilter_price is None:
                        _close_prefilter_blocked = True
                    elif _close_prefilter_anchor_initialized or not _close_anchor_valid:
                        # 구버전에서 넘어왔거나 기준가가 유실된 첫 주기는 기준가 초기화만 수행.
                        _close_prefilter_blocked = True
                    elif _close_prefilter_change_pct is None:
                        _close_prefilter_blocked = True
                    elif _close_prefilter_candidate == "BULLISH":
                        _close_prefilter_blocked = (
                            _close_prefilter_change_pct < _close_prefilter_pct
                        )
                    else:
                        _close_prefilter_blocked = (
                            _close_prefilter_change_pct > -_close_prefilter_pct
                        )

                    if not _close_prefilter_blocked and _close_prefilter_price is not None:
                        # 실제 방향 전환이 허용된 순간에만 기준가를 갱신한다.
                        _close_anchor_state = {
                            "price": _close_prefilter_price,
                            "bar_key": _close_prefilter_bar_key,
                            "direction": _close_prefilter_candidate,
                            "session_date": _close_prefilter_session_date,
                        }
                        _close_anchor_states[mode] = _close_anchor_state
                        _close_anchor_price = _close_prefilter_price
                        _close_anchor_direction = _close_prefilter_candidate
                elif _close_prefilter_price is not None:
                    # NEUTRAL에서 최초 방향을 확정하는 경우는 반대 전환이 아니므로 기준가만 설정한다.
                    _close_anchor_state = {
                        "price": _close_prefilter_price,
                        "bar_key": _close_prefilter_bar_key,
                        "direction": _close_prefilter_candidate,
                        "session_date": _close_prefilter_session_date,
                    }
                    _close_anchor_states[mode] = _close_anchor_state
                    _close_anchor_price = _close_prefilter_price
                    _close_anchor_direction = _close_prefilter_candidate
                    _close_anchor_valid = True
            elif (
                _close_prefilter_candidate in ("BULLISH", "BEARISH")
                and _close_prefilter_candidate == _close_prefilter_previous
                and not _close_anchor_valid
                and _close_prefilter_price is not None
            ):
                # 현재 확정 방향이 유지되는 첫 주기라면 현재 완료 종가를 초기 기준가로 설정한다.
                _close_anchor_state = {
                    "price": _close_prefilter_price,
                    "bar_key": _close_prefilter_bar_key,
                    "direction": _close_prefilter_candidate,
                    "session_date": _close_prefilter_session_date,
                }
                _close_anchor_states[mode] = _close_anchor_state
                _close_anchor_price = _close_prefilter_price
                _close_anchor_direction = _close_prefilter_candidate
                _close_anchor_valid = True

            if _close_prefilter_blocked and MAIN_SIGNAL_SOURCE not in ("SWING_BOS_5M", "EMA520"):
                _blocked_close_candidate = _close_prefilter_candidate
                new_signal = (
                    _close_prefilter_previous
                    if _close_prefilter_previous in ("BULLISH", "BEARISH")
                    else "NEUTRAL"
                )
                quant_result["TREND_DIRECTION"] = new_signal
                quant_result["CLOSE_CHANGE_PREFILTER_BLOCKED"] = True
                quant_result["CLOSE_CHANGE_PREFILTER_CANDIDATE"] = _blocked_close_candidate
                quant_result["CLOSE_CHANGE_PREFILTER_CHANGE_PCT"] = _close_prefilter_change_pct
                quant_result["CLOSE_CHANGE_PREFILTER_THRESHOLD_PCT"] = _close_prefilter_pct
                quant_result["CLOSE_CHANGE_PREFILTER_BAR_KEY"] = _close_prefilter_bar_key
                if _close_prefilter_change_pct is not None and _close_prefilter_reference_price is not None:
                    _close_prefilter_note = (
                        f"🛡️ [CLOSE CHANGE PREFILTER] {_blocked_close_candidate} 차단 "
                        f"| 고정 기준가 대비 변화={_close_prefilter_change_pct:+.3f}% "
                        f"| 기준가={_close_prefilter_reference_price:.4f} "
                        f"| 완료 종가={_close_prefilter_price:.4f}"
                    )
                elif _close_prefilter_anchor_initialized and _close_prefilter_price is not None:
                    _close_prefilter_note = (
                        f"🛡️ [CLOSE CHANGE PREFILTER] {_blocked_close_candidate} 차단 "
                        f"| 기준가 초기화={_close_prefilter_price:.4f} "
                        f"| 다음 완료봉부터 기준가 대비 변화율 확인"
                    )
                else:
                    _close_prefilter_note = (
                        f"🛡️ [CLOSE CHANGE PREFILTER] {_blocked_close_candidate} 차단 "
                        f"| 기준가/완료봉 종가 자료 부족"
                    )
                _close_prefilter_note += (
                    f" | 필요조건: BULLISH는 기준가 대비 +{_close_prefilter_pct:.2f}% 이상, "
                    f"BEARISH는 기준가 대비 -{_close_prefilter_pct:.2f}% 이하 "
                    f"| bar={_close_prefilter_bar_key or 'NA'}"
                )
                reason = f"{reason} | {_close_prefilter_note}"
                quant_result["REASON"] = reason
                _close_prefilter_log_key = (
                    f"{mode}:{_close_prefilter_bar_key}:{_blocked_close_candidate}"
                )
                if LIVE_CONFIG.get("_CLOSE_CHANGE_PREFILTER_LAST_LOG_KEY") != _close_prefilter_log_key:
                    log_to_file(_close_prefilter_note)
                    LIVE_CONFIG["_CLOSE_CHANGE_PREFILTER_LAST_LOG_KEY"] = _close_prefilter_log_key
            else:
                quant_result["CLOSE_CHANGE_PREFILTER_BLOCKED"] = False

            # 공유 실행 경로(KOR early-entry 포함)도 아래에서 이 기준가를 사용한다.
            _close_prefilter_anchor_price = (
                _close_anchor_price
                if _close_anchor_valid and _close_anchor_price is not None and _close_anchor_price > 0
                else None
            )
            LIVE_CONFIG["_CLOSE_CHANGE_ANCHOR_STATE"] = _close_anchor_states
            quant_result["CLOSE_CHANGE_PREFILTER_ANCHOR_PRICE"] = _close_prefilter_anchor_price
            quant_result["CLOSE_CHANGE_PREFILTER_ANCHOR_DIRECTION"] = _close_anchor_direction

            entry_filter_allowed = bool(
                quant_result.get("MAJOR_SWING_ENTRY_FILTER_ALLOWED", True)
            )
            if MAIN_SIGNAL_SOURCE in ("SWING_BOS_5M", "EMA520") and not ema520_warmup_active:
                entry_filter_allowed = True
                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = True
                quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = "SWING20_STRUCTURE_PRIMARY"
            # 11.10.04: Legacy Samsung gap-open override is disabled; EMA520 alone creates first entries.
            kor_gap_open_entry_active = False
            if (
                MAIN_SIGNAL_SOURCE != "SESSION_EMA"
                and isinstance(_kor_gap_open_entry_ctx, dict)
                and bool(LIVE_CONFIG.get("KOR_GAP_OPEN_OVERRIDE_ENABLED", False))
                and not bool(quant_result.get("SESSION_EMA_ENGINE_ENABLED", False))
            ):
                _kor_gap_direction = str(_kor_gap_open_entry_ctx.get("direction") or "").upper().strip()
                kor_gap_open_entry_active = _kor_gap_direction in ("BULLISH", "BEARISH")
                if kor_gap_open_entry_active:
                    new_signal = _kor_gap_direction
                    early_trade_signal = _kor_gap_direction
                    reason = (
                        f"KOR 09:00 Samsung gap entry | gap={float(_kor_gap_open_entry_ctx.get('gap_pct') or 0):+.3f}% "
                        f"| expected={float(_kor_gap_open_entry_ctx.get('expected_price') or 0):,.0f} "
                        f"| prior_close={float(_kor_gap_open_entry_ctx.get('prior_close') or 0):,.0f} "
                        f"| target={_kor_gap_open_entry_ctx.get('target')}"
                    )
                    quant_result["TREND_DIRECTION"] = _kor_gap_direction
                    quant_result["FINAL_SIGNAL_DIRECTION"] = _kor_gap_direction
                    quant_result["SIGNAL"] = _kor_gap_direction
                    quant_result["SIGNAL_ENGINE"] = "KOR_PREOPEN_GAP_OPEN"
                    quant_result["MAJOR_SWING_3M_TRIGGER"] = "KOR_PREOPEN_GAP_OPEN"
                    quant_result["MAJOR_SWING_3M_FLIP_CONFIRMED"] = True
                    quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = True
                    quant_result["MAJOR_SWING_ENTRY_FILTER_SCORE"] = 0
                    quant_result["MAJOR_SWING_ENTRY_FILTER_MIN_SCORE"] = 0
                    quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = "KOR opening gap rule; regular entry filter bypassed for this one-time opening order"
                    quant_result["EMA520_WARMUP_ACTIVE"] = False
                    quant_result["KOR_GAP_OPEN_ENTRY"] = True
                    quant_result["KOR_GAP_OPEN_ENTRY_DATE"] = str(_kor_gap_open_entry_ctx.get("session_date") or "")
                    quant_result["KOR_GAP_OPEN_GAP_PCT"] = float(_kor_gap_open_entry_ctx.get("gap_pct") or 0)
                    quant_result["KOR_GAP_OPEN_EXPECTED_PRICE"] = float(_kor_gap_open_entry_ctx.get("expected_price") or 0)
                    quant_result["KOR_GAP_OPEN_PRIOR_CLOSE"] = float(_kor_gap_open_entry_ctx.get("prior_close") or 0)
                    quant_result["REASON"] = reason
                    ema520_warmup_active = False
                    entry_filter_allowed = True
                    LIVE_CONFIG["_KOR_GAP_OPEN_ENTRY_IN_PROGRESS"] = {
                        "session_date": str(_kor_gap_open_entry_ctx.get("session_date") or ""),
                        "direction": _kor_gap_direction,
                        "expires_at": time.time() + 55.0,
                    }
                    log_to_file(
                        f"🚦 [KOR OPEN GAP APPLY] {prev_signal}→{new_signal} "
                        f"| target={_kor_gap_open_entry_ctx.get('target')} "
                        f"| gap={float(_kor_gap_open_entry_ctx.get('gap_pct') or 0):+.3f}% "
                        "| special 09:00 order gates enabled; regular KOR session begins at 09:00"
                    )
            # 11.25.04: A confirmed 5m BOS/CHoCH latch owns final direction; 1m EMA20 alignment and persistence gate new entries.
            _gainz_event = None
            _gainz_new_signal_event = False
            _ema_primary_countertrend_observation = False
            _ema_primary_bos_exit_only = False
            _ema_primary_action = ""
            _usa_day_sox_strategy_active = bool(
                MAIN_SIGNAL_SOURCE == "SWING_BOS_5M"
                and mode == "USA"
                and str(LIVE_CONFIG.get("USA_SESSION") or get_usa_session()).upper().strip() == "DAY"
                and False  # EMA-primary mode: legacy SOX pullback cannot create independent entries.
            )
            _usa_day_sox_strategy_result = {}
            _bos_entry_trigger = False
            if MAIN_SIGNAL_SOURCE in ("GAINZALGO", "SWING_BOS_5M", "EMA520", "SESSION_EMA"):
                try:
                    if _usa_day_sox_strategy_active:
                        _macro_snapshot = LIVE_CONFIG.get("_SOX_DIRECTION_MONITOR_LAST_SNAPSHOT")
                        _macro_snapshot = _macro_snapshot if isinstance(_macro_snapshot, dict) else {}
                        _macro_age = max(
                            0.0,
                            time.time() - float(LIVE_CONFIG.get("_SOX_DIRECTION_MONITOR_LAST_SNAPSHOT_TS") or 0.0),
                        )
                        _macro_metrics = _macro_snapshot.get("metrics")
                        _macro_metrics = _macro_metrics if isinstance(_macro_metrics, dict) else {}
                        _sox_metric = _macro_metrics.get("^SOX")
                        _sox_metric = _sox_metric if _macro_age <= 180.0 and isinstance(_sox_metric, dict) else {}
                        _usa_day_sox_strategy_result = evaluate_usa_sox_trend_pullback(
                            df_lev,
                            _sox_metric,
                            quant_result.get("SWING_BOS_5M_STATUS"),
                            quant_result.get("SWING_BOS_5M_DIRECTION"),
                            config={
                                "sox_intraday_max_age_min": LIVE_CONFIG.get("USA_DAY_SOX_INTRADAY_MAX_AGE_MIN", 10.0),
                                "max_last_bar_age_min": LIVE_CONFIG.get("USA_DAY_SOX_MAX_LAST_BAR_AGE_MIN", 3.0),
                                "sox_intraday_min_5m_pct": LIVE_CONFIG.get("USA_DAY_SOX_INTRADAY_MIN_5M_PCT", 0.08),
                                "sox_intraday_min_15m_pct": LIVE_CONFIG.get("USA_DAY_SOX_INTRADAY_MIN_15M_PCT", 0.20),
                                "sox_daily_min_change_pct": LIVE_CONFIG.get("USA_DAY_SOX_DAILY_MIN_CHANGE_PCT", 0.50),
                                "ema15_min_slope_pct": LIVE_CONFIG.get("USA_DAY_SOX_EMA15_MIN_SLOPE_PCT", 0.03),
                                "pullback_tolerance_pct": LIVE_CONFIG.get("USA_DAY_SOX_PULLBACK_TOLERANCE_PCT", 0.20),
                                "break_buffer_pct": LIVE_CONFIG.get("USA_DAY_SOX_BREAK_BUFFER_PCT", 0.02),
                                "rvol_min": LIVE_CONFIG.get("USA_DAY_SOX_RVOL_MIN", 1.10),
                            },
                            last_event_key=str(LIVE_CONFIG.get("_USA_DAY_SOX_PULLBACK_LAST_EVENT_KEY") or ""),
                        )
                        LIVE_CONFIG["_USA_DAY_SOX_PULLBACK_LAST_RESULT"] = dict(_usa_day_sox_strategy_result)
                        quant_result["USA_DAY_SOX_TREND_PULLBACK"] = dict(_usa_day_sox_strategy_result)
                        quant_result["USA_DAY_SOX_TREND_PULLBACK_ACTIVE"] = True
                        if isinstance(_usa_day_sox_strategy_result.get("event"), dict):
                            _gainz_event = dict(_usa_day_sox_strategy_result["event"])
                            LIVE_CONFIG["_USA_DAY_SOX_PULLBACK_LAST_EVENT_KEY"] = str(
                                _gainz_event.get("event_key") or ""
                            )
                            log_to_file(
                                f"✅ [USA DAY SOX TREND PULLBACK] {_gainz_event.get('direction')} "
                                f"| SOXL={float(_gainz_event.get('price') or 0):.4f} "
                                f"| RVOL={float(_gainz_event.get('rvol') or 0):.2f} "
                                f"| bar={_gainz_event.get('bar_key') or '-'} "
                                f"| {_gainz_event.get('reason') or ''}"
                            )
                        else:
                            _gainz_event = None
                            log_event_keepalive(
                                "USA_DAY_SOX_TREND_PULLBACK_WAIT",
                                f"⏳ [USA DAY SOX TREND PULLBACK] 신규 진입 대기 "
                                f"| {_usa_day_sox_strategy_result.get('reason') or '조건 미충족'}",
                                interval_sec=120,
                            )
                    elif MAIN_SIGNAL_SOURCE in ("SWING_BOS_5M", "EMA520", "SESSION_EMA"):
                        _ema_primary_direction = normalize_bos_direction(
                            quant_result.get("EMA520_CANDIDATE_DIRECTION")
                            or quant_result.get("TREND_DIRECTION")
                        )
                        _risk_observer_direction = normalize_bos_direction(
                            quant_result.get("SWING_BOS_5M_DIRECTION")
                        )
                        _bos_event_type = str(
                            quant_result.get("SWING_BOS_5M_EVENT_TYPE") or "NONE"
                        ).upper().strip()
                        _bos_bar_key = str(quant_result.get("SWING_BOS_5M_BAR_KEY") or "").strip()
                        _bos_event_key = str(
                            quant_result.get("SWING_BOS_5M_EVENT_KEY")
                            or f"{mode}:{_bos_bar_key}:{_risk_observer_direction}:{_bos_event_type}"
                        )
                        _bos_price_action_override = bool(
                            quant_result.get("SWING_BOS_5M_PRICE_ACTION_OVERRIDE", False)
                        )
                        _bos_status_for_action = str(
                            quant_result.get("SWING_BOS_5M_STATUS") or "WATCH"
                        ).upper().strip()
                        _bos_choch_algorithm_enabled = bool(
                            LIVE_CONFIG.get("BOS_CHOCH_5M_ALGORITHM_ENABLED", True)
                            and LIVE_CONFIG.get("SWING_BOS_5M_ENABLED", True)
                        )
                        _prior_final_states = LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE") or {}
                        _prior_final_state = (
                            _prior_final_states.get(mode)
                            if isinstance(_prior_final_states, dict) else {}
                        )
                        _prior_final_state = (
                            _prior_final_state if isinstance(_prior_final_state, dict) else {}
                        )
                        _prior_final_source = str(
                            _prior_final_state.get("direction_source") or ""
                        ).upper().strip()
                        _prior_final_bos_direction = normalize_bos_direction(
                            _prior_final_state.get("direction")
                        )
                        _current_direction_session_date = "".join(
                            ch for ch in str(
                                quant_result.get("EMA520_SESSION_DATE") or _session_date(mode) or ""
                            ) if ch.isdigit()
                        )[:8]
                        _prior_final_session_date = "".join(
                            ch for ch in str(_prior_final_state.get("session_date") or "")
                            if ch.isdigit()
                        )[:8]
                        _prior_final_state_same_session = bool(
                            _current_direction_session_date
                            and _prior_final_session_date
                            and _current_direction_session_date == _prior_final_session_date
                        )
                        _bos_choch_authority_active = bool(
                            _bos_choch_algorithm_enabled
                            and (
                                (
                                    not _bos_price_action_override
                                    and _risk_observer_direction in ("BULLISH", "BEARISH")
                                    and _bos_status_for_action in ("CONFIRMED", "DATA_WAIT")
                                )
                                or (
                                    _prior_final_source == "BOS_CHOCH"
                                    and _prior_final_bos_direction in ("BULLISH", "BEARISH")
                                    and _prior_final_state_same_session
                                )
                            )
                        )
                        quant_result["BOS_CHOCH_5M_ALGORITHM_ENABLED"] = _bos_choch_algorithm_enabled
                        quant_result["BOS_CHOCH_5M_AUTHORITY_ACTIVE"] = _bos_choch_authority_active
                        _action_states = LIVE_CONFIG.setdefault("_EMA_PRIMARY_BOS_ACTION_STATE", {})
                        _action_state = _action_states.get(mode) if isinstance(_action_states, dict) else {}
                        if not isinstance(_action_state, dict):
                            _action_state = {}
                        if (
                            _ema_primary_direction in ("BULLISH", "BEARISH")
                            and str(_action_state.get("ema_direction") or "").upper().strip()
                            != _ema_primary_direction
                            and not _bos_choch_authority_active
                        ):
                            _action_state = {
                                "ema_direction": _ema_primary_direction,
                                "last_event_key": "",
                                "last_event_type": "",
                                "last_bos_direction": "NEUTRAL",
                                "last_bar_key": "",
                                "consumed_at": 0.0,
                            }
                            _action_states[mode] = _action_state
                        _bos_fresh_for_action = bool(
                            quant_result.get("SWING_BOS_5M_NEW_EVENT", False)
                            and _bos_event_key
                            and _bos_event_key != str(_action_state.get("last_event_key") or "")
                        )
                        _ema_direction_changed = bool(
                            quant_result.get("EMA520_ACTIONABLE_DIRECTION_CHANGED", quant_result.get("EMA520_DIRECTION_CHANGED", False))
                            and not ema520_warmup_active
                        )

                        # Persist the active session EMA direction event.
                        # Cross-timeframe signals never confirm this direction; 5m risk management keeps its separate
                        # warning and risk-exit-only path.
                        _direction_event_states = LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE")
                        if not isinstance(_direction_event_states, dict):
                            _direction_event_states = {}
                        _prior_direction_event_state = _direction_event_states.get(mode)
                        _initial_event_direction = (
                            prev_signal
                            if prev_signal in ("BULLISH", "BEARISH")
                            else _ema_primary_direction
                        )
                        _bos_direction_event_new = bool(
                            quant_result.get(
                                "SWING_BOS_5M_DIRECTION_EVENT",
                                quant_result.get("SWING_BOS_5M_NEW_EVENT", False),
                            )
                            and not _bos_price_action_override
                        )
                        _bos_event_type_for_direction = _bos_event_type
                        # Seed the latch from an already-persisted structural direction
                        # when the event-state record is absent or being migrated.
                        if (
                            _bos_choch_authority_active
                            and not _bos_price_action_override
                            and _prior_final_source != "BOS_CHOCH"
                            and _risk_observer_direction in ("BULLISH", "BEARISH")
                        ):
                            _bos_direction_event_new = True
                            if _bos_event_type_for_direction not in ("BOS", "CHOCH", "IMPULSE"):
                                _bos_event_type_for_direction = "BOS"
                            if not _bos_event_key:
                                _bos_event_key = f"RECOVERED:{mode}:{_bos_bar_key}:{_risk_observer_direction}"
                        _bos_confirm_bar_key_for_direction = (
                            str(quant_result.get("SWING_BOS_5M_PRICE_ACTION_CONFIRM_BAR_KEY") or "")
                            if bool(quant_result.get("SWING_BOS_5M_PRICE_ACTION_OVERRIDE", False))
                            else ""
                        )
                        _direction_event_state = update_final_direction_event_state(
                            _prior_direction_event_state,
                            session_date=str(quant_result.get("EMA520_SESSION_DATE") or _session_date(mode)),
                            initial_direction=_initial_event_direction,
                            ema_direction=_ema_primary_direction,
                            ema_direction_changed=_ema_direction_changed,
                            ema_bar_key=str(quant_result.get("EMA520_BAR_KEY") or ""),
                            bos_direction=_risk_observer_direction,
                            bos_event_type=_bos_event_type_for_direction,
                            bos_new_event=_bos_direction_event_new,
                            bos_event_key=_bos_event_key,
                            bos_bar_key=_bos_bar_key,
                            bos_confirm_bar_key=_bos_confirm_bar_key_for_direction,
                            source_timezone=("America/New_York" if mode == "USA" else "Asia/Seoul"),
                            allow_structural_direction=_bos_choch_algorithm_enabled,
                            direction_event_source=str(quant_result.get("DIRECTION_EVENT_SOURCE") or "SESSION_EMA"),
                        )
                        _direction_event_states[mode] = _direction_event_state
                        LIVE_CONFIG["_FINAL_DIRECTION_EVENT_STATE"] = _direction_event_states
                        _latched_bos_direction = normalize_bos_direction(
                            _direction_event_state.get("direction")
                        )
                        _bos_latch_active = bool(
                            _bos_choch_algorithm_enabled
                            and str(_direction_event_state.get("direction_source") or "").upper().strip() == "BOS_CHOCH"
                            and _latched_bos_direction in ("BULLISH", "BEARISH")
                        )
                        _bos_choch_authority_active = bool(
                            _bos_choch_authority_active or _bos_latch_active
                        )
                        quant_result["BOS_CHOCH_5M_AUTHORITY_ACTIVE"] = _bos_choch_authority_active
                        quant_result["BOS_CHOCH_5M_DIRECTION"] = (
                            _latched_bos_direction if _bos_latch_active else _risk_observer_direction
                        )
                        _ema_event_is_latest = bool(
                            _direction_event_state.get("ema_event_applied", False)
                        )
                        _bos_event_is_latest = bool(
                            _direction_event_state.get("bos_event_applied", False)
                        )

                        _whipsaw_states = LIVE_CONFIG.setdefault("_EMA520_WHIPSAW_GUARD_STATE", {})
                        if not isinstance(_whipsaw_states, dict):
                            _whipsaw_states = {}
                            LIVE_CONFIG["_EMA520_WHIPSAW_GUARD_STATE"] = _whipsaw_states
                        _whipsaw_previous_state = _whipsaw_states.get(mode)
                        if not isinstance(_whipsaw_previous_state, dict):
                            _whipsaw_previous_state = {}
                        _whipsaw_session_date = str(
                            quant_result.get("EMA520_SESSION_DATE") or _session_date(mode)
                        )
                        _whipsaw_previous_same_date = (
                            str(_whipsaw_previous_state.get("session_date") or "") == _whipsaw_session_date
                        )
                        _whipsaw_previous_daily_count = (
                            int(_whipsaw_previous_state.get("daily_whipsaw_count", 0) or 0)
                            if _whipsaw_previous_same_date else 0
                        )
                        _whipsaw_previous_stage = int(
                            _whipsaw_previous_state.get("cooldown_stage", 0) or 0
                        )
                        _whipsaw_previous_until_ts = float(
                            _whipsaw_previous_state.get("cooldown_until_ts", 0.0) or 0.0
                        )
                        _whipsaw_state = update_ema_whipsaw_state(
                            _whipsaw_previous_state,
                            session_date=_whipsaw_session_date,
                            previous_direction=quant_result.get("EMA520_ACTIONABLE_PREVIOUS_DIRECTION", quant_result.get("EMA520_PREVIOUS_DIRECTION")),
                            direction=quant_result.get("EMA520_CANDIDATE_DIRECTION", _ema_primary_direction),
                            direction_changed=bool(quant_result.get("EMA520_ACTIONABLE_DIRECTION_CHANGED", False)),
                            bar_key=str(quant_result.get("EMA520_BAR_KEY") or ""),
                            window_minutes=int(LIVE_CONFIG.get("EMA520_WHIPSAW_RECOVERY_WINDOW_MINUTES", 10) or 10),
                            source_timezone=("America/New_York" if mode == "USA" else "Asia/Seoul"),
                            max_daily_trades=int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 6) or 6),
                        )
                        _whipsaw_states[mode] = _whipsaw_state
                        _whipsaw_cooldown_until_ts = float(
                            _whipsaw_state.get("cooldown_until_ts", 0.0) or 0.0
                        )
                        _whipsaw_cooldown_remaining_minutes = max(
                            0.0, (_whipsaw_cooldown_until_ts - time.time()) / 60.0
                        )
                        quant_result["EMA520_WHIPSAW_RECOVERY_SEEN"] = bool(_whipsaw_state.get("quick_recovery_seen", False))
                        quant_result["EMA520_WHIPSAW_FLIP_COUNT_10M"] = int(_whipsaw_state.get("flip_count_10m", 0) or 0)
                        quant_result["EMA520_WHIPSAW_COUNT_10M"] = int(_whipsaw_state.get("whipsaw_count_10m", 0) or 0)
                        quant_result["EMA520_WHIPSAW_COOLDOWN_REMAINING_MINUTES"] = _whipsaw_cooldown_remaining_minutes
                        quant_result["EMA520_WHIPSAW_COOLDOWN_STAGE"] = int(_whipsaw_state.get("cooldown_stage", 0) or 0)
                        quant_result["EMA520_WHIPSAW_CONSECUTIVE_CYCLES"] = int(_whipsaw_state.get("consecutive_whipsaw_cycles", 0) or 0)
                        quant_result["EMA520_WHIPSAW_DAILY_COUNT"] = int(_whipsaw_state.get("daily_whipsaw_count", 0) or 0)
                        quant_result["EMA520_WHIPSAW_DAILY_LIMIT"] = int(_whipsaw_state.get("daily_whipsaw_limit", 6) or 6)
                        quant_result["EMA520_WHIPSAW_SHUTDOWN"] = bool(_whipsaw_state.get("shutdown", False))

                        _whipsaw_pending_map_for_lock = LIVE_CONFIG.get("EMA520_WHIPSAW_LIQUIDATION_PENDING") or {}
                        if not isinstance(_whipsaw_pending_map_for_lock, dict):
                            _whipsaw_pending_map_for_lock = {}
                        _whipsaw_daily_shutdown = bool(_whipsaw_state.get("shutdown", False))
                        _whipsaw_global_block = bool(
                            _whipsaw_pending_map_for_lock or _whipsaw_daily_shutdown
                        )
                        LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK"] = _whipsaw_global_block
                        if _whipsaw_global_block:
                            LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK_REASON"] = (
                                "EMA520_WHIPSAW_LIQUIDATION_PENDING"
                                if _whipsaw_pending_map_for_lock
                                else "EMA520_WHIPSAW_DAILY_LIMIT"
                            )
                        else:
                            LIVE_CONFIG.pop("EMA520_WHIPSAW_BUY_BLOCK_REASON", None)

                        if (
                            int(_whipsaw_state.get("cooldown_stage", 0) or 0) != _whipsaw_previous_stage
                            or _whipsaw_cooldown_until_ts != _whipsaw_previous_until_ts
                        ):
                            _wait_minutes = int(
                                _whipsaw_state.get("cooldown_duration_minutes", 0) or 0
                            )
                            log_to_file(
                                f"⏳ [EMA WHIPSAW COOLDOWN] {mode} "
                                f"완료 왕복={int(_whipsaw_state.get('consecutive_whipsaw_cycles', 0) or 0)} "
                                f"| 단계={int(_whipsaw_state.get('cooldown_stage', 0) or 0)} "
                                f"| 이번 대기={_wait_minutes}분 "
                                f"| 남은 대기={_whipsaw_cooldown_remaining_minutes:.1f}분 "
                                f"| MAX_DAILY_TRADES={int(LIVE_CONFIG.get('MAX_DAILY_TRADES', 6) or 6)}"
                            )
                        if _whipsaw_state != _whipsaw_previous_state:
                            try:
                                save_engine_state()
                            except Exception as _whipsaw_save_error:
                                log_to_file(
                                    f"⚠️ [EMA WHIPSAW STATE SAVE] {mode} "
                                    f"{type(_whipsaw_save_error).__name__}: {_whipsaw_save_error}"
                                )
                        _whipsaw_daily_count = int(_whipsaw_state.get("daily_whipsaw_count", 0) or 0)
                        _whipsaw_daily_limit = int(_whipsaw_state.get("daily_whipsaw_limit", 6) or 6)
                        _whipsaw_new_completed_cycle = (
                            _whipsaw_daily_count > _whipsaw_previous_daily_count
                        )
                        if _whipsaw_new_completed_cycle:
                            _whipsaw_wait_minutes = int(
                                _whipsaw_state.get("cooldown_duration_minutes", 0) or 0
                            )
                            _whipsaw_from = str(_whipsaw_state.get("first_flip_from") or "-")
                            _whipsaw_to = str(_whipsaw_state.get("first_flip_to") or "-")
                            _whipsaw_return = str(_whipsaw_state.get("recovery_direction") or "-")
                            if _whipsaw_daily_shutdown:
                                _whipsaw_message = (
                                    f"🛑 [휩소 누적 한도 도달 — {mode}]\n"
                                    f"• 당일 완료 휩소: {_whipsaw_daily_count}/{_whipsaw_daily_limit}회\n"
                                    f"• 이번 휩소: {_whipsaw_from} → {_whipsaw_to} → {_whipsaw_return}\n"
                                    "• 당일 신규 자동매매: 중단\n"
                                    "• 보유 포지션 매도·손절·위험관리: 계속 허용\n"
                                    "• 당일 재개: /reset 실행 후 /auto on\n"
                                    "• /auto on만으로는 휩소 중단이 해제되지 않습니다."
                                )
                            else:
                                _whipsaw_message = (
                                    f"⚠️ [EMA 방향 휩소 감지 — {mode}]\n"
                                    f"• 완료 휩소: {_whipsaw_from} → {_whipsaw_to} → {_whipsaw_return}\n"
                                    f"• 당일 누적: {_whipsaw_daily_count}/{_whipsaw_daily_limit}회\n"
                                    f"• 연속 휩소 대기 단계: {int(_whipsaw_state.get('cooldown_stage', 0) or 0)}\n"
                                    f"• 이번 신규 자동매수 대기: {_whipsaw_wait_minutes}분\n"
                                    f"• 한도까지 남은 횟수: {max(0, _whipsaw_daily_limit - _whipsaw_daily_count)}회"
                                )
                            log_to_file(_whipsaw_message.replace("\n", " | "))
                            try:
                                send_telegram_message(_whipsaw_message)
                            except Exception as _whipsaw_alert_error:
                                log_to_file(
                                    f"⚠️ [EMA WHIPSAW TELEGRAM] {mode} "
                                    f"{type(_whipsaw_alert_error).__name__}: {_whipsaw_alert_error}"
                                )
                        _bos_prior_direction_for_action = normalize_bos_direction(
                            quant_result.get("SWING_BOS_5M_PRIOR_DIRECTION")
                        )
                        _bos_structure_bias_for_action = normalize_bos_direction(
                            quant_result.get("SWING_BOS_5M_STRUCTURE_BIAS")
                        )
                        _bos_status_for_action = str(
                            quant_result.get("SWING_BOS_5M_STATUS") or "WATCH"
                        ).upper().strip()
                        _ema_bos_actions = resolve_ema_primary_bos_actions(
                            _ema_primary_direction,
                            _risk_observer_direction,
                            _bos_event_type,
                            bool(_bos_direction_event_new and _bos_event_is_latest),
                            _ema_direction_changed,
                            bos_prior_direction=_bos_prior_direction_for_action,
                            bos_status=_bos_status_for_action,
                            bos_structure_bias=_bos_structure_bias_for_action,
                            current_final_direction=_direction_event_state.get("previous_direction") or prev_signal,
                            ema_event_is_latest=_ema_event_is_latest,
                            bos_event_is_latest=_bos_event_is_latest,
                            bos_ema_reference_direction=_ema_primary_direction,
                        )
                        # Keep the CHoCH observer active even when an EMA entry
                        # is selected in this same completed-bar polling cycle.
                        _ema_primary_bos_exit_only = bool(
                            _ema_bos_actions.get("bos_exit_only")
                            and not _bos_choch_authority_active
                        )
                        _ema_primary_countertrend_observation = bool(
                            _ema_bos_actions.get("countertrend_structure_observation")
                            and not _ema_primary_bos_exit_only
                        )
                        if (
                            _ema_direction_changed
                            and _ema_bos_actions.get("ema_entry_blocked_by_bos")
                        ):
                            log_to_file(
                                f"🛡️ [EMA BOS ALIGNMENT BLOCK] {mode} "
                                f"EMA={_ema_primary_direction} BOS={_risk_observer_direction} "
                                f"status={_bos_status_for_action} structure={_bos_structure_bias_for_action} "
                                "| countertrend EMA cross is observation-only; new entry blocked"
                            )
                        if _bos_fresh_for_action:
                            _action_state.update({
                                "ema_direction": _ema_primary_direction,
                                "last_event_key": _bos_event_key,
                                "last_event_type": _bos_event_type,
                                "last_bos_direction": _risk_observer_direction,
                                "last_bar_key": _bos_bar_key,
                                "consumed_at": time.time(),
                            })
                            _action_states[mode] = _action_state
                        _bos_price = float(
                            quant_result.get("SWING_BOS_5M_CLOSE")
                            or quant_result.get("EMA520_CLOSE")
                            or 0.0
                        )
                        _ema_price = float(quant_result.get("EMA520_CLOSE") or 0.0)
                        if _whipsaw_state.get("shutdown"):
                            _ema_primary_action = "WHIPSAW_SHUTDOWN"
                            _gainz_event = None
                        elif _bos_choch_authority_active:
                            if (
                                _bos_fresh_for_action
                                and _bos_status_for_action == "CONFIRMED"
                                and not _bos_price_action_override
                                and _risk_observer_direction in ("BULLISH", "BEARISH")
                            ):
                                _ema_primary_action = "BOS_CHOCH_DIRECTION_EVENT"
                                _ema_primary_countertrend_observation = False
                                _gainz_event = {
                                    "market": mode,
                                    "symbol": str(
                                        quant_result.get("SWING_BOS_5M_SOURCE_SYMBOL")
                                        or ("^SOX" if mode == "USA" else "KOR_CURRENT_LEV")
                                    ),
                                    "signal": "BUY" if _risk_observer_direction == "BULLISH" else "SELL",
                                    "direction": _risk_observer_direction,
                                    "interval": "5",
                                    "price": _bos_price,
                                    "bar_close_time_ms": 0,
                                    "event_key": f"BOS_CHOCH_5M:{mode}:{_bos_event_key}",
                                    "source": "BOS_CHOCH_5M",
                                    "event_type": _bos_event_type,
                                    "bar_key": _bos_bar_key,
                                    "reason": (
                                        f"완료 5분봉 {_bos_event_type} 확정 | "
                                        f"{quant_result.get('SWING_BOS_5M_REASON') or '스윙 구조 종가 돌파'}"
                                    ),
                                }
                            else:
                                _ema_primary_action = "BOS_CHOCH_HOLD"
                                _gainz_event = None
                        elif _ema_primary_bos_exit_only:
                            _ema_primary_action = "BOS_EXIT_ONLY"
                            _ema_primary_countertrend_observation = False
                            _gainz_event = None
                        elif bool(quant_result.get("EMA_1M_COUNTERTREND_EXIT_TRIGGERED", False)):
                            _ema_primary_action = "EMA_1M_COUNTERTREND_EXIT_ONLY"
                            _ema_primary_countertrend_observation = True
                            _gainz_event = None
                        elif _ema_bos_actions.get("ema_entry"):
                            _ema_primary_action = "EMA_ENTRY"
                            _gainz_event = {
                                "market": mode,
                                "symbol": "SOXL" if mode == "USA" else str(KOR_LEV),
                                "signal": "BUY" if _ema_primary_direction == "BULLISH" else "SELL",
                                "direction": _ema_primary_direction,
                                "ema_direction": _ema_primary_direction,
                                "interval": str(max(1, int(quant_result.get("SESSION_EMA_INTERVAL_MINUTES") or 1))),
                                "price": _ema_price,
                                "bar_close_time_ms": 0,
                                "event_key": f"EMA_PRIMARY_ENTRY:{mode}:{quant_result.get('EMA520_BAR_KEY') or ''}:{_ema_primary_direction}",
                                "source": "EMA_PRIMARY_ENTRY",
                                "event_type": "EMA_CROSS",
                                "bar_key": str(quant_result.get("EMA520_BAR_KEY") or ""),
                                "reason": str(
                                    quant_result.get("REASON")
                                    or f"완료 {int(quant_result.get('SESSION_EMA_INTERVAL_MINUTES') or 1)}분봉 "
                                       f"EMA{int(quant_result.get('SESSION_EMA_PERIOD') or 20)} 각도 확정"
                                ),
                            }

                        elif _ema_bos_actions.get("countertrend_structure_observation"):
                            _ema_primary_action = "COUNTERTREND_STRUCTURE_OBSERVATION"
                            _ema_primary_countertrend_observation = True
                            _gainz_event = None
                        else:
                            _gainz_event = None
                        quant_result["EMA_PRIMARY_ACTION"] = _ema_primary_action or "HOLD"
                        quant_result["EMA_PRIMARY_DIRECTION"] = _ema_primary_direction
                        quant_result["EMA_PRIMARY_CHOCH_OBSERVATION"] = bool(
                            _ema_bos_actions.get("choch_observation") and _bos_fresh_for_action
                        )
                        quant_result["EMA_PRIMARY_COUNTERTREND_STRUCTURE_OBSERVATION"] = bool(
                            _ema_primary_countertrend_observation and _bos_fresh_for_action
                        )
                        _risk_exit_primary_direction = _ema_primary_direction
                        if _bos_choch_authority_active:
                            _risk_latched_direction = normalize_bos_direction(
                                _direction_event_state.get("direction")
                            )
                            if (
                                str(_direction_event_state.get("direction_source") or "").upper().strip() == "BOS_CHOCH"
                                and _risk_latched_direction in ("BULLISH", "BEARISH")
                            ):
                                _risk_exit_primary_direction = _risk_latched_direction
                        _risk_exit_opposite_direction = (
                            "BEARISH" if _risk_exit_primary_direction == "BULLISH"
                            else "BULLISH" if _risk_exit_primary_direction == "BEARISH"
                            else "NEUTRAL"
                        )
                        _risk_candidate_direction = normalize_bos_direction(
                            quant_result.get("EMA_1M_COUNTERTREND_RISK_DIRECTION")
                        )
                        _risk_candidate_matches_primary = bool(
                            not _bos_choch_authority_active
                            or (
                                _risk_exit_opposite_direction in ("BULLISH", "BEARISH")
                                and _risk_candidate_direction == _risk_exit_opposite_direction
                            )
                        )
                        _ema_1m_countertrend_exit_triggered = bool(
                            quant_result.get("EMA_1M_COUNTERTREND_EXIT_TRIGGERED", False)
                            and _risk_candidate_matches_primary
                        )
                        quant_result["EMA_PRIMARY_BOS_EXIT_ONLY"] = False
                        quant_result["EMA_PRIMARY_BOS_EXIT_DIRECTION"] = str(
                            _risk_exit_primary_direction
                            if _ema_1m_countertrend_exit_triggered
                            else (
                                _ema_bos_actions.get("bos_exit_direction")
                                or _direction_event_state.get("previous_direction")
                                or prev_signal
                            )
                        ).upper().strip()
                        quant_result["EMA_PRIMARY_BOS_ACTION_EVENT_KEY"] = (
                            _bos_event_key if _bos_fresh_for_action else ""
                        )

                        # A fresh opposite confirmed BOS is queued once. The pending
                        # record survives later polling cycles so failed/partial exits
                        # can be retried without replaying the structural event.
                        _bos_exit_pending_map = LIVE_CONFIG.setdefault(
                            "_EMA_PRIMARY_BOS_EXIT_PENDING", {}
                        )
                        if not isinstance(_bos_exit_pending_map, dict):
                            _bos_exit_pending_map = {}
                            LIVE_CONFIG["_EMA_PRIMARY_BOS_EXIT_PENDING"] = _bos_exit_pending_map

                        _ema_1m_risk_event_key = str(
                            quant_result.get("EMA_1M_COUNTERTREND_EXIT_EVENT_KEY") or ""
                        ).strip()
                        _ema_1m_risk_event_handled = LIVE_CONFIG.setdefault(
                            "_EMA_1M_COUNTERTREND_EXIT_HANDLED", {}
                        )
                        if not isinstance(_ema_1m_risk_event_handled, dict):
                            _ema_1m_risk_event_handled = {}
                            LIVE_CONFIG["_EMA_1M_COUNTERTREND_EXIT_HANDLED"] = _ema_1m_risk_event_handled
                        _ema_1m_risk_new_event = bool(
                            _ema_1m_countertrend_exit_triggered
                            and _ema_1m_risk_event_key
                            and _ema_1m_risk_event_handled.get(mode) != _ema_1m_risk_event_key
                        )
                        _ema_risk_exit_new_event = False
                        if _ema_risk_exit_new_event:
                            if _ema_1m_risk_new_event:
                                _ema_1m_risk_event_handled[mode] = _ema_1m_risk_event_key
                                # Consume the cached one-shot pulse; the pending record now owns retries.
                                quant_result["EMA_1M_COUNTERTREND_EXIT_TRIGGERED"] = False
                            _risk_exit_source = (
                                "EMA_1M_COUNTERTREND"
                                if _ema_1m_risk_new_event else "5M_BOS"
                            )
                            _risk_exit_event_key = (
                                _ema_1m_risk_event_key
                                if _ema_1m_risk_new_event else str(_bos_event_key or "")
                            )
                            _risk_exit_reason = (
                                str(quant_result.get("EMA_1M_COUNTERTREND_RISK_REASON") or "")
                                if _ema_1m_risk_new_event else
                                "최신 완료 5분봉 반대 BOS 확정"
                            )
                            # Never replace a sell that is already pending verification/retry.
                            if not isinstance(_bos_exit_pending_map.get(mode), dict):
                                _bos_exit_pending_map[mode] = {
                                    "event_key": _risk_exit_event_key,
                                    "source": _risk_exit_source,
                                    "reason": _risk_exit_reason,
                                    "direction": quant_result["EMA_PRIMARY_BOS_EXIT_DIRECTION"],
                                    "created_at": time.time(),
                                    "retry_after": 0.0,
                                    "attempts": 0,
                                    "last_status": "NEW",
                                }
                                _risk_title = (
                                    "1분봉 반대추세 위험청산" if _ema_1m_risk_new_event
                                    else "5분봉 반대 BOS 위험청산"
                                )
                                _risk_detail = (
                                    f"• 근거: {_risk_exit_reason}\n"
                                    if _risk_exit_reason else ""
                                )
                                _risk_exit_direction_for_ticker = str(
                                    quant_result.get("EMA_PRIMARY_BOS_EXIT_DIRECTION") or ""
                                ).upper().strip()
                                _risk_exit_sell_ticker = (
                                    USA_LEV if _risk_exit_direction_for_ticker == "BULLISH" else
                                    USA_INV if _risk_exit_direction_for_ticker == "BEARISH" else ""
                                ) if mode == "USA" else (
                                    KOR_LEV if _risk_exit_direction_for_ticker == "BULLISH" else
                                    KOR_INV if _risk_exit_direction_for_ticker == "BEARISH" else ""
                                )
                                _risk_exit_opposite_ticker = (
                                    USA_INV if _risk_exit_sell_ticker == USA_LEV else
                                    USA_LEV if _risk_exit_sell_ticker == USA_INV else ""
                                ) if mode == "USA" else (
                                    KOR_INV if _risk_exit_sell_ticker == KOR_LEV else
                                    KOR_LEV if _risk_exit_sell_ticker == KOR_INV else ""
                                )
                                _risk_exit_position_line = (
                                    f"• 전략 보유분 전량 매도({_risk_exit_sell_ticker}) 요청하며, "
                                    f"반대 ETF({_risk_exit_opposite_ticker})는 매수하지 않습니다.\n"
                                    if _risk_exit_sell_ticker and _risk_exit_opposite_ticker
                                    else "• 전략 보유분만 전량 매도 요청하며 반대 ETF는 매수하지 않습니다.\n"
                                )
                                _bos_exit_notice = (
                                    f"🛡️ 📌 [{_risk_title}] {mode}\n"
                                    f"• 감지 시각: {_as_kst_datetime().strftime('%Y-%m-%d %H:%M:%S')} KST\n"
                                    f"{_risk_detail}"
                                    f"• 5분봉 최종 방향({quant_result['EMA_PRIMARY_BOS_EXIT_DIRECTION']})은 유지합니다.\n"
                                    f"{_risk_exit_position_line}"
                                    "• 수동 보호 종목은 자동청산 대상에서 제외합니다."
                                )
                                log_to_file(
                                    f"🛡️ [RISK MANAGEMENT EXIT SIGNAL] {mode} "
                                    f"source={_risk_exit_source} "
                                    f"direction={quant_result['EMA_PRIMARY_BOS_EXIT_DIRECTION']} "
                                    "exit-only queued; no opposite-side entry"
                                )
                                try:
                                    send_telegram_message(_bos_exit_notice)
                                except Exception as _bos_exit_notice_error:
                                    log_to_file(
                                        f"⚠️ [RISK EXIT TELEGRAM] {mode} "
                                        f"{type(_bos_exit_notice_error).__name__}: {_bos_exit_notice_error}"
                                    )

                        _bos_exit_pending = _bos_exit_pending_map.get(mode)
                        if isinstance(_bos_exit_pending, dict):
                            quant_result["EMA_PRIMARY_BOS_EXIT_ONLY"] = True
                            quant_result["EMA_PRIMARY_BOS_EXIT_DIRECTION"] = str(
                                _bos_exit_pending.get("direction") or _ema_primary_direction
                            ).upper().strip()
                            _bos_exit_retry_after = float(
                                _bos_exit_pending.get("retry_after") or 0.0
                            )
                            _last_order_result_for_bos_exit = get_current_order_result()
                            if not isinstance(_last_order_result_for_bos_exit, dict):
                                _last_order_result_for_bos_exit = {}
                            _last_order_status_for_bos_exit = str(
                                _last_order_result_for_bos_exit.get("status") or ""
                            ).upper().strip()
                            _last_order_side_for_bos_exit = str(
                                _last_order_result_for_bos_exit.get("side") or ""
                            ).upper().strip()
                            _last_order_no_for_bos_exit = str(
                                _last_order_result_for_bos_exit.get("order_no") or ""
                            ).strip()
                            _last_order_ticker_for_bos_exit = str(
                                _last_order_result_for_bos_exit.get("ticker") or ""
                            ).upper().strip()
                            _managed_bos_exit_tickers = (
                                {str(USA_LEV).upper(), str(USA_INV).upper()}
                                if mode == "USA"
                                else {str(KOR_LEV).upper(), str(KOR_INV).upper()}
                            )
                            _bos_exit_pending_order = bool(
                                _last_order_side_for_bos_exit == "SELL"
                                and _last_order_status_for_bos_exit in (
                                    "PENDING", "PARTIAL", "PENDING_CANCEL_UNCERTAIN",
                                    "SUBMISSION_UNKNOWN"
                                )
                                and _last_order_no_for_bos_exit
                                and _last_order_ticker_for_bos_exit in _managed_bos_exit_tickers
                            )
                            if is_observation_mode():
                                quant_result["EMA_PRIMARY_BOS_EXIT_PENDING"] = True
                                log_event_keepalive(
                                    f"BOS_EXIT_AUTO_OFF_{mode}",
                                    f"🟡 [RISK EXIT SIGNAL ONLY] {mode} AUTO OFF — "
                                    "실제 매도 주문 없음, /auto on 후 재평가",
                                    interval_sec=120,
                                )
                            elif not is_regular_auto_trade_session(
                                mode, "SELL", now_kst=_as_kst_datetime()
                            ):
                                _bos_exit_pending["retry_after"] = max(
                                    _bos_exit_retry_after, time.time() + 60.0
                                )
                                _bos_exit_pending["last_status"] = "SESSION_ORDER_TIME"
                                quant_result["EMA_PRIMARY_BOS_EXIT_PENDING"] = True
                                log_event_keepalive(
                                    f"BOS_EXIT_SESSION_WAIT_{mode}",
                                    f"⏳ [RISK EXIT SESSION WAIT] {mode} "
                                    "현재 매도 가능 시간이 아님 — 허용 세션에서 재시도",
                                    interval_sec=60,
                                )
                            elif _bos_exit_pending_order:
                                _bos_exit_pending["retry_after"] = max(
                                    _bos_exit_retry_after, time.time() + 15.0
                                )
                                _bos_exit_pending["last_status"] = _last_order_status_for_bos_exit
                                quant_result["EMA_PRIMARY_BOS_EXIT_PENDING"] = True
                                log_event_keepalive(
                                    f"BOS_EXIT_ORDER_PENDING_{mode}",
                                    f"⏳ [RISK EXIT ORDER PENDING] {mode} "
                                    f"ODNO={_last_order_no_for_bos_exit} — 기존 매도 주문 체결확인 중, 중복 주문 금지",
                                    interval_sec=30,
                                )
                            elif time.time() >= _bos_exit_retry_after:
                                _bos_exit_pending["attempts"] = int(
                                    _bos_exit_pending.get("attempts") or 0
                                ) + 1
                                _bos_exit_pending["last_status"] = "SUBMITTING"
                                try:
                                    _bos_exit_submit_ok = execute_decision(
                                        quant_result["EMA_PRIMARY_BOS_EXIT_DIRECTION"],
                                        df=df_lev,
                                        quant_result=quant_result,
                                        initial_entry_signal="NEUTRAL",
                                        initial_entry_allowed=False,
                                        entry_filter_allowed=False,
                                        exit_only=True,
                                    )
                                except Exception as _bos_exit_submit_error:
                                    _bos_exit_submit_ok = False
                                    log_to_file(
                                        f"❌ [RISK EXIT EXECUTION ERROR] {mode} "
                                        f"{type(_bos_exit_submit_error).__name__}: {_bos_exit_submit_error}"
                                    )
                                if _bos_exit_submit_ok:
                                    _bos_exit_pending_map.pop(mode, None)
                                    quant_result["EMA_PRIMARY_BOS_EXIT_PENDING"] = False
                                    quant_result["EMA_PRIMARY_BOS_EXIT_ONLY"] = False
                                    log_to_file(
                                        f"✅ [RISK EXIT PENDING CLEARED] {mode} "
                                        f"| attempts={_bos_exit_pending['attempts']} "
                                        "| exit-only execution completed"
                                    )
                                else:
                                    _bos_exit_pending["last_status"] = str(
                                        (get_current_order_result()).get("status")
                                        or "RETRY_REQUIRED"
                                    ).upper().strip()
                                    _bos_exit_pending["retry_after"] = (
                                        time.time() + 30.0
                                        if _bos_exit_pending["last_status"] == "PENDING"
                                        else time.time() + 5.0
                                    )
                                    quant_result["EMA_PRIMARY_BOS_EXIT_PENDING"] = True
                                    log_event_keepalive(
                                        f"BOS_EXIT_RETRY_{mode}",
                                        f"🟠 [RISK EXIT RETRY] {mode} "
                                        f"상태={_bos_exit_pending['last_status']} "
                                        f"| {int(_bos_exit_pending['retry_after'] - time.time())}초 후 재확인",
                                        interval_sec=15,
                                    )
                            else:
                                quant_result["EMA_PRIMARY_BOS_EXIT_PENDING"] = True

                        if _bos_fresh_for_action:
                            log_to_file(
                                f"🧭 [MA PRIMARY RISK MANAGER] {mode} "
                                f"EMA={_ema_primary_direction} risk_event={_bos_event_type} "
                                f"| action={_ema_primary_action or 'HOLD'} | event={_bos_event_key}"
                            )
                    else:
                        _gainz_event = calculate_gainzalgo_python_signal(df_lev, market=mode)
                except Exception as _gainz_read_error:
                    _error_label = "USA DAY SOX TREND PULLBACK" if _usa_day_sox_strategy_active else "GAINZALGO MAIN"
                    log_to_file(
                        f"⚠️ [{_error_label}] local calculation failed: "
                        f"{type(_gainz_read_error).__name__}: {_gainz_read_error}"
                    )
                    _gainz_event = None

                # 11.05.12: Do not let a short 3-bar GainzAlgo breakout buy bypass
                # the USA DAY 60-bar bearish-structure lock. A locked countertrend BUY
                # is deferred to the separate, stricter 20-bar recovery-breakout path below.
                # This guard is BUY-only; bearish signals and all order/exit risk controls remain intact.
                if (
                    MAIN_SIGNAL_SOURCE == "GAINZALGO"
                    and not _usa_day_sox_strategy_active
                    and isinstance(_gainz_event, dict)
                    and mode == "USA"
                    and get_usa_session() == "DAY"
                    and str(_gainz_event.get("direction") or "").upper().strip() == "BULLISH"
                    and bool(LIVE_CONFIG.get("USA_DAY_GAINZ_BULLISH_STRUCTURE_GUARD_ENABLED", True))
                ):
                    _gainz_structure_blocked = bool(
                        quant_result.get("USA_BULLISH_STRUCTURE_BLOCKED", False)
                    )
                    _gainz_breakout_lock = bool(
                        quant_result.get("USA_EMA520_BULLISH_REVERSAL_BREAKOUT_LOCK", False)
                    )
                    if _gainz_structure_blocked or _gainz_breakout_lock:
                        _gainz_trigger = str(quant_result.get("EMA520_TRIGGER") or "NA")
                        _gainz_pending_count = int(quant_result.get("EMA520_PENDING_COUNT") or 0)
                        _gainz_prior_peak = quant_result.get("USA_BULLISH_STRUCTURE_PRIOR_PEAK_CLOSE")
                        log_event_keepalive(
                            "USA_DAY_GAINZ_BULLISH_STRUCTURE_BLOCK",
                            f"🛡️ [USA DAY GAINZ BULLISH BLOCK] short-breakout BUY rejected "
                            f"| structure_blocked={_gainz_structure_blocked} "
                            f"| 60bar_lock={_gainz_breakout_lock} "
                            f"| QUANT={quant_result.get('TREND_DIRECTION', 'NA')} "
                            f"| pending={_gainz_pending_count} trigger={_gainz_trigger} "
                            f"| prior_peak={_gainz_prior_peak if _gainz_prior_peak is not None else 'NA'} "
                            f"| 20-bar recovery breakout required",
                            interval_sec=60,
                        )
                        _gainz_event = None

                # 10.31.04: USA early BULLISH order.
                # Two completed aligned pending bars are required, plus the existing
                # USA EMA20 early condition and release of the 60-bar breakout lock.
                # This creates an actionable 100%-allocation entry event only; it does
                # not weaken execute_decision's session, rapid-move, preflight, stop-loss,
                # re-entry, balance, spread, or available-quantity controls.
                if (
                    MAIN_SIGNAL_SOURCE == "GAINZALGO"
                    and _gainz_event is None
                    and mode == "USA"
                    and not ema520_warmup_active
                    and not _usa_day_sox_strategy_active
                ):
                    try:
                        _early_pending_direction = str(
                            quant_result.get("EMA520_PENDING_DIRECTION") or ""
                        ).upper().strip()
                        _early_pending_count = int(
                            quant_result.get("EMA520_PENDING_COUNT") or 0
                        )
                        _early_aligned_direction = str(
                            quant_result.get("EMA520_ALIGNED_DIRECTION") or ""
                        ).upper().strip()
                        _early_ema20_trend = str(
                            quant_result.get("EMA20_TREND_DIRECTION") or ""
                        ).upper().strip()
                        _early_bullish_active = bool(
                            quant_result.get("USA_EMA20_BULLISH_EARLY_ACTIVE", False)
                        )
                        _early_structure_blocked = bool(
                            quant_result.get("USA_BULLISH_STRUCTURE_BLOCKED", False)
                        )
                        _early_breakout_lock = bool(
                            quant_result.get("USA_EMA520_BULLISH_REVERSAL_BREAKOUT_LOCK", False)
                        )
                        _early_trigger = str(
                            quant_result.get("EMA520_TRIGGER") or ""
                        ).upper().strip()
                        _early_bar_key = str(
                            quant_result.get("EMA520_BAR_KEY") or ""
                        ).strip()
                        _early_last_key = str(
                            LIVE_CONFIG.get("_USA_EARLY_BULLISH_ORDER_LAST_BAR_KEY") or ""
                        ).strip()

                        # 11.05.11: USA DAY-only early reversal entry.
                        # Release the 60-bar peak lock only after a genuine short/medium
                        # reversal is visible on completed bars; do not apply in PREMARKET,
                        # REGULAR, AFTER, KOR, or during EMA warmup. The shared order executor
                        # still enforces NQ/macro, spread, balance, stop, re-entry and session gates.
                        _early_day_session = get_usa_session()
                        _early_day_now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
                        _early_day_after_1030 = _early_day_now_kst.strftime("%H%M") >= "1030"
                        _early_day_ema5 = float(quant_result.get("EMA5_VALUE") or 0.0)
                        _early_day_ema10 = float(quant_result.get("EMA10_VALUE") or 0.0)
                        _early_day_ema20 = float(quant_result.get("EMA20_VALUE") or 0.0)
                        _early_day_close = float(quant_result.get("EMA520_CLOSE") or 0.0)
                        _early_day_close_gap_pct = float(
                            quant_result.get("EMA520_CLOSE_VS_EMA20_PCT") or 0.0
                        )
                        _early_day_short_slope_pct = float(
                            quant_result.get("USA_EMA20_BULLISH_EARLY_SLOPE_PCT") or 0.0
                        )
                        _early_day_trend_slope_pct = float(
                            quant_result.get("EMA20_TREND_SLOPE_PCT") or 0.0
                        )
                        _early_day_min_close_gap_pct = max(
                            0.05,
                            float(LIVE_CONFIG.get("USA_DAY_EARLY_BULLISH_MIN_CLOSE_GAP_PCT", 0.10) or 0.10),
                        )
                        _early_day_min_short_slope_pct = max(
                            0.01,
                            float(LIVE_CONFIG.get("USA_DAY_EARLY_BULLISH_MIN_SHORT_SLOPE_PCT", 0.05) or 0.05),
                        )
                        _early_day_min_trend_slope_pct = max(
                            0.01,
                            float(LIVE_CONFIG.get("USA_DAY_EARLY_BULLISH_MIN_TREND_SLOPE_PCT", 0.05) or 0.05),
                        )
                        _early_day_candidate_ok = bool(
                            LIVE_CONFIG.get("USA_DAY_EARLY_BULLISH_ENABLED", True)
                            and _early_day_session == "DAY"
                            and _early_day_after_1030
                            and str(prev_signal or "").upper().strip() != "BULLISH"
                            and _early_pending_direction == "BULLISH"
                            and _early_pending_count >= 2
                            and _early_aligned_direction == "BULLISH"
                            and _early_ema20_trend == "BULLISH"
                            and _early_bullish_active
                            and not _early_structure_blocked
                            and not _early_breakout_lock
                            and _early_day_ema5 > _early_day_ema10 > _early_day_ema20 > 0
                            and _early_day_close > _early_day_ema20
                            and _early_day_close_gap_pct >= _early_day_min_close_gap_pct
                            and _early_day_short_slope_pct >= _early_day_min_short_slope_pct
                            and _early_day_trend_slope_pct >= _early_day_min_trend_slope_pct
                            and bool(re.fullmatch(r"\d{12}", _early_bar_key))
                            and _early_bar_key != _early_last_key
                        )

                        # Normal path: wait for the original 60-bar structure lock to release.
                        _early_standard_ok = bool(
                            LIVE_CONFIG.get("USA_EMA520_EARLY_BULLISH_ORDER_ENABLED", True)
                            and str(prev_signal or "").upper().strip() != "BULLISH"
                            and _early_pending_direction == "BULLISH"
                            and _early_pending_count >= 2
                            and _early_aligned_direction == "BULLISH"
                            and _early_ema20_trend == "BULLISH"
                            and _early_bullish_active
                            and not _early_structure_blocked
                            and not _early_breakout_lock
                            and "STRUCTURE_WAIT" not in _early_trigger
                            and "DOWNTREND_LOCK" not in _early_trigger
                            and bool(re.fullmatch(r"\d{12}", _early_bar_key))
                            and _early_bar_key != _early_last_key
                        )

                        # Accelerated recovery path: do not wait for the 60-bar peak if
                        # 20 completed bars have already formed a higher-high breakout and
                        # the full short/medium EMA structure confirms recovery.
                        _early_recovery_ok = False
                        _early_recovery_lookback = max(
                            10,
                            int(LIVE_CONFIG.get("USA_EARLY_BULLISH_RECOVERY_LOOKBACK_BARS", 20) or 20),
                        )
                        _early_recovery_buffer = max(
                            0.0,
                            float(LIVE_CONFIG.get("USA_EARLY_BULLISH_RECOVERY_BREAKOUT_BUFFER_PCT", 0.05) or 0.05),
                        )
                        _early_recovery_min_slope = max(
                            0.0,
                            float(LIVE_CONFIG.get("USA_EARLY_BULLISH_RECOVERY_MIN_EMA20_TREND_SLOPE_PCT", 0.05) or 0.05),
                        )
                        _early_recovery_ema5 = float(quant_result.get("EMA5_VALUE") or 0.0)
                        _early_recovery_ema10 = float(quant_result.get("EMA10_VALUE") or 0.0)
                        _early_recovery_ema20 = float(quant_result.get("EMA20_VALUE") or 0.0)
                        _early_recovery_trend_slope = float(quant_result.get("EMA20_TREND_SLOPE_PCT") or 0.0)
                        _early_recovery_close = float(quant_result.get("EMA520_CLOSE") or 0.0)
                        _early_recovery_prior_peak = 0.0
                        _early_recovery_breakout = False
                        try:
                            if (
                                bool(LIVE_CONFIG.get("USA_EARLY_BULLISH_RECOVERY_ENABLED", True))
                                and bool(re.fullmatch(r"\d{12}", _early_bar_key))
                                and "minute_key" in df_lev.columns
                            ):
                                _early_recovery_frame = df_lev.copy()
                                _early_recovery_keys = _early_recovery_frame["minute_key"].astype(str).str.strip()
                                _early_recovery_frame = _early_recovery_frame.loc[
                                    _early_recovery_keys <= _early_bar_key
                                ].copy()
                                if (
                                    not _early_recovery_frame.empty
                                    and str(_early_recovery_frame["minute_key"].iloc[-1]).strip() == _early_bar_key
                                ):
                                    _early_recovery_close_col = next(
                                        (
                                            col for col in ("stck_prpr", "close", "Close")
                                            if col in _early_recovery_frame.columns
                                        ),
                                        None,
                                    )
                                    if _early_recovery_close_col:
                                        _early_recovery_closes = pd.to_numeric(
                                            _early_recovery_frame[_early_recovery_close_col]
                                            .astype(str).str.replace(",", "", regex=False),
                                            errors="coerce",
                                        ).dropna()
                                        if len(_early_recovery_closes) >= _early_recovery_lookback + 1:
                                            _early_recovery_close = float(_early_recovery_closes.iloc[-1])
                                            _early_recovery_prior_peak = float(
                                                _early_recovery_closes.iloc[-_early_recovery_lookback-1:-1].max()
                                            )
                                            _early_recovery_breakout = bool(
                                                _early_recovery_prior_peak > 0
                                                and _early_recovery_close
                                                > _early_recovery_prior_peak * (1.0 + _early_recovery_buffer / 100.0)
                                            )
                        except Exception as _early_recovery_data_error:
                            log_event_keepalive(
                                "USA_EARLY_BULLISH_RECOVERY_DATA_ERROR",
                                f"⚠️ [USA EARLY BULLISH RECOVERY] 데이터 계산 실패: {_early_recovery_data_error}",
                                interval_sec=120,
                            )

                        _early_recovery_ema_stack = bool(
                            _early_recovery_ema5 > _early_recovery_ema10 > _early_recovery_ema20 > 0
                            and _early_recovery_close > _early_recovery_ema20
                        )
                        _early_recovery_context_ok = bool(
                            _early_pending_direction == "BULLISH"
                            and _early_pending_count >= 2
                            and _early_aligned_direction == "BULLISH"
                            and _early_ema20_trend == "BULLISH"
                            and _early_bullish_active
                            and _early_recovery_trend_slope >= _early_recovery_min_slope
                            and _early_recovery_ema_stack
                            and _early_recovery_breakout
                            and bool(re.fullmatch(r"\d{12}", _early_bar_key))
                            and _early_bar_key != _early_last_key
                            and str(prev_signal or "").upper().strip() != "BULLISH"
                        )
                        _early_recovery_candidate_ok = bool(
                            LIVE_CONFIG.get("USA_EMA520_EARLY_BULLISH_ORDER_ENABLED", True)
                            and LIVE_CONFIG.get("USA_EARLY_BULLISH_RECOVERY_ENABLED", True)
                            and _early_recovery_context_ok
                        )
                        _early_candidate_raw = bool(
                            _early_day_candidate_ok
                            or _early_standard_ok
                            or _early_recovery_candidate_ok
                        )
                        # SOXL/SOXS completed-bar Quant/EMA/structure conditions are the only directional gate.
                        _early_candidate_ok = bool(_early_candidate_raw)
                        _early_entry_type = (
                            "DAY_EARLY_TREND_TURN"
                            if _early_day_candidate_ok
                            else "20BAR_RECOVERY"
                            if _early_recovery_candidate_ok and not _early_standard_ok
                            else "STANDARD_60BAR_RELEASE"
                        )
                        if _early_candidate_ok:
                            # KIS minute_key is NY source time. Convert to KST before
                            # deriving the event close timestamp used by GainzAlgo.
                            _early_bar_open_kst = minute_key_to_kst(
                                _early_bar_key, source_timezone="America/New_York"
                            )
                            if _early_bar_open_kst is None:
                                log_to_file(
                                    f"⚠️ [USA EARLY ENTRY] 잘못된 봉 시간 키로 진입 이벤트 보류: {_early_bar_key}"
                                )
                                _early_candidate_ok = False
                                _early_bar_close_ms = 0
                            else:
                                _early_bar_close_kst = _early_bar_open_kst + timedelta(minutes=1)
                                _early_bar_close_ms = int(
                                    _early_bar_close_kst.timestamp() * 1000
                                )
                            _early_price = float(
                                quant_result.get("EMA520_CLOSE") or 0.0
                            )
                            if _early_candidate_ok and _early_price > 0:
                                _early_event_raw = (
                                    f"EMA520_EARLY_BULLISH|USA|{_session_date('USA')}|"
                                    f"{_early_bar_key}"
                                )
                                _early_event_key = hashlib.sha256(
                                    _early_event_raw.encode("utf-8")
                                ).hexdigest()
                                _gainz_event = {
                                    "market": "USA",
                                    "symbol": "SOXL",
                                    "signal": "BUY",
                                    "direction": "BULLISH",
                                    "interval": "1",
                                    "price": _early_price,
                                    "bar_close_time_ms": _early_bar_close_ms,
                                    "event_key": _early_event_key,
                                    "source": "EMA520_EARLY_BULLISH",
                                    "early_entry": True,
                                    "early_entry_type": _early_entry_type,
                                    "recovery_lookback_bars": _early_recovery_lookback if _early_entry_type == "20BAR_RECOVERY" else None,
                                    "recovery_prior_peak": _early_recovery_prior_peak if _early_entry_type == "20BAR_RECOVERY" else None,
                                    "allocation_pct": 100.0,
                                    "pending_count": _early_pending_count,
                                    "trigger": _early_trigger,
                                }
                                LIVE_CONFIG[
                                    "_USA_EARLY_BULLISH_ORDER_LAST_BAR_KEY"
                                ] = _early_bar_key
                                log_to_file(
                                    f"🚀 [USA EARLY BULLISH ORDER] bar={_early_bar_key} "
                                    f"| SOXL={_early_price:.4f} "
                                    f"| pending={_early_pending_count} "
                                    f"| EMA20 trend={_early_ema20_trend} "
                                    f"| aligned={_early_aligned_direction} "
                                    f"| allocation=100% of available order quantity "
                                    f"| path={_early_entry_type} "
                                    + (
                                        f"| 20bar_peak={_early_recovery_prior_peak:.4f} "
                                        if _early_entry_type == "20BAR_RECOVERY" else
                                        f"| trigger={_early_trigger} "
                                    )
                                    + "| final EMA520 confirmation remains independent"
                                )
                    except Exception as _early_bullish_error:
                        log_to_file(
                            f"⚠️ [USA EARLY BULLISH ORDER] candidate check failed: "
                            f"{type(_early_bullish_error).__name__}: {_early_bullish_error}"
                        )

                if isinstance(_gainz_event, dict):
                    _gainz_direction = str(_gainz_event.get("direction") or "").upper().strip()
                    _bos_authority_enabled = bool(
                        MAIN_SIGNAL_SOURCE != "SESSION_EMA"
                        and LIVE_CONFIG.get("SWING_BOS_5M_FINAL_DIRECTION_ENABLED", True)
                    )
                    if (
                        _bos_authority_enabled
                        and _gainz_direction in ("BULLISH", "BEARISH")
                        and not is_bos_entry_allowed(
                            quant_result.get("SWING_BOS_5M_STATUS"),
                            quant_result.get("SWING_BOS_5M_DIRECTION"),
                            _gainz_direction,
                        )
                    ):
                        _bos_gate_direction = normalize_bos_direction(
                            quant_result.get("SWING_BOS_5M_DIRECTION")
                        )
                        _bos_gate_status = str(
                            quant_result.get("SWING_BOS_5M_STATUS") or "WAIT"
                        ).upper().strip()
                        log_event_keepalive(
                            f"GAINZ_BOS_ENTRY_BLOCK_{mode}_{_gainz_direction}",
                            f"🛡️ [GAINZ/BOS ENTRY BLOCK] {mode} GainzAlgo {_gainz_direction} 신호 보류 "
                            f"| 최종 BOS={_bos_gate_direction} status={_bos_gate_status} "
                            "| BOS 확정 방향과 일치하는 진입 신호만 허용",
                            interval_sec=60,
                        )
                        _gainz_event = None
                        _gainz_direction = "NEUTRAL"
                    if _gainz_direction in ("BULLISH", "BEARISH"):
                        _gainz_new_signal_event = True
                        _event_source = str(_gainz_event.get("source") or "").upper().strip()
                        _is_ema_primary_entry_event = _event_source == "EMA_PRIMARY_ENTRY"
                        new_signal = (
                            normalize_bos_direction(_gainz_event.get("ema_direction"))
                            if _is_ema_primary_entry_event
                            else _gainz_direction
                        )
                        _gainz_symbol = str(_gainz_event.get("symbol") or "")
                        _gainz_interval = str(_gainz_event.get("interval") or "")
                        _gainz_price = float(_gainz_event.get("price") or 0.0)
                        _gainz_bar_ms = int(_gainz_event.get("bar_close_time_ms") or 0)
                        _gainz_bar_time = datetime.fromtimestamp(
                            _gainz_bar_ms / 1000.0, tz=timezone.utc
                        ).isoformat() if _gainz_bar_ms > 0 else ""
                        _is_usa_early_bullish_event = bool(
                            mode == "USA"
                            and str(_gainz_event.get("source") or "") == "EMA520_EARLY_BULLISH"
                            and bool(_gainz_event.get("early_entry", False))
                        )
                        _is_usa_day_sox_event = bool(
                            mode == "USA"
                            and str(_gainz_event.get("source") or "") == "SOX_TREND_PULLBACK"
                        )
                        _is_bos_entry_event = bool(
                            str(_gainz_event.get("source") or "") in ("SWING_BOS_5M", "BOS_CHOCH_5M")
                        )
                        _is_bos_choch_priority_event = bool(
                            str(_gainz_event.get("source") or "") == "BOS_CHOCH_5M"
                        )
                        if _is_ema_primary_entry_event:
                            _ema_bar_key = str(_gainz_event.get("bar_key") or quant_result.get("EMA520_BAR_KEY") or "")
                            _ema_bar_time_display = (
                                format_usa_kis_bar_time(
                                    _ema_bar_key,
                                    interval_minutes=max(
                                        1, int(quant_result.get("SESSION_EMA_INTERVAL_MINUTES") or 1)
                                    ),
                                )
                                if mode == "USA" else (_ema_bar_key or "-")
                            )
                            def _ema_metric_text(value, fmt=".4f", suffix=""):
                                try:
                                    return format(float(value), fmt) + suffix
                                except (TypeError, ValueError, OverflowError):
                                    return "N/A"
                            _ema_previous_direction = str(
                                quant_result.get("EMA520_PREVIOUS_DIRECTION") or prev_signal or "UNKNOWN"
                            ).upper().strip()
                            _ema_current_direction = str(
                                _gainz_event.get("ema_direction") or _ema_primary_direction
                            ).upper().strip()
                            _ema_raw_cross = str(
                                quant_result.get("EMA520_RAW_CROSS_DIRECTION")
                                or quant_result.get("EMA520_CROSS_DIRECTION") or "NONE"
                            )
                            _ema510_cross = str(quant_result.get("EMA510_CROSS_DIRECTION") or "NONE")
                            _ema_trigger = str(quant_result.get("EMA520_TRIGGER") or "EMA520_CONFIRM")
                            reason = (
                                f"최근 20개 완료 1분봉 스윙 구조 방향전환 확정: {_ema_previous_direction} → {_ema_current_direction}\n"
                                f"• 완료 1분봉: {_ema_bar_time_display} | 종가={_ema_metric_text(quant_result.get('EMA520_CLOSE'))}\n"
                                f"• 확정 스윙 관계: 고점={quant_result.get('SWING20_HIGH_RELATION') or '미확인'}, "
                                f"저점={quant_result.get('SWING20_LOW_RELATION') or '미확인'}\n"
                                f"• 비교 고점: {_ema_metric_text(quant_result.get('SWING20_PREVIOUS_HIGH'))} → "
                                f"{_ema_metric_text(quant_result.get('SWING20_CURRENT_HIGH'))}\n"
                                f"• 비교 저점: {_ema_metric_text(quant_result.get('SWING20_PREVIOUS_LOW'))} → "
                                f"{_ema_metric_text(quant_result.get('SWING20_CURRENT_LOW'))}\n"
                                f"• 확인 조건: 서로 다른 완료봉 2개 구조 확인 | "
                                f"EMA5/EMA20은 단기 참고만\n"
                                f"• 세부 판정: {quant_result.get('REASON') or '30봉 스윙 고점·저점 구조 전환'}"
                            )
                        elif _is_usa_early_bullish_event:
                            reason = (
                                "USA EMA520 EARLY BULLISH order event "
                                f"| pending={int(_gainz_event.get('pending_count') or 0)}/"
                                f"{int(quant_result.get('EMA520_REQUIRED_CONFIRM_BARS') or 3)} "
                                f"| source=SOXL | close={_gainz_price:.4f} "
                                f"| path={_gainz_event.get('early_entry_type') or 'STANDARD_60BAR_RELEASE'} "
                                "| allocation=100% of available order quantity "
                                "| EMA520 final direction confirmation remains separate"
                            )
                        elif _is_usa_day_sox_event:
                            reason = (
                                f"SOX TREND PULLBACK confirmed {_gainz_direction} "
                                f"| SOX source={_gainz_event.get('sox_source') or 'N/A'} "
                                f"| SOXL close={_gainz_price:.4f} | bar={_gainz_event.get('bar_key') or '-'} "
                                f"| RVOL={float(_gainz_event.get('rvol') or 0):.2f} "
                                f"| {_gainz_event.get('reason') or ''}"
                            )
                        elif _is_bos_entry_event:
                            reason = (
                                f"5분 BOS/CHoCH 구조 방향 이벤트(신규 진입·주문과 별도) "
                                f"| 방향={_gainz_direction} | 완료봉={_gainz_event.get('bar_key') or '-'} "
                                f"| 돌파선={_gainz_event.get('break_level') or '-'} "
                                f"| 종가={_gainz_price:.4f} | {_gainz_event.get('reason') or ''}"
                            )
                        else:
                            reason = (
                                f"GAINZALGO confirmed {_gainz_event.get('signal')} "
                                f"| source={_gainz_symbol} | interval={_gainz_interval}m "
                                f"| close={_gainz_price:.4f} | bar_close_utc={_gainz_bar_time} "
                                f"| event={str(_gainz_event.get('event_key') or '')[:16]}"
                            )
                        quant_result["TREND_DIRECTION"] = new_signal
                        quant_result["FINAL_SIGNAL_DIRECTION"] = new_signal
                        quant_result["SIGNAL"] = new_signal
                        quant_result["REASON"] = reason
                        _event_engine_name = (
                            "BOS_CHOCH_5M" if _is_bos_choch_priority_event else
                            "EMA_PRIMARY_ENTRY" if _is_ema_primary_entry_event else
                            "EMA520_EARLY_BULLISH"
                            if _is_usa_early_bullish_event else
                            "SOX_TREND_PULLBACK"
                            if _is_usa_day_sox_event else
                            "SWING_BOS_5M"
                            if _is_bos_entry_event else "GAINZALGO_PYTHON"
                        )
                        quant_result["SIGNAL_ENGINE"] = _event_engine_name
                        quant_result["ENGINE"] = _event_engine_name
                        quant_result["RESOLVED_ENGINE"] = _event_engine_name
                        quant_result["CURRENT_RESOLVED_MARKET_TYPE"] = _event_engine_name
                        LIVE_CONFIG["RESOLVED_ENGINE"] = _event_engine_name
                        LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = _event_engine_name
                        if _is_usa_early_bullish_event:
                            quant_result["USA_EARLY_BULLISH_AUTO_ENTRY"] = True
                            quant_result["USA_EARLY_BULLISH_ORDER_ALLOCATION_PCT"] = 100.0
                            quant_result["USA_EARLY_BULLISH_ORDER_EVENT_KEY"] = str(
                                _gainz_event.get("event_key") or ""
                            )
                        if (
                            _is_ema_primary_entry_event
                            or _is_usa_day_sox_event
                            or _is_usa_early_bullish_event
                        ):
                            quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = True
                            quant_result["MAJOR_SWING_ENTRY_FILTER_SCORE"] = 0
                            quant_result["MAJOR_SWING_ENTRY_FILTER_MIN_SCORE"] = 0
                            quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = str(
                                _gainz_event.get("reason") or reason
                            )
                            entry_filter_allowed = True
                        elif _is_bos_entry_event:
                            if _is_bos_choch_priority_event:
                                quant_result["MAJOR_SWING_ENTRY_FILTER_ENABLED"] = True
                                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = True
                                quant_result["MAJOR_SWING_ENTRY_FILTER_SCORE"] = 1
                                quant_result["MAJOR_SWING_ENTRY_FILTER_MIN_SCORE"] = 1
                                quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = (
                                    "완료 5분봉 BOS/CHoCH 확정 — EMA 보조필터보다 우선"
                                )
                                entry_filter_allowed = True
                            elif mode == "KOR":
                                _bos_secondary_filter = evaluate_bos_secondary_entry_filter(
                                    _gainz_direction,
                                    close=quant_result.get("EMA520_CLOSE"),
                                    ema20=quant_result.get("MAJOR_SWING_ENTRY_EMA20"),
                                    ema50=quant_result.get("MAJOR_SWING_ENTRY_EMA50"),
                                    rsi2=quant_result.get("MAJOR_SWING_ENTRY_RSI2"),
                                    rsi2_previous=quant_result.get("MAJOR_SWING_ENTRY_RSI2_PREV"),
                                    minimum_score=LIVE_CONFIG.get("KOR_BOS_ENTRY_FILTER_MIN_SCORE", 2),
                                )
                                quant_result["MAJOR_SWING_ENTRY_FILTER_ENABLED"] = True
                                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = bool(
                                    _bos_secondary_filter.get("allowed", False)
                                )
                                quant_result["MAJOR_SWING_ENTRY_FILTER_SCORE"] = int(
                                    _bos_secondary_filter.get("score", 0)
                                )
                                quant_result["MAJOR_SWING_ENTRY_FILTER_MIN_SCORE"] = int(
                                    _bos_secondary_filter.get("minimum_score", 2)
                                )
                                quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = str(
                                    _bos_secondary_filter.get("reason") or "KOR BOS 보조 필터 데이터 부족"
                                )
                                quant_result["MAJOR_SWING_ENTRY_BOS_OK"] = bool(
                                    _bos_secondary_filter.get("price_ema20_ok", False)
                                )
                                quant_result["MAJOR_SWING_ENTRY_EMA_OK"] = bool(
                                    _bos_secondary_filter.get("ema20_50_ok", False)
                                )
                                quant_result["MAJOR_SWING_ENTRY_RSI2_OK"] = bool(
                                    _bos_secondary_filter.get("rsi2_ok", False)
                                )
                                entry_filter_allowed = bool(
                                    _bos_secondary_filter.get("allowed", False)
                                )
                            else:
                                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = True
                                quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = (
                                    "새 완료 5분 BOS/CHoCH 이벤트 확인"
                                )
                                entry_filter_allowed = True
                        else:
                            quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = True
                            quant_result["MAJOR_SWING_ENTRY_FILTER_SCORE"] = 0
                            quant_result["MAJOR_SWING_ENTRY_FILTER_MIN_SCORE"] = 0
                            quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = (
                                "GainzAlgo completed-bar signal accepted"
                            )
                        quant_result["EMA520_WARMUP_ACTIVE"] = False
                        if not _is_usa_early_bullish_event:
                            quant_result["EMA520_ACTIONABLE_DIRECTION_CHANGED"] = bool(
                                quant_result.get("EMA520_ACTIONABLE_DIRECTION_CHANGED", False)
                                or new_signal != prev_signal
                            )
                        if not (_is_bos_entry_event or _is_usa_day_sox_event):
                            quant_result["GAINZALGO_EVENT_KEY"] = str(_gainz_event.get("event_key") or "")
                            quant_result["GAINZALGO_SOURCE_SYMBOL"] = _gainz_symbol
                            quant_result["GAINZALGO_SOURCE_INTERVAL"] = _gainz_interval
                            quant_result["GAINZALGO_SOURCE_PRICE"] = _gainz_price
                            quant_result["GAINZALGO_BAR_CLOSE_TIME_MS"] = _gainz_bar_ms
                        quant_result["CLOSE_CHANGE_PREFILTER_BLOCKED"] = False
                        quant_result["KOR_FINAL_DIRECTION_RECONCILIATION_BLOCKED"] = False
                        quant_result["BOS_ENTRY_TRIGGER_REQUIRED"] = True
                        quant_result["BOS_ENTRY_TRIGGERED"] = bool(
                            _is_ema_primary_entry_event or False
                        )
                        quant_result["BOS_ENTRY_EVENT_SOURCE"] = (
                            "BOS_ADD_DISABLED" if False
                            else "EMA_PRIMARY_ENTRY" if _is_ema_primary_entry_event
                            else str(_gainz_event.get("source") or "")
                        )
                        quant_result["BOS_ENTRY_TRIGGERED"] = bool(
                            _is_ema_primary_entry_event
                            or _is_bos_entry_event
                            or _is_usa_day_sox_event
                        )
                        quant_result["BOS_ENTRY_EVENT_SOURCE"] = (
                            "BOS_CHOCH_5M" if _is_bos_choch_priority_event
                            else "SOX_TREND_PULLBACK" if _is_usa_day_sox_event
                            else "SWING_BOS_5M" if _is_bos_entry_event
                            else str(_gainz_event.get("source") or "")
                        )
                        ema520_warmup_active = False
                        kor_gap_open_entry_active = False
                        _gainz_dropped = int(_gainz_event.get("dropped_older_pending_events", 0) or 0)
                        if _is_bos_choch_priority_event:
                            _bos_direction_korean = "상승" if new_signal == "BULLISH" else "하락"
                            _bos_direction_light = "🟢" if new_signal == "BULLISH" else "🔴"
                            _bos_transition_label = "방향 변경" if prev_signal != new_signal else "방향 유지"
                            _bos_target_ticker = (
                                USA_LEV if new_signal == "BULLISH" else USA_INV
                            ) if mode == "USA" else (
                                KOR_LEV if new_signal == "BULLISH" else KOR_INV
                            )
                            _bos_event_type_display = str(
                                _gainz_event.get("event_type") or "BOS/CHoCH"
                            ).upper().strip()
                            _bos_event_price_display = (
                                f"${_gainz_price:,.4f}" if mode == "USA"
                                else f"{_gainz_price:,.2f}원"
                            )
                            log_to_file(
                                f"🧩 [5M BOS STRUCTURE EVENT] {mode} "
                                f"| 이벤트={_bos_event_type_display} "
                                f"| 구조방향={_bos_direction_light} {new_signal} ({_bos_direction_korean}) "
                                f"| 이전→현재={prev_signal}→{new_signal} ({_bos_transition_label}) "
                                f"| 분석차트={_gainz_symbol or 'N/A'} 5분봉 "
                                f"| 관측종가={_bos_event_price_display} "
                                f"| 매매대상={_bos_target_ticker} "
                                "| 구분=구조 방향 확정 이벤트(실제 주문·체결 기록 아님) "
                                "| 1분 EMA 진입판정은 [BOS EMA ENTRY CHECK]에서 별도 확인"
                            )
                        elif _is_usa_early_bullish_event:
                            log_to_file(
                                f"🚀 [USA EARLY BULLISH ORDER] {prev_signal}→{new_signal} "
                                f"| SOXL={_gainz_price:.4f} | allocation=100% "
                                "| execute_decision handles available quantity and all existing risk gates"
                            )
                        else:
                            _event_log_label = (
                                "EMA_PRIMARY_DIRECTION" if _is_ema_primary_entry_event else
                                "USA DAY SOX TREND PULLBACK" if _is_usa_day_sox_event else
                                "5M BOS ENTRY CANDIDATE" if _is_bos_entry_event else
                                "GAINZALGO MAIN"
                            )
                            log_to_file(
                                f"✅ [{_event_log_label}] {mode} {prev_signal}→{new_signal} "
                                f"| chart={_gainz_symbol} interval={_gainz_interval}m price={_gainz_price:.4f} "
                                f"| event={str(_gainz_event.get('event_key') or '')[:16]} "
                                "| order decision remains subject to entry and risk gates"
                            )
                    else:
                        _gainz_event = None

                if not _gainz_new_signal_event:
                    new_signal = normalize_bos_direction(
                        quant_result.get("EMA20_FINAL_DIRECTION")
                        or quant_result.get("FINAL_SIGNAL_DIRECTION")
                    )
                    if new_signal not in ("BULLISH", "BEARISH"):
                        new_signal = "NEUTRAL"
                    reason = str(
                        quant_result.get("REASON")
                        or "EMA20 5분봉 완료봉 및 각도 계산 대기"
                    )
                    quant_result["TREND_DIRECTION"] = new_signal
                    quant_result["FINAL_SIGNAL_DIRECTION"] = new_signal
                    quant_result["SIGNAL"] = new_signal
                    quant_result["REASON"] = reason
                    quant_result["SIGNAL_ENGINE"] = str(quant_result.get("SIGNAL_ENGINE") or "SESSION_EMA")
                    quant_result["ENGINE"] = str(quant_result.get("SIGNAL_ENGINE") or "SESSION_EMA")
                    quant_result["RESOLVED_ENGINE"] = str(quant_result.get("SIGNAL_ENGINE") or "SESSION_EMA")
                    quant_result["CURRENT_RESOLVED_MARKET_TYPE"] = str(quant_result.get("SIGNAL_ENGINE") or "SESSION_EMA")
                    LIVE_CONFIG["BOS_DIRECTION_AUTHORITY"] = str(quant_result.get("SIGNAL_ENGINE") or "SESSION_EMA")
                    LIVE_CONFIG["RESOLVED_ENGINE"] = str(quant_result.get("SIGNAL_ENGINE") or "SESSION_EMA")
                    LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = str(quant_result.get("SIGNAL_ENGINE") or "SESSION_EMA")
                    quant_result["BOS_FINAL_DIRECTION_ENABLED"] = False
                    quant_result["BOS_ENTRY_ALLOWED"] = False
                    quant_result["BOS_ENTRY_TRIGGER_REQUIRED"] = False
                    quant_result["BOS_ENTRY_TRIGGERED"] = False
                    quant_result["BOS_ENTRY_EVENT_SOURCE"] = ""
                    quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = (
                        new_signal in ("BULLISH", "BEARISH")
                    )
                    quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = str(
                        quant_result.get("REASON") or "SESSION_EMA_ANGLE_WAIT"
                    )
                    entry_filter_allowed = new_signal in ("BULLISH", "BEARISH")
                    quant_result["CLOSE_CHANGE_PREFILTER_BLOCKED"] = False
                    kor_gap_open_entry_active = False

            # 11.25.02: Confirmed 5m BOS/CHoCH owns final direction; EMA is fallback only
            # until a structural direction is available, and cannot override the latch.
            _bos_final_authority_enabled = bool(
                quant_result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False)
            )
            _final_direction_event_states = LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE") or {}
            _final_direction_event_state = (
                _final_direction_event_states.get(mode)
                if isinstance(_final_direction_event_states, dict) else {}
            )
            _final_direction_event_state = (
                _final_direction_event_state
                if isinstance(_final_direction_event_state, dict) else {}
            )
            _ema_final_direction = normalize_bos_direction(
                quant_result.get("SESSION_EMA_DIRECTION")
                or quant_result.get("FINAL_SIGNAL_DIRECTION")
            )
            if _ema_final_direction not in ("BULLISH", "BEARISH"):
                _ema_final_direction = "NEUTRAL"
            _bos_observer_direction = normalize_bos_direction(
                quant_result.get("SWING_BOS_5M_DIRECTION")
            )
            _bos_observer_status = str(
                quant_result.get("SWING_BOS_5M_STATUS") or "WAIT"
            ).upper().strip()
            _bos_price_action_override = bool(
                quant_result.get("SWING_BOS_5M_PRICE_ACTION_OVERRIDE", False)
            )
            _bos_state_source = str(
                _final_direction_event_state.get("direction_source") or ""
            ).upper().strip()
            _bos_latched_direction = normalize_bos_direction(
                _final_direction_event_state.get("direction")
            )
            _bos_final_direction = (
                _bos_latched_direction
                if _bos_state_source == "BOS_CHOCH" and _bos_latched_direction in ("BULLISH", "BEARISH")
                else _bos_observer_direction
            )
            _bos_final_authority_enabled = bool(
                _bos_final_authority_enabled
                and _bos_final_direction in ("BULLISH", "BEARISH")
                and (
                    not _bos_price_action_override
                    or (_bos_state_source == "BOS_CHOCH" and _bos_latched_direction in ("BULLISH", "BEARISH"))
                )
            )
            quant_result["BOS_CHOCH_5M_AUTHORITY_ACTIVE"] = _bos_final_authority_enabled
            new_signal = (
                _bos_final_direction if _bos_final_authority_enabled else _ema_final_direction
            )
            quant_result["TREND_DIRECTION"] = new_signal
            quant_result["FINAL_SIGNAL_DIRECTION"] = new_signal
            quant_result["SIGNAL"] = new_signal
            quant_result["SCORE"] = (
                1 if new_signal == "BULLISH" else -1 if new_signal == "BEARISH" else 0
            )
            _final_direction_engine_name = (
                "BOS_CHOCH_5M" if _bos_final_authority_enabled else
                str(
                    quant_result.get("SESSION_EMA_ENGINE_NAME")
                    or quant_result.get("SIGNAL_ENGINE")
                    or "SESSION_EMA"
                )
            )
            quant_result["SIGNAL_ENGINE"] = _final_direction_engine_name
            quant_result["BOS_FINAL_DIRECTION_ENABLED"] = _bos_final_authority_enabled
            quant_result["BOS_FINAL_DIRECTION"] = (
                _bos_final_direction if _bos_final_authority_enabled else _bos_observer_direction
            )
            quant_result["BOS_ENTRY_ALLOWED"] = bool(
                _bos_final_authority_enabled
                and _bos_observer_status == "CONFIRMED"
                and not _bos_price_action_override
            )
            quant_result["BOS_ENTRY_TRIGGER_REQUIRED"] = False
            quant_result["SWING_BOS_5M_FILTER_ENABLED"] = False
            quant_result["BOS_DIRECTION_AUTHORITY"] = _final_direction_engine_name
            quant_result["FINAL_DIRECTION_EVENT_SOURCE"] = _final_direction_engine_name
            quant_result["FINAL_DIRECTION_EVENT_TYPE"] = (
                str(_final_direction_event_state.get("last_event_type") or quant_result.get("SWING_BOS_5M_EVENT_TYPE") or "BOS/CHoCH")
                if _bos_final_authority_enabled else _final_direction_engine_name
            )
            quant_result["FINAL_DIRECTION_EVENT_KEY"] = (
                str(_final_direction_event_state.get("last_event_key") or quant_result.get("SWING_BOS_5M_EVENT_KEY") or "")
                if _bos_final_authority_enabled else str(quant_result.get("SESSION_EMA_BAR_KEY") or "")
            )
            quant_result["FINAL_DIRECTION_EVENT_APPLIED_SOURCE"] = (
                "BOS_CHOCH_5M" if _bos_final_authority_enabled else
                str(quant_result.get("SIGNAL_ENGINE") or "SESSION_EMA")
                if bool(quant_result.get("SESSION_EMA_READY", False))
                else ""
            )
            quant_result["ENGINE"] = _final_direction_engine_name
            quant_result["RESOLVED_ENGINE"] = _final_direction_engine_name
            quant_result["CURRENT_RESOLVED_MARKET_TYPE"] = _final_direction_engine_name
            LIVE_CONFIG["BOS_DIRECTION_AUTHORITY"] = _final_direction_engine_name
            LIVE_CONFIG["RESOLVED_ENGINE"] = _final_direction_engine_name
            LIVE_CONFIG["CURRENT_RESOLVED_MARKET_TYPE"] = _final_direction_engine_name
            if mode == "USA":
                LIVE_CONFIG["USA_DIRECTION_AUTHORITY"] = _final_direction_engine_name
                quant_result["USA_DIRECTION_AUTHORITY"] = _final_direction_engine_name
                quant_result["USA_QUANT_DIRECTION"] = new_signal
                quant_result["USA_LOCAL_CANDIDATE_DIRECTION"] = new_signal
            quant_result["FINAL_DIRECTION_EVENT_SOURCE"] = _final_direction_engine_name
            quant_result["FINAL_DIRECTION_EVENT_TYPE"] = (
                str(_final_direction_event_state.get("last_event_type") or "BOS/CHoCH")
                if _bos_final_authority_enabled else _final_direction_engine_name
            )
            quant_result["FINAL_DIRECTION_EVENT_APPLIED_SOURCE"] = (
                "BOS_CHOCH_5M" if _bos_final_authority_enabled else
                str(quant_result.get("SIGNAL_ENGINE") or "SESSION_EMA")
                if bool(quant_result.get("SESSION_EMA_READY", False))
                else ""
            )
            _applied_direction_event_source = _final_direction_engine_name
            if bool(quant_result.get("SESSION_EMA_READY", False)):
                _direction_event_reason = str(quant_result.get("REASON") or "SESSION_EMA")
            else:
                _direction_event_reason = str(quant_result.get("REASON") or "세션 EMA 워밍업 대기")
            _direction_event_reason = str(
                quant_result.get("REASON") or "세션 EMA 워밍업 또는 각도 중립"
            )
            _quant_diagnostic_reason = (
                f"방향: {'🟢 BULLISH' if new_signal == 'BULLISH' else '🔴 BEARISH' if new_signal == 'BEARISH' else '🟡 NEUTRAL'}"
            )
            reason = (
                f"5분봉 BOS/CHoCH 우선 방향={new_signal} | EMA20={_ema_final_direction} (방향 변경 권한 없음)"
                if _bos_final_authority_enabled else f"방향={new_signal}"
            )
            if _bos_final_authority_enabled:
                quant_result["REASON"] = (
                    f"{reason} | {quant_result.get('SWING_BOS_5M_REASON') or '확정 구조 방향 유지'}"
                )
            else:
                quant_result["REASON"] = reason
            if _bos_final_authority_enabled:
                _bos_quality_pending = (
                    str(quant_result.get("SWING_BOS_5M_QUALITY_STATUS") or "").upper().strip()
                    == "WAIT_HOLD"
                )
                _bos_entry_ready = bool(
                    _bos_observer_status == "CONFIRMED"
                    and not _bos_price_action_override
                    and not _bos_quality_pending
                )
                _bos_ema_persistence = classify_ema_trend_persistence(
                    published_direction=new_signal,
                    angle_degrees=quant_result.get("EMA20_1M_ANGLE_DEG"),
                    previous_angle_degrees=quant_result.get("EMA_TREND_PERSISTENCE_PREVIOUS_ANGLE_DEG"),
                    previous_angle_2_degrees=quant_result.get("EMA_TREND_PERSISTENCE_PREVIOUS_2_ANGLE_DEG"),
                    price_aligned_bars=quant_result.get("EMA_TREND_PERSISTENCE_PRICE_ALIGNED_BARS", 0),
                    price_opposite_bars=quant_result.get("EMA_TREND_PERSISTENCE_PRICE_OPPOSITE_BARS", 0),
                    aligned_bos=True,
                    minimum_confirmed_angle_degrees=quant_result.get("EMA20_1M_ANGLE_THRESHOLD_DEG", 2.5),
                )
                _bos_ema_entry_direction = str(
                    _bos_ema_persistence.get("candidate_direction") or "NEUTRAL"
                ).upper().strip()
                _bos_ema_entry_status = str(
                    _bos_ema_persistence.get("status") or "WAIT"
                ).upper().strip()
                _bos_ema_entry_allowed = bool(
                    _bos_entry_ready
                    and bool(quant_result.get("EMA20_1M_READY", False))
                    and str(quant_result.get("EMA20_1M_DIRECTION") or "NEUTRAL").upper().strip() == new_signal
                    and _bos_ema_entry_direction == new_signal
                    and _bos_ema_entry_status == "CONFIRMED"
                    and bool(_bos_ema_persistence.get("entry_allowed", False))
                    and not bool(quant_result.get("EMA_REVERSAL_WATCH_ACTIVE", False))
                )
                quant_result["BOS_EMA_ENTRY_ALLOWED"] = _bos_ema_entry_allowed
                quant_result["BOS_EMA_ENTRY_DIRECTION"] = _bos_ema_entry_direction
                quant_result["BOS_EMA_ENTRY_STATUS"] = _bos_ema_entry_status
                quant_result["BOS_EMA_ENTRY_REASON"] = str(
                    _bos_ema_persistence.get("reason") or "1분 EMA 진입 근거 대기"
                )
                entry_filter_allowed = bool(_bos_entry_ready and _bos_ema_entry_allowed)
                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = entry_filter_allowed
                quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = (
                    "BOS 방향과 1분 EMA 방향·완료봉 지속성 일치 — 진입 허용"
                    if entry_filter_allowed else
                    f"BOS 방향 {new_signal} 유지 / 1분 EMA 진입 대기 — {quant_result['BOS_EMA_ENTRY_REASON']}"
                )
                quant_result["BOS_ENTRY_TRIGGER_REQUIRED"] = False
                quant_result["BOS_ENTRY_TRIGGERED"] = bool(
                    quant_result.get("BOS_ENTRY_TRIGGERED", False)
                    or (
                        quant_result.get("SWING_BOS_5M_NEW_EVENT", False)
                        and not _bos_price_action_override
                    )
                )
                quant_result["BOS_ENTRY_EVENT_SOURCE"] = (
                    "BOS_CHOCH_5M" if quant_result["BOS_ENTRY_TRIGGERED"] else ""
                )
                _ema_1m_direction_for_log = normalize_bos_direction(
                    quant_result.get("EMA20_1M_DIRECTION")
                )
                _ema_1m_angle_raw_for_log = quant_result.get("EMA20_1M_ANGLE_DEG")
                _ema_1m_threshold_raw_for_log = quant_result.get("EMA20_1M_ANGLE_THRESHOLD_DEG")
                try:
                    _ema_1m_angle_for_log = f"{float(_ema_1m_angle_raw_for_log):+.2f}°"
                except (TypeError, ValueError, OverflowError):
                    _ema_1m_angle_for_log = "미확인"
                try:
                    _ema_1m_threshold_for_log = f"±{float(_ema_1m_threshold_raw_for_log):.2f}°"
                except (TypeError, ValueError, OverflowError):
                    _ema_1m_threshold_for_log = "미확인"
                _bos_entry_target_for_log = (
                    (
                        USA_LEV if new_signal == "BULLISH" else USA_INV
                    ) if mode == "USA" else (
                        KOR_LEV if new_signal == "BULLISH" else KOR_INV
                    )
                ) if _bos_ema_entry_allowed else "WAIT (방향·진입 확인)"
                if _bos_price_action_override:
                    _bos_entry_reason_for_log = "1분 가격충격 관리 상태 — 신규진입 확인 대기"
                elif _bos_quality_pending:
                    _bos_entry_reason_for_log = str(
                        quant_result.get("SWING_BOS_5M_REASON")
                        or "다음 완료 5분봉에서 돌파 수준 유지 확인 대기"
                    )
                elif not bool(quant_result.get("EMA20_1M_READY", False)):
                    _bos_entry_reason_for_log = str(
                        quant_result.get("EMA20_1M_WARMUP_REASON")
                        or "1분 EMA20 완료봉 데이터 준비 대기"
                    )
                elif not _bos_ema_entry_allowed:
                    _bos_entry_reason_for_log = str(
                        quant_result.get("BOS_EMA_ENTRY_REASON")
                        or quant_result.get("MAJOR_SWING_ENTRY_FILTER_REASON")
                        or "1분 EMA 방향·완료봉 지속성 확인 대기"
                    )
                else:
                    _bos_entry_reason_for_log = "BOS 방향과 1분 EMA 방향·완료봉 지속성 일치"
                log_event_keepalive(
                    f"BOS_EMA_ENTRY_CHECK_{mode}_{new_signal}_{_ema_1m_direction_for_log}_{_bos_ema_entry_status}_{int(_bos_ema_entry_allowed)}",
                    f"🔎 [BOS EMA ENTRY CHECK] {mode} "
                    f"| 5분 BOS 방향={new_signal} "
                    f"| 1분 EMA20 방향={_ema_1m_direction_for_log} "
                    f"| 1분 EMA 각도={_ema_1m_angle_for_log} (기준={_ema_1m_threshold_for_log}) "
                    f"| EMA 지속성 판정={_bos_ema_entry_status} "
                    f"| 신규진입={'ALLOW' if _bos_ema_entry_allowed else 'BLOCKED'} "
                    f"| 목표 ETF={_bos_entry_target_for_log} "
                    f"| 사유={_bos_entry_reason_for_log} "
                    "| 주문·체결 여부는 별도 ORDER EXECUTION 로그에서 확인",
                    interval_sec=60,
                )
            if new_signal not in ("BULLISH", "BEARISH"):
                entry_filter_allowed = False
                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = False
            if BOS_PRIMARY_ENTRY_ENABLED and not _bos_final_authority_enabled:
                entry_filter_allowed = False
                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = False
                quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = (
                    "5분 BOS/CHoCH 확정 전 — EMA 단독 신규진입 금지"
                )
            if (
                not _bos_final_authority_enabled
                and bool(quant_result.get("EMA_TREND_PERSISTENCE_ENABLED", False))
                and new_signal in ("BULLISH", "BEARISH")
            ):
                _persistence_candidate_direction = str(quant_result.get("EMA_TREND_PERSISTENCE_CANDIDATE_DIRECTION") or "NEUTRAL").upper().strip()
                _persistence_status = str(quant_result.get("EMA_TREND_PERSISTENCE_STATUS") or "WAIT").upper().strip()
                _persistence_allowed = bool(
                    _persistence_status == "CONFIRMED"
                    and _persistence_candidate_direction == new_signal
                    and str(quant_result.get("EMA_TREND_DIRECTION_ALIGNMENT") or "DATA_WAIT").upper().strip() == "ALIGNED"
                    and str(quant_result.get("EMA20_1M_DIRECTION") or "NEUTRAL").upper().strip() == new_signal
                    and quant_result.get("EMA_TREND_PERSISTENCE_ENTRY_ALLOWED", False)
                )
                entry_filter_allowed = bool(entry_filter_allowed and _persistence_allowed)
                quant_result["EMA_TREND_PERSISTENCE_ENTRY_ALLOWED"] = _persistence_allowed
                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = bool(quant_result.get("MAJOR_SWING_ENTRY_FILTER_ALLOWED", False) and _persistence_allowed)
                if not _persistence_allowed:
                    _persistence_reason = str(quant_result.get("EMA_TREND_DIRECTION_ALIGNMENT_REASON") or quant_result.get("EMA_TREND_PERSISTENCE_REASON") or "상승/하락 지속성 근거 부족")
                    quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = (
                        f"추세 지속성 {_persistence_status} (후보={_persistence_candidate_direction}, 확정={new_signal}) | {_persistence_reason}"
                    )
            _bos_quality_waiting = (
                str(quant_result.get("SWING_BOS_5M_QUALITY_STATUS") or "").upper().strip()
                == "WAIT_HOLD"
            )
            if _bos_quality_waiting:
                entry_filter_allowed = False
                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = False
                quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = (
                    "5분 BOS 돌파 품질 통과 — 다음 완료 5분봉 유지 확인 중"
                )
            _reversal_watch_active = bool(
                quant_result.get("EMA_REVERSAL_WATCH_ACTIVE", False)
            )
            if _reversal_watch_active:
                entry_filter_allowed = False
                quant_result["EMA_TREND_PERSISTENCE_ENTRY_ALLOWED"] = False
                quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = False
                quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = (
                    f"REVERSAL_WATCH({quant_result.get('EMA_REVERSAL_WATCH_DIRECTION', 'NEUTRAL')}) — "
                    f"{quant_result.get('EMA_REVERSAL_WATCH_REASON') or '5분봉 확정 대기'}"
                )

            # Publish one unambiguous trade decision separately from the latched
            # structural direction. Risk/exit code keeps the structural direction;
            # new entries require an aligned, confirmed 1m EMA.
            _direction_authority = (
                "BOS_CHOCH_5M" if _bos_final_authority_enabled
                else str(quant_result.get("SIGNAL_ENGINE") or "SESSION_EMA")
            )
            _direction_decision = resolve_bos_trade_decision(
                structure_direction=new_signal,
                entry_direction=quant_result.get("EMA20_1M_DIRECTION"),
                structure_ready=(
                    _bos_final_authority_enabled
                    or bool(quant_result.get("SESSION_EMA_READY", False))
                ),
                entry_ready=bool(quant_result.get("EMA20_1M_READY", False)),
                entry_allowed=bool(entry_filter_allowed),
                reversal_watch_active=_reversal_watch_active,
                reversal_watch_direction=quant_result.get("EMA_REVERSAL_WATCH_DIRECTION", "NEUTRAL"),
                authority=_direction_authority,
            )
            quant_result["STRUCTURE_DIRECTION"] = _direction_decision["structure_direction"]
            quant_result["TRADE_DIRECTION"] = (
                _direction_decision["trade_direction"]
                if _direction_decision["allowed"] else "WAIT"
            )
            quant_result["TRADE_DIRECTION_ALLOWED"] = bool(_direction_decision["allowed"])
            quant_result["DIRECTION_DECISION_STATUS"] = _direction_decision["status"]
            quant_result["DIRECTION_DECISION_REASON"] = _direction_decision["reason"]
            quant_result["DIRECTION_AUTHORITY"] = _direction_authority
            _direction_decisions = LIVE_CONFIG.setdefault("_DIRECTION_DECISION_BY_MODE", {})
            if not isinstance(_direction_decisions, dict):
                _direction_decisions = {}
                LIVE_CONFIG["_DIRECTION_DECISION_BY_MODE"] = _direction_decisions
            _direction_decisions[mode] = {
                **_direction_decision,
                "source": _direction_authority,
                "session_date": str(_session_date(mode)),
                "updated_at": _as_kst_datetime().isoformat(),
            }
            _direction_target = (
                USA_LEV if mode == "USA" and _direction_decision["trade_direction"] == "BULLISH"
                else USA_INV if mode == "USA" and _direction_decision["trade_direction"] == "BEARISH"
                else KOR_LEV if mode == "KOR" and _direction_decision["trade_direction"] == "BULLISH"
                else KOR_INV if mode == "KOR" and _direction_decision["trade_direction"] == "BEARISH"
                else "WAIT"
            )
            log_event_keepalive(
                f"DIRECTION_DECISION_{mode}_{_direction_decision['status']}_{_direction_decision['structure_direction']}_{_direction_decision['entry_direction']}",
                f"🧭 [DIRECTION DECISION] {mode} | 주구조={_direction_decision['structure_direction']} "
                f"({_direction_authority}) | 진입 EMA={_direction_decision['entry_direction']} "
                f"| 매매방향={quant_result['TRADE_DIRECTION']} | 목표={_direction_target} "
                f"| 판정={_direction_decision['status']} | {_direction_decision['reason']}",
                interval_sec=60,
            )
            reason = str(quant_result.get("REASON") or reason)
            if _direction_decision["status"] != "ALLOW":
                reason = f"{reason} | 매매판정 WAIT: {_direction_decision['reason']}"
                quant_result["REASON"] = reason

            # Send a separate one-shot observation when the opposite 1m trend becomes actionable.
            if bool(quant_result.get("EMA_REVERSAL_WATCH_TRIGGERED_NOW", False)):
                _watch_direction = str(
                    quant_result.get("EMA_REVERSAL_WATCH_DIRECTION") or "NEUTRAL"
                ).upper().strip()
                _watch_primary = str(
                    new_signal if _bos_final_authority_enabled else
                    (quant_result.get("SESSION_EMA_PRIMARY_DIRECTION") or quant_result.get("SESSION_EMA_DIRECTION") or new_signal)
                ).upper().strip()
                _watch_primary_label = (
                    "🟢 BULLISH" if _watch_primary == "BULLISH"
                    else "🔴 BEARISH" if _watch_primary == "BEARISH"
                    else "🟡 NEUTRAL"
                )
                _watch_candidate_label = (
                    "🟢 BULLISH" if _watch_direction == "BULLISH"
                    else "🔴 BEARISH" if _watch_direction == "BEARISH"
                    else "🟡 NEUTRAL"
                )
                _watch_5m_angle = quant_result.get("EMA20_5M_ANGLE_DEG")
                _watch_1m_angle = quant_result.get("EMA20_1M_ANGLE_DEG")
                _watch_5m_angle_text = (
                    f"{float(_watch_5m_angle):+.2f}°"
                    if _watch_5m_angle is not None else "미확인"
                )
                _watch_1m_angle_text = (
                    f"{float(_watch_1m_angle):+.2f}°"
                    if _watch_1m_angle is not None else "미확인"
                )
                _watch_message = (
                    f"⚠️ [REVERSAL WATCH — {mode}]\n"
                    f"• 5분 주 추세: {_watch_primary_label} (각도 {_watch_5m_angle_text})\n"
                    f"• 1분 반전 후보: {_watch_candidate_label} (각도 {_watch_1m_angle_text})\n"
                    f"• 완료봉 EMA20 정렬: {int(quant_result.get('EMA_TREND_PERSISTENCE_PRICE_ALIGNED_BARS', 0) or 0)}/2\n"
                    f"• 각도 개선: {'예' if quant_result.get('EMA_TREND_PERSISTENCE_ANGLE_IMPROVING') else '아니오'}"
                    f" | 구조 확인: {'예' if quant_result.get('EMA_TREND_PERSISTENCE_STRUCTURE_CONFIRMED') else '아니오'}\n"
                    f"• 최종 방향: {_watch_primary_label} 유지 (EMA 반대신호는 위험 감시)\n"
                    "• 판단: 최종 방향은 바꾸지 않습니다. 신규진입을 차단하고 확인된 반대 EMA 위험은 청산 전용으로 대응합니다.\n"
                    "• 정식 방향 전환은 BOS 권한 활성 시 완료 5분봉 BOS/CHoCH 확정으로만 반영합니다."
                )
                log_to_file(_watch_message.replace("\n", " | "))
                try:
                    send_telegram_message(_watch_message)
                except Exception as _watch_telegram_error:
                    log_to_file(
                        f"⚠️ [REVERSAL WATCH TELEGRAM] {mode} "
                        f"{type(_watch_telegram_error).__name__}: {_watch_telegram_error}"
                    )

            elif (
                bool(quant_result.get("EMA_REVERSAL_WATCH_CLEARED_NOW", False))
                and not bool(quant_result.get("EMA_REVERSAL_WATCH_CLEARED_BY_PRIMARY", False))
            ):
                _watch_primary = str(
                    new_signal if _bos_final_authority_enabled else
                    (quant_result.get("SESSION_EMA_PRIMARY_DIRECTION") or quant_result.get("SESSION_EMA_DIRECTION") or new_signal)
                ).upper().strip()
                _watch_primary_label = (
                    "🟢 BULLISH" if _watch_primary == "BULLISH"
                    else "🔴 BEARISH" if _watch_primary == "BEARISH"
                    else "🟡 NEUTRAL"
                )
                _watch_clear_message = (
                    f"✅ [REVERSAL WATCH CLEARED — {mode}]\n"
                    f"• 기존 5분 주 추세: {_watch_primary_label}\n"
                    f"• 해제 사유: {quant_result.get('EMA_REVERSAL_WATCH_REASON') or '1분 EMA20 방향 복귀'}\n"
                    "• 신규진입은 기존 5분·1분 추세 지속성 조건을 다시 통과해야 합니다."
                )
                log_to_file(_watch_clear_message.replace("\n", " | "))
                try:
                    send_telegram_message(_watch_clear_message)
                except Exception as _watch_clear_telegram_error:
                    log_to_file(
                        f"⚠️ [REVERSAL WATCH CLEAR TELEGRAM] {mode} "
                        f"{type(_watch_clear_telegram_error).__name__}: {_watch_clear_telegram_error}"
                    )

            _capture_quant_snapshot(quant_result, mode=mode)
            if mode == "USA" and MAIN_SIGNAL_SOURCE != "SESSION_EMA" and not _bos_final_authority_enabled:
                # Explicit rollback switch: restore the previous USA SOXL/SOXS Quant authority only for legacy sources.
                _usa_quant_candidate = resolve_usa_quant_direction(new_signal)
                if _usa_quant_candidate in ("BULLISH", "BEARISH"):
                    new_signal = _usa_quant_candidate
                    quant_result["USA_DIRECTION_AUTHORITY"] = "SOXL_SOXS_QUANT"
                    quant_result["USA_QUANT_DIRECTION"] = _usa_quant_candidate
                    quant_result["USA_LOCAL_CANDIDATE_DIRECTION"] = _usa_quant_candidate
                    quant_result["TREND_DIRECTION"] = _usa_quant_candidate
                    quant_result["FINAL_SIGNAL_DIRECTION"] = _usa_quant_candidate
                    quant_result["SIGNAL"] = _usa_quant_candidate
                    LIVE_CONFIG["USA_DIRECTION_AUTHORITY"] = "SOXL_SOXS_QUANT"

            # 11.09.02: Calculate real_flip before the signal audit uses it.
            # No direction/warmup inputs are changed between this point and the later
            # signal-notification logic, so this is the same confirmed-flip condition.
            # Entry filters and risk gates remain independent.
            real_flip = (
                (not ema520_warmup_active or bool(quant_result.get("BOS_ENTRY_TRIGGERED", False)))
                and new_signal != prev_signal
                and new_signal in ("BULLISH", "BEARISH")
            )

            # 10.29.14: Persist actual external signal events only; don't flood the JSONL
            # backtest file with repeated neutral polls while awaiting the next webhook.
            if _gainz_new_signal_event or real_flip:
                try:
                    if _gainz_new_signal_event and isinstance(_gainz_event, dict):
                        audit_close = float(_gainz_event.get("price") or 0.0)
                        audit_bar_ts = str(_gainz_event.get("bar_close_time_ms") or "")
                    else:
                        audit_close = float(df_lev["close"].iloc[-2] if len(df_lev) >= 2 else df_lev["close"].iloc[-1])
                        audit_bar_ts = str(df_lev.index[-2] if len(df_lev) >= 2 else df_lev.index[-1])
                except Exception:
                    audit_close, audit_bar_ts = None, None
                append_backtest_event(
                    "SIGNAL", market=mode, session=str(LIVE_CONFIG.get("USA_SESSION") or get_usa_session()) if mode == "USA" else "REGULAR",
                    prev_signal=str(prev_signal), signal=str(new_signal), price=audit_close, bar_ts=str(audit_bar_ts),
                    auto_trade=bool(LIVE_CONFIG.get("AUTO_TRADE", False)), observation_mode=bool(OBSERVATION_MODE),
                    reason=str(reason),
                )

            # 10.08.08: 일시적인 NEUTRAL(구조 데이터 부족)은 마지막 확정 방향을 덮어쓰지 않는다.
            # 실제 방향 비교는 마지막 BULLISH/BEARISH를 유지해
            # NEUTRAL → 반대방향의 가짜 신규신호가 생기지 않도록 한다.
            LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = new_signal
            if mode == "USA" and new_signal in ("BULLISH", "BEARISH"):
                LIVE_CONFIG["_USA_LAST_DIRECTIONAL_SIGNAL"] = new_signal

            # 11.12.06: When USA mode is active, announce the latest GAP-resume
            # state only after this cycle has processed the current completed KIS bar.
            if mode == "USA":
                try:
                    if get_usa_session() == "DAY":
                        _notify_usa_gap_recovery_direction()
                except Exception as _usa_gap_recovery_error:
                    log_to_file(
                        f"⚠️ [USA GAP RECOVERY] post-Quant notice failed: "
                        f"{type(_usa_gap_recovery_error).__name__}: {_usa_gap_recovery_error}"
                    )

            # 10.13.12: 세션 baseline은 이전 방향의 반복 알림이므로 별도 Telegram을 보내지 않는다.
            # 실제로 새 방향이 확정된 경우에만 아래 단일 [매매] 알림이 발생한다.
            session_baseline_status_sent_this_cycle = False
            if mode == "USA":
                _baseline_pending_key = str(
                    LIVE_CONFIG.get("_USA_SESSION_START_REPLAY_PENDING") or ""
                ).strip()
                if _baseline_pending_key:
                    log_to_file(
                        "ℹ️ [USA SESSION BASELINE] 상태성 Telegram 알림 생략 "
                        "| 신규 방향 판단은 [매매] 알림으로 통일"
                    )
                LIVE_CONFIG["_USA_SESSION_START_REPLAY_PENDING"] = ""
                LIVE_CONFIG["_USA_SESSION_START_REPLAY_DIRECTION"] = ""
                LIVE_CONFIG["_USA_SESSION_SIGNAL_PENDING"] = ""
                LIVE_CONFIG["_USA_SESSION_START_REPLAY_SENT_KEY"] = ""
 
            # 10.13.12: 재시작 후 저장된 방향을 현재 매매 판단처럼 별도 Telegram으로 보내지 않는다.
            # 실제 신규 방향 전환/확정 알림은 [매매] 하나로 통일한다.
            startup_status_sent_this_cycle = False

            # 시스템 로그: 매 루프 파일 기록
            if (
                mode == "USA"
                and str(quant_result.get("ENGINE") or "") == "USA_FIXED_TREND_1M"
            ):
                _quant_entry_filter_text = "entry_filter=DISABLED"
            else:
                _quant_entry_filter_text = (
                    f"entry_filter={quant_result.get('MAJOR_SWING_ENTRY_FILTER_SCORE', 0)}/"
                    f"{quant_result.get('MAJOR_SWING_ENTRY_FILTER_MIN_SCORE', 0)} "
                    f"{'ALLOW' if entry_filter_allowed else 'WAIT'}"
                )
            if MAIN_SIGNAL_SOURCE == "GAINZALGO" and not _gainz_new_signal_event:
                if _usa_day_sox_strategy_active:
                    log_event_keepalive(
                        "USA_DAY_SOX_TREND_PULLBACK_WAITING",
                        f"⏳ [USA DAY SOX TREND PULLBACK] 15분 추세·5분 눌림/BOS 조건 대기 "
                        f"| {_usa_day_sox_strategy_result.get('reason') or '조건 확인 중'} "
                        f"| 기존 포지션/손절 감시는 유지 | 엔진={VERSION}",
                        interval_sec=300,
                    )
                else:
                    log_event_keepalive(
                        "GAINZALGO_WAITING_FOR_SIGNAL",
                        f"⏳ [GAINZALGO MAIN] {mode} 완료봉/거래량/5분 추세 조건 대기 중 "
                        f"| 기존 포지션/손절 감시는 유지 | 엔진={VERSION}",
                        interval_sec=300,
                    )
            else:
                _quant_session = str(quant_result.get("SESSION_EMA_SESSION") or "REGULAR")
                _quant_current_ready = bool(
                    quant_result.get("SESSION_EMA_ANGLE_CURRENT_READY", quant_result.get("SESSION_EMA_READY", False))
                )
                _quant_angle = (
                    quant_result.get("SESSION_EMA_ANGLE_DEG")
                    if _quant_current_ready
                    else quant_result.get("SESSION_EMA_DISPLAY_ANGLE_DEG")
                )
                _quant_angle_session = str(
                    quant_result.get("SESSION_EMA_DISPLAY_ANGLE_SESSION") or _quant_session
                ).upper().strip()
                _quant_lookback_bars = max(
                    1, int(quant_result.get("SESSION_EMA_LOOKBACK_BARS") or 5)
                )
                if _quant_angle is None:
                    _quant_angle_text = (
                        "미확인 (EMA 워밍업)"
                        if not _quant_current_ready else "미확인"
                    )
                elif _quant_current_ready:
                    _quant_angle_text = f"{float(_quant_angle):+.2f}°"
                else:
                    _quant_angle_text = (
                        f"{float(_quant_angle):+.2f}° "
                        f"(직전 {_quant_angle_session} 세션 마지막 값, 표시 전용)"
                    )
                _quant_entry_angle = quant_result.get("EMA20_1M_ANGLE_DEG")
                _quant_entry_angle_text = (
                    f"{float(_quant_entry_angle):+.2f}°"
                    if _quant_entry_angle is not None else "미확인"
                )
                _quant_1m_threshold = abs(float(quant_result.get("EMA20_1M_ANGLE_THRESHOLD_DEG", 2.5) or 2.5))
                _quant_5m_threshold = abs(float(quant_result.get("EMA20_5M_ANGLE_THRESHOLD_DEG", 2.5) or 2.5))
                _quant_1m_direction = str(quant_result.get("EMA20_1M_DIRECTION") or "NEUTRAL").upper().strip()
                _quant_5m_direction = str(quant_result.get("EMA20_5M_DIRECTION") or quant_result.get("SESSION_EMA_PRIMARY_DIRECTION") or "NEUTRAL").upper().strip()
                _quant_1m_ready = bool(quant_result.get("EMA20_1M_READY", False))
                if not _quant_1m_ready or _quant_entry_angle is None:
                    _quant_1m_angle_judgment = f"미확인 (판정 기준 ±{_quant_1m_threshold:.2f}°)"
                elif float(_quant_entry_angle) > _quant_1m_threshold:
                    _quant_1m_angle_judgment = (
                        f"각도 기준 상승 후보 (+{_quant_1m_threshold:.2f}° 초과) "
                        f"| 1분 방향={_quant_1m_direction}"
                    )
                elif float(_quant_entry_angle) < -_quant_1m_threshold:
                    _quant_1m_angle_judgment = (
                        f"각도 기준 하락 후보 (-{_quant_1m_threshold:.2f}° 미만) "
                        f"| 1분 방향={_quant_1m_direction}"
                    )
                else:
                    _quant_1m_angle_judgment = (
                        f"중립 범위 (±{_quant_1m_threshold:.2f}°) → NEUTRAL"
                    )
                if not _quant_current_ready or _quant_angle is None:
                    _quant_5m_angle_judgment = f"미확인 (판정 기준 ±{_quant_5m_threshold:.2f}°)"
                elif float(_quant_angle) > _quant_5m_threshold:
                    _quant_5m_angle_judgment = (
                        f"각도 기준 상승 후보 (+{_quant_5m_threshold:.2f}° 초과) "
                        f"| 5분 EMA20 방향={_quant_5m_direction}"
                    )
                elif float(_quant_angle) < -_quant_5m_threshold:
                    _quant_5m_angle_judgment = (
                        f"각도 기준 하락 후보 (-{_quant_5m_threshold:.2f}° 미만) "
                        f"| 5분 EMA20 방향={_quant_5m_direction}"
                    )
                else:
                    _quant_5m_angle_judgment = (
                        f"중립 범위 (±{_quant_5m_threshold:.2f}°) → NEUTRAL"
                    )
                _bos_final_authority_for_quant = bool(
                    _bos_final_authority_enabled
                    or quant_result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False)
                )
                if _bos_final_authority_for_quant:
                    # BOS/CHoCH owns the final trend in this mode. Compare the
                    # 1m entry EMA to that direction, not to the diagnostic 5m EMA.
                    _quant_alignment = classify_ema_direction_alignment(
                        primary_direction=new_signal,
                        entry_direction=_quant_1m_direction,
                        primary_ready=str(new_signal or "NEUTRAL").upper().strip()
                        in ("BULLISH", "BEARISH"),
                        entry_ready=_quant_1m_ready,
                    )
                    _quant_alignment_label = "BOS/1분 EMA 정렬"
                else:
                    _quant_alignment = str(
                        quant_result.get("EMA_TREND_DIRECTION_ALIGNMENT") or "DATA_WAIT"
                    ).upper().strip()
                    _quant_alignment_label = "EMA 방향 정렬(5분/1분)"
                _quant_primary_direction = (
                    str(new_signal or "NEUTRAL").upper().strip()
                    if _bos_final_authority_for_quant
                    else str(quant_result.get("SESSION_EMA_PRIMARY_DIRECTION") or _quant_5m_direction).upper().strip()
                )
                _quant_watch_active = bool(quant_result.get("EMA_REVERSAL_WATCH_ACTIVE", False))
                if _bos_final_authority_for_quant:
                    _quant_final_reason = build_bos_authority_quant_reason(
                        final_direction=new_signal,
                        five_minute_ema_direction=_quant_5m_direction,
                        one_minute_ema_direction=_quant_1m_direction,
                        reversal_watch_active=_quant_watch_active,
                        reversal_watch_direction=quant_result.get("EMA_REVERSAL_WATCH_DIRECTION", "NEUTRAL"),
                        entry_allowed=bool(quant_result.get("BOS_EMA_ENTRY_ALLOWED", False)),
                        entry_status=quant_result.get("BOS_EMA_ENTRY_STATUS", "WAIT"),
                    )
                elif not _quant_current_ready or _quant_primary_direction not in ("BULLISH", "BEARISH"):
                    _quant_final_reason = "5분 완료봉 데이터 대기 — 추세 방향 미확정, 신규진입 대기"
                elif _quant_watch_active:
                    _quant_final_reason = (
                        f"5분 EMA20 방향 {_quant_primary_direction} 유지 — "
                        f"1분 반전 감시 ({quant_result.get('EMA_REVERSAL_WATCH_DIRECTION', 'NEUTRAL')}), 신규진입 대기"
                    )
                elif _quant_alignment == "NEUTRAL":
                    _quant_final_reason = (
                        f"5분 EMA20 방향 {_quant_primary_direction} 유지 — "
                        "1분 EMA 중립, 신규진입 대기"
                    )
                elif _quant_alignment == "COUNTERTREND":
                    _quant_final_reason = (
                        f"5분 EMA20 방향 {_quant_primary_direction} 유지 — "
                        f"1분 방향 {_quant_1m_direction} 역방향, 신규진입 대기"
                    )
                elif _quant_alignment == "DATA_WAIT":
                    _quant_final_reason = (
                        f"5분 EMA20 방향 {_quant_primary_direction} 유지 — "
                        "1분 완료봉 데이터 대기, 신규진입 대기"
                    )
                elif _quant_alignment == "ALIGNED":
                    _quant_final_reason = (
                        f"5분 EMA20 방향 {_quant_primary_direction} 유지 — "
                        "1분 방향 일치, 신규진입 조건 통과"
                    )
                else:
                    _quant_final_reason = (
                        f"5분 EMA20 방향 {_quant_primary_direction} 유지 — "
                        f"진입 정렬 상태 확인 필요 ({_quant_alignment})"
                    )
                _quant_final_direction_source = (
                    "5분 BOS/CHoCH" if _bos_final_authority_for_quant else "5분 EMA20"
                )
                _quant_entry_status_display = (
                    str(quant_result.get("BOS_EMA_ENTRY_STATUS") or "WAIT")
                    if _bos_final_authority_for_quant
                    else str(quant_result.get("EMA_TREND_PERSISTENCE_STATUS") or "WAIT")
                )
                _quant_session_name = {
                    "REGULAR": "정규장",
                    "AFTER": "애프터마켓",
                    "DAY": "데이마켓",
                    "PREMARKET": "프리마켓",
                }.get(_quant_session, _quant_session)
                _quant_pending_count = int(quant_result.get("EMA520_PENDING_COUNT") or 0)
                _quant_pending_direction = str(
                    quant_result.get("EMA520_PENDING_DIRECTION") or "NEUTRAL"
                ).upper().strip()
                if _quant_pending_count > 0:
                    _quant_angle_text += (
                        f" | 전환 확인={_quant_pending_direction} "
                        f"{_quant_pending_count}/2"
                    )
                _quant_1m_lookback_bars = max(
                    1, int(quant_result.get("EMA20_1M_LOOKBACK_BARS") or 5)
                )
                _quant_1m_data_bars = int(quant_result.get("EMA20_1M_COMPLETED_BARS", 0) or 0)
                _quant_5m_completed = int(
                    quant_result.get("SESSION_EMA_DIAG_COMPLETE_5M_BUCKETS", 0) or 0
                )
                _quant_5m_required = int(
                    quant_result.get("SESSION_EMA_DIAG_REQUIRED_5M_BARS", 25) or 25
                )
                _quant_1m_compare_minutes = _quant_1m_lookback_bars
                _quant_5m_compare_minutes = _quant_lookback_bars * 5
                _quant_5m_progress_percent = int(
                    quant_result.get("SESSION_EMA_WARMUP_PROGRESS_PERCENT", 0) or 0
                )
                _quant_5m_remaining_bars = int(
                    quant_result.get("SESSION_EMA_WARMUP_REMAINING_BARS", 0) or 0
                )
                _quant_5m_eta_text = _format_ema_warmup_eta(
                    quant_result.get("SESSION_EMA_WARMUP_ETA_MINUTES")
                )
                _quant_5m_status_text = (
                    f"진행률 {_quant_5m_progress_percent}% "
                    f"| 남은 완료봉 {_quant_5m_remaining_bars}개 "
                    f"| 남은 시간 {_quant_5m_eta_text}"
                    f"{' | 데이터 정상' if _quant_current_ready else ''}"
                )
                _quant_5m_diag_text = (
                    f"• 5분봉 집계: 완료={_quant_5m_completed}/{_quant_5m_required} "
                    f"| 현재 세션 완료={quant_result.get('SESSION_EMA_DIAG_CURRENT_COMPLETE_5M_BUCKETS', 0)} "
                    f"| 원본 1분봉={quant_result.get('SESSION_EMA_RAW_MINUTE_BARS', 0)} "
                    f"(이전={quant_result.get('SESSION_EMA_DIAG_ARCHIVE_MINUTES', 0)}, "
                    f"현재={quant_result.get('SESSION_EMA_DIAG_CURRENT_MINUTES', 0)}) "
                    f"| 집계 구간={quant_result.get('SESSION_EMA_DIAG_TOTAL_5M_BUCKETS', 0)} "
                    f"| 미완료={quant_result.get('SESSION_EMA_DIAG_INCOMPLETE_5M_BUCKETS', 0)}\n"
                )
                if not _quant_current_ready:
                    _quant_5m_diag_text += (
                        f"• 5분봉 대기 사유: "
                        f"{quant_result.get('SESSION_EMA_WARMUP_REASON') or '원인 미상'}\n"
                    )
                _quant_5m_examples = quant_result.get("SESSION_EMA_DIAG_INCOMPLETE_EXAMPLES") or []
                if _quant_5m_examples:
                    _quant_5m_diag_text += (
                        f"• 미완료 구간 예시: {', '.join(str(x) for x in _quant_5m_examples)}\n"
                    )
                if _quant_should_log:
                    _quant_final_direction_display = (
                        "🟢 BULLISH" if new_signal == "BULLISH"
                        else "🔴 BEARISH" if new_signal == "BEARISH"
                        else "🟡 NEUTRAL"
                    )
                    log_to_file(
                        "🔍 [QUANT]\n"
                        f"• 세션: {_quant_session_name}\n"
                        f"• 1분봉 EMA20 각도: {_quant_entry_angle_text} ({_quant_1m_angle_judgment})\n"
                        f"  └ 기울기 비교: 최근 {_quant_1m_lookback_bars}개 1분봉 ({_quant_1m_compare_minutes}분)\n"
                        f"  └ 계산 데이터: 완료봉 {_quant_1m_data_bars}개 | {quant_result.get('EMA20_1M_WARMUP_REASON', '') if not quant_result.get('EMA20_1M_READY', False) else '데이터 정상'}\n"
                        f"• 5분봉 EMA20 각도: {_quant_angle_text} ({_quant_5m_angle_judgment})\n"
                        f"  └ 기울기 비교: 최근 {_quant_lookback_bars}개 5분봉 ({_quant_5m_compare_minutes}분)\n"
                        f"  └ 계산 데이터: 완료봉 {_quant_5m_completed}개 | 최소 필요 {_quant_5m_required}개 | {_quant_5m_status_text}\n"
                        f"{_quant_5m_diag_text}"
                        f"• 메인 구조 방향: {_quant_final_direction_display} ({_quant_final_direction_source})\n"
                        f"• 실제 매매 방향: {quant_result.get('TRADE_DIRECTION', new_signal)} "
                        f"({'진입 허용' if quant_result.get('TRADE_DIRECTION_ALLOWED', False) else 'WAIT — 신규매수 금지'})\n"
                        f"• 판정 근거: {quant_result.get('DIRECTION_DECISION_REASON') or _quant_final_reason}\n"
                        f"• 진입 판정: {_quant_entry_status_display}\n"
                        f"| 1분 방향={quant_result.get('EMA20_1M_DIRECTION', 'NEUTRAL')} "
                        f"| {_quant_alignment_label}={_quant_alignment} "
                        f"| 초기후보={quant_result.get('EMA_TREND_PERSISTENCE_CANDIDATE_DIRECTION', 'NEUTRAL')} "
                        f"| EMA20 정렬={quant_result.get('EMA_TREND_PERSISTENCE_PRICE_ALIGNED_BARS', 0)}/2 "
                        f"| 구조확인={bool(quant_result.get('EMA_TREND_PERSISTENCE_STRUCTURE_CONFIRMED', False))} "
                        f"| 반전감시={quant_result.get('EMA_REVERSAL_WATCH_STATUS', 'NONE')} "
                        f"({quant_result.get('EMA_REVERSAL_WATCH_DIRECTION', 'NEUTRAL')}) "
                        f"| {quant_result.get('EMA_REVERSAL_WATCH_REASON') or quant_result.get('EMA_TREND_PERSISTENCE_REASON', '')}"
                    )

            # KOR: 초기 시간 가드 없음. USA: 기존 시초 가드 유지.
            open_quiet = is_session_open_quiet(mode)
            if open_quiet:
                qmin = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
                log_to_file(
                    f"⏳ [OPEN] {mode} 시초 {qmin}분 관망 | "
                    f"{_as_kst_datetime().strftime('%H:%M:%S')} 자동매매 없음"
                )
            if (
                not open_quiet
                and new_signal in ("BULLISH", "BEARISH")
                and "⏳" not in str(reason)
            ):
                # 10.03.09: 레거시 추세엔진 근접 보조알림 비활성화
                pass  # 비활성화된 근접 보조알림 블록의 빈 본문 방지

            # 10.01.01: 실제 주문 여부와 별개로 확정된 매수 판단 시점을 1회 알린다.
            #
            # 핵심 수정:
            #   기존 key = "MODE:날짜" 만 사용하여 같은 날짜의
            #   USA PREMARKET → REGULAR → AFTER가 동일 신호로 묶였다.
            #   또한 KOR은 이전 세션에서 저장된 방향과 같으면
            #   장 시작 첫 BUY SIGNAL이 사라질 수 있었다.
            #
            # 따라서 실제 세션을 key에 포함한다.
            #   KOR  : KOR:날짜:REGULAR
            #   USA  : USA:날짜:NONREGULAR / REGULAR / AFTER
            #
            # 서버 재시작 중간에는 기존 key의 마지막 방향을 존중하고,
            # 실행 중 세션 전환(REGULAR/AFTER)에서만 강제로 첫 신호를 허용한다.
            notice_map = LIVE_CONFIG.setdefault("_LAST_BUY_SIGNAL_NOTICE", {})
            session_date = _session_date(mode)
            if mode == "KOR":
                signal_session = "REGULAR"
            elif mode == "USA":
                current_usa_session = str(
                    LIVE_CONFIG.get("USA_SESSION") or get_usa_session()
                ).upper().strip()
                signal_session = (
                    current_usa_session
                    if current_usa_session in ("REGULAR", "AFTER")
                    else "NONREGULAR"
                )
            else:
                signal_session = "OTHER"

            signal_notice_key = f"{mode}:{session_date}:{signal_session}"
            previous_seen_session = buy_signal_seen_session.get(mode)
            session_changed = (
                previous_seen_session is not None
                and previous_seen_session != signal_notice_key
            )

            # 10.01.01: 구버전(9.30.x)의 "MODE:날짜" 키가 남아 있어도
            # 새 세션 첫 신호를 막지 않도록 해당 시장의 legacy key를 제거한다.
            legacy_notice_key = f"{mode}:{session_date}"
            if session_changed or (
                previous_seen_session is None
                and signal_notice_key not in notice_map
            ):
                notice_map.pop(legacy_notice_key, None)

            # 세션 전환을 기록한다. 첫 실행/서버 재시작만으로는 강제 중복신호를 만들지 않는다.
            buy_signal_seen_session[mode] = signal_notice_key
            first_signal_for_session = (
                session_changed
                or notice_map.get(signal_notice_key) is None
            )
            last_notice_direction = notice_map.get(signal_notice_key)

            if (
                mode != "USA"
                and not open_quiet
                # KOR opening guard is disabled; the actionable direction may be recorded from 09:00.
                and (kor_gap_open_entry_active or not is_market_opening_warmup_active(mode))
                and new_signal in ("BULLISH", "BEARISH")
                and _gainz_new_signal_event
                and bool(quant_result.get("MAJOR_SWING_ENTRY_FILTER_ALLOWED", True))
                and (first_signal_for_session or new_signal != last_notice_direction)
                and "⏳" not in str(reason)
            ):
                try:
                    target_ticker = (
                        USA_LEV if mode == "USA" and new_signal == "BULLISH" else
                        USA_INV if mode == "USA" and new_signal == "BEARISH" else
                        KOR_LEV if mode == "KOR" and new_signal == "BULLISH" else
                        KOR_INV
                    )
                    direction_text = "BULLISH → 매수 판단" if new_signal == "BULLISH" else "BEARISH → 인버스 매수 판단"
                    state_text = "관망모드 → 실제 매수하지 않음" if is_observation_mode() else "자동매매 ON → 실제 주문 가능"
                    session_first_text = (
                        f"• 세션 시작 첫 신호: {signal_session} 1회 알림"
                        if first_signal_for_session
                        else "• 방향 전환 신호: 기존 방향과 다른 새 신호"
                    )
                    signal_msg = (
                        f"🎯 [BUY SIGNAL] {mode} {direction_text}\n"
                        f"• 판단시각: {datetime.now(ZoneInfo('Asia/Seoul')).strftime('%Y-%m-%d %H:%M:%S')} KST\n"
                        f"• 세션: {signal_session}\n"
                        f"• 대상: {target_ticker}\n"
                        f"• 최종 방향 엔진: {quant_result.get('SIGNAL_ENGINE', 'SESSION_EMA_ANGLE')}\n"
                        f"• 진입 신호 엔진: {quant_result.get('ENGINE', 'SESSION_EMA_ANGLE')}\n"
                        f"• {quant_result.get('ENGINE', 'MAJOR_SWING_3M' if mode == 'KOR' else 'USA_FIXED_TREND_1M')}: {new_signal}\n"
                        f"• Entry Filter: {quant_result.get('MAJOR_SWING_ENTRY_FILTER_SCORE', 0)}/{quant_result.get('MAJOR_SWING_ENTRY_FILTER_MIN_SCORE', 0)} "
                        f"ALLOW | {quant_result.get('MAJOR_SWING_ENTRY_FILTER_REASON', '')}\n"
                        f"{session_first_text}\n"
                        f"• 상태: {state_text}\n"
                        f"• 이 메시지는 매수 판단이며 실제 체결을 의미하지 않습니다."
                    )
                    # 10.08.07: 확정 BUY SIGNAL은 내부 로그/시트에만 기록하고 Telegram에서는 전송하지 않는다.
                    # 실제 매매 타이밍 Telegram은 아래 [매매 타이밍]에서만 전송한다.
                    log_to_all(COL_DECI, signal_msg)
                    log_to_file(
                        f"📨 [BUY SIGNAL] 로그 기록 완료 | {mode} {new_signal} | "
                        f"session={signal_session} | target={target_ticker} | Telegram 전송 생략"
                    )
                    notice_map[signal_notice_key] = new_signal
                except Exception as signal_notice_e:
                    log_to_file(f"⚠️ [BUY SIGNAL] 알림 실패: {type(signal_notice_e).__name__}: {signal_notice_e}")
            # 11.09.02: real_flip was calculated before the backtest signal audit above.
            # 10.02.05: KOR 역방향 가상 비교 로그.
            if real_flip and new_signal in ("BULLISH", "BEARISH"):
                try:
                    _record_switch_context_audit(
                        mode,
                        prev_signal,
                        new_signal,
                        df_lev,
                        quant_result=quant_result,
                        reason=reason,
                    )
                except Exception as audit_e:
                    log_to_file(
                        f"⚠️ [SWITCH AUDIT] {mode} 기록 호출 실패: "
                        f"{type(audit_e).__name__}: {audit_e}"
                    )

            # 10.05.03: 실제 SWITCH 이후 성과 관측 시작.
            # 주문/방향 결정에는 사용하지 않는다.
            if mode == "KOR" and real_flip and new_signal in ("BULLISH", "BEARISH"):
                try:
                    _start_kor_switch_post_observation(
                        prev_signal,
                        new_signal,
                        switch_ts=time.time(),
                    )
                except Exception as post_start_e:
                    log_to_file(
                        f"⚠️ [SWITCH POST] 시작 호출 실패: "
                        f"{type(post_start_e).__name__}: {post_start_e}"
                    )

            # 10.02.05: KOR 역방향 가상 비교 로그.
            if mode == "KOR" and real_flip and new_signal in ("BULLISH", "BEARISH"):
                shadow_signal = "BEARISH" if new_signal == "BULLISH" else "BULLISH"
                normal_ticker = KOR_LEV if new_signal == "BULLISH" else KOR_INV
                shadow_ticker = KOR_LEV if shadow_signal == "BULLISH" else KOR_INV
                try:
                    normal_px = fetch_current_price(normal_ticker, mode="KOR")
                    shadow_px = fetch_current_price(shadow_ticker, mode="KOR")
                    log_to_file(
                        f"🧪 [KOR SHADOW] raw={new_signal} 기존={normal_ticker}@{float(normal_px):.2f} "
                        f"역방향가정={shadow_signal} {shadow_ticker}@{float(shadow_px):.2f} | 주문 없음"
                    )
                except Exception as e:
                    log_to_file(f"🧪 [KOR SHADOW] raw={new_signal} 기존={normal_ticker} "
                                f"역방향가정={shadow_signal} {shadow_ticker} | 가격조회 실패: {e} | 주문 없음")



            # ==========================================================
            # 9.22.13: QUANT-ONLY 실시간 매매
            #
            # 장중 자동매매에서는 Local AI를 호출하지 않는다.
            # PRICE_PATTERN이 실제 매매 방향을 결정한다.
            # 장전 KOR/USA Local AI는 별도 premarket 경로에서만 유지한다.
            # AI_FINAL_DIRECTION / Google Sheet 컬럼은 기존 구조를 유지하되
            # 실제 장중 매매 방향을 Quant와 동일하게 기록한다.
            # ==========================================================
            now_ts = time.time()

            # 9.23.01: 4봉 강제전환/후보 로직 제거.
            # EARLY REVERSAL은 작은 노이즈를 배제하고 초기 반전을 포착한다.
            # MAJOR_SWING_3M Quant와 충돌하면 즉시 방향을 뒤집지 않고 완료봉으로 확인한다.
            # 10.03.10: 기존 레거시 추세엔진 / EARLY REVERSAL / KOR TIMING을
            # 장중 자동매매 방향에서 완전히 분리한다.
            # 가격패턴 CORE의 확정 방향만 사용하며, 4봉/급변은 단독 전환에 사용하지 않는다.
            early_trade_signal = None

            # 10.14.01 / 10.18.11: guard time suppresses actions; release the first Local AI direction once after warmup.
            real_flip = (
                not ema520_warmup_active
                and new_signal != prev_signal
                and new_signal in ("BULLISH", "BEARISH")
            )
            usa_open_release_signal = False
            if mode == "USA" and new_signal in ("BULLISH", "BEARISH"):
                try:
                    _open_release_kst = _as_kst_datetime()
                    _open_release_ny = _open_release_kst.astimezone(ZoneInfo("America/New_York"))
                    _open_release_date = _open_release_ny.strftime("%Y-%m-%d")
                    _fixed_open_state = LIVE_CONFIG.get("_USA_FIXED_TREND_STATE") or {}
                    _fixed_open_state_valid = (
                        isinstance(_fixed_open_state, dict)
                        and str(_fixed_open_state.get("session_date") or "") == _open_release_date
                        and str(_fixed_open_state.get("direction") or "").upper().strip() == new_signal
                    ) or (
                        bool(quant_result.get("MA10_ENGINE_ACTIVE", False))
                        and str(quant_result.get("MA10_SESSION_DATE") or "") == _open_release_date
                        and str(quant_result.get("TREND_DIRECTION") or "").upper().strip() == new_signal
                    )
                    _open_released_date = str(
                        LIVE_CONFIG.get("_USA_OPEN_WARMUP_RELEASED_KEY") or ""
                    ).strip()
                    if (
                        _fixed_open_state_valid
                        and not ema520_warmup_active
                        and _open_release_kst >= usa_exchange_clock_to_kst(_open_release_kst, "0935")
                        and not usa_open_warmup_active
                        and _open_released_date != _open_release_date
                    ):
                        usa_open_release_signal = True
                        real_flip = True
                        # This is the first actionable direction of today's USA regular session,
                        # not a reversal from yesterday's saved/last-notified direction.
                        prev_signal = "NEUTRAL"
                        LIVE_CONFIG["_USA_OPEN_WARMUP_RELEASED_KEY"] = _open_release_date
                        log_to_file(
                            f"🚦 [USA OPEN WARMUP RELEASE] date={_open_release_date} "
                            f"| first actionable Local AI direction={new_signal} | warmup finished"
                        )
                        try:
                            save_engine_state()
                        except Exception as _open_release_save_error:
                            log_to_file(
                                f"⚠️ [USA OPEN WARMUP RELEASE] save failed: "
                                f"{type(_open_release_save_error).__name__}: {_open_release_save_error}"
                            )
                except Exception as _open_release_error:
                    log_to_file(
                        f"⚠️ [USA OPEN WARMUP RELEASE] {type(_open_release_error).__name__}: {_open_release_error}"
                    )

            usa_session_now = (
                str(LIVE_CONFIG.get("USA_SESSION") or get_usa_session()).upper().strip()
                if mode == "USA"
                else ""
            )

            # 10.13.12: 별도 [USA 세션 시작 신호]를 보내지 않는다.
            # PREMARKET/정규장의 신규 방향 전환은 아래 공통 [매매] 알림으로만 전달한다.
            usa_session_start_signal_sent = False
            if mode == "USA" and str(
                LIVE_CONFIG.get("_USA_SESSION_SIGNAL_PENDING") or ""
            ).strip():
                log_to_file(
                    f"ℹ️ [USA SESSION SIGNAL] 별도 Telegram 생략 "
                    f"| direction={new_signal} | 통합 알림=[매매]"
                )
                LIVE_CONFIG["_USA_SESSION_SIGNAL_PENDING"] = ""

            # 10.15.01: 유예 종료 자체로는 기준 방향 알림을 만들지 않는다.
            # 워밍업 중 내부 계산은 유지하며, 유예 이후 실제 방향 전환만 알림/주문 판단으로 전달한다.

            usa_premarket_flip = (
                mode == "USA"
                and usa_session_now == "PREMARKET"
                and real_flip
                and not usa_session_start_signal_sent
            )
            usa_regular_flip = (
                mode == "USA"
                and usa_session_now == "REGULAR"
                and real_flip
            )
            usa_day_flip = (
                mode == "USA"
                and usa_session_now == "DAY"
                and real_flip
            )
            usa_after_flip = (
                mode == "USA"
                and usa_session_now == "AFTER"
                and real_flip
            )
            usa_actionable_flip = bool(
                usa_day_flip or usa_premarket_flip or usa_regular_flip or usa_after_flip
                or (mode == "USA" and _gainz_new_signal_event)
            )

            # 10.14.05: 마지막 알림 방향은 시장별로 보관하며 날짜/세션이 바뀌어도 유지한다.
            # 레거시 MODE:DATE 키는 이전 버전에서 저장한 값 복구에만 사용한다.
            # 방향이 바뀌지 않았다면 재알림하지 않는다. 실제 반전은 10분 쿨다운으로 막지 않는다.
            timing_alert_map = LIVE_CONFIG.setdefault(
                "_LAST_TIMING_ALERT_DIRECTION", {}
            )
            timing_alert_key = mode
            timing_now = time.time()
            last_notified_direction = str(
                timing_alert_map.get(timing_alert_key) or ""
            ).upper().strip()

            if last_notified_direction not in ("BULLISH", "BEARISH"):
                # 구버전 저장 데이터와의 호환: 이 시장의 가장 최근 레거시 방향을 찾는다.
                legacy_keys = [
                    key for key in timing_alert_map
                    if str(key).upper().startswith(f"{mode}:")
                ]
                for legacy_key in reversed(legacy_keys):
                    legacy_direction = str(
                        timing_alert_map.get(legacy_key) or ""
                    ).upper().strip()
                    if legacy_direction in ("BULLISH", "BEARISH"):
                        last_notified_direction = legacy_direction
                        break

            timing_same_direction = (
                last_notified_direction == str(new_signal or "").upper().strip()
            )
            _usa_premarket_last_record = (
                (LIVE_CONFIG.get("_LAST_TIMING_ALERT_RECORD") or {}).get("USA") or {}
            )
            # A successful startup [시작 방향] notice also publishes today's direction.
            # Use it with the [매매] record so the previous-session bypass runs only once.
            _usa_direction_notice_map = LIVE_CONFIG.get("_LAST_DIRECTION_STATUS_NOTICE") or {}
            _usa_premarket_notice_record = (
                (_usa_direction_notice_map.get("USA") or {})
                if isinstance(_usa_direction_notice_map, dict) else {}
            )
            usa_premarket_first_signal_release = bool(
                mode == "USA"
                and should_release_first_session_direction(
                    _session_date("USA"),
                    usa_session_now,
                    new_signal,
                    _usa_premarket_last_record,
                    _usa_premarket_notice_record,
                )
            )
            if usa_premarket_first_signal_release:
                # A new PREMARKET trading date gets one fresh direction report,
                # even when it continues yesterday's BULLISH/BEARISH direction.
                timing_same_direction = False
                log_to_file(
                    f"🚦 [USA PREMARKET FIRST SIGNAL] date={_session_date('USA')} "
                    f"| direction={new_signal} | previous-session duplicate guard bypassed once"
                )
            if usa_open_release_signal:
                # Ignore previous-session's last Telegram direction on today's first actionable signal.
                timing_same_direction = False
            # 10.27.05: KOR first confirmed direction can be notified from 09:00, even if it matches the persisted direction.
            # 주문 시간 게이트와 Entry Filter는 그대로 유지하며 이 경로는 알림 누락만 방지한다.
            kor_open_release_signal = False
            kor_open_release_date = ""
            if mode == "KOR" and not ema520_warmup_active and new_signal in ("BULLISH", "BEARISH"):
                try:
                    _kor_release_now = datetime.now(ZoneInfo("Asia/Seoul"))
                    kor_open_release_date = _kor_release_now.strftime("%Y-%m-%d")
                    _kor_released_date = str(
                        LIVE_CONFIG.get("_KOR_OPEN_WARMUP_RELEASED_KEY") or ""
                    ).strip()
                    if (
                        _kor_release_now.strftime("%H%M") >= "0900"
                        and _kor_released_date != kor_open_release_date
                        and not is_kor_open_warmup_active(_kor_release_now)
                    ):
                        kor_open_release_signal = True
                        real_flip = True
                        prev_signal = "NEUTRAL"
                        timing_same_direction = False
                        log_to_file(
                            f"🚦 [KOR OPEN SIGNAL RELEASE] date={kor_open_release_date} "
                            f"| first post-open direction={new_signal} "
                            f"| entry_filter={quant_result.get('MAJOR_SWING_ENTRY_FILTER_SCORE', 'N/A')}/"
                            f"{quant_result.get('MAJOR_SWING_ENTRY_FILTER_MIN_SCORE', 'N/A')}"
                        )
                except Exception as _kor_open_release_error:
                    log_to_file(
                        f"⚠️ [KOR OPEN SIGNAL RELEASE] "
                        f"{type(_kor_open_release_error).__name__}: {_kor_open_release_error}"
                    )

            # 10.20.07: If the first post-guard check is ENTRY FILTER WAIT, keep watching.
            # Once the live KOR filter becomes ALLOW for the same direction, send one actionable
            # [매매] alert even when the direction itself has not changed.
            kor_actionable_alert_map = LIVE_CONFIG.setdefault(
                "_LAST_KOR_ACTIONABLE_SIGNAL", {}
            )
            kor_actionable_alert_key = (
                f"KOR:{kor_open_release_date or datetime.now(ZoneInfo('Asia/Seoul')).strftime('%Y-%m-%d')}:REGULAR"
            )
            kor_entry_ready_release_signal = False
            if mode == "KOR" and new_signal in ("BULLISH", "BEARISH") and entry_filter_allowed:
                try:
                    _kor_actionable_now = datetime.now(ZoneInfo("Asia/Seoul"))
                    if (
                        _kor_actionable_now.strftime("%H%M") >= "0900"
                        and not is_kor_open_warmup_active(_kor_actionable_now)
                        and kor_actionable_alert_map.get(kor_actionable_alert_key) != new_signal
                    ):
                        kor_entry_ready_release_signal = True
                except Exception as _kor_actionable_error:
                    log_to_file(
                        f"⚠️ [KOR ACTIONABLE SIGNAL] {type(_kor_actionable_error).__name__}: {_kor_actionable_error}"
                    )

            # If Telegram is temporarily unavailable, retain the opening trigger and retry at most every 30 seconds.
            _kor_open_attempt_blocked = False
            if mode == "KOR" and (kor_open_release_signal or kor_entry_ready_release_signal):
                try:
                    _last_kor_open_attempt = float(
                        LIVE_CONFIG.get("_KOR_OPEN_SIGNAL_LAST_ATTEMPT_TS", 0) or 0
                    )
                    _kor_open_attempt_blocked = (
                        time.time() - _last_kor_open_attempt < 30.0
                    )
                except Exception:
                    _kor_open_attempt_blocked = False
                if _kor_open_attempt_blocked:
                    kor_open_release_signal = False
                    kor_entry_ready_release_signal = False

            # 10.27.05: Recheck opening-guard state at the current time; KOR guard is disabled.
            try:
                _market_open_warmup_quiet = bool(
                    is_market_opening_warmup_active(mode)
                )
            except Exception:
                _market_open_warmup_quiet = bool(
                    kor_open_warmup_active or usa_open_warmup_active
                )

            # 11.24.13: USA must publish [매매] when the already-active 5m direction
            # becomes entry-ready later (WAIT -> CONFIRMED), even without a new direction flip.
            usa_actionable_alert_map = LIVE_CONFIG.setdefault(
                "_LAST_USA_ACTIONABLE_SIGNAL", {}
            )
            usa_actionable_alert_key = f"USA:{_session_date('USA')}:{usa_session_now}"
            usa_entry_ready_release_signal = False
            if (
                mode == "USA"
                and usa_session_now in ("DAY", "PREMARKET", "REGULAR", "AFTER")
                and new_signal in ("BULLISH", "BEARISH")
                and entry_filter_allowed
                and timing_same_direction
                and not _gainz_new_signal_event
                and not _market_open_warmup_quiet
            ):
                _last_usa_actionable_direction = str(
                    usa_actionable_alert_map.get(usa_actionable_alert_key) or ""
                ).upper().strip()
                usa_entry_ready_release_signal = (
                    _last_usa_actionable_direction != new_signal
                )
            if usa_entry_ready_release_signal:
                # This is a new actionable entry event, not a change to the 5m direction.
                usa_actionable_flip = True

            # 10.20.10: 재시작 직후 현재 Quant 방향이 이전 성공 매매 알림과 일치할 때
            # 과거 알림을 1회 복원한다. 이전 알림을 새 주문/전환 신호로 취급하지 않는다.
            startup_replay_signal = False
            _startup_session_key = f"{mode}:{_session_date(mode)}"
            _startup_record_map = LIVE_CONFIG.get("_LAST_TIMING_ALERT_RECORD") or {}
            _startup_record = (
                _startup_record_map.get(mode)
                if isinstance(_startup_record_map, dict) else None
            )
            _startup_restore_first_signal = bool(
                mode == engine_startup_mode
                and not ema520_warmup_active
                and time.time() - engine_process_started_ts <= 15 * 60
                and new_signal in ("BULLISH", "BEARISH")
                and not _market_open_warmup_quiet
                and startup_signal_sent_sessions.get(mode) != _startup_session_key
                and not _gainz_new_signal_event
            )
            if _startup_restore_first_signal:
                # 실제 새로운 전환/개장 유예 해제 알림은 기존 경로가 담당하므로 재생하지 않는다.
                if real_flip or kor_open_release_signal or kor_entry_ready_release_signal or usa_open_release_signal or usa_entry_ready_release_signal:
                    startup_signal_sent_sessions[mode] = _startup_session_key
                else:
                    try:
                        _startup_rec_direction = str(
                            (_startup_record or {}).get("direction") or ""
                        ).upper().strip()
                        _startup_rec_ts = float(
                            (_startup_record or {}).get("signal_ts") or 0
                        )
                        _startup_rec_date = str(
                            (_startup_record or {}).get("session_date") or ""
                        ).strip()
                        _startup_rec_age = time.time() - _startup_rec_ts
                        _startup_restored_direction = str(
                            LIVE_CONFIG.get("_STATE_RESTORED_DIRECTION") or ""
                        ).upper().strip()
                        _startup_record_valid = bool(
                            _startup_rec_direction == new_signal
                            and _startup_restored_direction == new_signal
                            and _startup_rec_date == _session_date(mode)
                            and 0 < _startup_rec_ts <= time.time() + 5
                            and 0 <= _startup_rec_age <= 24 * 3600
                        )
                        _startup_last_attempt = float(
                            startup_restore_attempt_ts.get(mode, 0) or 0
                        )
                        if (
                            _startup_record_valid
                            and time.time() - _startup_last_attempt >= 30
                        ):
                            startup_replay_signal = True
                            startup_restore_attempt_ts[mode] = time.time()
                        else:
                            startup_signal_sent_sessions[mode] = _startup_session_key
                    except Exception as _startup_restore_error:
                        startup_signal_sent_sessions[mode] = _startup_session_key
                        log_to_file(
                            f"⚠️ [STARTUP SIGNAL RESTORE] 검증 실패: "
                            f"{type(_startup_restore_error).__name__}: {_startup_restore_error}"
                        )

            timing_alert_allowed = (
                (not ema520_warmup_active or bool(quant_result.get("BOS_ENTRY_TRIGGERED", False)))
                and new_signal in ("BULLISH", "BEARISH")
                and (kor_gap_open_entry_active or not _market_open_warmup_quiet)
                and (
                    (
                        _gainz_new_signal_event
                        and (
                            kor_gap_open_entry_active
                            or (not timing_same_direction and real_flip)
                        )
                    )
                    or startup_replay_signal
                    or kor_open_release_signal
                    or kor_entry_ready_release_signal
                    or usa_entry_ready_release_signal
                    or (BOS_PRIMARY_ENTRY_ENABLED and bool(quant_result.get("BOS_ENTRY_TRIGGERED", False)))
                    # Same-direction GainzAlgo setups remain available to the execution
                    # path, but cannot bypass the duplicate-direction Telegram guard.
                )
            )

            if (
                FAST_STOCHASTIC_PRIMARY_TRADE_ALERT_ENABLED
                and mode in ("KOR", "USA")
                and timing_alert_allowed
            ):
                timing_alert_allowed = False
                log_event_keepalive(
                    f"MAIN_TRADE_ALERT_ROUTED_TO_STOCH_BOS_{mode}",
                    f"ℹ️ [SIGNAL ROUTING] {mode} 메인 BOS/EMA [매매] 타이밍 알림 생략 "
                    "| BUY=완료 5분봉 Stochastic | EXIT=완료 3분봉 Bearish BOS",
                    interval_sec=300,
                )

            # 11.10.17: Publish one confirmed startup Direction per process only.
            # Later EMA flips are reported by the existing [매매] transition alert.
            _direction_notice_map = LIVE_CONFIG.setdefault("_LAST_DIRECTION_STATUS_NOTICE", {})
            _direction_notice_session = (
                usa_session_now if mode == "USA" else "REGULAR"
            )
            _direction_notice_session_key = (
                f"{_session_date(mode)}:{_direction_notice_session}"
            )
            _startup_notice_direction = str(new_signal or "").upper().strip()
            _startup_notice_kind = (
                "CURRENT_FINAL"
                if _startup_notice_direction in ("BULLISH", "BEARISH")
                and not ema520_warmup_active
                else ""
            )
            _startup_primary_direction = str(
                quant_result.get("SESSION_EMA_PRIMARY_DIRECTION")
                or quant_result.get("EMA20_5M_DIRECTION")
                or ""
            ).upper().strip()
            _startup_primary_ready = bool(
                quant_result.get(
                    "SESSION_EMA_ANGLE_CURRENT_READY",
                    quant_result.get("SESSION_EMA_READY", False),
                )
            )
            if (
                not _startup_notice_kind
                and _startup_primary_ready
                and _startup_primary_direction in ("BULLISH", "BEARISH")
            ):
                # The 5m EMA is the primary trend authority. Even when 1m alignment
                # publishes NEUTRAL, show the actual 5m trend and explain the hold.
                _startup_notice_direction = _startup_primary_direction
                _startup_notice_kind = "CURRENT_PRIMARY"

            _startup_restored_direction = str(
                LIVE_CONFIG.get("_STATE_RESTORED_DIRECTION") or ""
            ).upper().strip()
            try:
                _startup_restored_ts = float(
                    LIVE_CONFIG.get("_STATE_RESTORED_TS", 0) or 0
                )
            except (TypeError, ValueError, OverflowError):
                _startup_restored_ts = 0.0
            _startup_restored_date = str(
                LIVE_CONFIG.get("_STATE_RESTORED_SESSION_DATE") or ""
            ).strip()
            _startup_restored_age = (
                time.time() - _startup_restored_ts if _startup_restored_ts > 0 else None
            )
            _startup_restored_state_fresh = bool(
                mode == engine_startup_mode
                and bool(LIVE_CONFIG.get("_STATE_RESTORED", False))
                and _startup_restored_direction in ("BULLISH", "BEARISH")
                and _startup_restored_date == _session_date(mode)
                and _startup_restored_age is not None
                and 0 <= _startup_restored_age <= 24 * 3600
            )
            _startup_status_restored = bool(
                not _startup_notice_kind
                and ema520_warmup_active
                and _startup_restored_state_fresh
            )
            if _startup_status_restored:
                # Display-only restoration: never copy this value into new_signal,
                # order execution, direction confirmation, or the current EMA state.
                _startup_notice_direction = _startup_restored_direction
                _startup_notice_kind = "RESTORED_STATE"

            _direction_notice_required = bool(
                mode == engine_startup_mode
                and not startup_direction_notice_sent
                and _startup_notice_direction in ("BULLISH", "BEARISH")
                and bool(_startup_notice_kind)
            )
            _direction_notice_record = {
                "key": _direction_notice_session_key,
                "session": _direction_notice_session,
                "session_date": _session_date(mode),
                "direction": str(_startup_notice_direction),
                "notice_type": str(_startup_notice_kind),
                "current_quant_direction": str(new_signal or "NEUTRAL"),
                "ts": time.time(),
            }
            if (
                _direction_notice_required
                and not timing_alert_allowed
                and time.time() - startup_direction_notice_last_attempt_ts >= 30.0
            ):
                _direction_notice_dt = datetime.now(ZoneInfo("Asia/Seoul"))
                _direction_notice_final_raw = normalize_telegram_direction(
                    _startup_notice_direction
                )
                _direction_notice_final_display = format_direction_labels(
                    _direction_notice_final_raw
                )
                _direction_notice_final_korean = {
                    "BULLISH": "상승",
                    "BEARISH": "하락",
                    "NEUTRAL": "중립",
                    "UNKNOWN": "확인 불가",
                }.get(_direction_notice_final_raw, "확인 불가")
                _direction_notice_market_label = (
                    "USA 미장" if mode == "USA" else "KOR 국장"
                )
                _direction_notice_session_raw = str(
                    quant_result.get("SESSION_EMA_SESSION") or _direction_notice_session
                ).upper().strip()
                if mode == "KOR":
                    _direction_notice_session_text = "국내 정규장(REGULAR)"
                else:
                    _direction_notice_session_text = {
                        "REGULAR": "미국 정규장(REGULAR)",
                        "PREMARKET": "미국 프리마켓(PREMARKET)",
                        "PRE": "미국 프리마켓(PREMARKET)",
                        "DAY": "미국 주간거래(DAY)",
                        "AFTER": "미국 애프터마켓(AFTER)",
                        "GAP": "미국 거래 공백(GAP)",
                        "CLOSED": "미국 장 마감(CLOSED)",
                    }.get(
                        _direction_notice_session_raw,
                        f"미국 세션({_direction_notice_session_raw or 'UNKNOWN'})",
                    )
                _direction_notice_title = (
                    f"🧾 [{_direction_notice_market_label} 시작 상태 복원]"
                    if _startup_notice_kind == "RESTORED_STATE"
                    else f"🚀 [{_direction_notice_market_label} 시작 방향]"
                )
                if _startup_notice_kind == "RESTORED_STATE":
                    _warmup_progress = int(
                        quant_result.get("SESSION_EMA_WARMUP_PROGRESS_PERCENT", 0) or 0
                    )
                    _warmup_eta = _format_ema_warmup_eta(
                        quant_result.get("SESSION_EMA_WARMUP_ETA_MINUTES")
                    )
                    _direction_notice_message = (
                        f"{_direction_notice_title}\n"
                        f"• 마지막 저장 확정 추세: {_direction_notice_final_display} ({_direction_notice_final_korean})\n"
                        f"• 저장 시각: {datetime.fromtimestamp(_startup_restored_ts, ZoneInfo('Asia/Seoul')).strftime('%Y-%m-%d %H:%M:%S')} KST "
                        f"({int(_startup_restored_age)}초 전)\n"
                        f"• 현재 세션: {_direction_notice_session_text}\n"
                        f"• 현재 5분 EMA20: 워밍업 진행률 {_warmup_progress}% | 남은 시간 {_warmup_eta}\n"
                        f"• 최신 방향 확인: 대기 — 저장 방향은 현재 Quant 확정값으로 사용하지 않습니다.\n"
                        "• 진입/주문 판단: WAIT — 최신 5분 EMA20 확인 전 신규 진입 없음"
                    )
                elif _startup_notice_kind == "CURRENT_PRIMARY":
                    _current_final_raw = normalize_telegram_direction(new_signal)
                    _current_final_display = format_direction_labels(_current_final_raw)
                    _current_1m_raw = str(
                        quant_result.get("EMA20_1M_DIRECTION") or "NEUTRAL"
                    ).upper().strip()
                    _current_1m_display = format_direction_labels(_current_1m_raw)
                    _direction_notice_message = (
                        f"{_direction_notice_title}\n"
                        f"• 5분 기준 추세: {_direction_notice_final_display} ({_direction_notice_final_korean})\n"
                        f"• 현재 최종 표시: {_current_final_display}\n"
                        f"• 1분 진입 방향: {_current_1m_display}\n"
                        f"• 세션 설정: {_direction_notice_session_text} | EMA20 5분봉 + 1분 진입 확인\n"
                        "• 판단: 5분 기준 추세는 확인됐지만 최종 방향/진입 필터가 별도로 확인될 때까지 신규 진입 대기"
                    )
                else:
                    _direction_notice_message = (
                        f"{_direction_notice_title}\n"
                        f"• 확인 시각: {_direction_notice_dt.strftime('%Y-%m-%d %H:%M:%S')} KST\n"
                        f"• 세션 설정: {_direction_notice_session_text} "
                        f"| EMA{int(quant_result.get('SESSION_EMA_PERIOD') or 20)} "
                        f"{int(quant_result.get('SESSION_EMA_INTERVAL_MINUTES') or 5)}분봉\n"
                        f"• 최종 방향: {_direction_notice_final_display} ({_direction_notice_final_korean})"
                    )
                log_to_file(_direction_notice_message)
                _direction_sheet_queued = bool(
                    log_to_sheet_col(COL_SUMM, _direction_notice_message, dedup_sec=30)
                )
                startup_direction_notice_last_attempt_ts = time.time()
                _startup_notice_usa_gap_quiet = bool(
                    mode == "USA" and get_usa_session() == "GAP"
                )
                if _startup_notice_usa_gap_quiet:
                    _direction_telegram_sent = False
                    log_to_file(
                        f"⏭️ [DIRECTION NOTICE WAIT] USA GAP 알림 공백 "
                        f"| {mode} {new_signal} | DAY 재개 후 최초 상태 알림 대기"
                    )
                else:
                    _direction_telegram_sent = bool(
                        send_telegram_message(_direction_notice_message)
                    )

                if _direction_telegram_sent:
                    _direction_notice_map[mode] = _direction_notice_record
                    if mode == engine_startup_mode:
                        startup_direction_notice_sent = True
                    if _startup_notice_kind == "CURRENT_FINAL":
                        try:
                            save_engine_state()
                        except Exception as _direction_state_save_error:
                            log_to_file(
                                f"⚠️ [DIRECTION NOTICE] 상태 저장 실패: "
                                f"{type(_direction_state_save_error).__name__}: {_direction_state_save_error}"
                            )
                    else:
                        log_to_file(
                            f"ℹ️ [DIRECTION NOTICE] {_startup_notice_kind} 표시 전용 알림 "
                            "| 현재 Quant/저장 방향 및 주문 상태 변경 없음"
                        )
                    log_to_file(
                        f"✅ [DIRECTION NOTICE TELEGRAM] {mode} {new_signal} 최초 상태 전송 완료"
                    )
                elif not _startup_notice_usa_gap_quiet:
                    log_to_file(
                        f"⚠️ [DIRECTION NOTICE TELEGRAM] {mode} {new_signal} 전송 실패 "
                        "| 성공 처리하지 않고 30초 후 재시도"
                    )

            # 10.13.12: [PREMARKET SIGNAL] 별도 전송 제거.
            # 확정된 신규 방향은 정규장 신호와 동일한 단일 [매매] 메시지로만 알린다.

            # USA AFTER 세션도 자동매매 대상이다. DAY 종료 전 일일 청산만 별도 적용한다.
            # 9.22.13 Quant-only 구조에서 기존 AI 블록과 함께 제거되었던
            # usa_after 변수를 여기서 다시 명시적으로 계산한다.
            # 9.25.1: AFTER 세션에서는 신규매매를 절대 허용하지 않는다.
            usa_after = mode == "USA" and LIVE_CONFIG.get("USA_SESSION") == "AFTER"

            # 내부 상태 호환을 위해 AI_FINAL_DIRECTION은 유지하지만,
            # Google Sheets에는 더 이상 기록하지 않는다.
            _set_ai_final_direction(new_signal)

            # USA EMA/QUANT direction is diagnostic only; the market-regime
            # module is the sole automatic direction and entry authority.

            # 11.04.14: /auto on은 USA DAY/PREMARKET/REGULAR/AFTER 모든 거래 가능 세션에서 BUY/SELL 허용.
            # 예외는 KST 07:00~10:00 AFTER→DAY 공백과 DAY 종료 직전 10분 청산 구간뿐이다.
            # 10.29.15: 장중 방향/알림/주문은 server.py 내 GainzAlgo Python 계산 결과가 결정한다. Webhook은 사용하지 않는다.
            # KOR/USA 장전 AI 방향·신뢰도와의 일치 여부는 실시간 신호를 차단하거나 바꾸지 않는다.
            if (
                not MARKET_REGIME_TRADING_ENABLED
                and new_signal in ("BULLISH", "BEARISH")
                and (
                    _gainz_new_signal_event
                    or kor_entry_ready_release_signal
                    or usa_entry_ready_release_signal
                    or (BOS_PRIMARY_ENTRY_ENABLED and bool(quant_result.get("BOS_ENTRY_TRIGGERED", False)))
                )
            ):
                # 10.03.07: 가격패턴 CORE에는 거래량 방향필터를 적용하지 않는다.
                # 거래량은 참고 데이터일 뿐 신규진입을 차단하지 않는다.
                volume_gate = {"allowed": True, "rvol": None, "reason": "PRICE_PATTERN_CORE"}

                # BEARISH 방어/청산 신호는 항상 실행한다.
                # BULLISH의 경우에도 execute_decision() 자체는 실행하되,
                # initial_entry_allowed=False로 넘겨 반대 포지션 청산은 수행하고
                # 신규 BULLISH 진입만 거래량 부족 시 막는다.
                # 이렇게 해야 SOXS → SOXL 전환에서 "거래량 부족" 때문에 기존 SOXS가
                # 청산되지 않는 문제가 생기지 않는다.
                # 9.22.52: 동일 신호라고 해서 execute_decision() 자체를 60초간 막지 않는다.
                # 10.02.06: KOR 실거래 역방향 비교 테스트.
                # Quant 원신호/상태와 USA 방향은 유지하고, KOR 주문 방향만 반전한다.
                # execute_decision 내부의 기존 보유종목 청산·리스크 관리 경로는 그대로 사용.
                # KOR early-confirmed entry overrides direction once; otherwise retain Quant.
                execution_signal = (
                    early_trade_signal
                    if MAIN_SIGNAL_SOURCE not in ("SWING_BOS_5M", "EMA520", "SESSION_EMA")
                    and mode == "KOR"
                    and early_trade_signal in ("BULLISH", "BEARISH")
                    else new_signal
                )
                # 사전 필터에 막힌 방향은 KOR early-entry 보조 경로도 우회하지 못하게 한다.
                if bool(quant_result.get("CLOSE_CHANGE_PREFILTER_BLOCKED", False)):
                    execution_signal = new_signal
                elif mode == "KOR" and execution_signal in ("BULLISH", "BEARISH") and execution_signal != new_signal:
                    # 10.16.09: KOR early-entry도 직전 봉이 아니라 마지막 허용 전환 기준가와 비교한다.
                    _early_close_change_pct = None
                    if (
                        _close_prefilter_price is not None
                        and _close_prefilter_anchor_price is not None
                        and _close_prefilter_anchor_price > 0
                    ):
                        _early_close_change_pct = (
                            (_close_prefilter_price / _close_prefilter_anchor_price) - 1.0
                        ) * 100.0
                    _early_direction_supported = (
                        _early_close_change_pct is not None
                        and (
                            (_early_close_change_pct >= _close_prefilter_pct)
                            if execution_signal == "BULLISH"
                            else (_early_close_change_pct <= -_close_prefilter_pct)
                        )
                    )
                    if not _early_direction_supported:
                        log_to_file(
                            f"🛡️ [CLOSE CHANGE PREFILTER] KOR EARLY ENTRY 차단 "
                            f"| 후보={execution_signal} | 고정 기준가 대비 변화="
                            f"{_early_close_change_pct:+.3f}%"
                            if _early_close_change_pct is not None
                            else "🛡️ [CLOSE CHANGE PREFILTER] KOR EARLY ENTRY 차단 | 기준가/완료봉 종가 자료 부족"
                        )
                        execution_signal = new_signal
                if mode == "KOR" and execution_signal != new_signal:
                    log_to_file(f"⚡ [KOR EARLY ENTRY] Quant/ST={new_signal} → 진입 방향={execution_signal}")
                # AI와의 방향 일치 여부는 주문 실행에 관여하지 않는다.
                # 자동주문 가능 여부는 관망모드/세션시간/리스크 및 기존 주문 게이트만 적용한다.
                exec_ok = False
                _ema_primary_decision_signal = execution_signal
                _ema_primary_initial_entry_allowed = (
                    (
                        bool(volume_gate.get("allowed", True))
                        if execution_signal == "BULLISH" else True
                    ) and not startup_replay_signal
                )
                execution_side = (
                    "BUY" if execution_signal == "BULLISH" else "SELL"
                )
                # Capture one KST instant and use it for both the order-time decision
                # and the user-facing status. Do not label non-time guards as a time block.
                _order_gate_now_kst = _as_kst_datetime()
                _order_gate_session = (
                    get_usa_session(_order_gate_now_kst)
                    if mode == "USA" else "REGULAR"
                )
                _session_order_time_allowed = is_regular_auto_trade_session(
                    mode, execution_side, now_kst=_order_gate_now_kst
                )
                execute_time_allowed = (
                    _session_order_time_allowed
                    and (
                        mode != "USA"
                        or usa_actionable_flip
                        or bool(quant_result.get("BOS_ENTRY_TRIGGERED", False))
                    )
                    and "⏳" not in str(reason)
                )

                # 10.15.08: 주문 판단 전에 가격을 조회해 선택 대상의 기준가로 기록한다.
                # 표시한 기준가는 조회 가격이며 실제 체결 가격과 구분한다.
                signal_price_lookup_kst = ""
                signal_selected_ticker = ""
                signal_selected_price = None
                signal_price_text = ""
                soxl_price = None
                soxs_price = None
                kor_lev_price = None
                kor_inv_price = None
                if timing_alert_allowed and not startup_replay_signal:
                    if mode == "USA":
                        signal_selected_ticker = "SOXL" if execution_signal == "BULLISH" else "SOXS"
                        try:
                            soxl_price = fetch_current_price("SOXL", mode="USA")
                            soxs_price = fetch_current_price("SOXS", mode="USA")
                        except Exception as price_e:
                            log_to_file(
                                f"⚠️ [SIGNAL PRICE] SOXL/SOXS 조회 실패: "
                                f"{type(price_e).__name__}: {price_e}"
                            )
                        signal_price_lookup_kst = datetime.now(
                            ZoneInfo("Asia/Seoul")
                        ).strftime("%Y-%m-%d %H:%M:%S")
                        signal_selected_price = (
                            soxl_price if signal_selected_ticker == "SOXL" else soxs_price
                        )
                        soxl_text = (
                            "SOXL=$" + "{:,.2f}".format(float(soxl_price))
                            if soxl_price and float(soxl_price) > 0
                            else "SOXL=조회실패"
                        )
                        soxs_text = (
                            "SOXS=$" + "{:,.2f}".format(float(soxs_price))
                            if soxs_price and float(soxs_price) > 0
                            else "SOXS=조회실패"
                        )
                        _selected_price_text = (
                            "$" + "{:,.2f}".format(float(signal_selected_price))
                            if signal_selected_price and float(signal_selected_price) > 0
                            else "조회실패"
                        )
                        signal_price_text = (
                            f"💵 선택 종목 기준가: {signal_selected_ticker} {_selected_price_text}"
                            f" (주문 처리 전 조회 {signal_price_lookup_kst} KST · 실제 체결가 아님)\n"
                            f"• 참고 현재가: {soxl_text} | {soxs_text}"
                        )
                    else:
                        # 국장은 KODEX 200(1배)과 KODEX 인버스(-1배) 가격을 항상 함께 표시한다.
                        # 원화 상품은 소수점이 없는 원 단위로 출력한다.
                        try:
                            kor_lev_price = float(fetch_current_price(KOR_LEV, mode="KOR") or 0)
                        except Exception as price_e:
                            kor_lev_price = 0.0
                            log_to_file(
                                f"⚠️ [SIGNAL PRICE] KOR 상승형 가격 조회 실패: "
                                f"{type(price_e).__name__}: {price_e}"
                            )
                        try:
                            kor_inv_price = float(fetch_current_price(KOR_INV, mode="KOR") or 0)
                        except Exception as price_e:
                            kor_inv_price = 0.0
                            log_to_file(
                                f"⚠️ [SIGNAL PRICE] KOR 인버스 가격 조회 실패: "
                                f"{type(price_e).__name__}: {price_e}"
                            )
                        signal_selected_ticker = KOR_LEV if execution_signal == "BULLISH" else KOR_INV
                        signal_selected_price = kor_lev_price if execution_signal == "BULLISH" else kor_inv_price
                        signal_price_lookup_kst = datetime.now(
                            ZoneInfo("Asia/Seoul")
                        ).strftime("%Y-%m-%d %H:%M:%S")
                        _kor_lev_text = (
                            "{:,.0f}원".format(kor_lev_price)
                            if kor_lev_price > 0 else "조회실패"
                        )
                        _kor_inv_text = (
                            "{:,.0f}원".format(kor_inv_price)
                            if kor_inv_price > 0 else "조회실패"
                        )
                        _kor_selected_name = (
                            "KODEX 200(1배, 069500)" if execution_signal == "BULLISH"
                            else "KODEX 인버스(-1배, 114800)"
                        )
                        signal_price_text = (
                            f"💵 국장 ETF 기준가 (조회 {signal_price_lookup_kst} KST · 실제 체결가 아님)\n"
                            f"• KODEX 200(1배, 069500): {_kor_lev_text}\n"
                            f"• KODEX 인버스(-1배, 114800): {_kor_inv_text}\n"
                            f"• 선택 대상: {_kor_selected_name}"
                        )

                    # 10.26.03: Observation mode records a separate paper position at the quoted ETF prices.
                    if mode == "KOR" and is_observation_mode() and execution_signal in ("BULLISH", "BEARISH"):
                        try:
                            record_kor_observation_virtual_signal(
                                direction=execution_signal,
                                prices={
                                    str(KOR_LEV).upper(): float(kor_lev_price or 0.0),
                                    str(KOR_INV).upper(): float(kor_inv_price or 0.0),
                                },
                                entry_allowed=bool(entry_filter_allowed),
                                signal_time=signal_price_lookup_kst,
                            )
                        except Exception as _kor_virtual_signal_error:
                            log_to_file(
                                f"⚠️ [KOR OBS VIRTUAL] 신호 기록 실패: "
                                f"{type(_kor_virtual_signal_error).__name__}: {_kor_virtual_signal_error}"
                            )

                # 뉴욕 정규장 종료 직전의 시간대별 BUY/SELL 제한은 적용하지 않는다.

                if is_observation_mode():
                    # 관망모드는 기존 상태 추적 경로를 유지하되 실주문은 실행하지 않는다.
                    exec_ok = execute_decision(
                        _ema_primary_decision_signal,
                        df=df_lev,
                        quant_result=quant_result,
                        initial_entry_signal=_ema_primary_decision_signal,
                        initial_entry_allowed=_ema_primary_initial_entry_allowed,
                        entry_filter_allowed=entry_filter_allowed,

                    )
                elif execute_time_allowed:
                    exec_ok = execute_decision(
                        _ema_primary_decision_signal,
                        df=df_lev,
                        quant_result=quant_result,
                        initial_entry_signal=_ema_primary_decision_signal,
                        initial_entry_allowed=_ema_primary_initial_entry_allowed,
                        entry_filter_allowed=entry_filter_allowed,

                    )
                elif real_flip or timing_alert_allowed:
                    if not _session_order_time_allowed:
                        quant_result["TRADE_BLOCK_CODE"] = "SESSION_ORDER_TIME"
                        quant_result["TRADE_BLOCK_REASON"] = f"{_order_gate_session} 자동주문 가능 시간이 아님"
                    elif open_quiet:
                        quant_result["TRADE_BLOCK_CODE"] = "OPEN_QUIET"
                        quant_result["TRADE_BLOCK_REASON"] = "장 시작 관망 구간 — 신규주문 유예"
                    elif is_market_opening_warmup_active(mode):
                        quant_result["TRADE_BLOCK_CODE"] = "OPEN_WARMUP"
                        quant_result["TRADE_BLOCK_REASON"] = "장 시작 워밍업 구간 — 완료봉 계산만 진행"
                    elif mode == "USA" and not usa_actionable_flip:
                        quant_result["TRADE_BLOCK_CODE"] = "NO_ACTIONABLE_SESSION_EVENT"
                        quant_result["TRADE_BLOCK_REASON"] = f"{_order_gate_session} 세션의 새 실행 가능 방향 이벤트가 아님"
                    elif "⏳" in str(reason):
                        quant_result["TRADE_BLOCK_CODE"] = "DIRECTION_CONFIRMATION_WAIT"
                        quant_result["TRADE_BLOCK_REASON"] = "완료봉 방향 확정 대기 조건이 남아 있음"
                    else:
                        quant_result["TRADE_BLOCK_CODE"] = "EXECUTION_TIME_GATE"
                        quant_result["TRADE_BLOCK_REASON"] = "실행 시간/안전 게이트 미충족"
                    _signal_only_price_log = (
                        f"{signal_selected_ticker}={float(signal_selected_price):.4f} "
                        f"(조회 {signal_price_lookup_kst} KST)"
                        if signal_selected_ticker
                        and signal_selected_price is not None
                        and float(signal_selected_price) > 0
                        else (
                            f"{signal_selected_ticker}=조회실패 "
                            f"(조회 {signal_price_lookup_kst or '미조회'} KST)"
                            if signal_selected_ticker
                            else "선택 기준가 미조회"
                        )
                    )
                    log_to_file(
                        f"📢 [SIGNAL ONLY] {mode} {execution_signal} | "
                        f"session={LIVE_CONFIG.get('USA_SESSION', 'REGULAR') if mode == 'USA' else 'REGULAR'} "
                        f"| 선택기준가={_signal_only_price_log} "
                        f"| 거래 가드/판정 대기 → 실제 주문 차단"
                    )

                if timing_alert_allowed:
                    action_text = signal_action_text(execution_signal, mode)
                    if is_observation_mode():
                        exec_result_text = "👁️ 관망모드 → 자동매매 주문 미실행"
                    elif not _session_order_time_allowed:
                        session_name = str(LIVE_CONFIG.get("USA_SESSION") or get_usa_session()).upper() if mode == "USA" else "KOR_NON_REGULAR"
                        exec_result_text = (
                            f"📢 신호만 알림 → {session_name} 세션은 자동주문 없음"
                        )
                    elif exec_ok:
                        exec_result_text = "✅ 자동매매 로직 정상 처리"
                    else:
                        exec_result_text = "🛑 매매 처리 보류/차단"

                    # 9.25.3: 방향 전환 알림에 내부 상태코드를 그대로 노출하지 않고
                    # 각 코드 뒤에 한국어 설명을 붙인다. 계산/판단 로직은 변경하지 않는다.
                    status_display_map = {
                        "BULLISH": "BULLISH (상승)",
                        "BEARISH": "BEARISH (하락)",
                        "NEUTRAL": "NEUTRAL (중립)",
                        "NONE": "NONE (보조 판단 없음)",
                        "BULLISH_OVERBOUGHT": "BULLISH_OVERBOUGHT (상승 추세 과매수)",
                        "BULLISH_OVERSOLD": "BULLISH_OVERSOLD (상승 추세 과매도·반등 보조)",
                        "BEARISH_OVERBOUGHT": "BEARISH_OVERBOUGHT (하락 추세 과매수·반락 보조)",
                        "BEARISH_OVERSOLD": "BEARISH_OVERSOLD (하락 추세 과매도·하락 과열)",
                        "DEFENSIVE_OR_NON_ENTRY": "DEFENSIVE_OR_NON_ENTRY (방어 신호 또는 신규진입 대상 아님)",
                        "FILTER_DISABLED": "FILTER_DISABLED (거래량 필터 비활성화)",
                        "VOLUME_NA_PASS": "VOLUME_NA_PASS (거래량 데이터 없음, 매수 차단 없이 통과)",
                        "VOLUME_INSUFFICIENT_PASS": "VOLUME_INSUFFICIENT_PASS (거래량 데이터 부족, 매수 차단 없이 통과)",
                        "VOLUME_ZERO_OR_EMPTY_PASS": "VOLUME_ZERO_OR_EMPTY_PASS (현재 거래량이 0이거나 비교 거래량이 없음, 매수 차단 없이 통과)",
                        "VOLUME_AVG_ZERO_PASS": "VOLUME_AVG_ZERO_PASS (평균 거래량이 0, 매수 차단 없이 통과)",
                        "VOLUME_ERROR_PASS": "VOLUME_ERROR_PASS (거래량 계산 오류, 매수 차단 없이 통과)",
                        "REGULAR_RVOL_STRONG": "REGULAR_RVOL_STRONG (정규장 거래량 강함)",
                        "REGULAR_RVOL_NORMAL": "REGULAR_RVOL_NORMAL (정규장 거래량 보통)",
                        "REGULAR_RVOL_WEAK": "REGULAR_RVOL_WEAK (정규장 거래량 약함·기준 미달)",
                        "PREMARKET_VOLUME_ADVISORY": "PREMARKET_VOLUME_ADVISORY (프리마켓 거래량은 참고만 함, 거래량 부족으로 매수 차단 안 함)",
                        "DAY_VOLUME_ADVISORY": "DAY_VOLUME_ADVISORY (장중 거래량은 참고만 함, 거래량 부족으로 매수 차단 안 함)",
                        "AFTER_VOLUME_ADVISORY": "AFTER_VOLUME_ADVISORY (시간외 거래량은 참고만 함, 거래량 부족으로 매수 차단 안 함)",
                        "PREMARKET_NO_VOLUME_GATE": "PREMARKET_NO_VOLUME_GATE (프리마켓 거래량 게이트 미적용)",
                        "DAY_NO_VOLUME_GATE": "DAY_NO_VOLUME_GATE (장중 거래량 게이트 미적용)",
                        "AFTER_NO_VOLUME_GATE": "AFTER_NO_VOLUME_GATE (시간외 거래량 게이트 미적용)",
                        "EARLY_BEARISH": "EARLY_BEARISH (조기 하락 감지)",
                        "EARLY_BULLISH": "EARLY_BULLISH (조기 상승 감지)",
                        "EARLY_REVERSAL_CANDIDATE": "EARLY_REVERSAL_CANDIDATE (조기 반전 후보)",
                    }

                    def _display_status_code(value):
                        text = str(value or "")
                        # 긴 코드부터 치환해 BULLISH_OVERBOUGHT 등이 BULLISH에 먼저
                        # 걸리는 문제를 방지한다.
                        for code in sorted(status_display_map, key=len, reverse=True):
                            text = re.sub(
                                rf"(?<![A-Z0-9_]){re.escape(code)}(?![A-Z0-9_])",
                                status_display_map[code],
                                text,
                            )
                        return text

                    # 9.24.09: 방향 전환 시 거래량 상태를 항상 표시.
                    rvol = volume_gate.get("rvol")
                    volume_reason = str(volume_gate.get("reason") or "N/A")
                    volume_reason_display = _display_status_code(volume_reason)

                    if rvol is not None:
                        volume_text = f"📊 VOLUME (거래량): {volume_reason_display} | RVOL={float(rvol):.2f}"
                    else:
                        volume_text = f"📊 VOLUME (거래량): {volume_reason_display}"

                    reason_display = _display_status_code(str(reason))
                    reason_display = reason_display.replace(
                        "[EARLY REVERSAL 2.0]",
                        "[EARLY REVERSAL 2.0] (조기 반전 감지)",
                    )
                    reason_display = reason_display.replace(
                        "[EARLY BEARISH]",
                        "[EARLY BEARISH] (조기 하락 감지)",
                    )
                    signal_display = {
                        "BULLISH": "BULLISH (상승)",
                        "BEARISH": "BEARISH (하락)",
                        "NEUTRAL": "NEUTRAL (중립)",
                    }.get(new_signal, str(new_signal))

                    # 10.01.20: Telegram 매매 알림은 확정된 SIGNAL 전환만 전송한다.
                    # STRUCTURE / EARLY REVERSAL / VOLUME / FINAL EXEC 상세정보는
                    # 파일/시트 로그에만 남기고 Telegram에서는 제거한다.
                    if bool(quant_result.get("USA_EARLY_BULLISH_AUTO_ENTRY", False)):
                        target_word = "SOXL 조기 매수 — 매수가능수량 100% 주문"
                    elif bool(quant_result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False)):
                        _entry_ema_direction = normalize_bos_direction(
                            quant_result.get("EMA20_1M_DIRECTION")
                        )
                        _bos_ema_ready_for_alert = bool(
                            quant_result.get("BOS_EMA_ENTRY_ALLOWED", False)
                        )
                        if bool(quant_result.get("EMA_REVERSAL_WATCH_ACTIVE", False)):
                            target_word = (
                                f"메인 구조={new_signal} / 1분 EMA={_entry_ema_direction} 반전 감시 — "
                                "매매방향 WAIT, 목표 ETF 미지정, 신규매수 금지"
                            )
                        elif not _bos_ema_ready_for_alert:
                            target_word = (
                                f"메인 구조={new_signal} / 1분 EMA={_entry_ema_direction} — "
                                "진입 확인 전까지 매매방향 WAIT, 목표 ETF 미지정"
                            )
                        else:
                            _bos_entry_target_word = (
                                USA_LEV if new_signal == "BULLISH" else USA_INV
                            ) if mode == "USA" else (
                                KOR_LEV if new_signal == "BULLISH" else KOR_INV
                            )
                            target_word = (
                                f"5분 BOS {new_signal} + 1분 EMA {_entry_ema_direction} 정렬 "
                                f"— {_bos_entry_target_word} 진입 조건 통과"
                            )
                    elif bool(quant_result.get("EMA_REVERSAL_WATCH_ACTIVE", False)):
                        _watch_direction = str(
                            quant_result.get("EMA_REVERSAL_WATCH_DIRECTION") or "NEUTRAL"
                        ).upper().strip()
                        target_word = (
                            f"1분 {_watch_direction} 반전 감시 — 5분봉 확정 전 신규진입 차단"
                        )
                    elif mode in ("KOR", "USA") and not entry_filter_allowed:
                        _alignment_status = str(
                            quant_result.get("EMA_TREND_DIRECTION_ALIGNMENT") or ""
                        ).upper().strip()
                        if bool(quant_result.get("EMA_TREND_PERSISTENCE_ENABLED", False)) and _alignment_status == "NEUTRAL":
                            target_word = "5분 주추세 유지 / 1분 중립 — 신규진입 대기"
                        elif bool(quant_result.get("EMA_TREND_PERSISTENCE_ENABLED", False)) and _alignment_status == "COUNTERTREND":
                            target_word = "1분 반대추세 경계 — 신규진입 차단"
                        elif bool(quant_result.get("EMA_TREND_PERSISTENCE_ENABLED", False)) and _alignment_status == "ALIGNED":
                            target_word = "5분·1분 방향 일치 / 가격·구조 확인 대기"
                        elif bool(quant_result.get("EMA_TREND_PERSISTENCE_ENABLED", False)):
                            target_word = "추세 데이터 확인 대기 — 신규진입 차단"
                        else:
                            target_word = "기존 포지션 청산 / 신규진입 대기 (ENTRY FILTER WAIT)"
                    else:
                        target_word = (
                            "레버리지 매수 타이밍"
                            if mode == "KOR" and execution_signal == "BULLISH"
                            else "인버스 매수 / 레버리지 청산 타이밍"
                            if mode == "KOR" and execution_signal == "BEARISH"
                            else "SOXL 매수 타이밍"
                            if mode == "USA" and new_signal == "BULLISH"
                            else "SOXS 매수 / SOXL 청산 타이밍"
                        )
                    if mode == "USA":
                        if is_observation_mode():
                            usa_action_status = "👁️ 관망모드 → 신호만 알림, 실주문 없음"
                        elif usa_actionable_flip and exec_ok:
                            usa_action_status = "✅ 현재 세션의 새로운 방향 → 자동매매 실행"
                        else:
                            usa_action_status = "⏳ 자동매매 미실행"
                    else:
                        usa_action_status = ""

                    _timing_from_signal = (
                        "가드 종료 후 재평가"
                        if mode == "KOR" and kor_open_release_signal
                        else "진입 필터 ALLOW 재확인"
                        if mode == "KOR" and kor_entry_ready_release_signal and timing_same_direction
                        else prev_signal
                    )
                    if (
                        str(quant_result.get("FINAL_DIRECTION_EVENT_APPLIED_SOURCE") or "").upper().strip()
                        == "EMA520_CROSS"
                    ):
                        _timing_from_signal = resolve_trade_alert_previous_direction(
                            prev_signal, quant_result, new_signal
                        )

                    def _direction_with_traffic_light(value):
                        direction = str(value or "").upper().strip()
                        return {
                            "BULLISH": "🟢 BULLISH",
                            "BEARISH": "🔴 BEARISH",
                            "NEUTRAL": "🟡 NEUTRAL",
                        }.get(direction, str(value or "-"))

                    _timing_from_signal_display = _direction_with_traffic_light(
                        _timing_from_signal
                    )
                    _current_direction_display = _direction_with_traffic_light(new_signal)
                    _current_direction_korean = {
                        "BULLISH": "상승",
                        "BEARISH": "하락",
                        "NEUTRAL": "중립",
                    }.get(str(new_signal or "").upper().strip(), "")

                    _entry_score = int(
                        quant_result.get("MAJOR_SWING_ENTRY_FILTER_SCORE", 0) or 0
                    )
                    _entry_min_score = int(
                        quant_result.get("MAJOR_SWING_ENTRY_FILTER_MIN_SCORE", 0) or 0
                    )
                    _entry_status = "ALLOW" if entry_filter_allowed else "WAIT"
                    if bool(quant_result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False)):
                        _entry_status_label = (
                            "CONFIRMED" if bool(quant_result.get("BOS_EMA_ENTRY_ALLOWED", False))
                            else "REVERSAL_WATCH"
                            if bool(quant_result.get("EMA_REVERSAL_WATCH_ACTIVE", False))
                            else "WAIT"
                        )
                    else:
                        _entry_status_label = (
                            str(quant_result.get("EMA_TREND_PERSISTENCE_STATUS") or _entry_status)
                            .upper().strip()
                            if bool(quant_result.get("EMA_TREND_PERSISTENCE_ENABLED", False))
                            else _entry_status
                        )
                    _entry_reason = str(
                        quant_result.get("MAJOR_SWING_ENTRY_FILTER_REASON", "") or ""
                    ).strip()
                    _trade_block_reason = str(quant_result.get("TRADE_BLOCK_REASON") or "").strip()
                    _trade_block_code = str(quant_result.get("TRADE_BLOCK_CODE") or "").strip()
                    if not _trade_block_reason and not exec_ok and not is_observation_mode():
                        _trade_block_reason = "주문 실행 경로가 보류를 반환했습니다. 세부 안전 게이트 로그를 확인해야 합니다."
                        _trade_block_code = "UNCLASSIFIED_EXECUTION_HOLD"
                        quant_result["TRADE_BLOCK_CODE"] = _trade_block_code
                        quant_result["TRADE_BLOCK_REASON"] = _trade_block_reason
                    # Report the live session calculated from the same KST instant as the order gate.
                    _session_display = _order_gate_session
                    _trade_status = ""
                    if is_observation_mode():
                        _trade_status = "👁️ 관망모드(자동매매 OFF) — 신호만 알림, 실제 주문 미실행"
                    elif not _session_order_time_allowed:
                        _trade_status = (
                            f"⏰ {_session_display} 자동주문 시간 제한 · 주문 없음 "
                            f"(KST {_order_gate_now_kst:%H:%M:%S})"
                        )
                    elif not execute_time_allowed:
                        _trade_status = (
                            "🛡️ 신호/안전 조건 미충족 · 주문 없음 "
                            f"(KST {_order_gate_now_kst:%H:%M:%S})"
                        )
                    elif _trade_block_code == "POSITION_ALREADY_HELD":
                        _trade_status = "ℹ️ 기존 포지션 유지 · 중복주문 없음"
                    elif not entry_filter_allowed:
                        _trade_status = "🛡️ 진입 조건 미충족 · 신규진입 차단"
                    elif _trade_block_reason:
                        _trade_status = "⏸️ 신규매수 보류"
                    elif exec_ok:
                        _trade_status = "✅ 자동매매 처리 완료 · 체결 여부 확인 필요"
                    else:
                        _trade_status = "⏸️ 주문 실행 보류"
                    _trade_reason_line = (
                        f"• 보류 사유: {_trade_block_reason}\n"
                        if _trade_block_reason and not is_observation_mode()
                        else ""
                    )

                    _timing_signal_event_dt = datetime.now(ZoneInfo("Asia/Seoul"))
                    _timing_signal_event_ts = _timing_signal_event_dt.timestamp()
                    _timing_signal_event_text = _timing_signal_event_dt.strftime("%Y-%m-%d %H:%M:%S")
                    # Telegram: show only the decision essentials. Full EMA/BOS diagnostics
                    # remain in the server log and quant result for troubleshooting.
                    def _telegram_price(value, usa=False):
                        try:
                            number = float(value)
                            if number <= 0:
                                return "미조회"
                            return "$" + format(number, ",.2f") if usa else format(number, ",.0f") + "원"
                        except (TypeError, ValueError, OverflowError):
                            return "미조회"

                    if mode == "USA":
                        _telegram_price_line = (
                            f"• 기준가: SOXL {_telegram_price(soxl_price, True)}"
                            f" | SOXS {_telegram_price(soxs_price, True)}"
                        )
                    else:
                        _telegram_price_line = (
                            f"• 기준가: KODEX 200 {_telegram_price(kor_lev_price)}"
                            f" | 인버스 {_telegram_price(kor_inv_price)}"
                        )

                    _timing_evidence_lines = build_ema_telegram_evidence(
                        quant_result, new_signal
                    )
                    _timing_evidence_text = "\n".join(_timing_evidence_lines)

                    # Emphasize only the completed 5m primary trend angle.
                    # The 1m entry angle remains separate and never upgrades this title.
                    _timing_angle_title = (
                        build_ema_angle_strength_title(
                            new_signal, quant_result.get("EMA20_5M_ANGLE_DEG")
                        )
                        if bool(quant_result.get("SESSION_EMA_ENGINE_ENABLED", False))
                        else ""
                    )
                    _timing_market_tag = (
                        "[USA] " if str(mode or "").strip().upper() == "USA" else ""
                    )
                    _timing_market_suffix = (
                        "" if _timing_market_tag else f" | {mode}"
                    )
                    _timing_title = (
                        f"📌 {_timing_market_tag}[매매] {_timing_angle_title}{_timing_market_suffix} | {_session_display}"
                        if _timing_angle_title
                        else f"📌 {_timing_market_tag}[매매]{_timing_market_suffix} | {_session_display}"
                    )

                    _trade_kind_line = (
                        "• 구분: 5분 BOS/CHoCH가 최종 방향을 결정하고, 1분 EMA20이 신규진입을 확인합니다. 실제 주문·체결은 별도입니다."
                        if bool(quant_result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False))
                        else "• 구분: EMA 방향 신호이며 실제 주문·체결과는 별도입니다."
                    )
                    _fresh_timing_msg = (
                        f"{_timing_title}\n"
                        f"• 시각: {_timing_signal_event_text} KST\n"
                        f"• 방향: {_timing_from_signal_display} → {_current_direction_display} ({_current_direction_korean})\n"
                        f"• 판단: {target_word}\n"
                        f"• 진입 판정: {_entry_status_label}\n"
                        f"{_timing_evidence_text}\n"
                        f"{_trade_reason_line}"
                        f"{_telegram_price_line}\n"
                        f"{_trade_kind_line}\n"
                        f"• 상태: {_trade_status}"
                    )
                    if startup_replay_signal:
                        _timing_msg_record = (
                            _startup_record if isinstance(_startup_record, dict) else {}
                        )
                        timing_msg = _build_startup_restored_timing_message(
                            _timing_msg_record,
                            mode,
                            _session_display,
                            datetime.now(ZoneInfo("Asia/Seoul")),
                            new_signal,
                            fallback_message=_fresh_timing_msg,
                        )
                    else:
                        timing_msg = _fresh_timing_msg
                    # B열 TREND_DIRECTION is sourced from this exact confirmed EMA event,
                    # not the prior LIVE_CONFIG snapshot or a later asynchronous state.
                    log_to_all(COL_SUMM, timing_msg, trend_direction=new_signal)
                    # The regular [매매] row is the Direction record for this event.
                    if _direction_notice_required:
                        _direction_notice_map[mode] = _direction_notice_record
                    if mode == "KOR" and (kor_open_release_signal or kor_entry_ready_release_signal):
                        LIVE_CONFIG["_KOR_OPEN_SIGNAL_LAST_ATTEMPT_TS"] = time.time()
                    # 11.12.17: Restore the actual EMA direction/trade-opinion Telegram.
                    # Candidate stories are supplemental context, not a replacement for [매매].
                    _timing_telegram_sent = bool(send_telegram_message(timing_msg))
                    if _timing_telegram_sent:
                        log_to_file(
                            f"✅ [TIMING SIGNAL TELEGRAM] {mode} {new_signal} 전송 완료 "
                            f"| {timing_alert_key}"
                        )
                    else:
                        log_to_file(
                            f"⚠️ [TIMING SIGNAL TELEGRAM] {mode} {new_signal} 전송 실패 "
                            f"| {timing_alert_key} | 중복 방지 상태는 성공으로 기록하지 않음"
                        )
                    if _timing_telegram_sent:
                        # The [매매] message also fulfills the matching Direction notice.
                        if _direction_notice_required:
                            _direction_notice_map[mode] = _direction_notice_record
                        # A successful initial [매매] message already contains the startup direction.
                        if mode == engine_startup_mode and new_signal in ("BULLISH", "BEARISH"):
                            startup_direction_notice_sent = True
                        # Only mark a direction/release as delivered after Telegram confirms success.
                        timing_alert_map[timing_alert_key] = new_signal
                        if startup_replay_signal:
                            startup_signal_sent_sessions[mode] = _startup_session_key
                        else:
                            _timing_record_map = LIVE_CONFIG.setdefault("_LAST_TIMING_ALERT_RECORD", {})
                            _timing_record_map[mode] = {
                                "direction": str(new_signal),
                                "execution_direction": str(execution_signal),
                                "signal_ts": float(_timing_signal_event_ts),
                                "signal_time_kst": str(_timing_signal_event_text),
                                "session_date": str(_session_date(mode)),
                                "session": str(_session_display),
                                "message": str(timing_msg),
                                "recovered_from": "TIMING_TELEGRAM_SENT",
                            }
                            if mode == engine_startup_mode:
                                startup_signal_sent_sessions[mode] = _startup_session_key
                        # 10.23.05: Once an ENTRY-FILTER-ALLOW direction was successfully
                        # sent, do not emit a second same-direction release alert next loop.
                        # A flip alert with WAIT still leaves this map untouched, so the later
                        # WAIT→ALLOW actionable release remains available.
                        if (
                            mode == "KOR"
                            and entry_filter_allowed
                            and new_signal in ("BULLISH", "BEARISH")
                        ):
                            kor_actionable_alert_map[kor_actionable_alert_key] = new_signal
                        if (
                            mode == "USA"
                            and entry_filter_allowed
                            and new_signal in ("BULLISH", "BEARISH")
                        ):
                            usa_actionable_alert_map[usa_actionable_alert_key] = new_signal
                        if usa_premarket_first_signal_release:
                            try:
                                save_engine_state()
                            except Exception as _usa_premarket_release_save_error:
                                log_to_file(
                                    f"⚠️ [USA PREMARKET FIRST SIGNAL] state save failed: "
                                    f"{type(_usa_premarket_release_save_error).__name__}: {_usa_premarket_release_save_error}"
                                )
                        if mode == "KOR":
                            if kor_open_release_signal and kor_open_release_date:
                                LIVE_CONFIG["_KOR_OPEN_WARMUP_RELEASED_KEY"] = kor_open_release_date
                            if kor_open_release_signal or kor_entry_ready_release_signal:
                                try:
                                    save_engine_state()
                                except Exception as _kor_release_save_error:
                                    log_to_file(
                                        f"⚠️ [KOR OPEN SIGNAL RELEASE] state save failed: "
                                        f"{type(_kor_release_save_error).__name__}: {_kor_release_save_error}"
                                    )
                    else:
                        # Preserve legacy deduplication for ordinary direction alerts.
                        # Post-guard KOR release/actionable alerts remain pending for retry.
                        if not (
                            mode == "KOR"
                            and (kor_open_release_signal or kor_entry_ready_release_signal)
                        ):
                            timing_alert_map[timing_alert_key] = new_signal
                        log_to_file(
                            f"⚠️ [TIMING ALERT DELIVERY] {mode} {new_signal} Telegram 전송 실패; "
                            "알림 상태 미확정, 30초 후 재시도 예정"
                        )

                    # Switch the price-reference ticker only after an actual USA [매매] alert
                    # is sent with observation mode OFF. BULLISH stays on SOXL; BEARISH uses SOXS.
                    if (
                        not startup_replay_signal
                        and mode == "USA"
                        and str(quant_result.get("ENGINE") or "") == "USA_FIXED_TREND_1M"
                        and not is_observation_mode()
                        and execution_signal in ("BULLISH", "BEARISH")
                    ):
                        _fixed_state = LIVE_CONFIG.get("_USA_FIXED_TREND_STATE")
                        if isinstance(_fixed_state, dict) and _fixed_state:
                            _current_ref_ticker = str(
                                _fixed_state.get("reference_ticker") or "SOXL"
                            ).upper().strip()
                            _target_ref_ticker = (
                                "SOXS" if execution_signal == "BEARISH"
                                else "SOXL" if _current_ref_ticker == "SOXS"
                                else _current_ref_ticker
                            )
                            # Do not recenter ordinary BULLISH alerts: preserve existing SOXL behavior.
                            _should_switch_reference = (
                                _target_ref_ticker != _current_ref_ticker
                                or (
                                    execution_signal == "BEARISH"
                                    and _current_ref_ticker != "SOXS"
                                )
                            )
                            _target_ref_price = (
                                soxs_price if _target_ref_ticker == "SOXS"
                                else soxl_price if _target_ref_ticker == "SOXL"
                                else None
                            )
                            try:
                                _target_ref_price = float(_target_ref_price or 0.0)
                            except (TypeError, ValueError):
                                _target_ref_price = 0.0

                            if (
                                _should_switch_reference
                                and _target_ref_ticker in ("SOXL", "SOXS")
                                and _target_ref_price > 0
                            ):
                                _reference_prices = _fixed_state.get("reference_prices")
                                if not isinstance(_reference_prices, dict):
                                    _reference_prices = {}
                                else:
                                    _reference_prices = dict(_reference_prices)
                                _reference_prices[_target_ref_ticker] = _target_ref_price
                                try:
                                    _switch_pct = max(
                                        0.10,
                                        min(
                                            5.0,
                                            float(
                                                LIVE_CONFIG.get(
                                                    "USA_FIXED_TREND_REVERSAL_PCT", 1.20
                                                ) or 1.20
                                            ),
                                        ),
                                    )
                                except (TypeError, ValueError):
                                    _switch_pct = 1.20
                                _fixed_direction = str(
                                    _fixed_state.get("direction") or execution_signal
                                ).upper().strip()
                                _fixed_state["reference_ticker"] = _target_ref_ticker
                                _fixed_state["reference_prices"] = _reference_prices
                                _fixed_state["reference_price"] = _target_ref_price
                                _fixed_state["structure_baseline_initialized"] = False
                                _fixed_state["last_structure_query_key"] = ""
                                _fixed_state["last_structure_query_type"] = ""
                                _fixed_state["structure_query_event_keys"] = []
                                _fixed_state["reversal_pct"] = _switch_pct
                                _fixed_state["reversal_line"] = (
                                    _target_ref_price * (1.0 - _switch_pct / 100.0)
                                    if _fixed_direction == "BULLISH"
                                    else _target_ref_price * (1.0 + _switch_pct / 100.0)
                                    if _fixed_direction == "BEARISH"
                                    else None
                                )
                                _fixed_state["last_close"] = _target_ref_price
                                _fixed_state["last_trigger"] = (
                                    "BEARISH_TRADE_ALERT_SOXS_BASELINE"
                                    if _target_ref_ticker == "SOXS"
                                    else "BULLISH_TRADE_ALERT_SOXL_BASELINE"
                                )
                                try:
                                    save_engine_state()
                                except Exception as _reference_switch_save_error:
                                    log_to_file(
                                        f"⚠️ [USA REFERENCE SWITCH] 상태 저장 실패: "
                                        f"{type(_reference_switch_save_error).__name__}: {_reference_switch_save_error}"
                                    )
                                log_to_file(
                                    f"🧭 [USA REFERENCE SWITCH] trade_signal={execution_signal} "
                                    f"| ticker={_target_ref_ticker} reference={_target_ref_price:.4f} "
                                    f"| threshold=±{_switch_pct:.2f}% | observation=OFF"
                                )
                            elif _should_switch_reference and _target_ref_price <= 0:
                                log_to_file(
                                    f"⚠️ [USA REFERENCE SWITCH] { _target_ref_ticker } 가격 조회 실패 "
                                    f"→ 기존 기준 유지"
                                )

                    # 다음 루프/세션 전환/서버 재시작 후에도 같은 방향을 재알림하지 않도록 저장한다.

                    # 10.08.08: 마지막 Telegram 시각만 저장해 10분 재전환 쿨다운을 유지한다.
                    LIVE_CONFIG["_TIMING_ALERT_LAST_TS"] = timing_now
                    save_engine_state()

                    _selected_price_log = (
                        f"{signal_selected_ticker}={float(signal_selected_price):.4f}"
                        if signal_selected_price is not None and float(signal_selected_price) > 0
                        else f"{signal_selected_ticker}=조회실패"
                    )
                    if startup_replay_signal:
                        _restored_original_time = str(
                            (_startup_record or {}).get("signal_time_kst") or "unknown"
                        )
                        log_to_file(
                            f"✅ [매매 복원] {mode} 이전 Telegram 알림 재표시 | "
                            f"direction={new_signal} | original_signal_time={_restored_original_time} KST"
                        )
                    else:
                        log_to_file(
                            f"✅ [매매] {mode} 단일 매매 Telegram 전송 | "
                            f"direction={new_signal} | 선택기준가={_selected_price_log} "
                            f"| 가격조회시각={signal_price_lookup_kst} KST "
                            f"| 체결가는 별도 체결로그 참조"
                        )

            if (
                mode == "USA"
                and usa_session_now == "REGULAR"
                and new_signal == prev_signal
                and new_signal in ("BULLISH", "BEARISH")
            ):
                log_event_keepalive(
                    "USA_SAME_SIGNAL_HOLD",
                    f"ℹ️ [USA SIGNAL HOLD] REGULAR 동일 신호 유지 → "
                    f"재알림/재매매 없음 | direction={new_signal}"
                )

            # NEUTRAL이면 신규 매매하지 않고 기존 포지션을 유지한다.

            # 9.22.62 / 10.08.08:
            # 일시적인 NEUTRAL은 마지막 확정 방향을 유지한다.
            # 그래야 구조 데이터 부족 순간마다 BEARISH/BULLISH의 기준점이
            # NEUTRAL로 리셋되어 가짜 방향전환이 만들어지지 않는다.
            if new_signal in ("BULLISH", "BEARISH"):
                # 11.11.16: Persist only the direction chosen by the newest confirmed event.
                LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = new_signal
                LIVE_CONFIG["TREND_DIRECTION"] = new_signal
                LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = new_signal
            else:
                LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["TREND_DIRECTION"] = "NEUTRAL"
                LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = None
                if mode == "USA":
                    LIVE_CONFIG["_USA_LAST_DIRECTIONAL_SIGNAL"] = "NEUTRAL"

            # 10.23.03: Opening-order time override must not leak into the following loop.
            if kor_gap_open_entry_active:
                LIVE_CONFIG.pop("_KOR_GAP_OPEN_ENTRY_IN_PROGRESS", None)
            # 상태 저장
            save_engine_state()
            update_trading_status(force=False)
            # USA polls every 2s during supported sessions; KOR cadence is unchanged.
            loop_interval = USA_DATA_LOOP_INTERVAL_SEC if mode == "USA" else 10.0
            time.sleep(loop_interval)

        except Exception as e:
            log_to_file(f"❌ [DATA_THREAD] 메인 루프 예외: {e}\n{traceback.format_exc()}")
            time.sleep(2.0 if str(CURRENT_MODE).upper() == "USA" else 10.0)

# ==============================================================================
# 10.29.15: GainzAlgo core signal rules implemented locally in Python
# ==============================================================================


def install_runtime_loop(namespace):
    return {"data_thread": bind_server_function(data_thread, namespace)}
