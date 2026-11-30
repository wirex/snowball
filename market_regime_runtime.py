"""KOR/USA market-regime state, confirmation, and routing runtime."""
from __future__ import annotations

from server_runtime_binding import bind_server_function


def _market_regime_engine_window_active(mode, now_kst=None):
    """Return whether a market's Decision Engine is allowed to evaluate now.

    KOR owns [08:00, 16:00) KST. USA owns [16:00, 08:00) KST,
    so the two windows are exclusive and cover the full day without a gap.
    """
    mode = str(mode or "").upper().strip()
    now_kst = _as_kst_datetime(now_kst)
    local_clock = now_kst.time().replace(tzinfo=None)
    if mode == "KOR":
        return dtime(8, 0) <= local_clock < dtime(16, 0)
    if mode == "USA":
        return local_clock >= dtime(16, 0) or local_clock < dtime(8, 0)
    return False


def _market_regime_engine_window_wait_result(mode, now_kst=None):
    """Return a non-evaluated WAIT result without changing any engine state."""
    mode = str(mode or "").upper().strip()
    now_kst = _as_kst_datetime(now_kst)
    window = "08:00~16:00 KST" if mode == "KOR" else "16:00~익일 08:00 KST"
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


def _market_regime_usa_execution_context(result, now_kst, previous_direction=""):
    """Describe the live USA transition, holdings, and order gate without claiming a fill."""
    result = result if isinstance(result, dict) else {}
    now_kst = _as_kst_datetime(now_kst)
    session = get_usa_session(now_kst)
    _, local_clock, session_date = _market_regime_local_clock("USA", now_kst)
    market_regime_state = _market_regime_state_load()
    regime_state_error = bool(market_regime_state.get("state_load_error"))
    market_state = _market_regime_market_state("USA", session_date) or {}
    fast_state = _decision_engine_trade_state_load()
    fast_state = fast_state if isinstance(fast_state, dict) else {}
    positions = fast_state.get("positions") if isinstance(fast_state.get("positions"), dict) else {}
    pending_orders = fast_state.get("pending_orders") if isinstance(fast_state.get("pending_orders"), dict) else {}
    position = positions.get("USA") if isinstance(positions.get("USA"), dict) else None
    pending_order = pending_orders.get("USA") if isinstance(pending_orders.get("USA"), dict) else None
    held_direction = _market_regime_position_direction(position)
    held_ticker = str((position or {}).get("ticker") or "").upper().strip()
    direction = str(result.get("direction") or "WAIT").upper().strip()
    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    target_ticker = _market_regime_direction_ticker("USA", direction)
    pending_flip = str(market_state.get("pending_flip_direction") or "").upper().strip()
    candidate_count = int(_safe_float(market_state.get("candidate_count"), 0) or 0)
    required_confirmations = int(MARKET_REGIME_REVERSAL_CONFIRM_MINUTES)
    last_trade_direction = str(market_state.get("last_trade_direction") or "").upper().strip()
    state_error = bool(regime_state_error or fast_state.get("state_load_error"))

    try:
        observation_mode = bool(is_observation_mode())
    except Exception:
        observation_mode = True

    if state_error:
        action = "STATE_LOAD_ERROR_BLOCK"
    elif status != "READY":
        action = "DATA_WAIT"
    elif direction not in ("BULLISH", "BEARISH"):
        action = "NEUTRAL_HOLD" if held_direction else "NEUTRAL_WAIT"
    elif held_direction == direction:
        action = "HOLD_EXISTING"
    elif held_direction in ("BULLISH", "BEARISH"):
        if bool((position or {}).get("exit_requested")) or pending_flip == direction:
            action = "FLIP_SELL_REQUESTED"
        else:
            action = f"FLIP_CONFIRM_{min(candidate_count, required_confirmations)}_{required_confirmations}"
    elif pending_order:
        action = "ORDER_PENDING_VERIFY"
    elif pending_flip == direction:
        action = "FLIP_BUY_AFTER_FLAT"
    elif last_trade_direction == direction:
        action = "SAME_DIRECTION_DAILY_REENTRY_BLOCK"
    elif local_clock < dtime(10, 0):
        action = "ENTRY_WAIT_UNTIL_10_00_NY"
    elif observation_mode:
        action = "SIGNAL_ONLY_AUTO_OFF"
    else:
        action = "OPEN_CANDIDATE"

    if state_error:
        order_gate = "포지션/주문 상태 파일 오류 — 안전을 위해 신규 주문 차단"
    elif session != "REGULAR":
        order_gate = "정규장 외 — 실제 주문 없음"
    elif observation_mode:
        order_gate = "AUTO OFF — 신호만 기록"
    elif BUY_DISABLED:
        order_gate = "BUY_DISABLED — 신규 매수 차단"
    elif TRADING_SHUTDOWN_TODAY:
        order_gate = "당일 거래 중지 — 신규 매수 차단"
    elif STOP_LOSS_IN_PROGRESS:
        order_gate = "손절 처리 중 — 신규 매수 차단"
    elif pending_order:
        order_gate = "기존 미체결/확인 중 주문 존재"
    elif local_clock < dtime(10, 0):
        order_gate = "뉴욕 10:00 전 — 신규 진입 관찰 구간, 실제 주문 없음"
    elif local_clock >= dtime(15, 50):
        order_gate = "뉴욕 15:50 이후 — Decision Engine 신규 진입/전환 주문 차단"
    else:
        order_gate = "AUTO ON — 리스크·중복주문·잔고 최종 확인 후 허용"

    previous = str(previous_direction or "").upper().strip() or "UNKNOWN"
    return {
        "previous_direction": previous,
        "current_direction": direction,
        "status": status,
        "session": session,
        "held_direction": held_direction or "NONE",
        "held_ticker": held_ticker or "NONE",
        "target_ticker": target_ticker or "NONE",
        "action": action,
        "candidate_count": candidate_count,
        "required_confirmations": required_confirmations,
        "pending_flip_direction": pending_flip,
        "pending_order": bool(pending_order),
        "order_gate": order_gate,
        "auto_mode": "OFF" if observation_mode else "ON",
        "state_error": state_error,
    }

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
    """Format the score first, then every weighted factor and its data freshness."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    nested = details.get("details") if isinstance(details.get("details"), dict) else {}
    direction = str(result.get("direction") or "NEUTRAL").upper()
    status = str(result.get("status") or "DATA_WAIT").upper()
    score = _safe_float(result.get("score"), None)
    now_kst = _as_kst_datetime(now_kst)
    if mode == "KOR":
        local_clock = now_kst.time().replace(tzinfo=None)
        trading_day = now_kst.weekday() < 5 and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
        regular = bool(trading_day and dtime(9, 0) <= local_clock < dtime(15, 30))
        session = "REGULAR" if regular else "CLOSED"
        timezone_label = "KST"
        parameters = getattr(DECISION_ENGINE, "kor_parameters", {}) or {}
    else:
        session = get_usa_session(now_kst)
        regular = session == "REGULAR"
        timezone_label = "New York"
        parameters = getattr(DECISION_ENGINE, "usa_parameters", {}) or {}

    direction_label = {
        "BULLISH": "BULLISH 🟢",
        "BEARISH": "BEARISH 🔴",
        "NEUTRAL": "NEUTRAL 🟡",
    }.get(direction, direction)
    if score is None:
        score_text = "산출 불가"
    elif status != "READY":
        score_text = f"{score:+.2f}/100 (참고점수·판정 보류)"
    else:
        score_text = f"{score:+.2f}/100"

    lines = [
        f"🧭 [DIRECTION] [DECISION ENGINE] [{mode}] 총점 {score_text} | 현재 상태: {direction_label}",
        f"• 판정 상태: {status} | 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
    ]
    execution = result.get("execution_context") if isinstance(result.get("execution_context"), dict) else {}
    if mode == "USA" and execution:
        previous = str(execution.get("previous_direction") or "UNKNOWN")
        current = str(execution.get("current_direction") or direction)
        held = str(execution.get("held_ticker") or "NONE")
        target = str(execution.get("target_ticker") or "NONE")
        action = str(execution.get("action") or "WAIT")
        confirmations = int(_safe_float(execution.get("candidate_count"), 0) or 0)
        required = int(_safe_float(execution.get("required_confirmations"), 2) or 2)
        transition = f"{previous} → {current}"
        if action.startswith("FLIP_CONFIRM"):
            transition += f" ({confirmations}/{required}회 확인)"
        lines.append(
            f"• 매매 전환/포지션: {transition} | 엔진 등록 포지션: {held} | 목표 ETF: {target} | 실행 판단: {action}"
        )
        lines.append(
            f"• 신규 주문 게이트: AUTO {execution.get('auto_mode', 'OFF')} | {execution.get('order_gate') or '상태 확인 필요'}"
        )
        if execution.get("pending_order"):
            lines.append("• 주문 확인: 기존 미체결/체결 확인 대기 주문이 있어 추가 주문을 보류합니다.")

    if mode == "USA":
        quality = details.get("data_quality") if isinstance(details.get("data_quality"), dict) else {}
        if quality:
            quality_status = str(quality.get("status") or "UNKNOWN")
            quality_gate = "방향판정 허용" if quality.get("direction_ready") else "방향판정 보류"
            component_count = int(_safe_float(quality.get("component_available_count"), 0) or 0)
            expected_components = int(_safe_float(quality.get("component_expected_count"), 0) or 0)
            component_coverage = _safe_float(quality.get("component_coverage_pct"), 0.0)
            macro_count = int(_safe_float(quality.get("macro_available_count"), 0) or 0)
            expected_macro = int(_safe_float(quality.get("macro_expected_count"), 0) or 0)
            macro_points = _safe_float(quality.get("macro_coverage_points"), 0.0)
            macro_total = _safe_float(quality.get("macro_configured_points"), 0.0)
            soxx_quality = "READY" if quality.get("soxx_ready") else "WAIT"
            lines.append(
                f"• 데이터 품질: {quality_status} ({quality_gate}) | SOXX 직접추세 {soxx_quality}"
                f" | 구성종목 {component_count}/{expected_components} "
                f"({component_coverage:.1f}%; 기준 {int(_safe_float(quality.get('component_min_required_count'), 24) or 24)}개/"
                f"{_safe_float(quality.get('component_min_coverage_pct'), 90.0):.0f}%)"
                f" | 거시 {macro_count}/{expected_macro} ({macro_points:.1f}/{macro_total:.1f}점)"
            )
        source_health = details.get("source_health") if isinstance(details.get("source_health"), dict) else {}
        if source_health:
            lines.append(
                "• KIS 수집 현황: 구성종목 "
                f"{int(_safe_float(source_health.get('kis_component_count'), 0.0))}/"
                f"{int(_safe_float(source_health.get('expected_component_count'), 0.0))}개"
                f" | SOXX={'KIS' if source_health.get('kis_soxx') else '외부 보완'}"
                f" | SOX={'KIS 미사용/외부' if not source_health.get('kis_sox') else 'KIS'}"
                f" | IEF={'KIS 완료' if source_health.get('kis_ief') and source_health.get('kis_ief_trend_ready') else 'KIS 부분' if source_health.get('kis_ief') else '미수집'}"
                f"({int(_safe_float(source_health.get('kis_ief_bars'), 0.0))}/"
                f"{int(_safe_float(source_health.get('kis_ief_required_bars'), 49.0))})"
                f" | VIXY={'KIS 완료' if source_health.get('kis_vix') and source_health.get('kis_vix_trend_ready') else 'KIS 부분' if source_health.get('kis_vix') else '미수집'}"
                f"({int(_safe_float(source_health.get('kis_vix_bars'), 0.0))}/"
                f"{int(_safe_float(source_health.get('kis_vix_required_bars'), 49.0))})"
                f" | NQ={'KIS' if source_health.get('kis_nq') else '외부 보완'}"
                f" | WTI={'KIS' if source_health.get('kis_wti') else '외부 보완'}"
                f" | KIS 부족/노후 {int(_safe_float(source_health.get('kis_fallback_count'), 0.0))}개"
            )
            provider_counts = source_health.get("provider_counts")
            if isinstance(provider_counts, dict) and provider_counts:
                priority = (
                    "KIS OpenAPI", "KIS OpenAPI (partial)", "Databento",
                    "Alpaca/IEX", "Alpaca/SIP", "Twelve Data",
                    "Yahoo Finance", "Yahoo Finance backup",
                )
                provider_parts = [
                    f"{name} {int(_safe_float(provider_counts.get(name), 0.0))}개"
                    for name in priority if _safe_float(provider_counts.get(name), 0.0) > 0
                ]
                other_parts = [
                    f"{name} {int(_safe_float(count, 0.0))}개"
                    for name, count in provider_counts.items() if name not in priority
                ]
                provider_parts.extend(other_parts)
                if provider_parts:
                    lines.append("• 실제 선택 공급자: " + " | ".join(provider_parts))
            api_parts = [
                f"Databento {'설정' if source_health.get('databento_api_key_configured') else '미설정'}",
                f"Alpaca {'설정' if source_health.get('alpaca_api_configured') else '미설정'}"
                f"({str(source_health.get('alpaca_data_feed') or 'iex').upper()})",
                f"Twelve Data {'설정' if source_health.get('twelve_data_api_key_configured') else '미설정'}",
            ]
            lines.append("• 대체 API 키: " + " | ".join(api_parts))
        kis_errors = details.get("kis_errors") if isinstance(details.get("kis_errors"), dict) else {}
        if kis_errors:
            examples = list(kis_errors.items())[:3]
            lines.append(
                "• KIS 미수집 항목: "
                + " | ".join(f"{key}: {str(value)[:90]}" for key, value in examples)
            )

    if mode == "KOR":
        component_scores = details.get("component_scores") if isinstance(details.get("component_scores"), dict) else {}
        factor_weights = details.get("effective_factor_weights")
        if not isinstance(factor_weights, dict):
            factor_weights = {
                "FLOW_FX_PRICE": _safe_float(parameters.get("flow_context_weight"), 40.0),
                "SAMSUNG": _safe_float(parameters.get("samsung_weight"), 20.0),
                "SK_HYNIX": _safe_float(parameters.get("hynix_weight"), 20.0),
                "US_MARKET": _safe_float(parameters.get("us_market_weight"), 20.0),
            }
        factor_names = {
            "FLOW_FX_PRICE": "국내 수급·환율",
            "SAMSUNG": "삼성전자",
            "SK_HYNIX": "SK하이닉스",
            "US_MARKET": "미국 반도체·매크로",
        }
        lines.append("• 항목별 평가 점수 (요인점수 / 전체 가중치)")
        for key in ("FLOW_FX_PRICE", "SAMSUNG", "SK_HYNIX", "US_MARKET"):
            value = _safe_float(component_scores.get(key), None)
            value_text = f"{value:+.1f}" if value is not None else "N/A"
            lines.append(
                f"  - {factor_names[key]}: {value_text}점 "
                f"({factor_weights[key]:.0f}%)"
            )

        us_scores = details.get("us_market_scores") if isinstance(details.get("us_market_scores"), dict) else {}
        us_rows = details.get("us_market_rows") if isinstance(details.get("us_market_rows"), dict) else {}
        us_weights = details.get("effective_us_market_weights")
        if not isinstance(us_weights, dict):
            us_weights = parameters.get("us_market_weights") if isinstance(parameters.get("us_market_weights"), dict) else {}
        if us_scores:
            us_parts = []
            for key in ("SOX", "SOXX", "NQ", "US10Y", "VIX"):
                if key in us_scores:
                    value = _safe_float(us_scores.get(key), None)
                    row = us_rows.get(key) if isinstance(us_rows.get(key), dict) else {}
                    weight = _safe_float(row.get("weight"), _safe_float(us_weights.get(key), 0.0))
                    multiplier = _safe_float(row.get("v18_multiplier"), 1.0)
                    weight_label = f"{weight:.1f}%"
                    if abs(multiplier - 1.0) > 1e-9:
                        weight_label += f"/V18×{multiplier:g}"
                    us_parts.append(
                        f"{key} {value:+.1f}({weight_label})"
                        if value is not None else f"{key} N/A({weight_label})"
                    )
            lines.append("• 미국 세부 항목: " + " | ".join(us_parts))
        us_source_parts = []
        for key in ("US10Y", "VIX"):
            item = us_rows.get(key) if isinstance(us_rows.get(key), dict) else {}
            if not item:
                continue
            raw_value = _safe_float(item.get("last_value"), None)
            source = str(item.get("source") or "출처 미확인")
            frequency = str(item.get("source_frequency") or "1m")
            data_date = str(item.get("data_date") or "")
            if key == "US10Y":
                value_text = f"IEF ${raw_value:.2f}" if raw_value is not None else "IEF 값 없음"
            else:
                value_text = f"VIXY ${raw_value:.2f}" if raw_value is not None else "VIXY 값 없음"
            suffix = f"/{data_date}" if data_date else ""
            source_delay = _safe_float(item.get("source_delay_minutes"), 0.0)
            if source_delay > 0:
                suffix += f"/지연 {source_delay:.0f}분"
            age_sec = _safe_float(item.get("age_sec"), None)
            if age_sec is not None:
                suffix += f"/경과 {age_sec / 3600.0:.1f}h"
            us_source_parts.append(f"{key} {value_text} [{source}/{frequency}{suffix}]")
            fallback_reason = str(item.get("fallback_reason") or "")
            if fallback_reason:
                lines.append(f"  - {key} 대체 공급자 전환 사유: {fallback_reason[:220]}")
        if us_source_parts:
            lines.append("• 미국 필수 거시 원값·출처: " + " | ".join(us_source_parts))
        us_errors = details.get("us_market_errors") if isinstance(details.get("us_market_errors"), dict) else {}
        for key, error_text in us_errors.items():
            lines.append(f"• 미국 시장 데이터 수집 오류: {key} — {str(error_text)[:220]}")

        flow_fx = nested
        raw_flow = flow_fx.get("flow_inputs") if isinstance(flow_fx.get("flow_inputs"), dict) else {}
        if raw_flow:
            lines.append(
                "• 수급 원자료: 선물 외국인 {:+.0f} / 기관 {:+.0f} | "
                "현물 외국인 {:+.0f} / 기관 {:+.0f} | 프로그램 {:+.0f}".format(
                    _safe_float(raw_flow.get("futures_foreign_net_qty"), 0.0),
                    _safe_float(raw_flow.get("futures_institution_net_qty"), 0.0),
                    _safe_float(raw_flow.get("spot_foreign_net_qty"), 0.0),
                    _safe_float(raw_flow.get("spot_institution_net_qty"), 0.0),
                    _safe_float(raw_flow.get("program_net_buy_amt"), 0.0),
                )
            )
        fx_score = _safe_float(flow_fx.get("fx_trend_score"), None)
        if fx_score is not None:
            weighting = details.get("v18_weighting") if isinstance(details.get("v18_weighting"), dict) else {}
            fx_multiplier = _safe_float(weighting.get("usdkrw_multiplier"), 1.0)
            lines.append(
                f"• USD/KRW EMA 추세 점수: {fx_score:+.1f}"
                + (f" (V18 역방향 가중 {fx_multiplier:.1f}배)" if fx_multiplier != 1.0 else "")
            )
    else:
        soxx_score = _safe_float(details.get("soxx_score"), None)
        component_score = _safe_float(details.get("component_score"), None)
        component_strength_score = _safe_float(details.get("component_strength_score"), None)
        component_breadth_score = _safe_float(details.get("component_breadth_score"), None)
        macro_score = _safe_float(details.get("macro_score"), None)
        soxx_weight = _safe_float(parameters.get("soxx_weight"), 50.0)
        constituent_weight = _safe_float(parameters.get("constituent_weight"), 30.0)
        macro_portfolio_weight = _safe_float(
            details.get("macro_portfolio_weight"),
            100.0 - soxx_weight - constituent_weight,
        )
        soxx_data = details.get("soxx_data") if isinstance(details.get("soxx_data"), dict) else {}
        vix_risk = details.get("vix_risk") if isinstance(details.get("vix_risk"), dict) else {}
        lines.append("• 항목별 평가 점수 (요인점수 / 전체 가중치)")
        lines.append(
            f"  - SOXX 자체 추세: {soxx_score:+.1f}점 ({soxx_weight:.0f}%)"
            if soxx_score is not None else
            f"  - SOXX 자체 추세: N/A ({soxx_weight:.0f}%)"
        )
        lines.append(
            f"  - SOXX 구성종목 종합: {component_score:+.1f}점 ({constituent_weight:.0f}%)"
            if component_score is not None else
            f"  - SOXX 구성종목 종합: N/A ({constituent_weight:.0f}%)"
        )
        lines.append(
            f"  - 거시경제 종합: {macro_score:+.1f}점 ({macro_portfolio_weight:.0f}%)"
            if macro_score is not None else
            f"  - 거시경제 종합: N/A ({macro_portfolio_weight:.0f}%)"
        )
        if component_strength_score is not None and component_breadth_score is not None:
            lines.append(
                f"  - 구성종목 강도/상승·하락 확산: "
                f"{component_strength_score:+.1f}/{component_breadth_score:+.1f}점 "
                "(강도 70% / 확산 30%, 실제 수집 종목만 계산)"
            )
        if soxx_data:
            trend_detail = soxx_data.get("trend") if isinstance(soxx_data.get("trend"), dict) else {}
            soxx_trend_direction = str(trend_detail.get("trend_direction") or "WAIT").upper()
            soxx_trend_label = {
                "BULLISH": "BULLISH 🟢",
                "BEARISH": "BEARISH 🔴",
                "WAIT": "WAIT 🟡",
            }.get(soxx_trend_direction, soxx_trend_direction)
            lines.append(
                f"• SOXX 자체 추세 방향: {soxx_trend_label} | SnowBall 매매 판단: {direction_label}"
            )
            last_soxx = _safe_float(soxx_data.get("last"), None)
            soxx_day = _safe_float(soxx_data.get("day_change_pct"), None)
            soxx_15m = _safe_float(soxx_data.get("change_15m_pct"), None)
            soxx_1h = _safe_float(soxx_data.get("change_60m_pct"), None)
            lines.append(
                "• SOXX 직접 시세: "
                f"{last_soxx:.2f}" if last_soxx is not None else "• SOXX 직접 시세: N/A"
            )
            lines.append(
                "• SOXX 변화율: "
                f"당일 {soxx_day:+.2f}% / 15분 {soxx_15m:+.2f}% / 1시간 {soxx_1h:+.2f}%"
                if soxx_day is not None and soxx_15m is not None and soxx_1h is not None
                else "• SOXX 변화율: 일부 구간 데이터 부족"
            )
        if vix_risk:
            level = str(vix_risk.get("level") or "UNAVAILABLE")
            daily = _safe_float(vix_risk.get("daily_change_pct"), None)
            one_hour = _safe_float(vix_risk.get("change_60m_pct"), None)
            two_hour = _safe_float(vix_risk.get("change_120m_pct"), None)
            ratio = _safe_float(vix_risk.get("vix_vix3m_ratio"), None)
            sma_dev = _safe_float(vix_risk.get("sma10_deviation_pct"), None)
            lines.append(
                f"• VIX 위험 판정: {level}"
                + (" | Risk-Off 강제전환" if vix_risk.get("risk_off") else "")
            )
            vix_parts = []
            vix_last = _safe_float(vix_risk.get("vix_last"), None)
            vix3m_last = _safe_float(vix_risk.get("vix3m_last"), None)
            vix3m_age = _safe_float(vix_risk.get("vix3m_age_sec"), None)
            if vix_last is not None:
                proxy_label = str(vix_risk.get("proxy_symbol") or "VIX").upper()
                vix_parts.append(f"{proxy_label} ${vix_last:.2f}" if proxy_label == "VIXY" else f"VIX {vix_last:.2f}")
            if vix3m_last is not None:
                term_age = f" / 자료 {vix3m_age / 60.0:.0f}분 전" if vix3m_age is not None else ""
                vix_parts.append(f"VIX3M {vix3m_last:.2f}{term_age}")
            if daily is not None:
                vix_parts.append(f"전일 대비 {daily:+.1f}%")
            if one_hour is not None:
                vix_parts.append(f"1시간 {one_hour:+.1f}%")
            if two_hour is not None:
                vix_parts.append(f"2시간 {two_hour:+.1f}%")
            if sma_dev is not None:
                vix_parts.append(f"10일 평균 이격 {sma_dev:+.1f}%")
            if ratio is not None:
                vix_parts.append(f"VIX/VIX3M {ratio:.3f}")
            if vix_parts:
                lines.append("  - " + " | ".join(vix_parts))
            if vix_risk.get("reason"):
                lines.append("  - " + str(vix_risk.get("reason"))[:260])
        rows = details.get("component_scores_by_ticker")
        if isinstance(rows, list) and rows:
            lines.append("• SOXX 구성종목별 다중시간대 추세구조 점수 (5분 OHLC/V18 상대가중치 편입비중)")
            row_chunks = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                value = _safe_float(row.get("score"), None)
                weight = _safe_float(row.get("weight_pct"), 0.0)
                issuer_weight = _safe_float(row.get("issuer_weight_pct"), weight)
                multiplier = _safe_float(row.get("v18_multiplier"), 1.0)
                ticker = str(row.get("ticker") or "?")
                ticker_label = "SNDK(샌디스크)" if ticker == "SNDK" else ticker
                imputed_mark = "~" if bool(row.get("imputed")) else ""
                weight_label = f"{weight:.1f}%"
                if abs(multiplier - 1.0) > 1e-9:
                    weight_label += f"({issuer_weight:.1f}%×{multiplier:g})"
                row_chunks.append(
                    f"{imputed_mark}{ticker_label} {value:+.0f}({weight_label})"
                    if value is not None else f"{imputed_mark}{ticker_label} N/A({weight_label})"
                )
            for start in range(0, len(row_chunks), 5):
                lines.append("  - " + " | ".join(row_chunks[start:start+5]))
        macro_scores = details.get("macro_scores") if isinstance(details.get("macro_scores"), dict) else {}
        macro_rows = details.get("macro") if isinstance(details.get("macro"), dict) else {}
        macro_weights = details.get("macro_effective_weights")
        if not isinstance(macro_weights, dict):
            macro_weights = parameters.get("macro_weights") if isinstance(parameters.get("macro_weights"), dict) else {}
        macro_weight_multipliers = details.get("macro_weight_multipliers")
        if not isinstance(macro_weight_multipliers, dict):
            macro_weight_multipliers = {}
        if macro_scores:
            lines.append("• 거시 항목별 역방향 반영 점수 (~표시는 평균 대체)")
            for key in ("US10Y", "VIX", "DXY", "WTI"):
                if key in macro_scores:
                    normalized_value = _safe_float(macro_scores.get(key), None)
                    value = normalized_value * 100.0 if normalized_value is not None else None
                    weight = _safe_float(macro_weights.get(key), 0.0)
                    macro_row = macro_rows.get(key) if isinstance(macro_rows.get(key), dict) else {}
                    multiplier = _safe_float(macro_weight_multipliers.get(key), 1.0)
                    weight_label = f"{weight:.1f}%"
                    if abs(multiplier - 1.0) > 1e-9:
                        weight_label += f"/V18×{multiplier:g}"
                    marker = "~" if bool(macro_row.get("imputed")) else ""
                    lines.append(
                        f"  - {marker}{key}: {value:+.1f}점 ({weight_label})"
                        if value is not None else f"  - {marker}{key}: N/A ({weight_label})"
                    )
        macro_diagnostics = (
            details.get("data_diagnostics", {}).get("macro", {})
            if isinstance(details.get("data_diagnostics"), dict) else {}
        )
        raw_macro_rows = (
            macro_diagnostics.get("raw_rows")
            if isinstance(macro_diagnostics.get("raw_rows"), dict) else {}
        )
        scored_macro_rows = details.get("macro") if isinstance(details.get("macro"), dict) else {}
        source_health = details.get("source_health") if isinstance(details.get("source_health"), dict) else {}
        critical_macro_parts = []
        for key in ("US10Y", "VIX"):
            # Merge diagnostics first, then let the primary scoring row override it.
            item = dict(raw_macro_rows.get(key) or {})
            scored_item = scored_macro_rows.get(key)
            if isinstance(scored_item, dict):
                item.update({name: value for name, value in scored_item.items() if value is not None and value != ""})

            health_prefix = "kis_ief" if key == "US10Y" else "kis_vix"
            raw_value = _safe_float(item.get("last_value"), None)
            if raw_value is None:
                raw_value = _safe_float(source_health.get(f"{health_prefix}_last"), None)
            source = str(
                item.get("source")
                or source_health.get(f"{health_prefix}_source")
                or "출처 미확인"
            )
            frequency = str(
                item.get("source_frequency")
                or source_health.get(f"{health_prefix}_frequency")
                or "주기 미확인"
            )
            data_date = str(item.get("data_date") or "")
            age_sec = _safe_float(item.get("age_sec"), None)
            exchange = str(
                item.get("source_exchange")
                or source_health.get(f"{health_prefix}_exchange")
                or ""
            )
            if key == "US10Y":
                value_text = f"IEF ${raw_value:.2f}" if raw_value is not None else "IEF 값 없음"
            else:
                value_text = f"VIXY ${raw_value:.2f}" if raw_value is not None else "VIXY 값 없음"

            source_text = f"{source}/{frequency}"
            if exchange:
                source_text += f"/{exchange}"
            source_delay = _safe_float(item.get("source_delay_minutes"), 0.0)
            if source_delay > 0:
                source_text += f"/지연 {source_delay:.0f}분"
            if data_date:
                source_text += f"/{data_date}"
            if age_sec is not None:
                source_text += f"/경과 {age_sec / 3600.0:.1f}h"

            bars = _safe_float(
                item.get("five_minute_bars"),
                _safe_float(source_health.get(f"{health_prefix}_bars"), None),
            )
            required_bars = _safe_float(
                item.get("required_bars"),
                _safe_float(source_health.get(f"{health_prefix}_required_bars"), 49.0),
            )
            if bars is not None:
                source_text += f"/5분봉 {int(bars)}/{int(required_bars or 49)}"
            if item.get("scoring_ready") is True:
                source_text += "/점수 반영"
            elif item.get("imputed"):
                source_text += "/실제점수 제외·참고 평균 보정"
            elif bars is not None and required_bars is not None and bars < required_bars:
                source_text += "/추세 미완성·점수 제외"
            elif item:
                source_text += "/점수 미반영"

            critical_macro_parts.append(f"{key} {value_text} [{source_text}]")
            fallback_reason = str(item.get("fallback_reason") or "")
            if fallback_reason:
                lines.append(f"  - {key} 공급자/품질 진단: {fallback_reason[:240]}")
        if critical_macro_parts:
            lines.append("• 필수 거시 실제 원값·출처·봉 수: " + " | ".join(critical_macro_parts))

        reference = details.get("reference_macro") if isinstance(details.get("reference_macro"), dict) else {}
        nq = reference.get("NQ") if isinstance(reference.get("NQ"), dict) else {}
        if nq:
            lines.append(
                f"• 나스닥 선물 참고: 당일 { _safe_float(nq.get('day_change_pct'), 0.0):+.2f}% "
                f"/ 15분 { _safe_float(nq.get('change_15m_pct'), 0.0):+.2f}% "
                "(점수 가중치 중복 반영 없음)"
            )

    diagnostics = details.get("data_diagnostics") if isinstance(details.get("data_diagnostics"), dict) else {}
    component_diag = diagnostics.get("component") if isinstance(diagnostics.get("component"), dict) else {}
    macro_diag = diagnostics.get("macro") if isinstance(diagnostics.get("macro"), dict) else {}

    component_imputed_count = int(_safe_float(component_diag.get("imputed_count"), 0) or 0)
    component_mean = _safe_float(component_diag.get("imputed_mean_score"), None)
    if component_imputed_count:
        lines.append(
            f"• SOXX 누락값 평균 보정: {component_imputed_count}개 종목 "
            f"| 대체 평균 {component_mean:+.1f}점"
            f" | 실제 수집 비중 { _safe_float(component_diag.get('coverage_pct'), 0.0):.1f}%"
        )

    component_missing = component_diag.get("missing_details")
    if isinstance(component_missing, list) and component_missing:
        missing_parts = []
        for item in component_missing:
            if not isinstance(item, dict):
                continue
            ticker = str(item.get("ticker") or "?")
            reason_text = str(item.get("reason") or "원인 미확인")
            fetch_error = str(item.get("fetch_error") or "")
            part = f"{ticker}:{reason_text}"
            if fetch_error:
                part += f" / 수집오류={fetch_error[:90]}"
            missing_parts.append(part)
        if missing_parts:
            lines.append("• SOXX 데이터 진단: " + " | ".join(missing_parts))

    macro_imputed = macro_diag.get("imputed_keys")
    if isinstance(macro_imputed, list) and macro_imputed:
        macro_mean = _safe_float(macro_diag.get("imputed_mean_score"), None)
        macro_mean_text = f"{macro_mean:+.1f}점" if macro_mean is not None else "N/A"
        lines.append(
            f"• 거시 누락값 평균 보정: {', '.join(str(x) for x in macro_imputed)} "
            f"| 대체 평균 {macro_mean_text}"
        )

    macro_missing = macro_diag.get("missing_details")
    if isinstance(macro_missing, list) and macro_missing:
        macro_parts = []
        for item in macro_missing:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key") or "?")
            reason_text = str(item.get("reason") or "원인 미확인")
            fetch_error = str(item.get("fetch_error") or "")
            part = f"{key}:{reason_text}"
            if fetch_error:
                part += f" / 수집오류={fetch_error[:120]}"
            macro_parts.append(part)
        if macro_parts:
            lines.append("• 거시 데이터 진단: " + " | ".join(macro_parts))

    required_missing = macro_diag.get("required_missing")
    if isinstance(required_missing, list) and required_missing:
        lines.append(
            "• 필수 거시 데이터 실시간 기준 미충족: " + ", ".join(str(x) for x in required_missing)
        )

    fetch_errors = diagnostics.get("fetch_errors") if isinstance(diagnostics.get("fetch_errors"), dict) else {}
    reported_error_keys = {
        str(item.get("ticker") or "")
        for item in (component_missing if isinstance(component_missing, list) else [])
        if isinstance(item, dict)
    }
    reported_error_keys.update(
        str(item.get("key") or "")
        for item in (macro_missing if isinstance(macro_missing, list) else [])
        if isinstance(item, dict)
    )
    extra_errors = [
        (str(key), str(value))
        for key, value in fetch_errors.items()
        if str(key) not in reported_error_keys
    ]
    for key, error_text in extra_errors:
        label = "공식 SOXX 비중자료" if key == "SOXX_HOLDINGS" else key
        lines.append(f"• 추가 데이터 수집 오류: {label} — {error_text[:220]}")

    if status == "READY":
        age_text = (
            "최근 완료 데이터 기준"
            + (" / 개별 누락값은 평균 보정" if component_imputed_count or macro_imputed else "")
        )
    else:
        age_text = "필수 데이터 누락 — 참고점수만 표시, 방향 판정 유보"
    provisional_score = _safe_float(details.get("provisional_score"), None)
    if status != "READY" and provisional_score is not None:
        lines.append(
            f"• 참고 합산점수: {provisional_score:+.2f} "
            "(실제 구성종목 데이터 기준 미달로 방향 판정에 사용하지 않음)"
        )
    lines.append(f"• 데이터 기준: {age_text} | 근거: {str(result.get('reason') or '-')[:500]}")
    lines.append(
        "• 실제 주문: 정규장 외 감시 전용·주문 없음"
        if not regular else
        "• 실제 주문: /auto ON 및 리스크·중복주문 조건 통과 시에만 허용"
    )
    return "\n".join(lines)


def _market_regime_notify_direction_change(mode, result, now_kst=None):
    """Telegram state updates are 24/7; reversals require two fresh completed samples."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    if mode not in ("KOR", "USA") or str(result.get("status") or "").upper() != "READY":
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
    """Apply READY directions; USA NEUTRAL holds and opposite directions flip ETFs."""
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
        and status == "READY"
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

        if status != "READY":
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
    if status != "READY":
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
    runtime = KOR_MARKET_REGIME_RUNTIME
    now_ts = time.time()
    cached = runtime.get("snapshot")
    cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
    cached_period = str(runtime.get("snapshot_range_period") or "")
    if (
        not force and isinstance(cached, dict)
        and cached_period == range_period
        and now_ts - cached_at < 300.0
    ):
        return cached
    with KOR_MARKET_REGIME_FETCH_LOCK:
        cached = runtime.get("snapshot")
        cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
        cached_period = str(runtime.get("snapshot_range_period") or "")
        if (
            not force and isinstance(cached, dict)
            and cached_period == range_period
            and now_ts - cached_at < 300.0
        ):
            return cached
        snapshot = fetch_kor_bluechip_snapshots(
            now_ts=now_ts, max_workers=2, range_period=range_period
        )
        runtime["snapshot"] = snapshot
        runtime["fetched_at"] = now_ts
        runtime["snapshot_range_period"] = range_period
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
        provider_keys = _market_regime_provider_keys()
        snapshot = fetch_kor_us_market_snapshot(
            now_ts=now_ts, max_workers=3, provider_keys=provider_keys,
            kis_macro_snapshot_fetcher=_fetch_kis_usa_macro_etf_snapshots,
        )
        runtime["us_market_snapshot"] = snapshot
        runtime["us_market_fetched_at"] = now_ts
        return snapshot


