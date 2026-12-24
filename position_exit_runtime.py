"""Decision Engine strategy/risk exits; worksheet CLOSE liquidation is managed separately."""
from __future__ import annotations

from server_runtime_binding import bind_server_function


def _decision_engine_clear_retired_usa_vertex_exit(mode, position):
    """Discard an unsent USA exit latch created by the retired Vertex strategy.

    USA direction/exits are now owned by STR V1.1. A Vertex exit persisted while
    AUTO was OFF is historical intent, not a fresh STR reversal, and must never
    be replayed merely because the operator later enables AUTO.
    """
    mode = str(mode or "").upper().strip()
    if mode != "USA" or not isinstance(position, dict):
        return False
    if not bool(position.get("exit_requested")):
        return False
    reason = str(position.get("exit_reason") or "").upper().strip()
    if not reason.startswith("USA_VERTEX_DETECTION:"):
        return False
    position["exit_requested"] = False
    position["exit_reason"] = ""
    position.pop("exit_source", None)
    position["last_order_attempt_ts"] = 0.0
    return True


def _decision_engine_exit_reason_for_request(mode, existing_reason, requested_reason):
    """Keep a latched KOR/USA flash-crash reason so later exits retain aggressive pricing."""
    mode = str(mode or "").upper().strip()
    existing = str(existing_reason or "").strip()
    requested = str(requested_reason or "").strip()
    if (
        (mode == "KOR" and existing.startswith("KOR_FLASH_CRASH:"))
        or (mode == "USA" and existing.startswith("USA_FLASH_CRASH:"))
    ):
        return existing, True
    return requested or existing, False


def _kor_flash_crash_aggressive_limit_price(reference_price):
    """One 5-won tick below a live KRX ETF reference."""
    try:
        price = float(reference_price)
    except (TypeError, ValueError, OverflowError):
        return None
    if not (price > 0 and price < float("inf")):
        return None
    # KRX ETF quotations use a 5-won tick; do not apply common-stock bands.
    tick = 5
    limit_price = int(round(price)) - tick
    return limit_price if limit_price > 0 else None


def _usa_flash_crash_aggressive_limit_price(reference_price):
    """One US ETF tick below the live best bid for SOXL-class ETFs."""
    try:
        price = float(reference_price)
    except (TypeError, ValueError, OverflowError):
        return None
    if not (price >= 1.0 and price < float("inf")):
        # The KIS overseas ETF order bridge formats limit prices to two decimals.
        # Fail closed below USD 1 rather than pretending to submit a 0.0001 tick.
        return None
    limit_price = round(price - 0.01, 2)
    return limit_price if limit_price > 0 else None


