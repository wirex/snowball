"""KOR/USA market-regime state, confirmation, and routing runtime."""
from __future__ import annotations

from server_runtime_binding import bind_server_function


def _market_regime_engine_window_active(mode, now_kst=None):
    """KOR evaluates during its KST daytime window; USA evaluates 24 hours.

    Direction analysis is independent from execution eligibility. The USA
    scorer stays active during KOR DAYMARKET hours, overnight, weekends and
    exchange closures; live orders remain guarded by REGULAR-session checks.
    """
    mode = str(mode or "").upper().strip()
    now_kst = _as_kst_datetime(now_kst)
    local_clock = now_kst.time().replace(tzinfo=None)
    if mode == "KOR":
        return dtime(8, 0) <= local_clock < dtime(16, 0)
    if mode == "USA":
        return True
    return False


def _market_regime_engine_window_wait_result(mode, now_kst=None):
    """Return a non-evaluated WAIT result without changing any engine state."""
    mode = str(mode or "").upper().strip()
    now_kst = _as_kst_datetime(now_kst)
    window = "08:00~16:00 KST" if mode == "KOR" else "24시간 분석 (미국 정규장만 주문 가능)"
    return {
        "market": mode,
        "direction": "WAIT",
        "weight": 0.0,
        "score": None,
        "decision": "WAIT",
        "status": "OUTSIDE_ENGINE_WINDOW",
        "reason": f"{mode} Decision Engine 비가동 시간 ({window}); 현재 {now_kst:%H:%M:%S} KST",
        "evaluated": False,
    }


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
        state.setdefault("notifications", {"KOR": None, "USA": None})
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