def _market_regime_kor_result(now_kst, market):
    """Score KOR with live session inputs or latest completed data outside session."""
    state = _kor_vwap_state_load()
    history = state.get("flow_history") or []
    current_flow = history[-1] if len(history) >= 1 else None
    previous_flow = history[-2] if len(history) >= 2 else None

    local_clock = now_kst.time().replace(tzinfo=None)
    is_kor_regular = bool(
        now_kst.weekday() < 5
        and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
        and dtime(9, 0) <= local_clock < dtime(15, 30)
    )
    off_session = not is_kor_regular
    market = dict(market) if isinstance(market, dict) else {}
    market["off_session"] = off_session

    fx = _kor_vwap_fetch_usdkrw_state(force=False)
    fx = dict(fx) if isinstance(fx, dict) else {}
    fx.setdefault("points", list(state.get("fx_points") or []))
    if off_session:
        try:
            fx_points = fx.get("points") or state.get("fx_points") or []
            if fx_points:
                extended_fx = kor_vwap_analyze_usdkrw_series(
                    fx_points,
                    now_ts=time.time(),
                    max_age_sec=604800.0,
                )
                if extended_fx.get("status") == "READY":
                    fx = extended_fx
        except Exception as exc:
            log_event_keepalive(
                "KOR_DECISION_OFF_SESSION_FX_ERROR",
                f"⚠️ [DECISION ENGINE] KOR 장외 환율 재평가 오류 "
                f"| {type(exc).__name__}: {exc}",
                interval_sec=300,
            )

    range_period = "1d" if not off_session else "5d"
    bluechips = _market_regime_fetch_kor_bluechips(
        force=False, range_period=range_period
    )
    us_market = _market_regime_fetch_kor_us_context(force=False)
    bluechips = dict(bluechips) if isinstance(bluechips, dict) else {}
    bluechips["us_market"] = us_market if isinstance(us_market, dict) else {}

    now_ts = time.time()
    current_ts = _safe_float((current_flow or {}).get("timestamp"), 0.0)
    previous_ts = _safe_float((previous_flow or {}).get("timestamp"), 0.0)
    max_flow_age = 604800.0 if off_session else 180.0
    current_fresh = bool(
        isinstance(current_flow, dict)
        and current_flow.get("futures_ok")
        and current_flow.get("spot_ok")
        and current_ts > 0
        and 0.0 <= now_ts - current_ts <= max_flow_age
    )
    previous_ready = bool(
        isinstance(previous_flow, dict)
        and previous_ts > 0
        and previous_ts < current_ts
        and current_ts - previous_ts <= max_flow_age
        and now_ts - previous_ts <= max_flow_age
    )
    bluechip_components = (
        bluechips.get("components")
        if isinstance(bluechips, dict) and isinstance(bluechips.get("components"), dict)
        else {}
    )
    if not current_fresh or not previous_ready:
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
    # completed source sample is scored once, including the last completed close.
    flow_ts = int(_safe_float(current_flow.get("timestamp"), 0.0) or 0)
    fx_points = fx.get("points") or []
    fx_ts = (
        int(_safe_float(fx_points[-1].get("timestamp"), 0.0) or 0)
        if fx_points and isinstance(fx_points[-1], dict) else 0
    )
    samsung_ts = int(_safe_float((bluechip_components.get("SAMSUNG") or {}).get("timestamp"), 0.0) or 0)
    hynix_ts = int(_safe_float((bluechip_components.get("SK_HYNIX") or {}).get("timestamp"), 0.0) or 0)
    us_market = bluechips.get("us_market") if isinstance(bluechips.get("us_market"), dict) else {}
    us_keys = ":".join(
        f"{key}={int(_safe_float((us_market.get(key) or {}).get('timestamp'), 0.0) or 0) // 60}"
        for key in ("SOX", "SOXX", "NQ", "US10Y", "VIX")
    )
    bar_key = str(market.get("last_three_minute_bar_key") or market.get("last_bar_key") or "")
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


