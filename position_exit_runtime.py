"""Held-position BOS exit manager extracted from server.py; installed with server globals."""
from __future__ import annotations

from server_runtime_binding import bind_server_function

def _fast_stochastic_process_live_exit(mode, ticker, bos_alert, now_kst):
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return False
    state = _fast_stochastic_trade_state_load()
    reconcile = _fast_stochastic_reconcile_pending(mode, state)
    if reconcile == "WAIT":
        return False

    position = state["positions"].get(mode)
    if not isinstance(position, dict):
        return False
    if str(position.get("ticker") or "").upper() != ticker:
        return False
    exit_requested_before = bool(position.get("exit_requested", False))
    exit_reason_before = str(position.get("exit_reason") or "")
    current_session_date = (
        now_kst.strftime("%Y%m%d") if mode == "KOR"
        else now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")
    )
    entry_session_date = str(position.get("session_date") or "")
    if entry_session_date and current_session_date != entry_session_date:
        position["exit_requested"] = True
        position["exit_reason"] = "OVERNIGHT_SAFETY_EXIT"
    elif mode == "KOR" and now_kst.time().replace(tzinfo=None) >= dtime(15, 15):
        position["exit_requested"] = True
        position["exit_reason"] = "EOD_15_15"
    elif mode == "USA":
        now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
        if now_ny.timetz().replace(tzinfo=None) >= dtime(15, 50):
            position["exit_requested"] = True
            position["exit_reason"] = "EOD_15_50"
    if (
        bos_alert and bool(bos_alert.get("event"))
        and not str(position.get("exit_reason") or "").startswith(("EOD_", "OVERNIGHT_"))
    ):
        bar_key = str(bos_alert.get("bar_key") or "")
        if bar_key and bar_key != str(state["last_exit_keys"].get(mode) or ""):
            state["last_exit_keys"][mode] = bar_key
            position["exit_requested"] = True
            position["exit_reason"] = str(bos_alert.get("reason") or "3M_BEARISH_BOS")
            position["exit_bar_key"] = bar_key

    if (
        bool(position.get("exit_requested", False))
        and (
            not exit_requested_before
            or str(position.get("exit_reason") or "") != exit_reason_before
        )
    ):
        state["positions"][mode] = position
        _fast_stochastic_trade_state_save()

    if not bool(position.get("exit_requested", False)):
        return False
    if is_observation_mode():
        log_event_keepalive(
            f"FAST_STOCH_EXIT_AUTO_OFF_{mode}_{ticker}",
            f"👁️ [BOS 실매도 보류] [{mode}] /auto OFF — 청산 요청을 보존하고 실제 주문은 하지 않습니다.",
            interval_sec=180,
        )
        return False
    if not is_regular_auto_trade_session(mode, "SELL", now_kst):
        log_event_keepalive(
            f"FAST_STOCH_EXIT_SESSION_BLOCK_{mode}_{ticker}",
            f"⏱️ [BOS 실매도 보류] [{mode}] 정규장 자동매도 허용시간까지 대기",
            interval_sec=180,
        )
        return False

    last_attempt = _safe_float(position.get("last_order_attempt_ts"), 0.0)
    if time.time() - last_attempt < 20.0:
        return False
    holdings = _fast_stochastic_market_holdings(mode)
    if holdings is None:
        log_event_keepalive(
            f"FAST_STOCH_EXIT_BALANCE_BLOCK_{mode}_{ticker}",
            f"🛡️ [BOS 실매도 보류] [{mode}] KIS 잔고 확인 실패",
            interval_sec=60,
        )
        return False
    qty = _fast_stochastic_holding_qty(mode, holdings, ticker)
    if qty <= 0:
        state["positions"][mode] = None
        state["pending_orders"][mode] = None
        _fast_stochastic_trade_state_save()
        return True

    manual_state = _manual_position_get_state()
    manual_tickers = {
        str(key).upper().strip()
        for key in ((manual_state or {}).get("positions") or {})
    }
    protected_tickers = {
        str(item).upper().strip()
        for item in (MANUAL_PROTECTED_TICKERS or [])
    }
    if ticker in manual_tickers or ticker in protected_tickers:
        log_event_keepalive(
            f"FAST_STOCH_MANUAL_EXIT_BLOCK_{mode}_{ticker}",
            f"🔐 [BOS 실매도 차단] {ticker}는 수동 보호 대상",
            interval_sec=300,
        )
        return False

    state["pending_orders"][mode] = {
        "side": "SELL", "ticker": ticker, "before_qty": qty,
        "action": str(position.get("exit_reason") or "BOS_EXIT"), "created_at": time.time(),
    }
    position["last_order_attempt_ts"] = time.time()
    state["positions"][mode] = position
    _fast_stochastic_trade_state_save()

    try:
        if mode == "USA":
            bid, ask = fetch_usa_bid_ask(ticker)
            if not bid or float(bid) <= 0:
                state["pending_orders"][mode] = None
                _fast_stochastic_trade_state_save()
                return False
            execute_order(
                ticker, "SELL", qty, order_price=float(bid),
                mode="USA", is_manual=False, single_attempt=True,
                is_market_close=str(position.get("exit_reason") or "").startswith(("EOD_", "OVERNIGHT_")),
            )
        else:
            execute_order(
                ticker, "SELL", qty, mode="KOR", is_manual=False,
                is_market_close=str(position.get("exit_reason") or "").startswith(("EOD_", "OVERNIGHT_")),
            )
        order = get_current_order_result() or {}
    except Exception as exc:
        order = {"status": "SUBMISSION_UNKNOWN", "reason": f"{type(exc).__name__}: {exc}"}

    after_holdings = _fast_stochastic_market_holdings(mode)
    if after_holdings is None:
        state["pending_orders"][mode]["order_no"] = str(order.get("order_no") or "")
        _fast_stochastic_trade_state_save()
        send_telegram_message(
            f"🟡 [BOS 매도 주문 확인 대기] [{mode}] {ticker}\n"
            "• 주문 응답 후 잔고 확인 실패 — 중복 매도 금지"
        )
        return False

    remaining = _fast_stochastic_holding_qty(mode, after_holdings, ticker)
    if remaining < qty:
        state["pending_orders"][mode] = None
        if remaining <= 0:
            state["positions"][mode] = None
            _fast_stochastic_trade_state_save()
            send_telegram_message(
                f"✅ [BOS 실제 매도 체결 확인] [{mode}] {ticker}\n"
                f"• 매도 확인 수량: {qty:,}주\n"
                f"• 사유: {position.get('exit_reason') or '완료 3분봉 Bearish BOS'}"
            )
            return True
        position["qty"] = remaining
        position["exit_requested"] = True
        state["positions"][mode] = position
        _fast_stochastic_trade_state_save()
        send_telegram_message(
            f"🟠 [BOS 부분 매도 확인] [{mode}] {ticker}\n"
            f"• 잔여 수량: {remaining:,}주 — 잔여분 청산 재확인"
        )
        return False

    status = str(order.get("status") or "").upper()
    if (
        status in ("PENDING", "PARTIAL", "FILLED", "SUBMISSION_UNKNOWN", "PENDING_CANCEL_UNCERTAIN")
        or str(order.get("order_no") or "").strip()
    ):
        state["pending_orders"][mode]["order_no"] = str(order.get("order_no") or "")
        _fast_stochastic_trade_state_save()
        send_telegram_message(
            f"🟡 [BOS 매도 주문 체결 대기] [{mode}] {ticker}\n"
            f"• 주문상태: {status or 'UNKNOWN'} | 잔고 확인 전 재주문 금지"
        )
        return False

    state["pending_orders"][mode] = None
    _fast_stochastic_trade_state_save()
    log_event_keepalive(
        f"FAST_STOCH_EXIT_RETRY_{mode}_{ticker}",
        f"⚠️ [BOS 매도 미확인] [{mode}] {ticker} 잔고 {remaining:,}주 — "
        "다음 3분봉 주기에서 재시도",
        interval_sec=20,
    )
    return False


def install_position_exit_runtime(namespace):
    return {"_fast_stochastic_process_live_exit": bind_server_function(_fast_stochastic_process_live_exit, namespace)}