def _market_regime_status_message(mode, result, now_kst=None):
    """Compact report of only the active Decision Engine factors."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    direction = str(result.get("direction") or "NEUTRAL").upper()
    status = str(result.get("status") or "DATA_WAIT").upper()
    score = _safe_float(result.get("score"), None)
    now_kst = _as_kst_datetime(now_kst)
    if mode == "KOR":
        local_clock = now_kst.time().replace(tzinfo=None)
        trading_day = now_kst.weekday() < 5 and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
        session = "REGULAR" if trading_day and dtime(9, 0) <= local_clock < dtime(15, 30) else "CLOSED"
    else:
        session = get_usa_session(now_kst)

    labels = {
        "BULLISH": "BULLISH 🟢", "BEARISH": "BEARISH 🔴",
        "NEUTRAL": "NEUTRAL 🟡",
    }
    score_text = f"{score:+.2f}/100" if score is not None else "산출 불가"
    lines = [
        f"🧭 [DIRECTION] [DECISION ENGINE] [{mode}] 총점 {score_text} | 현재 상태: {labels.get(direction, direction)}",
        f"• 판정 상태: {status} | 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
        "• 항목별 평가 점수 (요인점수 / 전체 가중치)",
        "• 계산 방식: 완료봉 추세점수 × 고정 가중치 (미수신 항목은 0점 처리)",
    ]

    factors = details.get("component_scores") if isinstance(details.get("component_scores"), dict) else {}
    weights = details.get("factor_weights") if isinstance(details.get("factor_weights"), dict) else {}
    rows = details.get("factor_rows") if isinstance(details.get("factor_rows"), dict) else {}
    if mode == "KOR":
        factor_labels = {
            "K200F": "KOSPI200 선물", "SAMSUNG": "삼성전자",
            "SK_HYNIX": "SK하이닉스", "US_MARKET": "미국시장 종합",
        }
        for key in ("K200F", "SAMSUNG", "SK_HYNIX", "US_MARKET"):
            value = _safe_float(factors.get(key), None)
            suffix = f"{value:+.1f}점" if value is not None else "N/A"
            lines.append(f"  - {factor_labels[key]}: {suffix} ({_safe_float(weights.get(key), 0.0):.0f}%)")
        us_scores = details.get("us_market_scores") if isinstance(details.get("us_market_scores"), dict) else {}
        us_weights = details.get("us_market_weights") if isinstance(details.get("us_market_weights"), dict) else {}
        us_rows = details.get("us_market_rows") if isinstance(details.get("us_market_rows"), dict) else {}
    else:
        names = {
            "NQ": "나스닥 선물", "SOXX": "SOXX", "VIX": "VIX/VIXY",
            "OIL": "원유 CL=F", "TNX": "미국 10년물 TNX/IEF",
        }
        for key in ("NQ", "SOXX", "VIX", "OIL", "TNX"):
            value = _safe_float(factors.get(key), None)
            suffix = f"{value:+.1f}점" if value is not None else "N/A"
            lines.append(f"  - {names[key]}: {suffix} ({_safe_float(weights.get(key), 0.0):.0f}%)")
        us_scores = factors
        us_weights = weights
        us_rows = rows

    if mode == "KOR" and us_scores:
        lines.append("• 미국시장 세부 항목")
        for key in ("NQ", "SOXX", "VIX", "OIL", "TNX"):
            value = _safe_float(us_scores.get(key), None)
            row = us_rows.get(key) if isinstance(us_rows.get(key), dict) else {}
            proxy = str(row.get("proxy_symbol") or row.get("symbol") or "")
            weight = _safe_float(us_weights.get(key), 0.0)
            score_label = f"{value:+.1f}" if value is not None else "N/A"
            lines.append(f"  - {key}{'[' + proxy + ']' if proxy else ''}: {score_label} ({weight:.0f}%)")

    # Explain why a provider's quote was not eligible for a completed-trend score.
    if mode == "USA":
        quality_items = []
        for key in ("NQ", "SOXX", "VIX", "OIL", "TNX"):
            value = _safe_float(factors.get(key), None)
            row = rows.get(key) if isinstance(rows.get(key), dict) else {}
            if value is not None:
                continue
            age_sec = _safe_float(row.get("age_sec"), None)
            age_text = f"{age_sec:.0f}s" if age_sec is not None else "age=N/A"
            bars = int(_safe_float(row.get("trend_bars"), 0) or 0)
            required = int(_safe_float(row.get("trend_required_bars"), 49) or 49)
            ready = "Y" if bool(row.get("trend_ready")) else "N"
            reason = str(row.get("trend_reason") or "").strip()
            item = f"{key}:{bars}/{required}봉, age={age_text}, ready={ready}"
            if reason:
                item += f" ({reason[:100]})"
            quality_items.append(item)
        if quality_items:
            lines.append("• 추세 품질 진단: " + " | ".join(quality_items)[:700])

    # Show actual feed provenance so KIS data and external fallbacks are visible.
    source_rows = us_rows if mode == "KOR" else rows
    if isinstance(source_rows, dict):
        source_items = []
        for key in ("NQ", "SOXX", "VIX", "OIL", "TNX"):
            row = source_rows.get(key) if isinstance(source_rows.get(key), dict) else {}
            source = str(row.get("source") or "").strip()
            symbol = str(row.get("proxy_symbol") or row.get("symbol") or "").strip()
            if source:
                source_items.append(f"{key}={symbol or key}({source})")
        if source_items:
            lines.append("• 데이터 출처: " + " | ".join(source_items))

    source_errors = details.get("source_errors")
    if isinstance(source_errors, dict) and source_errors:
        diagnostic_items = []
        for key in ("FUTURES_MASTER", "NQ", "SOXX", "VIXY", "IEF", "OIL", "KIS", "KIS_FUTURES"):
            message = str(source_errors.get(key) or "").strip()
            if message:
                diagnostic_items.append(f"{key}: {message[:180]}")
        if diagnostic_items:
            lines.append("• 수집 진단: " + " | ".join(diagnostic_items)[:700])

    missing = details.get("missing")
    if isinstance(missing, list) and missing:
        lines.append("• 미수신 입력: " + ", ".join(str(item) for item in missing))
    lines.append("• 판단 근거: " + str(result.get("reason") or "없음"))
    lines.append("• 실제 주문: /auto ON 및 독립적인 주문·리스크 조건 통과 시에만 허용")
    return "\n".join(lines)
def _market_regime_notify_direction_change(mode, result, now_kst=None):
    """Telegram state updates are 24/7; reversals require two fresh completed samples."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    if mode not in ("KOR", "USA") or str(result.get("status") or "").upper() not in {"READY", "PARTIAL"}:
        return False
    direction = str(result.get("direction") or "NEUTRAL").upper().strip()
    if direction not in ("BULLISH", "BEARISH", "NEUTRAL"):
        return False
    if result.get("evaluated") is False:
        return False

    source_key = str(result.get("data_key") or result.get("bar_key") or "").strip()
    if not source_key:
        return False

    state = _market_regime_state_load()
    if bool(state.get("state_load_error")):
        return False
    notifications = state.get("notifications")
    if not isinstance(notifications, dict):
        notifications = {"KOR": None, "USA": None}
        state["notifications"] = notifications

    previous = notifications.get(mode)
    if isinstance(previous, dict):
        previous_direction = str(previous.get("direction") or "").upper()
        last_source_key = str(previous.get("last_source_key") or "")
        candidate_direction = str(previous.get("candidate_direction") or "")
        candidate_count = int(previous.get("candidate_count") or 0)
    else:
        previous_direction = str(previous or "").upper()
        last_source_key = ""
        candidate_direction = ""
        candidate_count = 0

    if source_key == last_source_key:
        return False

    now_kst = _as_kst_datetime(now_kst)
    if not previous_direction:
        # One initial READY result establishes the baseline after first install.
        confirmed = True
        candidate_count = 0
        candidate_direction = ""
    elif direction == previous_direction:
        notifications[mode] = {
            "direction": previous_direction,
            "candidate_direction": "",
            "candidate_count": 0,
            "last_source_key": source_key,
            "score": result.get("score"),
            "status": result.get("status"),
            "sent_at": (
                previous.get("sent_at", "")
                if isinstance(previous, dict) else ""
            ),
        }
        _market_regime_state_save()
        return False
    else:
        if candidate_direction == direction:
            candidate_count += 1
        else:
            candidate_direction = direction
            candidate_count = 1
        confirmed = candidate_count >= MARKET_REGIME_REVERSAL_CONFIRM_MINUTES
        if not confirmed:
            notifications[mode] = {
                "direction": previous_direction,
                "candidate_direction": candidate_direction,
                "candidate_count": candidate_count,
                "last_source_key": source_key,
                "score": result.get("score"),
                "status": result.get("status"),
                "sent_at": (
                    previous.get("sent_at", "")
                    if isinstance(previous, dict) else ""
                ),
            }
            _market_regime_state_save()
            return False

    message = _market_regime_status_message(mode, result, now_kst=now_kst)
    try:
        sent = bool(send_telegram_message(message, apply_direction_light=False))
    except Exception as exc:
        sent = False
        log_event_keepalive(
            f"DECISION_ENGINE_TELEGRAM_ERROR_{mode}",
            f"⚠️ [DECISION ENGINE] {mode} 상태 변경 Telegram 오류 "
            f"| {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
    if not sent:
        # Preserve the candidate so the same confirmed source can be retried
        # on the next fresh sample without announcing a false transition.
        notifications[mode] = {
            "direction": previous_direction,
            "candidate_direction": direction if previous_direction else "",
            "candidate_count": candidate_count,
            "last_source_key": last_source_key,
            "score": result.get("score"),
            "status": result.get("status"),
            "sent_at": (
                previous.get("sent_at", "")
                if isinstance(previous, dict) else ""
            ),
        }
        _market_regime_state_save()
        return False

    notifications[mode] = {
        "direction": direction,
        "candidate_direction": "",
        "candidate_count": 0,
        "last_source_key": source_key,
        "score": result.get("score"),
        "status": result.get("status"),
        "sent_at": now_kst.isoformat(timespec="seconds"),
    }
    _market_regime_state_save()
    log_to_file(
        f"✅ [DECISION ENGINE] {mode} 상태 변경 Telegram 전송 "
        f"| {previous_direction or '초기'} → {direction}"
    )
    return True

def _market_regime_publish_status(mode, result, now_kst=None):
    """Write a detailed score-first status to the log and worksheet."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    now_kst = _as_kst_datetime(now_kst)
    direction_changed = _market_regime_notify_direction_change(
        mode, result, now_kst=now_kst
    )

    last_logs = LIVE_CONFIG.get("_DECISION_ENGINE_STATUS_SHEET_TS")
    if not isinstance(last_logs, dict):
        last_logs = {"KOR": 0.0, "USA": 0.0}
    last_ts = _safe_float(last_logs.get(mode), 0.0)
    # Keep the detailed worksheet useful without appending an identical
    # minute-by-minute off-session status. A confirmed direction change is
    # written immediately; otherwise each market gets one status row/5 minutes.
    if last_ts > 0 and time.time() - last_ts < 300.0 and not direction_changed:
        return False

    message = _market_regime_status_message(mode, result, now_kst=now_kst)
    log_to_all(COL_SUMM, message, trend_direction=str(result.get("direction") or "NEUTRAL"))
    last_logs[mode] = time.time()
    LIVE_CONFIG["_DECISION_ENGINE_STATUS_SHEET_TS"] = last_logs
    return True


def _market_regime_try_buy(mode, direction, reason, now_kst, market_state, signal_key):
    """Submit a regime-selected BUY using the existing daily-strategy KIS bridge."""
    if direction not in ("BULLISH", "BEARISH"):
        return False
    if not _market_regime_engine_window_active(mode, now_kst):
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


def _market_regime_usa_transition_action(held_direction, direction):
    """Map a READY USA direction to the action for the currently held ETF."""
    held = str(held_direction or "").upper().strip()
    current = str(direction or "").upper().strip()
    if current not in ("BULLISH", "BEARISH"):
        return "WAIT"
    if held not in ("BULLISH", "BEARISH"):
        return "OPEN"
    return "HOLD" if held == current else "FLIP"


def _market_regime_apply_direction(mode, result, now_kst=None):
    """Apply READY/PARTIAL directions; USA NEUTRAL holds and opposite directions flip ETFs."""

    mode = str(mode or "").upper().strip()
    if not MARKET_REGIME_TRADING_ENABLED or mode not in ("KOR", "USA"):
        return False
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_engine_window_active(mode, now_kst):
        return False
    local_now, local_clock, session_date = _market_regime_local_clock(mode, now_kst)
    minute_key = local_now.strftime("%Y%m%d%H%M")
    result = result if isinstance(result, dict) else {}
    source_key = str(result.get("data_key") or result.get("bar_key") or "").strip()
    market_state = _market_regime_market_state(mode, session_date)
    if market_state is None:
        return False
    if not source_key:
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
    # Entry observation window applies to BUY only; exits remain available
    # from the first regular-session minute.
    if local_clock >= close_start:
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

    direction = str(result.get("direction") or "WAIT").upper().strip()
    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    result_details = result.get("details") if isinstance(result.get("details"), dict) else {}
    vix_risk = result_details.get("vix_risk") if isinstance(result_details.get("vix_risk"), dict) else {}

    # Confirmed VIX panic bypasses ordinary direction/strength confirmation.
    vix_emergency = bool(
        mode == "USA"
        and status in {"READY", "PARTIAL"}
        and vix_risk.get("risk_off")
        and direction == "BEARISH"
    )
    pending_flip = str(market_state.get("pending_flip_direction") or "").upper().strip()
    if vix_emergency:
        market_state["pending_flip_direction"] = "BEARISH"
        market_state["pending_flip_reason"] = (
            "VIX SPIKE + VIX/VIX3M 기간구조 역전 — " + str(vix_risk.get("reason") or "긴급 Risk-Off")
        )
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        _market_regime_state_save()

        if not isinstance(position, dict):
            if _daily_single_trade_adopt_matching_account_holding(
                mode, fast_state, "BEARISH", now_kst
            ):
                position = (fast_state.get("positions") or {}).get(mode)
                held_direction = _market_regime_position_direction(position)

        if isinstance(position, dict):
            # Keep an already-held SOXS position; liquidate only the opposite
            # managed ETF, then reconcile flat before acquiring SOXS.
            if held_direction == "BEARISH":
                # A renewed confirmed Risk-Off regime cancels a stale weak-regime
                # cash-out request on the already-held SOXS position.
                position["exit_requested"] = False
                position["exit_reason"] = ""
                position["exit_source"] = ""
                fast_state["positions"]["USA"] = position
                _decision_engine_trade_state_save()
                market_state["pending_flip_direction"] = ""
                market_state["pending_flip_reason"] = ""
                market_state["candidate_direction"] = ""
                market_state["candidate_count"] = 0
                _market_regime_state_save()
                return False
            ticker = str(position.get("ticker") or "").upper().strip()
            _decision_engine_process_exit(
                mode, ticker, "VIX_SPIKE_RISK_OFF_TO_BEARISH", now_kst
            )
            _market_regime_state_save()
            return False

        if local_clock < entry_start:
            _market_regime_state_save()
            return False
        signal_key = f"{mode}:{session_date}:VIX_SPIKE:{source_key}:BEARISH"
        return _market_regime_try_buy(
            mode, "BEARISH", market_state["pending_flip_reason"],
            now_kst, market_state, signal_key,
        )

    # Discard legacy CASH requests from the previous weak/neutral liquidation rule.
    # NEUTRAL is now a hold/wait state, not an instruction to exit a position.
    pending_flip = str(market_state.get("pending_flip_direction") or "").upper().strip()
    if pending_flip == "CASH":
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        pending_flip = ""
        _market_regime_state_save()

    # An opposite direction is completed only after SELL -> verified flat -> BUY.
    if pending_flip in ("BULLISH", "BEARISH"):
        if isinstance(position, dict):
            ticker = str(position.get("ticker") or "").upper().strip()
            _decision_engine_process_exit(
                mode, ticker,
                str(market_state.get("pending_flip_reason") or "Decision Engine 추세 반전"),
                now_kst,
            )
            _market_regime_state_save()
            return False

        if status not in {"READY", "PARTIAL"}:
            _market_regime_state_save()
            return False
        if direction == "NEUTRAL":
            # Keep the confirmed opposite target pending through a temporary
            # neutral sample while the broker reports the old position flat.
            _market_regime_state_save()
            return False
        if direction != pending_flip:
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False
        if local_clock < entry_start:
            _market_regime_state_save()
            return False
        if mode == "USA" and _daily_single_trade_adopt_matching_account_holding(
            mode, fast_state, pending_flip, now_kst
        ):
            market_state["last_trade_direction"] = pending_flip
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return True
        signal_key = f"{mode}:{session_date}:REGIME_FLIP:{source_key}:{pending_flip}"
        reason = str(market_state.get("pending_flip_reason") or result.get("reason") or "종합 시장점수 반전")
        return _market_regime_try_buy(
            mode, pending_flip, reason, now_kst, market_state, signal_key
        )

    # Only fresh READY samples participate in position decisions.
    if status not in {"READY", "PARTIAL"}:
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        _market_regime_state_save()
        return False

    # If no managed USA position exists, adopt account shares only when the
    # currently selected direction matches the ETF. An opposite ETF is ignored.
    if (
        mode == "USA"
        and not isinstance(position, dict)
        and direction in ("BULLISH", "BEARISH")
        and _daily_single_trade_adopt_matching_account_holding(
            mode, fast_state, direction, now_kst
        )
    ):
        position = (fast_state.get("positions") or {}).get(mode)
        held_direction = _market_regime_position_direction(position)
        market_state["last_trade_direction"] = held_direction

    market_state["last_direction"] = direction

    if isinstance(position, dict):
        if mode == "USA" and held_direction in ("BULLISH", "BEARISH"):
            transition_action = _market_regime_usa_transition_action(
                held_direction, direction
            )
            if transition_action in ("HOLD", "WAIT"):
                # BULLISH→NEUTRAL and BEARISH→NEUTRAL both keep the current ETF.
                # Only an opposite READY direction can start a sell/buy reversal.
                market_state["candidate_direction"] = ""
                market_state["candidate_count"] = 0
                _market_regime_state_save()
                return False

            # The Decision Engine's BULLISH/BEARISH classification is the
            # entry/flip threshold; no separate ±35 strong-trend gate is applied.
            target = direction
            candidate = str(market_state.get("candidate_direction") or "")
            if candidate == target:
                market_state["candidate_count"] = int(market_state.get("candidate_count") or 0) + 1
            else:
                market_state["candidate_direction"] = target
                market_state["candidate_count"] = 1
            _market_regime_state_save()

            if int(market_state.get("candidate_count") or 0) < MARKET_REGIME_REVERSAL_CONFIRM_MINUTES:
                return False

            market_state["pending_flip_direction"] = target
            market_state["pending_flip_reason"] = str(
                result.get("reason") or "반대 방향 신호 2회 확인"
            )
            _market_regime_state_save()
            ticker = str(position.get("ticker") or "").upper().strip()
            _decision_engine_process_exit(
                mode, ticker, f"MARKET_REGIME_REVERSAL_TO_{target}", now_kst
            )
            _market_regime_state_save()
            return False

        # KOR continues to use the original two-sample opposite-direction rule.
        if direction not in ("BULLISH", "BEARISH"):
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False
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
            mode, ticker, f"MARKET_REGIME_REVERSAL_TO_{direction}", now_kst
        )
        _market_regime_state_save()
        return False

    if direction not in ("BULLISH", "BEARISH"):
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["last_direction"] = "WAIT"
        _market_regime_state_save()
        return False

    # Any READY BULLISH/BEARISH Decision Engine direction may open the mapped ETF.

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
        if local_clock < entry_start:
            _market_regime_state_save()
            return False
        if mode == "USA" and _daily_single_trade_adopt_matching_account_holding(
            mode, fast_state, direction, now_kst
        ):
            market_state["last_trade_direction"] = direction
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return True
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

    if local_clock < entry_start:
        _market_regime_state_save()
        return False
    signal_key = f"{mode}:{session_date}:REGIME_INITIAL:{source_key}:{direction}"
    return _market_regime_try_buy(
        mode, direction, str(result.get("reason") or "시장 종합점수 최초 판단"),
        now_kst, market_state, signal_key
    )


def _market_regime_fetch_kor_bluechips(force=False, range_period="1d"):
    """Fetch KIS KOSPI200 futures, Samsung and SK hynix for simple scoring."""
    runtime = KOR_MARKET_REGIME_RUNTIME
    now_ts = time.time()
    cached = runtime.get("snapshot")
    cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
    if not force and isinstance(cached, dict) and now_ts - cached_at < 45.0:
        return cached
    with KOR_MARKET_REGIME_FETCH_LOCK:
        cached = runtime.get("snapshot")
        cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
        if not force and isinstance(cached, dict) and now_ts - cached_at < 45.0:
            return cached
        snapshot = _fetch_kis_kor_decision_snapshot(now_ts=now_ts)
        runtime["snapshot"] = snapshot
        runtime["fetched_at"] = now_ts
        return snapshot
def _market_regime_fetch_kor_us_context(force=False):
    """Fetch only the compact US context used by the KOR Decision Engine."""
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
        from market_regime_strategy import fetch_simple_us_market_snapshot
        snapshot = fetch_simple_us_market_snapshot(
            now_ts=now_ts,
            provider_keys=_market_regime_provider_keys(),
            kis_snapshot_fetcher=_fetch_kis_usa_simple_snapshot,
        )
        runtime["us_market_snapshot"] = snapshot
        runtime["us_market_fetched_at"] = now_ts
        return snapshot
def _market_regime_kor_result(now_kst, market):
    """Score only KIS KOSPI200 futures, Samsung, Hynix and the compact US context."""
    now_ts = now_kst.timestamp()
    local_clock = now_kst.time().replace(tzinfo=None)
    is_kor_regular = bool(
        now_kst.weekday() < 5
        and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
        and dtime(9, 0) <= local_clock < dtime(15, 30)
    )
    domestic = _market_regime_fetch_kor_bluechips(force=False)
    us_market = _market_regime_fetch_kor_us_context(force=False)
    domestic = dict(domestic) if isinstance(domestic, dict) else {}
    snapshot = {
        "off_session": not is_kor_regular,
        "futures": domestic.get("futures"),
        "stocks": domestic.get("stocks") if isinstance(domestic.get("stocks"), dict) else {},
        "us_market": us_market if isinstance(us_market, dict) else {},
    }
    key_parts = []
    for item in (
        snapshot.get("futures"),
        snapshot["stocks"].get("SAMSUNG"),
        snapshot["stocks"].get("SK_HYNIX"),
        *(snapshot["us_market"].get(key) for key in ("NQ", "SOXX", "VIX", "OIL", "TNX")),
    ):
        stamp = _safe_float((item or {}).get("timestamp"), 0.0)
        key_parts.append(str(int(stamp) // 60) if stamp > 0 else "NA")
    completed_bar_key = ":".join(key_parts)
    if completed_bar_key.replace("NA", "") == "":
        completed_bar_key = "NO_DATA:" + now_kst.strftime("%Y%m%d%H%M")
    return DECISION_ENGINE.evaluate_minute(
        "KOR", completed_bar_key, snapshot=snapshot
    )
def _market_regime_kor_tick(now_kst=None, market=None):
    """Score and publish KOR only during 08:00-16:00 KST."""
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_engine_window_active("KOR", now_kst):
        return _market_regime_engine_window_wait_result("KOR", now_kst)
    result = _market_regime_kor_result(now_kst, market)
    _market_regime_publish_status("KOR", result, now_kst=now_kst)
    _market_regime_apply_direction("KOR", result, now_kst=now_kst)
    return result



def _market_regime_provider_keys():
    """Read provider credentials from server CONFIG (config.json), then environment."""
    file_config = CONFIG if isinstance(CONFIG, dict) else {}
    live_config = LIVE_CONFIG if isinstance(LIVE_CONFIG, dict) else {}

    def _credential(name, *aliases):
        for candidate in (name, *aliases):
            value = os.environ.get(candidate)
            if value is None or not str(value).strip():
                value = file_config.get(candidate)
            if value is None or not str(value).strip():
                value = live_config.get(candidate)
            if value is not None and str(value).strip():
                return str(value).strip()
        return ""

    return {
        "databento_api_key": _credential("DATABENTO_API_KEY"),
        "databento_dataset": _credential("DATABENTO_DATASET") or "EQUS.MINI",
        "alpaca_api_key": _credential("ALPACA_API_KEY"),
        "alpaca_api_secret": _credential("ALPACA_API_SECRET", "ALPACA_SECRET_KEY"),
        "alpaca_data_feed": _credential("ALPACA_DATA_FEED") or "iex",
        "twelve_data_api_key": _credential("TWELVE_DATA_API_KEY", "TWELVEDATA_API_KEY"),
    }


def _market_regime_fetch_usa_snapshot(force=False, allow_fetch=True, range_period="5d"):
    """Fetch only Nasdaq futures, SOXX, VIX/VIXY, CL=F and TNX/IEF."""
    runtime = USA_MARKET_REGIME_RUNTIME
    now_ts = time.time()
    cached = runtime.get("snapshot")
    cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
    if not allow_fetch and isinstance(cached, dict):
        return cached
    if not force and isinstance(cached, dict) and now_ts - cached_at < 45.0:
        return cached
    with USA_MARKET_REGIME_FETCH_LOCK:
        cached = runtime.get("snapshot")
        cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
        if not force and isinstance(cached, dict) and now_ts - cached_at < 45.0:
            return cached
        from market_regime_strategy import fetch_simple_us_market_snapshot
        snapshot = fetch_simple_us_market_snapshot(
            now_ts=now_ts,
            provider_keys=_market_regime_provider_keys(),
            kis_snapshot_fetcher=_fetch_kis_usa_simple_snapshot,
        )
        runtime["snapshot"] = snapshot
        runtime["fetched_at"] = now_ts
        return snapshot
def _market_regime_usa_tick(now_kst=None, force_fetch=False, allow_fetch=True):
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_engine_window_active("USA", now_kst):
        return _market_regime_engine_window_wait_result("USA", now_kst)
    session = get_usa_session(now_kst)
    snapshot = _market_regime_fetch_usa_snapshot(
        force=force_fetch, allow_fetch=True, range_period="5d"
    )
    snapshot = dict(snapshot) if isinstance(snapshot, dict) else {}
    snapshot["off_session"] = session != "REGULAR"
    latest = []
    for key in ("NQ", "SOXX", "VIX", "OIL", "TNX"):
        item = snapshot.get(key)
        if isinstance(item, dict):
            stamp = _safe_float(item.get("timestamp"), 0.0)
            if stamp > 0:
                latest.append(int(stamp) // 60)
    completed_bar_key = str(max(latest)) if latest else (
        "NO_DATA:" + now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d%H%M")
    )
    result = DECISION_ENGINE.evaluate_minute(
        "USA", completed_bar_key, snapshot=snapshot
    )
    _market_regime_publish_status("USA", result, now_kst=now_kst)
    if session == "REGULAR":
        _market_regime_apply_direction("USA", result, now_kst=now_kst)
    return result
def usa_market_regime_thread():
    """Collect USA DAYMARKET candles, then run scoring during 16:00~08:00 KST."""
    log_to_file(
        "🇺🇸 [USA DECISION ENGINE] 실행 예약 시작 "
        f"| DAYMARKET 이력수집=10:00~17:00/18:00 KST "
        f"| 방향평가=24시간 (KOR 분석과 병행) "
        "| 입력=NQ/SOXX/VIX(VIXY)/CL=F/TNX(IEF) "
        "| 실제 주문은 REGULAR + /auto on에서만 허용"
    )
    last_minute_key = ""
    last_daymarket_warmup_bucket = ""
    last_window_active = None
    while True:
        try:
            now_kst = _as_kst_datetime()
            window_active = _market_regime_engine_window_active("USA", now_kst)
            if window_active != last_window_active:
                status = "ACTIVE" if window_active else "SUSPENDED"
                log_to_file(
                    f"🇺🇸 [USA DECISION ENGINE] {status} "
                    f"| 방향평가=24시간 (KOR 분석과 병행) "
                    f"| 현재={now_kst:%H:%M:%S}"
                )
                last_window_active = window_active
            if not window_active:
                # Reserved for future explicit USA suspension states. USA
                # analysis currently remains active 24 hours a day.
                if get_usa_session(now_kst) == "DAY":
                    warmup_bucket = str(int(now_kst.timestamp() // 300.0))
                    if warmup_bucket != last_daymarket_warmup_bucket:
                        try:
                            kis_collector = globals().get("_fetch_kis_usa_simple_snapshot")
                            if not callable(kis_collector):
                                raise RuntimeError("KIS USA simple-input collector unavailable")
                            raw = kis_collector(now_ts=now_kst.timestamp())
                            soxx_trend = ((raw.get("SOXX") or {}).get("trend") or {})
                            ief_trend = ((raw.get("IEF") or {}).get("trend") or {})
                            vixy_trend = ((raw.get("VIXY") or {}).get("trend") or {})
                            log_to_file(
                                "📚 [USA DAYMARKET WARMUP] KIS 핵심 ETF 완료 5분봉 저장 "
                                f"| SOXX={'READY' if soxx_trend.get('ready') else 'WAIT'} "
                                f"| IEF={'READY' if ief_trend.get('ready') else 'WAIT'} "
                                f"| VIXY={'READY' if vixy_trend.get('ready') else 'WAIT'} "
                                "| 평가·알림·주문 미실행"
                            )
                        except Exception as warmup_exc:
                            log_event_keepalive(
                                "USA_DAYMARKET_WARMUP_ERROR",
                                "⚠️ [USA DAYMARKET WARMUP] KIS 이력 수집 실패 — 다음 5분 주기 재시도 "
                                f"| {type(warmup_exc).__name__}: {warmup_exc}",
                                interval_sec=300,
                            )
                        last_daymarket_warmup_bucket = warmup_bucket
                time.sleep(1.0)
                continue

            now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
            minute_key = now_ny.strftime("%Y%m%d%H%M")
            if minute_key != last_minute_key:
                _market_regime_usa_tick(
                    now_kst=now_kst,
                    force_fetch=False,
                    allow_fetch=True,
                )
                last_minute_key = minute_key
            time.sleep(1.0)
        except Exception as exc:
            log_event_keepalive(
                "USA_MARKET_REGIME_THREAD_ERROR",
                f"⚠️ [USA DECISION ENGINE] 평가 오류 — 다음 주기에 재시도: "
                f"{type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            time.sleep(5.0)


def install_market_regime_runtime(namespace):
    names = (
        "_market_regime_engine_window_active", "_market_regime_engine_window_wait_result",
        "_market_regime_state_default", "_market_regime_state_load",
        "_market_regime_state_save", "_market_regime_market_state",
        "_market_regime_local_clock", "_market_regime_position_direction",
        "_market_regime_direction_ticker", "_market_regime_signal_message",
        "_market_regime_status_message", "_market_regime_notify_direction_change",
        "_market_regime_publish_status",
        "_market_regime_try_buy", "_market_regime_apply_direction",
        "_market_regime_fetch_kor_bluechips", "_market_regime_fetch_kor_us_context",
        "_market_regime_kor_result",
        "_market_regime_kor_tick", "_market_regime_provider_keys",
        "_market_regime_fetch_usa_snapshot",
        "_market_regime_usa_tick", "usa_market_regime_thread",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
