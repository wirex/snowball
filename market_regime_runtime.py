"""KOR/USA market-regime state, confirmation, and routing runtime."""
from __future__ import annotations

from server_runtime_binding import bind_server_function

def _market_regime_state_default():
    return {
        "version": 1,
        "markets": {"KOR": {}, "USA": {}},
        "state_load_error": False,
    }


def _market_regime_state_load():
    global MARKET_REGIME_STATE
    with MARKET_REGIME_STATE_LOCK:
        if isinstance(MARKET_REGIME_STATE, dict):
            return MARKET_REGIME_STATE
        state = _market_regime_state_default()
        try:
            if os.path.exists(MARKET_REGIME_STATE_PATH):
                with open(MARKET_REGIME_STATE_PATH, "r", encoding="utf-8") as handle:
                    loaded = json.load(handle)
                if not isinstance(loaded, dict):
                    raise ValueError("market-regime state root is not an object")
                state.update(loaded)
                if not isinstance(state.get("markets"), dict):
                    raise ValueError("market-regime markets state is not an object")
        except FileNotFoundError:
            pass
        except Exception as exc:
            state["state_load_error"] = True
            log_event_keepalive(
                "MARKET_REGIME_STATE_LOAD_ERROR",
                f"⚠️ [MARKET REGIME] 상태 파일 오류 — 신규 자동주문 차단: {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
        state.setdefault("markets", {"KOR": {}, "USA": {}})
        state["markets"].setdefault("KOR", {})
        state["markets"].setdefault("USA", {})
        MARKET_REGIME_STATE = state
        return state


def _market_regime_state_save():
    state = MARKET_REGIME_STATE
    if not isinstance(state, dict):
        return False
    with MARKET_REGIME_STATE_LOCK:
        try:
            os.makedirs(os.path.dirname(MARKET_REGIME_STATE_PATH) or SYS_DIR, exist_ok=True)
            temp_path = MARKET_REGIME_STATE_PATH + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(state, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, MARKET_REGIME_STATE_PATH)
            return True
        except Exception as exc:
            log_event_keepalive(
                "MARKET_REGIME_STATE_SAVE_ERROR",
                f"⚠️ [MARKET REGIME] 상태 저장 실패 — 재진입 안전 차단: {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
            return False


def _market_regime_market_state(mode, session_date):
    state = _market_regime_state_load()
    if bool(state.get("state_load_error")):
        return None
    markets = state.setdefault("markets", {"KOR": {}, "USA": {}})
    market = markets.setdefault(mode, {})
    if str(market.get("session_date") or "") != str(session_date):
        market = {
            "session_date": str(session_date),
            "last_eval_key": "",
            "last_source_key": "",
            "last_direction": "WAIT",
            "last_trade_direction": "",
            "candidate_direction": "",
            "candidate_count": 0,
            "pending_initial_direction": "",
            "pending_flip_direction": "",
            "pending_flip_reason": "",
            "last_buy_attempt_ts": 0.0,
            "last_notified_direction": "",
            "last_notified_status": "",
            "premarket_direction": "WAIT",
            "premarket_score": None,
        }
        markets[mode] = market
        _market_regime_state_save()
    return market


def _market_regime_local_clock(mode, now_kst):
    if mode == "KOR":
        return now_kst, now_kst.time().replace(tzinfo=None), now_kst.strftime("%Y%m%d")
    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    return now_ny, now_ny.timetz().replace(tzinfo=None), now_ny.strftime("%Y%m%d")


def _market_regime_position_direction(position):
    if not isinstance(position, dict):
        return ""
    direction = str(position.get("direction") or "").upper().strip()
    if direction in ("BULLISH", "BEARISH"):
        return direction
    ticker = str(position.get("ticker") or "").upper().strip()
    if ticker in (KOR_LEV, USA_LEV):
        return "BULLISH"
    if ticker in (KOR_INV, USA_INV):
        return "BEARISH"
    return ""


def _market_regime_direction_ticker(mode, direction):
    if direction == "BULLISH":
        return KOR_LEV if mode == "KOR" else USA_LEV
    if direction == "BEARISH":
        return KOR_INV if mode == "KOR" else USA_INV
    return ""


def _market_regime_signal_message(mode, direction, result, action_text):
    local_label = "KST" if mode == "KOR" else "New York"
    score_text = (
        f"점수={result.get('score'):+.1f}/100"
        if isinstance(result.get("score"), (int, float))
        else f"상승={result.get('bull_score', 0)} / 하락={result.get('bear_score', 0)}"
    )
    detail = str(result.get("reason") or result.get("conclusion") or "-")
    ticker = _market_regime_direction_ticker(mode, direction)
    target = {
        KOR_LEV: "KODEX 200", KOR_INV: "KODEX 인버스",
        USA_LEV: "SOXL", USA_INV: "SOXS",
    }.get(ticker, "관망")
    return (
        f"🧭 [{mode} 시장 종합판단] {direction}\\n"
        f"• 평가: {score_text} | 가중치={_safe_float(result.get('weight'), 0.0):.1f}/100\\n"
        f"• 선택: {target}{f' ({ticker})' if ticker else ''}\\n"
        f"• 처리: {action_text}\\n"
        f"• 근거: {detail[:420]}\\n"
        f"• 평가 주기: 새 데이터 기준 매 1분 | 시각 기준: {local_label}"
    )


def _market_regime_try_buy(mode, direction, reason, now_kst, market_state, signal_key):
    """Submit a regime-selected BUY using the existing daily-strategy KIS bridge."""
    if direction not in ("BULLISH", "BEARISH"):
        return False
    if is_observation_mode():
        market_state["pending_initial_direction"] = direction
        market_state["last_signal_only_direction"] = direction
        _market_regime_state_save()
        return False
    if BUY_DISABLED or TRADING_SHUTDOWN_TODAY or STOP_LOSS_IN_PROGRESS:
        return False
    if not is_regular_auto_trade_session(mode, "BUY", now_kst):
        return False
    last_attempt = _safe_float(market_state.get("last_buy_attempt_ts"), 0.0)
    if time.time() - last_attempt < 50.0:
        return False

    ticker = _market_regime_direction_ticker(mode, direction)
    if not ticker:
        return False
    market_state["last_buy_attempt_ts"] = time.time()
    _market_regime_state_save()
    submitted = _daily_single_trade_submit_buy(
        mode,
        ticker,
        signal_key,
        direction,
        reason,
        now_kst,
        regime_entry=True,
    )
    fast_state = _decision_engine_trade_state_load()
    position = (fast_state.get("positions") or {}).get(mode)
    pending = (fast_state.get("pending_orders") or {}).get(mode)
    accepted_or_pending = bool(submitted or isinstance(position, dict) or isinstance(pending, dict))
    if accepted_or_pending:
        market_state["last_trade_direction"] = direction
        market_state["pending_initial_direction"] = ""
        market_state["pending_flip_direction"] = ""
        market_state["last_trade_at"] = now_kst.isoformat(timespec="seconds")
        _market_regime_state_save()
    return accepted_or_pending


def _market_regime_apply_direction(mode, result, now_kst=None):
    """Apply one fresh score; two distinct opposite source samples are required to reverse."""
    mode = str(mode or "").upper().strip()
    if not MARKET_REGIME_TRADING_ENABLED or mode not in ("KOR", "USA"):
        return False
    now_kst = _as_kst_datetime(now_kst)
    local_now, local_clock, session_date = _market_regime_local_clock(mode, now_kst)
    minute_key = local_now.strftime("%Y%m%d%H%M")
    result = result if isinstance(result, dict) else {}
    source_key = str(result.get("data_key") or result.get("bar_key") or "").strip()
    market_state = _market_regime_market_state(mode, session_date)
    if market_state is None:
        return False
    if not source_key:
        # A missing/failed minute breaks the consecutive-reversal sequence.
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["last_direction"] = "WAIT"
        market_state["last_result_direction"] = "WAIT"
        _market_regime_state_save()
        return False
    if str(market_state.get("last_source_key") or "") == source_key:
        return False
    market_state["last_source_key"] = source_key
    market_state["last_eval_key"] = minute_key
    market_state["last_score"] = result.get("score")
    market_state["last_result_direction"] = str(result.get("direction") or "WAIT").upper()

    if mode == "KOR":
        entry_start, close_start = dtime(10, 30), dtime(15, 15)
    else:
        entry_start, close_start = dtime(10, 0), dtime(15, 50)
    if local_clock < entry_start or local_clock >= close_start:
        _market_regime_state_save()
        return False

    fast_state = _decision_engine_trade_state_load()
    if bool(fast_state.get("state_load_error")):
        _market_regime_state_save()
        return False
    if _decision_engine_reconcile_pending(mode, fast_state) == "WAIT":
        _market_regime_state_save()
        return False

    position = (fast_state.get("positions") or {}).get(mode)
    if isinstance((fast_state.get("pending_orders") or {}).get(mode), dict):
        _market_regime_state_save()
        return False

    held_direction = _market_regime_position_direction(position)
    if held_direction:
        market_state["last_trade_direction"] = held_direction

    direction = str(result.get("direction") or "WAIT").upper().strip()
    status = str(result.get("status") or "DATA_WAIT").upper().strip()

    # Once a reversal is confirmed, finish the sell/verify/buy sequence even
    # if a later sample becomes temporarily unavailable.
    pending_flip = str(market_state.get("pending_flip_direction") or "").upper().strip()
    if pending_flip in ("BULLISH", "BEARISH"):
        if isinstance(position, dict):
            ticker = str(position.get("ticker") or "").upper().strip()
            _decision_engine_process_exit(mode, ticker, str(market_state.get("pending_flip_reason") or "Decision Engine 추세 반전"), now_kst)
            _market_regime_state_save()
            return False

        # The old ETF is confirmed flat. Buy only while a fresh score still
        # agrees with the previously confirmed reversal direction.
        if status != "READY":
            _market_regime_state_save()
            return False
        if direction != pending_flip:
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False
        signal_key = f"{mode}:{session_date}:REGIME_FLIP:{source_key}:{pending_flip}"
        reason = str(market_state.get("pending_flip_reason") or result.get("reason") or "종합 시장점수 반전")
        return _market_regime_try_buy(
            mode, pending_flip, reason, now_kst, market_state, signal_key
        )

    # Only fresh READY samples participate in the directional state machine.
    if status != "READY":
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        _market_regime_state_save()
        return False
    if direction not in ("BULLISH", "BEARISH"):
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["last_direction"] = "WAIT"
        _market_regime_state_save()
        return False

    market_state["last_direction"] = direction
    if isinstance(position, dict):
        if direction == held_direction:
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False

        candidate = str(market_state.get("candidate_direction") or "")
        if candidate == direction:
            market_state["candidate_count"] = int(market_state.get("candidate_count") or 0) + 1
        else:
            market_state["candidate_direction"] = direction
            market_state["candidate_count"] = 1
        _market_regime_state_save()

        if int(market_state.get("candidate_count") or 0) < MARKET_REGIME_REVERSAL_CONFIRM_MINUTES:
            return False

        market_state["pending_flip_direction"] = direction
        market_state["pending_flip_reason"] = str(result.get("reason") or "서로 다른 데이터 표본에서 반대 방향 2회 확인")
        _market_regime_state_save()
        ticker = str(position.get("ticker") or "").upper().strip()
        _decision_engine_process_exit(
            mode,
            ticker,
            f"MARKET_REGIME_REVERSAL_TO_{direction}",
            now_kst,
        )
        _market_regime_state_save()
        return False

    # A Decision Engine trend exit may leave the account flat. Do not re-enter the same
    # side; a confirmed opposite regime may establish the next position.
    last_trade_direction = str(market_state.get("last_trade_direction") or "").upper().strip()
    if last_trade_direction in ("BULLISH", "BEARISH") and direction == last_trade_direction:
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        _market_regime_state_save()
        return False

    if last_trade_direction in ("BULLISH", "BEARISH") and direction != last_trade_direction:
        candidate = str(market_state.get("candidate_direction") or "")
        if candidate == direction:
            market_state["candidate_count"] = int(market_state.get("candidate_count") or 0) + 1
        else:
            market_state["candidate_direction"] = direction
            market_state["candidate_count"] = 1
        if int(market_state.get("candidate_count") or 0) < MARKET_REGIME_REVERSAL_CONFIRM_MINUTES:
            _market_regime_state_save()
            return False
        market_state["pending_flip_direction"] = direction
        market_state["pending_flip_reason"] = str(result.get("reason") or "청산 후 반대 방향 2회 확인")
        _market_regime_state_save()
        return _market_regime_try_buy(
            mode, direction, market_state["pending_flip_reason"], now_kst,
            market_state, f"{mode}:{session_date}:REGIME_REENTRY:{source_key}:{direction}"
        )

    # First entry after the observation window. AUTO OFF records the signal only.
    if is_observation_mode():
        if market_state.get("pending_initial_direction") != direction:
            market_state["pending_initial_direction"] = direction
            market_state["last_notified_direction"] = ""
        if market_state.get("last_notified_direction") != direction:
            message = _market_regime_signal_message(
                mode, direction, result, "신호만 기록 — /auto ON 대기"
            )
            send_telegram_message(message, apply_direction_light=False)
            market_state["last_notified_direction"] = direction
        _market_regime_state_save()
        return False

    signal_key = f"{mode}:{session_date}:REGIME_INITIAL:{source_key}:{direction}"
    return _market_regime_try_buy(
        mode, direction, str(result.get("reason") or "시장 종합점수 최초 판단"),
        now_kst, market_state, signal_key
    )


def _market_regime_fetch_kor_bluechips(force=False):
    runtime = KOR_MARKET_REGIME_RUNTIME
    now_ts = time.time()
    cached = runtime.get("snapshot")
    cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
    if not force and isinstance(cached, dict) and now_ts - cached_at < 55.0:
        return cached
    with KOR_MARKET_REGIME_FETCH_LOCK:
        cached = runtime.get("snapshot")
        cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
        if not force and isinstance(cached, dict) and now_ts - cached_at < 55.0:
            return cached
        snapshot = fetch_kor_bluechip_snapshots(now_ts=now_ts, max_workers=2)
        runtime["snapshot"] = snapshot
        runtime["fetched_at"] = now_ts
        return snapshot


def _market_regime_fetch_kor_us_context(force=False):
    """Cache SOX/SOXX previous-session candles and the live Nasdaq futures sample."""
    runtime = KOR_MARKET_REGIME_RUNTIME
    now_ts = time.time()
    cached = runtime.get("us_market_snapshot")
    cached_at = _safe_float(runtime.get("us_market_fetched_at"), 0.0)
    if not force and isinstance(cached, dict) and now_ts - cached_at < 55.0:
        return cached
    with KOR_MARKET_REGIME_FETCH_LOCK:
        cached = runtime.get("us_market_snapshot")
        cached_at = _safe_float(runtime.get("us_market_fetched_at"), 0.0)
        if not force and isinstance(cached, dict) and now_ts - cached_at < 55.0:
            return cached
        from market_regime_strategy import fetch_kor_us_market_snapshot
        snapshot = fetch_kor_us_market_snapshot(now_ts=now_ts, max_workers=3)
        runtime["us_market_snapshot"] = snapshot
        runtime["us_market_fetched_at"] = now_ts
        return snapshot


def _market_regime_kor_result(now_kst, market):
    """Return the common regime contract using KOSPI flows plus both chip leaders."""
    state = _kor_vwap_state_load()
    history = state.get("flow_history") or []
    current_flow = history[-1] if len(history) >= 1 else None
    previous_flow = history[-2] if len(history) >= 2 else None
    fx = _kor_vwap_fetch_usdkrw_state(force=False)
    fx = dict(fx) if isinstance(fx, dict) else {}
    fx.setdefault("points", list(state.get("fx_points") or []))
    bluechips = _market_regime_fetch_kor_bluechips(force=False)
    us_market = _market_regime_fetch_kor_us_context(force=False)
    bluechips = dict(bluechips) if isinstance(bluechips, dict) else {}
    bluechips["us_market"] = us_market if isinstance(us_market, dict) else {}
    now_ts = time.time()
    current_ts = _safe_float((current_flow or {}).get("timestamp"), 0.0)
    previous_ts = _safe_float((previous_flow or {}).get("timestamp"), 0.0)
    current_fresh = bool(
        isinstance(current_flow, dict)
        and current_flow.get("futures_ok")
        and current_flow.get("spot_ok")
        and current_ts > 0
        and now_ts - current_ts <= 180.0
    )
    previous_ready = bool(
        isinstance(previous_flow, dict)
        and previous_ts > 0
        and previous_ts < current_ts
        and current_ts - previous_ts <= 180.0
        and now_ts - previous_ts <= 240.0
    )
    bluechip_components = (
        bluechips.get("components")
        if isinstance(bluechips, dict) and isinstance(bluechips.get("components"), dict)
        else {}
    )
    if not current_fresh or not previous_ready:
        # Still pass a minute-keyed DATA_WAIT through the shared Decision Engine.
        # This keeps the KOR scorer active 24/7 without fabricating stale signals.
        wait_key = "DATA_WAIT:" + now_kst.strftime("%Y%m%d%H%M")
        return DECISION_ENGINE.evaluate_minute(
            "KOR",
            wait_key,
            market=market,
            current_flow=current_flow or {},
            previous_flow=previous_flow or {},
            fx=fx,
            bluechips=bluechips,
        )
    # Use the same source key as score_kor_market_regime so each distinct
    # completed source sample is scored once, even if the KOR worker loops faster.
    flow_ts = int(_safe_float(current_flow.get("timestamp"), 0.0) or 0)
    fx_points = fx.get("points") or []
    fx_ts = (
        int(_safe_float(fx_points[-1].get("timestamp"), 0.0) or 0)
        if fx_points and isinstance(fx_points[-1], dict) else 0
    )
    samsung_ts = int(_safe_float((bluechip_components.get("SAMSUNG") or {}).get("timestamp"), 0.0) or 0)
    hynix_ts = int(_safe_float((bluechip_components.get("SK_HYNIX") or {}).get("timestamp"), 0.0) or 0)
    bar_key = str(market.get("last_three_minute_bar_key") or market.get("last_bar_key") or "")
    us_keys = ":".join(
        f"{key}={int(_safe_float((us_market.get(key) or {}).get('timestamp'), 0.0) or 0) // 60}"
        for key in ("SOX", "SOXX", "NQ", "US10Y", "VIX")
    )
    completed_bar_key = (
        f"{flow_ts // 60}:{fx_ts // 60}:"
        f"{samsung_ts // 60}:{hynix_ts // 60}:{bar_key}:US:{us_keys}"
    )
    return DECISION_ENGINE.evaluate_minute(
        "KOR",
        completed_bar_key,
        market=market,
        current_flow=current_flow,
        previous_flow=previous_flow,
        fx=fx,
        bluechips=bluechips,
    )


def _market_regime_kor_tick(now_kst=None, market=None):
    """Score KOR once per minute at all hours; order routing stays session-gated."""
    now_kst = _as_kst_datetime(now_kst)
    result = _market_regime_kor_result(now_kst, market)
    _market_regime_apply_direction("KOR", result, now_kst=now_kst)
    log_event_keepalive(
        f"KOR_MARKET_REGIME_{result.get('direction')}_{result.get('status')}",
        f"🇰🇷 [KOR DECISION ENGINE] {result.get('direction')} "
        f"| score={result.get('score')} | status={result.get('status')} "
        f"| {result.get('reason') or '-'}",
        interval_sec=60,
    )
    return result


def _market_regime_fetch_usa_snapshot(force=False, allow_fetch=True):
    runtime = USA_MARKET_REGIME_RUNTIME
    now_ts = time.time()
    cached = runtime.get("snapshot")
    cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
    if not allow_fetch:
        return cached if isinstance(cached, dict) else {
            "components": {}, "macro": {}, "errors": {},
            "weights": MARKET_REGIME_SOXX_CONSTITUENTS,
            "weights_as_of": MARKET_REGIME_SOXX_WEIGHTS_AS_OF,
        }
    if not force and isinstance(cached, dict) and now_ts - cached_at < 55.0:
        return cached
    with USA_MARKET_REGIME_FETCH_LOCK:
        cached = runtime.get("snapshot")
        cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
        if not force and isinstance(cached, dict) and now_ts - cached_at < 55.0:
            return cached
        snapshot = fetch_usa_market_regime_snapshot(
            now_ts=now_ts, max_workers=12
        )
        runtime["snapshot"] = snapshot
        runtime["fetched_at"] = now_ts
        return snapshot


def _market_regime_usa_tick(now_kst=None, force_fetch=False, allow_fetch=True):
    now_kst = _as_kst_datetime(now_kst)
    snapshot = _market_regime_fetch_usa_snapshot(
        force=force_fetch, allow_fetch=allow_fetch
    )
    components = snapshot.get("components") if isinstance(snapshot.get("components"), dict) else {}
    macro = snapshot.get("macro") if isinstance(snapshot.get("macro"), dict) else {}
    source_minutes = sorted(
        int(_safe_float(item.get("timestamp"), 0.0) or 0) // 60
        for item in list(components.values()) + list(macro.values())
        if isinstance(item, dict)
        and _safe_float(item.get("timestamp"), 0.0) > 0
        and _safe_float(item.get("age_sec"), 1e9) <= 180.0
    )
    if source_minutes:
        completed_bar_key = str(source_minutes[len(source_minutes) // 2])
    else:
        completed_bar_key = "NO_DATA:" + now_kst.astimezone(
            ZoneInfo("America/New_York")
        ).strftime("%Y%m%d%H%M")
    result = DECISION_ENGINE.evaluate_minute(
        "USA", completed_bar_key, snapshot=snapshot
    )
    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    session = get_usa_session(now_kst)
    if (
        now_ny.timetz().replace(tzinfo=None) < dtime(10, 0)
        and session in ("DAY", "PREMARKET")
    ):
        # DAY/PREMARKET and Nasdaq-futures context are scored, but orders wait.
        _, _, session_date = _market_regime_local_clock("USA", now_kst)
        market_state = _market_regime_market_state("USA", session_date)
        if market_state is not None:
            market_state["premarket_direction"] = str(result.get("direction") or "WAIT")
            market_state["premarket_score"] = result.get("score")
            market_state["premarket_data_key"] = result.get("data_key") or ""
            _market_regime_state_save()
        return result
    if session != "REGULAR":
        return result
    _market_regime_apply_direction("USA", result, now_kst=now_kst)
    return result


def usa_market_regime_thread():
    """Run USA Decision Engine scoring 24/7; fetch only while market data can update."""
    log_to_file(
        "🇺🇸 [USA DECISION ENGINE] 24시간 감시 시작 "
        f"| SOXX 구성종목 {len(MARKET_REGIME_SOXX_CONSTITUENTS)}개 "
        f"| 비중자료={MARKET_REGIME_SOXX_WEIGHTS_AS_OF} "
        "| 1분마다 점수 평가 | 장외에는 캐시만 사용해 DATA_WAIT 처리 "
        "| 실제 주문은 REGULAR + /auto on에서만 허용"
    )
    last_minute_key = ""
    while True:
        try:
            now_kst = _as_kst_datetime()
            now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
            session = get_usa_session(now_kst)
            market_data_session = session in ("DAY", "PREMARKET", "REGULAR", "AFTER")
            minute_key = now_ny.strftime("%Y%m%d%H%M")

            if minute_key != last_minute_key:
                result = _market_regime_usa_tick(
                    now_kst=now_kst,
                    force_fetch=market_data_session,
                    allow_fetch=market_data_session,
                )
                last_minute_key = minute_key

                if market_data_session:
                    log_event_keepalive(
                        f"USA_MARKET_REGIME_{result.get('direction')}_{result.get('status')}",
                        f"🇺🇸 [USA DECISION ENGINE] {result.get('direction')} "
                        f"| score={result.get('score')} "
                        f"| SOXX coverage={result.get('component_coverage_pct')}% "
                        f"| macro={result.get('macro_coverage_points')}/20 "
                        f"| {result.get('reason') or '-'}",
                        interval_sec=60,
                    )
                else:
                    log_event_keepalive(
                        "USA_DECISION_ENGINE_OFF_SESSION",
                        f"🇺🇸 [USA DECISION ENGINE] 24시간 평가 유지 "
                        f"| session={session} | 신규 데이터 없음/캐시 기준 WAIT "
                        f"| 실제 주문 없음",
                        interval_sec=300,
                    )

            time.sleep(1.0)
        except Exception as exc:
            log_event_keepalive(
                "USA_MARKET_REGIME_THREAD_ERROR",
                f"⚠️ [USA DECISION ENGINE] 24시간 평가 오류 — 다음 주기에 재시도: "
                f"{type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            time.sleep(5.0)


def install_market_regime_runtime(namespace):
    names = (
        "_market_regime_state_default", "_market_regime_state_load",
        "_market_regime_state_save", "_market_regime_market_state",
        "_market_regime_local_clock", "_market_regime_position_direction",
        "_market_regime_direction_ticker", "_market_regime_signal_message",
        "_market_regime_try_buy", "_market_regime_apply_direction",
        "_market_regime_fetch_kor_bluechips", "_market_regime_fetch_kor_us_context",
        "_market_regime_kor_result",
        "_market_regime_kor_tick", "_market_regime_fetch_usa_snapshot",
        "_market_regime_usa_tick", "usa_market_regime_thread",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