def _decision_engine_process_exit(mode, ticker, reason, now_kst):
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return False
    state = _decision_engine_trade_state_load()
    reconcile = _decision_engine_reconcile_pending(mode, state)
    if reconcile == "WAIT":
        return False

    position = state["positions"].get(mode)
    if not isinstance(position, dict):
        return False
    if str(position.get("ticker") or "").upper() != ticker:
        return False

    # USA Vertex Detection was retired in favor of STR V1.1. Do not replay an
    # old Vertex SELL latch when AUTO is re-enabled after an observation period.
    if _decision_engine_clear_retired_usa_vertex_exit(mode, position):
        state["positions"][mode] = position
        _decision_engine_trade_state_save()
        log_event_keepalive(
            f"DECISION_EXIT_RETIRED_STRATEGY_CLEARED_{mode}_{ticker}",
            f"🛡️ [{mode}] 폐기된 Vertex 매도 요청 제거 | {ticker} "
            "| 과거 신호 재실행 금지 — 새 STR V1.1 완료봉 반전 신호 대기",
            interval_sec=300,
        )
        return False

    exit_requested_before = bool(position.get("exit_requested", False))
    exit_reason_before = str(position.get("exit_reason") or "")

    # KOR and USA positions are both allowed to cross session and calendar-date
    # boundaries. Clear only obsolete scheduled-close requests persisted by
    # older releases; confirmed strategy and genuine risk exits remain active.
    saved_reason = str(position.get("exit_reason") or "").upper().strip()
    if saved_reason.startswith(("EOD_", "OVERNIGHT_")):
        position["exit_requested"] = False
        position["exit_reason"] = ""
        position.pop("exit_source", None)
        state["positions"][mode] = position
        _decision_engine_trade_state_save()

    # Ignore stale scheduled-close reasons passed by a legacy caller after upgrade.
    if str(reason or "").upper().startswith(("EOD_", "OVERNIGHT_")):
        reason = ""
    _existing_exit_reason = str(position.get("exit_reason") or "")
    if reason and not _existing_exit_reason.startswith(("EOD_", "OVERNIGHT_")):
        position["exit_requested"] = True
        # A confirmed flash-crash exit keeps its aggressive one-tick price path;
        # a simultaneous ordinary direction flip must not downgrade it to market.
        selected_reason, flash_crash_reason_preserved = (
            _decision_engine_exit_reason_for_request(
                mode, _existing_exit_reason, reason
            )
        )
        position["exit_reason"] = selected_reason
        if not flash_crash_reason_preserved:
            position["exit_source"] = "DECISION_ENGINE"

    if (
        bool(position.get("exit_requested", False))
        and (
            not exit_requested_before
            or str(position.get("exit_reason") or "") != exit_reason_before
        )
    ):
        state["positions"][mode] = position
        _decision_engine_trade_state_save()

    if not bool(position.get("exit_requested", False)):
        return False
    if not is_regular_auto_trade_session(mode, "SELL", now_kst):
        log_event_keepalive(
            f"DECISION_EXIT_SESSION_BLOCK_{mode}_{ticker}",
            f"⏱️ [추세 청산 보류] [{mode}] 정규장 자동매도 허용시간까지 대기",
            interval_sec=180,
        )
        return False

    last_attempt = _safe_float(position.get("last_order_attempt_ts"), 0.0)
    if time.time() - last_attempt < 20.0:
        return False
    holdings = _decision_engine_market_holdings(mode)
    if holdings is None:
        log_event_keepalive(
            f"DECISION_EXIT_BALANCE_BLOCK_{mode}_{ticker}",
            f"🛡️ [추세 청산 보류] [{mode}] KIS 잔고 확인 실패",
            interval_sec=60,
        )
        return False
    qty = _decision_engine_holding_qty(mode, holdings, ticker)
    if qty <= 0:
        state["positions"][mode] = None
        state["pending_orders"][mode] = None
        _decision_engine_trade_state_save()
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
    if (ticker in manual_tickers or ticker in protected_tickers) and not bool(position.get("account_adopted")):
        log_event_keepalive(
            f"DECISION_MANUAL_EXIT_BLOCK_{mode}_{ticker}",
            f"🔐 [추세 청산 차단] {ticker}는 수동 보호 대상",
            interval_sec=300,
        )
        return False

    exit_reason = str(position.get("exit_reason") or "DECISION_ENGINE_EXIT")
    kor_flash_crash_limit_price = None
    usa_flash_crash_limit_price = None
    if mode == "USA" and exit_reason.startswith("USA_FLASH_CRASH:"):
        best_bid, _best_ask = fetch_usa_bid_ask(ticker)
        reference_price = float(best_bid or 0.0)
        reference_source = "BEST_BID"
        if reference_price <= 0:
            reference_price = float(fetch_current_price(ticker, mode="USA") or 0.0)
            reference_source = "LAST_PRICE_FALLBACK"
        usa_flash_crash_limit_price = _usa_flash_crash_aggressive_limit_price(
            reference_price
        )
        if usa_flash_crash_limit_price is None:
            log_event_keepalive(
                f"USA_FLASH_CRASH_QUOTE_WAIT_{ticker}",
                f"🛡️ [USA 급락 매도 대기] {ticker} 실시간 호가/현재가 확인 불가 "
                "— 가격 없는 매도 주문은 제출하지 않습니다",
                interval_sec=15,
            )
            return False
        log_to_file(
            f"🔴 [USA FLASH CRASH SELL] {ticker} "
            f"| 기준={reference_source} ${reference_price:.2f} "
            f"| 공격적 지정가=${usa_flash_crash_limit_price:.2f} "
            "| US ETF 1틱 아래"
        )
    if mode == "KOR" and exit_reason.startswith("KOR_FLASH_CRASH:"):
        best_bid, _best_ask = fetch_kor_bid_ask(ticker)
        reference_price = float(best_bid or 0.0)
        reference_source = "BEST_BID"
        if reference_price <= 0:
            reference_price = float(fetch_current_price(ticker, mode="KOR") or 0.0)
            reference_source = "LAST_PRICE_FALLBACK"
        kor_flash_crash_limit_price = _kor_flash_crash_aggressive_limit_price(
            reference_price
        )
        if kor_flash_crash_limit_price is None:
            log_event_keepalive(
                f"KOR_FLASH_CRASH_QUOTE_WAIT_{ticker}",
                f"🛡️ [KOR 급락 매도 대기] {ticker} 실시간 호가/현재가 확인 불가 "
                "— 가격 없는 매도 주문은 제출하지 않습니다",
                interval_sec=15,
            )
            return False
        log_to_file(
            f"🔴 [KOR FLASH CRASH SELL] {ticker} "
            f"| 기준={reference_source} ₩{reference_price:,.0f} "
            f"| 공격적 지정가=₩{kor_flash_crash_limit_price:,} "
            "| ETF 1틱 아래"
        )

    state["pending_orders"][mode] = {
        "side": "SELL",
        "ticker": ticker,
        "before_qty": qty,
        "requested_qty": qty,
        "order_no": "",
        "order_orgno": "",
        "status": "SUBMITTING",
        "filled_qty": 0.0,
        "action": exit_reason,
        "created_at": time.time(),
    }
    position["last_order_attempt_ts"] = time.time()
    state["positions"][mode] = position
    _decision_engine_trade_state_save()

    try:
        if mode == "USA":
            if usa_flash_crash_limit_price is not None:
                # Flash-crash exits intentionally require a live Bid1 so the
                # one-tick-aggressive limit is grounded in a verified quote.
                usa_sell_price = float(usa_flash_crash_limit_price)
                sell_price_source = "FLASH_CRASH_BID1_MINUS_TICK"
            else:
                # Ordinary strategy exits must not silently stop just because
                # PREMARKET/DAY Bid1 is absent. Prefer Bid1, then fall back to
                # the latest KIS Last price, matching the common order route.
                try:
                    best_bid, _best_ask = fetch_usa_bid_ask(ticker)
                    best_bid_value = float(best_bid or 0.0)
                except Exception:
                    best_bid_value = 0.0
                if best_bid_value > 0.0:
                    usa_sell_price = best_bid_value
                    sell_price_source = "BID1"
                else:
                    try:
                        latest_price = float(
                            fetch_current_price(ticker, mode="USA") or 0.0
                        )
                    except (TypeError, ValueError, OverflowError):
                        latest_price = 0.0
                    if latest_price <= 0.0:
                        state["pending_orders"][mode] = None
                        _decision_engine_trade_state_save()
                        log_event_keepalive(
                            f"DECISION_EXIT_QUOTE_WAIT_{mode}_{ticker}",
                            f"⏳ [추세 청산 보류] [{mode}] {ticker} Bid1 및 현재가 모두 확인 불가 "
                            "— 유효한 매도 가격 확인 후 재시도",
                            interval_sec=30,
                        )
                        return False
                    usa_sell_price = latest_price
                    sell_price_source = "LAST_FALLBACK"
                log_to_file(
                    f"📤 [DECISION EXIT PRICE] [{mode}] {ticker} "
                    f"| source={sell_price_source} | limit=${usa_sell_price:.2f}"
                )
            execute_order(
                ticker, "SELL", qty, order_price=float(usa_sell_price),
                mode="USA", is_manual=False,
                is_market_close=str(position.get("exit_reason") or "").startswith(("EOD_", "OVERNIGHT_")),
            )
        else:
            execute_order(
                ticker, "SELL", qty,
                order_price=kor_flash_crash_limit_price,
                mode="KOR", is_manual=False,
                is_market_close=str(position.get("exit_reason") or "").startswith(("EOD_", "OVERNIGHT_")),
            )
        order = get_current_order_result() or {}
    except Exception as exc:
        order = {"status": "SUBMISSION_UNKNOWN", "reason": f"{type(exc).__name__}: {exc}"}

    # Persist the broker identifiers immediately so a later Decision Engine
    # cycle can reconcile this exact SELL instead of waiting forever on a latch.
    pending_record = (state.get("pending_orders") or {}).get(mode)
    if isinstance(pending_record, dict):
        pending_record.update({
            "order_no": str(order.get("order_no") or "").strip(),
            "order_orgno": str(order.get("order_orgno") or order.get("ord_gno_brno") or "").strip(),
            "status": str(order.get("status") or "UNKNOWN").upper(),
            "filled_qty": max(0.0, float(order.get("filled_qty", 0) or 0)),
            "cancel_confirmed": bool(order.get("cancel_confirmed", False)),
            "fully_filled": bool(order.get("fully_filled", False)),
        })
        state["pending_orders"][mode] = pending_record
        _decision_engine_trade_state_save()

    after_holdings = _decision_engine_market_holdings(mode)
    if (
        str(order.get("status") or "").upper() == "BLOCKED"
        and "AUTO_OFF" in str(order.get("reason") or "").upper()
    ):
        # Keep the exit request and verified account snapshot, but never leave
        # a fake pending broker order when AUTO OFF prevented submission.
        state["pending_orders"][mode] = None
        position["last_order_attempt_ts"] = 0.0
        state["positions"][mode] = position
        _decision_engine_trade_state_save()
        log_event_keepalive(
            f"DECISION_EXIT_AUTO_OFF_{mode}_{ticker}",
            f"🟡 [추세 청산 신호 유지] [{mode}] {ticker} | "
            "AUTO OFF — KIS 주문만 미전송, 방향·잔고·수동보호 확인은 정상 수행",
            interval_sec=180,
        )
        return False

    if after_holdings is None:
        _decision_engine_trade_state_save()
        send_telegram_message(
            f"🟡 [추세 반전 매도 주문 확인 대기] [{mode}] {ticker}\n"
            "• 주문 응답 후 잔고 확인 실패 — 중복 매도 금지"
        )
        return False

    status = str(order.get("status") or "").upper()
    order_no = str(order.get("order_no") or "").strip()
    if (
        status in ("PENDING", "PARTIAL", "FILLED", "CANCELLED", "SUBMISSION_UNKNOWN", "PENDING_CANCEL_UNCERTAIN")
        or bool(order_no)
    ):
        pending_record = (state.get("pending_orders") or {}).get(mode)
        if isinstance(pending_record, dict):
            pending_record.update({
                "order_no": order_no or str(pending_record.get("order_no") or ""),
                "order_orgno": str(order.get("order_orgno") or order.get("ord_gno_brno") or pending_record.get("order_orgno") or ""),
                "status": status or "UNKNOWN",
                "filled_qty": max(0.0, float(order.get("filled_qty", 0) or 0)),
            })
            state["pending_orders"][mode] = pending_record
            _decision_engine_trade_state_save()
        send_telegram_message(
            f"🟡 [추세 매도 체결 대기] [{mode}] {ticker}\n"
            f"• 주문상태: {status or 'UNKNOWN'} | 주문번호: {order_no or '확인 대기'}\n"
            "• 동일 주문의 KIS 취소·체결 및 주문 이후 잔고 확인 전에는 새 매도를 보내지 않습니다."
        )
        return False

    remaining = _decision_engine_holding_qty(mode, after_holdings, ticker)
    if remaining < qty:
        state["pending_orders"][mode] = None
        if remaining <= 0:
            state["positions"][mode] = None
            _decision_engine_trade_state_save()
            send_telegram_message(
                f"✅ [추세 반전 실제 매도 체결 확인] [{mode}] {ticker}\n"
                f"• 매도 확인 수량: {qty:,}주\n"
                f"• 사유: {position.get('exit_reason') or 'Decision Engine 추세 반전'}"
            )
            return True
        position["qty"] = remaining
        position["exit_requested"] = True
        state["positions"][mode] = position
        _decision_engine_trade_state_save()
        send_telegram_message(
            f"🟠 [추세 반전 부분 매도 확인] [{mode}] {ticker}\n"
            f"• 잔여 수량: {remaining:,}주 — 잔여분 청산 재확인"
        )
        return False

    state["pending_orders"][mode] = None
    _decision_engine_trade_state_save()
    order_reason = str(
        order.get("reason") or order.get("error") or order.get("message") or "-"
    ).strip()
    order_status_text = status or "UNKNOWN"
    log_to_file(
        f"⚠️ [DECISION EXIT ORDER NOT CONFIRMED] [{mode}] {ticker} "
        f"| status={order_status_text} | reason={order_reason[:180]} "
        f"| order_no={str(order.get('order_no') or '-')}"
        f" | remaining={remaining:,}"
    )
    log_event_keepalive(
        f"DECISION_EXIT_RETRY_{mode}_{ticker}",
        f"⚠️ [추세 매도 미확인] [{mode}] {ticker} 잔고 {remaining:,}주 "
        f"| 주문상태={order_status_text} | 사유={order_reason[:100]} "
        "— 다음 Decision Engine 주기에서 재확인",
        interval_sec=20,
    )
    return False