def _market_regime_fetch_usa_snapshot(force=False, allow_fetch=True, range_period="1d"):
    runtime = USA_MARKET_REGIME_RUNTIME
    now_ts = time.time()
    cached = runtime.get("snapshot")
    cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
    cached_period = str(runtime.get("snapshot_range_period") or "")
    # The 5d range is a history window, not a reason to cache the latest quote for 5 minutes.
    ttl = 55.0
    if not allow_fetch and isinstance(cached, dict):
        return cached
    if (
        not force and isinstance(cached, dict)
        and cached_period == range_period
        and now_ts - cached_at < ttl
    ):
        return cached
    with USA_MARKET_REGIME_FETCH_LOCK:
        cached = runtime.get("snapshot")
        cached_at = _safe_float(runtime.get("fetched_at"), 0.0)
        cached_period = str(runtime.get("snapshot_range_period") or "")
        if (
            not force and isinstance(cached, dict)
            and cached_period == range_period
            and now_ts - cached_at < ttl
        ):
            return cached
        provider_keys = _market_regime_provider_keys()
        snapshot = fetch_usa_market_regime_snapshot(
            now_ts=now_ts,
            max_workers=12,
            range_period=range_period,
            provider_keys=provider_keys,
            kis_snapshot_fetcher=_fetch_kis_usa_market_regime_snapshot,
        )
        runtime["snapshot"] = snapshot
        runtime["fetched_at"] = now_ts
        runtime["snapshot_range_period"] = range_period
        return snapshot