def _decision_engine_clear_stale_sell_pending(mode, ticker, state, actual_qty):
    """Clear only an operator-confirmed stale USA SOXL SELL latch; preserve the live position."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    if mode != "USA" or ticker != "SOXL" or not isinstance(state, dict):
        return "UNSUPPORTED"
    pending_orders = state.get("pending_orders")
    positions = state.get("positions")
    if not isinstance(pending_orders, dict) or not isinstance(positions, dict):
        return "INVALID_STATE"
    pending = pending_orders.get("USA")
    position = positions.get("USA")
    if not isinstance(pending, dict):
        return "NO_PENDING"
    if str(pending.get("side") or "").upper() != "SELL":
        return "NOT_SELL"
    if str(pending.get("ticker") or "").upper() != "SOXL":
        return "TICKER_MISMATCH"
    if not isinstance(position, dict) or str(position.get("ticker") or "").upper() != "SOXL":
        return "POSITION_MISMATCH"
    try:
        qty = int(actual_qty)
    except (TypeError, ValueError, OverflowError):
        return "INVALID_BALANCE"
    if qty <= 0:
        return "NO_HOLDING"
    pending_orders["USA"] = None
    position["qty"] = qty
    position["exit_requested"] = False
    position["exit_reason"] = ""
    position.pop("exit_source", None)
    position["last_order_attempt_ts"] = 0.0
    positions["USA"] = position
    state["pending_orders"] = pending_orders
    state["positions"] = positions
    return "CLEARED"


def install_position_exit_runtime(namespace):
    return {
        "_kor_flash_crash_aggressive_limit_price": _kor_flash_crash_aggressive_limit_price,
        "_usa_flash_crash_aggressive_limit_price": _usa_flash_crash_aggressive_limit_price,
        "_decision_engine_exit_reason_for_request": _decision_engine_exit_reason_for_request,
        "_decision_engine_clear_retired_usa_vertex_exit": bind_server_function(
            _decision_engine_clear_retired_usa_vertex_exit, namespace
        ),
        "_decision_engine_process_exit": bind_server_function(_decision_engine_process_exit, namespace),
        "_decision_engine_clear_stale_sell_pending": _decision_engine_clear_stale_sell_pending,
    }