def _market_regime_usa_tick(now_kst=None, force_fetch=False, allow_fetch=True):
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_engine_window_active("USA", now_kst):
        return _market_regime_engine_window_wait_result("USA", now_kst)
    session = get_usa_session(now_kst)
    # Always keep the previous regular-session bars available during premarket
    # and early trading; 1d contains too few bars for many USA constituents.
    range_period = "5d"
    snapshot = _market_regime_fetch_usa_snapshot(
        force=force_fetch,
        allow_fetch=True,
        range_period=range_period,
    )
    snapshot = dict(snapshot) if isinstance(snapshot, dict) else {}
    snapshot["off_session"] = session != "REGULAR"
    components = snapshot.get("components") if isinstance(snapshot.get("components"), dict) else {}
    macro = snapshot.get("macro") if isinstance(snapshot.get("macro"), dict) else {}
    usa_parameters = getattr(DECISION_ENGINE, "usa_parameters", {}) or {}
    max_source_age = (
        180.0 if session == "REGULAR"
        else max(180.0, _safe_float(
            usa_parameters.get("off_session_intraday_max_age_sec"), 900.0
        ))
    )
    source_minutes = []
    reference = snapshot.get("reference") if isinstance(snapshot.get("reference"), dict) else {}
    for item in list(components.values()) + list(reference.values()) + list(macro.values()):
        if not isinstance(item, dict):
            continue
        frequency = str(item.get("source_frequency") or "1m").lower()
        if frequency in {"1d", "daily"}:
            continue
        delay_minutes = max(0.0, _safe_float(item.get("source_delay_minutes"), 0.0))
        allowed_age = max_source_age + delay_minutes * 60.0 + 120.0
        timestamp = _safe_float(item.get("timestamp"), 0.0)
        age_sec = _safe_float(item.get("age_sec"), 1e9)
        if timestamp > 0 and age_sec <= allowed_age:
            source_minutes.append(int(timestamp) // 60)
    source_minutes.sort()
    if source_minutes:
        # In premarket, many holdings have no fresh trade. Use the newest
        # completed source minute, not the median stale constituent timestamp.
        completed_bar_key = str(source_minutes[-1])
    else:
        completed_bar_key = "NO_DATA:" + now_kst.astimezone(
            ZoneInfo("America/New_York")
        ).strftime("%Y%m%d%H%M")
    result = DECISION_ENGINE.evaluate_minute(
        "USA", completed_bar_key, snapshot=snapshot
    )

    # Capture the preceding completed-sample direction before the execution
    # router stores the current result. This is diagnostic only; it does not
    # change the two-sample reversal rule or the regular-session order gate.
    _, _, session_date = _market_regime_local_clock("USA", now_kst)
    prior_market_state = _market_regime_market_state("USA", session_date) or {}
    previous_direction = str(
        prior_market_state.get("last_result_direction")
        or prior_market_state.get("last_direction")
        or "UNKNOWN"
    ).upper().strip()

    # Route first so the report can distinguish a hold, flip confirmation,
    # sell request, pending verification, and an AUTO-off observation signal.
    if session == "REGULAR":
        try:
            _market_regime_apply_direction("USA", result, now_kst=now_kst)
        except Exception as apply_exc:
            log_event_keepalive(
                "USA_MARKET_REGIME_APPLY_ERROR",
                f"⚠️ [USA DECISION ENGINE] 매매 방향 적용 오류 | {type(apply_exc).__name__}: {apply_exc}",
                interval_sec=60,
            )
    result["execution_context"] = _market_regime_usa_execution_context(
        result, now_kst, previous_direction=previous_direction
    )
    # State reporting and Telegram changes operate 24/7; order routing above
    # remains restricted to the USA regular session.
    _market_regime_publish_status("USA", result, now_kst=now_kst)
    return result


def usa_market_regime_thread():
    """Collect USA DAYMARKET candles, then run scoring during 16:00~08:00 KST."""
    log_to_file(
        "🇺🇸 [USA DECISION ENGINE] 실행 예약 시작 "
        f"| DAYMARKET 이력수집=10:00~17:00/18:00 KST "
        f"| 방향평가=16:00~익일 08:00 KST "
        f"| SOXX 구성종목 {len(MARKET_REGIME_SOXX_CONSTITUENTS)}개 "
        f"| 비중자료={MARKET_REGIME_SOXX_WEIGHTS_AS_OF} "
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
                    f"| 방향평가=16:00~익일 08:00 KST "
                    f"| 현재={now_kst:%H:%M:%S}"
                )
                last_window_active = window_active
            if not window_active:
                # DAYMARKET overlaps the KOR scoring window. Collect only:
                # no Decision Engine score, direction notification, or order.
                if get_usa_session(now_kst) == "DAY":
                    warmup_bucket = str(int(now_kst.timestamp() // 300.0))
                    if warmup_bucket != last_daymarket_warmup_bucket:
                        try:
                            kis_collector = globals().get(
                                "_fetch_kis_usa_market_regime_snapshot"
                            )
                            if not callable(kis_collector):
                                raise RuntimeError("KIS USA history collector unavailable")
                            raw = kis_collector(
                                now_ts=now_kst.timestamp(),
                                constituents=MARKET_REGIME_SOXX_CONSTITUENTS,
                            )
                            component_rows = (
                                raw.get("components", {})
                                if isinstance(raw, dict) else {}
                            )
                            ready_count = sum(
                                1 for item in component_rows.values()
                                if isinstance(item, dict)
                                and isinstance(item.get("trend"), dict)
                                and bool(item["trend"].get("ready"))
                            )
                            macro_rows = (
                                raw.get("macro", {})
                                if isinstance(raw, dict) else {}
                            )
                            ief_trend = (
                                (macro_rows.get("US10Y") or {}).get("trend") or {}
                            )
                            vixy_trend = (
                                (macro_rows.get("VIX") or {}).get("trend") or {}
                            )
                            log_to_file(
                                "📚 [USA DAYMARKET WARMUP] KIS 완료 5분봉 저장 "
                                f"| 준비 구성종목={ready_count}/{len(MARKET_REGIME_SOXX_CONSTITUENTS)} "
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
        "_market_regime_try_buy", "_market_regime_usa_strong_direction", "_market_regime_apply_direction",
        "_market_regime_fetch_kor_bluechips", "_market_regime_fetch_kor_us_context",
        "_market_regime_kor_result",
        "_market_regime_kor_tick", "_market_regime_provider_keys",
        "_market_regime_fetch_usa_snapshot",
        "_market_regime_usa_tick", "usa_market_regime_thread",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
