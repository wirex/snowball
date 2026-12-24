"""SnowBall runtime extracted from server.py; shared globals preserve existing behavior."""
from __future__ import annotations

VERSION = "12.25.01"

from server_runtime_binding import bind_server_function

def _range_guard_blocks_non_guard_sell(side, ticker, is_range_guard=False):
    side = str(side or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    if side == "SELL" and ticker in RANGE_GUARD_PENDING_TICKERS and not is_range_guard:
        return True
    return False

def _manual_position_default_state():
    return {"version": 1, "updated_at": "", "positions": {}}

def _manual_position_load_state():
    with MANUAL_POSITION_STATE_LOCK:
        try:
            if not os.path.exists(MANUAL_POSITION_STATE_PATH):
                return _manual_position_default_state()
            state = read_json_state_file(MANUAL_POSITION_STATE_PATH)
            if not isinstance(state, dict):
                return _manual_position_default_state()
            if not isinstance(state.get("positions"), dict):
                state["positions"] = {}
            state.setdefault("version", 1)
            state.setdefault("updated_at", "")
            return state
        except Exception as exc:
            log_to_file(
                f"⚠️ [MANUAL POSITION] 상태 파일 읽기 실패: "
                f"{type(exc).__name__}: {exc}"
            )
            return _manual_position_default_state()

def _manual_position_save_state(state):
    if not isinstance(state, dict):
        return False
    with MANUAL_POSITION_STATE_LOCK:
        try:
            state["version"] = 1
            state["updated_at"] = datetime.now(
                ZoneInfo("Asia/Seoul")
            ).isoformat(timespec="seconds")
            write_json_state_file_atomic(
                MANUAL_POSITION_STATE_PATH,
                state,
                ensure_ascii=False,
                indent=2,
                fsync=True,
            )
            LIVE_CONFIG["_MANUAL_POSITION_STATE"] = state
            return True
        except Exception as exc:
            log_to_file(
                f"⚠️ [MANUAL POSITION] 상태 파일 저장 실패: "
                f"{type(exc).__name__}: {exc}"
            )
            return False

def _manual_position_get_state():
    state = LIVE_CONFIG.get("_MANUAL_POSITION_STATE")
    if not isinstance(state, dict) or not isinstance(state.get("positions"), dict):
        state = _manual_position_load_state()
        LIVE_CONFIG["_MANUAL_POSITION_STATE"] = state
    return state

def _manual_position_session(mode):
    mode = str(mode or "").upper().strip()
    now_kst = _as_kst_datetime()
    if mode == "USA":
        is_open, _reason = is_trading_day(mode="USA")
        session = get_usa_session(now_kst)
        return bool(is_open and session in ("DAY", "PREMARKET", "REGULAR", "AFTER", "GAP")), session
    if mode == "KOR":
        is_open, _reason = is_trading_day(mode="KOR")
        hm = now_kst.hour * 100 + now_kst.minute
        active = bool(is_open and 900 <= hm < 1520)
        return active, "REGULAR" if active else "CLOSED"
    return False, "CLOSED"

def _manual_position_remove(state, ticker):
    ticker = str(ticker or "").upper().strip()
    positions = state.setdefault("positions", {})
    existed = positions.pop(ticker, None) is not None
    if existed:
        MANUAL_PROTECTED_TICKERS.discard(ticker)
        _manual_position_save_state(state)
        send_telegram_message(
            f"✅ [MANUAL POSITION] {ticker} 보유수량 0주 확인 — 자동 손절/익절 감시 종료",
            apply_direction_light=False,
        )
    return existed

def _range_guard_default_state():
    return {
        "version": 1,
        "active": False,
        "mode": "USA",
        "low": None,
        "high": None,
        "tickers": [],
        "exchanges": {},
        "pending_orders": {},
        "retry_after": {},
        "activated_at": "",
        "updated_at": "",
    }

def _range_guard_load_state():
    with RANGE_GUARD_STATE_LOCK:
        try:
            if not os.path.exists(RANGE_GUARD_STATE_PATH):
                return _range_guard_default_state()
            state = read_json_state_file(RANGE_GUARD_STATE_PATH)
            if not isinstance(state, dict):
                return _range_guard_default_state()
            state.setdefault("version", 1)
            state.setdefault("mode", "USA")
            state.setdefault("low", None)
            state.setdefault("high", None)
            state.setdefault("tickers", [])
            state.setdefault("exchanges", {})
            state.setdefault("pending_orders", {})
            state.setdefault("retry_after", {})
            state.setdefault("activated_at", "")
            state.setdefault("updated_at", "")
            if not isinstance(state.get("tickers"), list):
                state["tickers"] = []
            if not isinstance(state.get("exchanges"), dict):
                state["exchanges"] = {}
            if not isinstance(state.get("pending_orders"), dict):
                state["pending_orders"] = {}
            if not isinstance(state.get("retry_after"), dict):
                state["retry_after"] = {}
            state["tickers"] = sorted({
                str(ticker).upper().strip()
                for ticker in state["tickers"]
                if str(ticker or "").strip()
            })
            return state
        except Exception as exc:
            log_to_file(
                f"⚠️ [USA RANGE GUARD] 상태 파일 읽기 실패: "
                f"{type(exc).__name__}: {exc}"
            )
            return _range_guard_default_state()

def _range_guard_save_state(state):
    if not isinstance(state, dict):
        return False
    with RANGE_GUARD_STATE_LOCK:
        try:
            state["version"] = 1
            state["updated_at"] = datetime.now(
                ZoneInfo("Asia/Seoul")
            ).isoformat(timespec="seconds")
            write_json_state_file_atomic(
                RANGE_GUARD_STATE_PATH,
                state,
                ensure_ascii=False,
                indent=2,
                fsync=True,
            )
            LIVE_CONFIG["_RANGE_GUARD_STATE"] = state
            return True
        except Exception as exc:
            log_to_file(
                f"⚠️ [USA RANGE GUARD] 상태 파일 저장 실패: "
                f"{type(exc).__name__}: {exc}"
            )
            return False

def _range_guard_get_state():
    state = LIVE_CONFIG.get("_RANGE_GUARD_STATE")
    if not isinstance(state, dict) or not isinstance(state.get("tickers"), list):
        state = _range_guard_load_state()
        LIVE_CONFIG["_RANGE_GUARD_STATE"] = state
    return state

def _range_guard_remove_ticker(ticker, reason=""):
    ticker = str(ticker or "").upper().strip()
    if not ticker:
        return
    state = _range_guard_get_state()
    with RANGE_GUARD_STATE_LOCK:
        state["tickers"] = [
            item for item in (state.get("tickers") or [])
            if str(item).upper().strip() != ticker
        ]
        (state.get("pending_orders") or {}).pop(ticker, None)
        (state.get("retry_after") or {}).pop(ticker, None)
        if not state["tickers"]:
            state["active"] = False
        _range_guard_save_state(state)
    RANGE_GUARD_PENDING_TICKERS.discard(ticker)
    if ticker in MANUAL_PROTECTED_TICKERS:
        try:
            _manual_position_remove(_manual_position_get_state(), ticker)
        except Exception as exc:
            log_to_file(
                f"⚠️ [USA RANGE GUARD] {ticker} 수동보호 상태 정리 실패: {exc}"
            )
    if reason:
        log_to_file(f"✅ [USA RANGE GUARD] {ticker} 감시 해제 | {reason}")

def range_guard_thread():
    """Persistent USA price-range monitor; KIS access is available only while AUTO ON.

    Only holdings captured when /rg <low> <high> is entered are monitored.
    """
    state = _range_guard_load_state()
    LIVE_CONFIG["_RANGE_GUARD_STATE"] = state
    LIVE_CONFIG["_USA_TICKER_EXCHANGE_MAP"] = dict(state.get("exchanges") or {})
    RANGE_GUARD_PENDING_TICKERS.clear()
    RANGE_GUARD_PENDING_TICKERS.update(
        str(ticker).upper().strip()
        for ticker in (state.get("pending_orders") or {})
    )
    log_to_file(
        f"🛡️ [USA RANGE GUARD] thread started | active={bool(state.get('active', False))} "
        f"| tickers={','.join(state.get('tickers') or [])}"
    )
    last_balance_refresh = 0.0

    while True:
        try:
            if is_observation_mode():
                time.sleep(5.0)
                continue

            state = _range_guard_get_state()
            with RANGE_GUARD_STATE_LOCK:
                active = bool(state.get("active", False))
                low = float(state.get("low") or 0)
                high = float(state.get("high") or 0)
                tickers = list(state.get("tickers") or [])
                pending_orders = dict(state.get("pending_orders") or {})
                retry_after = dict(state.get("retry_after") or {})

            if not active and not pending_orders:
                time.sleep(3.0)
                continue
            if not (low > 0 and high > low and low != float("inf") and high != float("inf")):
                log_to_file("❌ [USA RANGE GUARD] 저장된 가격 범위가 유효하지 않아 감시를 중단합니다.")
                with RANGE_GUARD_STATE_LOCK:
                    state["active"] = False
                    _range_guard_save_state(state)
                time.sleep(3.0)
                continue
            if not tickers:
                with RANGE_GUARD_STATE_LOCK:
                    state["active"] = False
                    _range_guard_save_state(state)
                time.sleep(3.0)
                continue

            # Do not act on stale/closed-session prices during the overnight gap.
            usa_session = get_usa_session()
            if usa_session not in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
                log_event_keepalive(
                    "USA_RANGE_GUARD_SESSION_WAIT",
                    f"🕒 [USA RANGE GUARD] 현재 세션={usa_session} — 새 실시간 가격이 제공되는 세션까지 감시 대기",
                    interval_sec=180,
                )
                time.sleep(5.0)
                continue

            now_ts = time.time()
            if now_ts - last_balance_refresh >= 15.0:
                account_balance(mode="USA", force=True)
                last_balance_refresh = now_ts

            cache = BALANCE_CACHE.get("USA", {}) or {}
            cache_ts = float(cache.get("timestamp", 0) or 0)
            cache_age = max(0.0, now_ts - cache_ts) if cache_ts > 0 else float("inf")
            if cache_age > 45.0:
                log_event_keepalive(
                    "USA_RANGE_GUARD_BALANCE_WAIT",
                    f"⏳ [USA RANGE GUARD] 계좌 잔고 확인이 오래됨(age={cache_age:.1f}s) — 매도 판단 보류",
                    interval_sec=30,
                )
                time.sleep(5.0)
                continue

            raw_holdings = cache.get("holdings") or {}
            holdings = {
                str(key).upper().strip(): value
                for key, value in raw_holdings.items()
                if isinstance(value, dict)
            }

            for ticker in tickers:
                info = holdings.get(ticker) or {}
                try:
                    qty = max(0.0, float(info.get("qty", 0) or 0))
                except (TypeError, ValueError, OverflowError):
                    continue
                if qty <= 0:
                    _range_guard_remove_ticker(ticker, "계좌 잔고에서 보유수량 0주 확인")
                    continue

                pending = pending_orders.get(ticker) or {}
                if pending:
                    order_no = str(pending.get("order_no") or "").strip()
                    last_query_ts = float(pending.get("last_query_ts", 0) or 0)
                    if order_no and now_ts - last_query_ts >= 15.0:
                        fill = _query_order_fill(
                            ticker, "SELL", "USA", order_no,
                            float(pending.get("requested_qty", qty) or qty),
                        )
                        status = str(fill.get("status") or "UNKNOWN").upper()
                        with RANGE_GUARD_STATE_LOCK:
                            current_state = _range_guard_get_state()
                            current_pending = (current_state.get("pending_orders") or {}).get(ticker) or {}
                            current_pending["last_query_ts"] = now_ts
                            current_pending["last_checked_status"] = status
                            current_pending["filled_qty"] = float(fill.get("filled_qty", 0) or 0)
                            current_pending["avg_fill_price"] = float(fill.get("avg_fill_price", 0) or 0)
                            current_state.setdefault("pending_orders", {})[ticker] = current_pending
                            _range_guard_save_state(current_state)

                        if status == "FILLED":
                            account_balance(mode="USA", force=True)
                            latest_cache = BALANCE_CACHE.get("USA", {}) or {}
                            latest_cache_ts = float(latest_cache.get("timestamp", 0) or 0)
                            if latest_cache_ts <= float(pending.get("submitted_at", 0) or 0):
                                log_event_keepalive(
                                    f"USA_RANGE_GUARD_FILLED_BALANCE_WAIT_{ticker}",
                                    f"⏳ [USA RANGE GUARD] {ticker} 체결은 확인됐으나 주문 후 잔고 갱신 대기",
                                    interval_sec=30,
                                )
                                continue
                            latest_holdings = latest_cache.get("holdings") or {}
                            latest_info = latest_holdings.get(ticker) or {}
                            latest_qty = max(0.0, float(latest_info.get("qty", 0) or 0))
                            if latest_qty <= 0:
                                _range_guard_remove_ticker(ticker, "KIS 주문체결조회 FILLED 및 잔고 0주 확인")
                            else:
                                with RANGE_GUARD_STATE_LOCK:
                                    current_state = _range_guard_get_state()
                                    current_state.setdefault("pending_orders", {}).pop(ticker, None)
                                    current_state.setdefault("retry_after", {})[ticker] = time.time() + 15.0
                                    _range_guard_save_state(current_state)
                                RANGE_GUARD_PENDING_TICKERS.discard(ticker)
                                log_to_file(
                                    f"⚠️ [USA RANGE GUARD] {ticker} 주문 FILLED 확인 후에도 "
                                    f"잔고 {latest_qty:g}주 남음 — 최신 잔고 기준으로 재감시"
                                )
                        else:
                            log_event_keepalive(
                                f"USA_RANGE_GUARD_ORDER_WAIT_{ticker}",
                                f"⏳ [USA RANGE GUARD] {ticker} 매도 주문 상태={status} "
                                f"| 체결={float(fill.get('filled_qty', 0) or 0):g}주 — 중복주문 방지 대기",
                                interval_sec=60,
                            )
                    continue

                if not active:
                    continue

                if now_ts < float(retry_after.get(ticker, 0) or 0):
                    continue

                bid, ask = fetch_usa_bid_ask(ticker)
                current_price = float(bid or 0)
                if current_price <= 0:
                    current_price = float(fetch_current_price(ticker, mode="USA") or 0)
                if current_price <= 0 or current_price != current_price:
                    log_event_keepalive(
                        f"USA_RANGE_GUARD_QUOTE_WAIT_{ticker}",
                        f"⏳ [USA RANGE GUARD] {ticker} 유효한 현재가/매수호가 미확인 — 청산 판정 대기",
                        interval_sec=30,
                    )
                    continue

                side_text = "하한 미만" if current_price < low else ("상한 초과" if current_price > high else "")
                if not side_text:
                    continue

                # Refresh balance and quote again at the trigger; only sell the latest KIS-held quantity.
                account_balance(mode="USA", force=True)
                trigger_cache = BALANCE_CACHE.get("USA", {}) or {}
                trigger_cache_ts = float(trigger_cache.get("timestamp", 0) or 0)
                trigger_cache_age = max(0.0, time.time() - trigger_cache_ts) if trigger_cache_ts > 0 else float("inf")
                if trigger_cache_age > 45.0:
                    log_event_keepalive(
                        f"USA_RANGE_GUARD_TRIGGER_BALANCE_WAIT_{ticker}",
                        f"⏳ [USA RANGE GUARD] {ticker} 조건 도달했으나 잔고 갱신이 오래됨 — 주문 보류",
                        interval_sec=30,
                    )
                    continue
                trigger_holdings = trigger_cache.get("holdings") or {}
                trigger_info = trigger_holdings.get(ticker) or {}
                try:
                    sell_qty = max(0.0, float(trigger_info.get("qty", 0) or 0))
                except (TypeError, ValueError, OverflowError):
                    sell_qty = 0.0
                if sell_qty <= 0:
                    _range_guard_remove_ticker(ticker, "매도 직전 잔고 재확인 결과 이미 미보유")
                    continue

                trigger_bid, trigger_ask = fetch_usa_bid_ask(ticker)
                trigger_price = float(trigger_bid or 0)
                if trigger_price <= 0:
                    trigger_price = float(fetch_current_price(ticker, mode="USA") or 0)
                if trigger_price <= 0:
                    continue
                trigger_side_text = (
                    "하한 미만" if trigger_price < low
                    else ("상한 초과" if trigger_price > high else "")
                )
                if not trigger_side_text:
                    continue

                # Mark the ticker pending before sending the order so the other stop thread
                # cannot submit a duplicate SELL while the broker response is in flight.
                now_attempt = time.time()
                with RANGE_GUARD_STATE_LOCK:
                    current_state = _range_guard_get_state()
                    current_state.setdefault("pending_orders", {})[ticker] = {
                        "status": "SUBMITTING",
                        "order_no": "",
                        "requested_qty": sell_qty,
                        "submitted_at": now_attempt,
                        "last_query_ts": 0.0,
                        "last_checked_status": "SUBMITTING",
                    }
                    current_state.setdefault("retry_after", {}).pop(ticker, None)
                    _range_guard_save_state(current_state)
                RANGE_GUARD_PENDING_TICKERS.add(ticker)

                # If the holding was registered by /b, hand its own guard to the same pending SELL.
                manual_state = _manual_position_get_state()
                manual_position = (manual_state.get("positions") or {}).get(ticker)
                if isinstance(manual_position, dict):
                    manual_position.update({
                        "pending_side": "SELL_SUBMITTING",
                        "pending_reason": "RANGE_GUARD",
                        "pending_since_ts": now_attempt,
                        "pending_before_qty": sell_qty,
                        "pending_requested_qty": sell_qty,
                        "pending_order_no": "",
                        "last_attempt_ts": now_attempt,
                    })
                    _manual_position_save_state(manual_state)

                send_telegram_message(
                    f"🚨 [USA RANGE GUARD] {ticker} {trigger_side_text} — 전량 매도 실행\\n"
                    f"• 현재가: ${trigger_price:,.2f} | 범위: ${low:,.2f} 미만 / ${high:,.2f} 초과\\n"
                    f"• KIS 보유수량: {sell_qty:g}주 | AUTO ON에서만 계좌/매도 감시"
                )
                log_to_file(
                    f"🚨 [USA RANGE GUARD] trigger | {ticker} price={trigger_price:.4f} "
                    f"low={low:.4f} high={high:.4f} qty={sell_qty:g}"
                )

                order_ok = execute_order(
                    ticker,
                    "SELL",
                    sell_qty,
                    is_manual=True,
                    mode="USA",
                    single_attempt=True,
                    is_range_guard=True,
                )
                order_result = dict(get_current_order_result())
                order_no = str(order_result.get("order_no") or "").strip()
                order_status = str(order_result.get("status") or "UNKNOWN").upper()
                rejected = order_status in (
                    "REJECTED", "FAILED", "NOT_SENT", "BLOCKED",
                    "CANCELLED", "CANCELED",
                )
                accepted = bool(order_ok) or bool(order_no) or (
                    not rejected and order_status in (
                        "PENDING", "PARTIAL", "FILLED", "SUBMITTED",
                        "SUBMISSION_UNKNOWN", "UNKNOWN",
                    )
                )

                if accepted:
                    with RANGE_GUARD_STATE_LOCK:
                        current_state = _range_guard_get_state()
                        current_state.setdefault("pending_orders", {})[ticker] = {
                            "status": order_status,
                            "order_no": order_no,
                            "requested_qty": sell_qty,
                            "submitted_at": now_attempt,
                            "last_query_ts": 0.0,
                            "last_checked_status": order_status,
                        }
                        _range_guard_save_state(current_state)
                    if isinstance(manual_position, dict):
                        manual_position.update({
                            "pending_side": "SELL" if order_no else "SELL_UNCERTAIN",
                            "pending_reason": "RANGE_GUARD",
                            "pending_order_no": order_no,
                            "last_order_status": order_status,
                            "last_order_ok": bool(order_ok),
                        })
                        _manual_position_save_state(manual_state)
                    send_telegram_message(
                        f"🟡 [USA RANGE GUARD] {ticker} 매도 주문 접수/상태 확인 대기\\n"
                        f"• 상태: {order_status} | 주문번호: {order_no or '확인 대기'}\\n"
                        "• 잔고 0주 확인 전까지 중복 매도 주문을 보내지 않습니다."
                    )
                    log_to_file(
                        f"📤 [USA RANGE GUARD] submitted | {ticker} status={order_status} "
                        f"order_no={order_no or '-'} qty={sell_qty:g}"
                    )
                else:
                    with RANGE_GUARD_STATE_LOCK:
                        current_state = _range_guard_get_state()
                        current_state.setdefault("pending_orders", {}).pop(ticker, None)
                        current_state.setdefault("retry_after", {})[ticker] = time.time() + 20.0
                        _range_guard_save_state(current_state)
                    RANGE_GUARD_PENDING_TICKERS.discard(ticker)
                    if isinstance(manual_position, dict):
                        manual_position.update({
                            "pending_side": "",
                            "pending_reason": "",
                            "pending_order_no": "",
                            "pending_requested_qty": 0,
                            "last_order_status": order_status,
                            "last_attempt_ts": now_attempt,
                        })
                        _manual_position_save_state(manual_state)
                    send_telegram_message(
                        f"❌ [USA RANGE GUARD] {ticker} 매도 주문 전송 실패\\n"
                        f"• 상태: {order_status} | 20초 후 조건을 다시 확인합니다."
                    )
                    log_to_file(
                        f"❌ [USA RANGE GUARD] order failed | {ticker} status={order_status}"
                    )

            time.sleep(5.0)

        except Exception as exc:
            log_to_file(
                f"❌ [USA RANGE GUARD] monitor error: "
                f"{type(exc).__name__}: {exc}\\n{traceback.format_exc()}"
            )
            time.sleep(5.0)

def manual_position_guard_thread():
    """Monitor /b-tracked positions only while AUTO ON authorizes KIS account access."""
    state = _manual_position_load_state()
    LIVE_CONFIG["_MANUAL_POSITION_STATE"] = state
    for tracked_ticker in (state.get("positions") or {}):
        MANUAL_PROTECTED_TICKERS.add(str(tracked_ticker).upper().strip())

    log_to_file(
        "🛡️ [MANUAL POSITION GUARD] 시작 "
        "| /b 전용 | AUTO ON에서 계좌 방향 대조에 인계 | USA 개별 익절/손절 청산 안 함"
    )

    while True:
        try:
            if is_observation_mode():
                time.sleep(5.0)
                continue

            state = _manual_position_get_state()
            positions = state.setdefault("positions", {})
            if not positions:
                time.sleep(5.0)
                continue

            for ticker, position in list(positions.items()):
                ticker = str(ticker or "").upper().strip()
                if not isinstance(position, dict):
                    positions.pop(ticker, None)
                    _manual_position_save_state(state)
                    continue

                mode = str(position.get("mode") or "").upper().strip()
                if mode not in ("USA", "KOR"):
                    continue
                _market_close_state = (LIVE_CONFIG.get("MARKET_CLOSE_LIQUIDATION") or {}).get(mode) or {}
                if bool(_market_close_state.get("active")):
                    continue

                session_allowed, session = _manual_position_session(mode)
                if not session_allowed:
                    continue

                cache = BALANCE_CACHE.get(mode, {}) or {}
                cache_ts = float(cache.get("timestamp", 0) or 0)
                cache_age = time.time() - cache_ts if cache_ts > 0 else float("inf")
                if cache_age > 8.0:
                    try:
                        account_balance(mode=mode, force=True)
                    except Exception as balance_error:
                        log_event_keepalive(
                            f"MANUAL_POSITION_BALANCE_ERROR_{mode}",
                            f"⚠️ [MANUAL POSITION] {mode} 잔고 갱신 실패: {balance_error}",
                            interval_sec=60,
                        )

                cache = BALANCE_CACHE.get(mode, {}) or {}
                cache_ts = float(cache.get("timestamp", 0) or 0)
                cache_age = time.time() - cache_ts if cache_ts > 0 else float("inf")
                if cache_age > 45.0:
                    log_event_keepalive(
                        f"MANUAL_POSITION_BALANCE_STALE_{mode}",
                        f"🟡 [MANUAL POSITION] {mode} 잔고 스냅샷 오래됨(age={cache_age:.1f}s) — 매도 판단 보류",
                        interval_sec=60,
                    )
                    continue

                raw_holdings = cache.get("holdings") or {}
                holdings = {
                    str(key).upper().strip(): value
                    for key, value in raw_holdings.items()
                    if isinstance(value, dict)
                }
                holding = holdings.get(ticker) or {}
                try:
                    actual_qty = max(0.0, float(holding.get("qty", 0) or 0))
                    avg_price = max(0.0, float(holding.get("avg_price", 0) or 0))
                except (TypeError, ValueError, OverflowError):
                    continue

                if actual_qty <= 0:
                    _manual_position_remove(state, ticker)
                    continue

                pending_side = str(position.get("pending_side") or "").upper().strip()
                if pending_side == "BUY":
                    before_qty = max(0.0, float(position.get("pre_buy_qty", 0) or 0))
                    if actual_qty > before_qty and avg_price > 0:
                        profit_pct = float(position.get("profit_pct", 0) or 0)
                        stop_loss_pct = float(position.get("stop_loss_pct", 0) or 0)
                        stop_loss_text = f"-{stop_loss_pct:g}%" if stop_loss_pct > 0.0 else "비활성화"
                        position.update({
                            "status": "ACTIVE",
                            "qty": actual_qty,
                            "avg_price": avg_price,
                            "target_price": avg_price * (1.0 + profit_pct / 100.0),
                            "stop_price": (
                                avg_price * (1.0 - stop_loss_pct / 100.0)
                                if stop_loss_pct > 0.0 else None
                            ),
                            "pending_side": "",
                            "pending_order_no": "",
                        })
                        _manual_position_save_state(state)
                        MANUAL_PROTECTED_TICKERS.add(ticker)
                        send_telegram_message(
                            f"✅ [MANUAL POSITION] {ticker} 지연 체결 확인\n"
                            f"• 보유: {actual_qty:g}주 | 평균단가: {avg_price:.2f}\n"
                            f"• 손절: {stop_loss_text} | 익절: +{profit_pct:g}%",
                            apply_direction_light=False,
                        )
                    else:
                        order_no = str(position.get("pending_order_no") or "").strip()
                        if order_no:
                            fill = _query_order_fill(
                                ticker, "BUY", mode, order_no,
                                float(position.get("requested_qty", 0) or 0),
                            )
                            position["last_order_status"] = str(fill.get("status") or "UNKNOWN")
                            _manual_position_save_state(state)
                    continue

                if pending_side in ("SELL", "SELL_SUBMITTING", "SELL_UNCERTAIN"):
                    order_no = str(position.get("pending_order_no") or "").strip()
                    if order_no:
                        fill = _query_order_fill(
                            ticker, "SELL", mode, order_no,
                            float(position.get("pending_requested_qty", actual_qty) or actual_qty),
                        )
                        position["last_order_status"] = str(fill.get("status") or "UNKNOWN")
                        position["last_order_filled_qty"] = float(fill.get("filled_qty", 0) or 0)
                        position["last_order_fill_price"] = float(fill.get("avg_fill_price", 0) or 0)
                        _manual_position_save_state(state)
                    # Accepted/uncertain SELL is not blindly duplicated; wait for zero balance.
                    continue

                if mode == "USA" and bool(LIVE_CONFIG.get("AUTO_ENABLED", False)):
                    log_event_keepalive(
                        f"MANUAL_POSITION_DIRECTION_MANAGED_{ticker}",
                        f"ℹ️ [MANUAL POSITION] {ticker} USA AUTO ON — 익절/손절 개별 청산을 생략하고 계좌 방향 대조 및 3분 전환 정책에 맡깁니다.",
                        interval_sec=300,
                    )
                    continue

                if avg_price <= 0:
                    log_event_keepalive(
                        f"MANUAL_POSITION_AVG_WAIT_{ticker}",
                        f"⏳ [MANUAL POSITION] {ticker} 평균매입단가 확인 대기 — 매도 판단 보류",
                        interval_sec=60,
                    )
                    continue

                position["qty"] = actual_qty
                position["avg_price"] = avg_price
                try:
                    profit_pct = float(position.get("profit_pct", 0) or 0)
                    stop_loss_pct = float(position.get("stop_loss_pct", 0) or 0)
                except (TypeError, ValueError, OverflowError):
                    continue
                stop_loss_valid = (
                    stop_loss_pct == 0.0 or 0.1 <= stop_loss_pct <= 50.0
                ) if mode == "USA" else 0.1 <= stop_loss_pct <= 50.0
                if not (0.1 <= profit_pct <= 100.0 and stop_loss_valid):
                    continue
                stop_loss_text = f"-{stop_loss_pct:g}%" if stop_loss_pct > 0.0 else "비활성화"

                if mode == "USA":
                    bid, ask = fetch_usa_bid_ask(ticker)
                    price_digits = 2
                else:
                    bid, ask = fetch_kor_bid_ask(ticker)
                    price_digits = 0
                if bid <= 0 or (ask > 0 and ask < bid):
                    log_event_keepalive(
                        f"MANUAL_POSITION_QUOTE_WAIT_{ticker}",
                        f"⏳ [MANUAL POSITION] {ticker} 유효한 매수호가 미확인 — 손절/익절 판단 보류",
                        interval_sec=30,
                    )
                    continue

                current_bid = float(bid)
                if current_bid <= 0 or current_bid < avg_price * 0.1 or current_bid > avg_price * 3.0:
                    continue
                current_return = ((current_bid - avg_price) / avg_price) * 100.0

                exit_reason = ""
                if stop_loss_pct > 0.0 and current_return <= -stop_loss_pct:
                    exit_reason = "STOP_LOSS"
                elif current_return >= profit_pct:
                    exit_reason = "TAKE_PROFIT"
                if not exit_reason:
                    continue

                now_ts = time.time()
                last_attempt = float(position.get("last_attempt_ts", 0) or 0)
                if now_ts - last_attempt < 30.0:
                    continue

                sell_qty = int(actual_qty)
                if sell_qty <= 0:
                    continue

                position.update({
                    "pending_side": "SELL_SUBMITTING",
                    "pending_reason": exit_reason,
                    "pending_since_ts": now_ts,
                    "pending_before_qty": actual_qty,
                    "pending_requested_qty": sell_qty,
                    "last_attempt_ts": now_ts,
                })
                _manual_position_save_state(state)

                try:
                    order_ok = execute_order(
                        ticker,
                        "SELL",
                        sell_qty,
                        order_price=round(current_bid, price_digits),
                        is_manual=True,
                        mode=mode,
                        single_attempt=True,
                    )
                    order_result = dict(get_current_order_result())
                    order_no = str(order_result.get("order_no") or "").strip()
                    order_status = str(order_result.get("status") or "UNKNOWN").upper()
                    accepted = bool(order_ok) or bool(order_no) or order_status in (
                        "PENDING", "PARTIAL", "FILLED", "SUBMITTED",
                        "SUBMISSION_UNKNOWN", "UNKNOWN",
                    )
                    if accepted:
                        position.update({
                            "pending_side": "SELL",
                            "pending_order_no": order_no,
                            "last_order_status": order_status,
                            "last_order_ok": bool(order_ok),
                            "last_order_filled_qty": float(order_result.get("filled_qty", 0) or 0),
                            "last_order_fill_price": float(order_result.get("avg_fill_price", 0) or 0),
                        })
                    else:
                        position.update({
                            "pending_side": "",
                            "pending_reason": "",
                            "pending_order_no": "",
                            "last_order_status": order_status,
                            "last_attempt_ts": now_ts,
                        })
                    _manual_position_save_state(state)

                    status_line = (
                        f"• 수익률: {current_return:+.2f}% | 주문상태: {order_status}"
                    )
                    send_telegram_message(
                        f"{'🛑' if exit_reason == 'STOP_LOSS' else '🎯'} [MANUAL {exit_reason}] {ticker}\n"
                        f"• 평균단가: {avg_price:.2f} | 현재 매도호가: {current_bid:.2f}\n"
                        f"• 손절선: {stop_loss_text} | 익절선: +{profit_pct:g}%\n"
                        f"{status_line}\n"
                        f"• 전량 매도 요청: {sell_qty}주 | 주문번호: {order_no or '확인 대기'}\n"
                        "• 잔고 0주 확인 전에는 중복 매도하지 않습니다.",
                        apply_direction_light=False,
                    )
                except Exception as order_error:
                    position["pending_side"] = "SELL_UNCERTAIN"
                    position["pending_reason"] = exit_reason
                    position["last_order_status"] = "EXCEPTION"
                    position["last_error"] = f"{type(order_error).__name__}: {order_error}"
                    _manual_position_save_state(state)
                    log_to_file(
                        f"🛑 [MANUAL POSITION] {ticker} 매도 결과 불확실 — 재주문 중단: "
                        f"{type(order_error).__name__}: {order_error}"
                    )

        except Exception as exc:
            log_event_keepalive(
                "MANUAL_POSITION_GUARD_ERROR",
                f"⚠️ [MANUAL POSITION GUARD] 예외: {type(exc).__name__}: {exc}",
                interval_sec=60,
            )
        time.sleep(5.0)

def stop_loss_thread():
    """고정 비율 Hard Stop을 최후의 비상 안전장치로 감시하는 전담 스레드.

    세션 정책:
      - KOR 15:20 이후에는 국내 비상 손절 감시/잔고 조회를 중단한다.
      - USA DAY/PREMARKET/REGULAR/AFTER에서 비상 Hard Stop만 감시한다.
      - USA AFTER에서는 매 감시 주기마다 현재가를 새로 조회하고, 오래된 가격으로 손절 판단하지 않는다.
      - 해당 시장에만 KOR CLOSE 우선 게이트를 적용한다. USA 보유 보호는 독립 유지한다.
      - 고정 비율 보조 손절과 유예 타이머는 사용하지 않는다.
    """
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY, BALANCE_REFRESH_REQUESTED, STOP_LOSS_COOLDOWN_DICT

    log_to_file("🛡️ [RISK GUARD] 비상 Hard Stop 보호장치 가동 시작 (15초 주기)")

    while True:
        try:
            with STATE_LOCK:
                is_running = IS_ENGINE_RUNNING

            if not is_running:
                time.sleep(5)
                continue

            # AUTO OFF has no KIS account, position, quote-risk, or order interaction.
            # The market-direction/data workers remain active independently.
            if is_observation_mode():
                time.sleep(5)
                continue

            # 9.29.1: 당일 Equity 손실한도는 실제 자동매매 BUY 직전의
            # Risk Gate에서만 확인한다. 보유 평가액 변동을 15초마다 감시하지 않는다.
            # No post-/auto on arming delay: emergency Hard Stop is checked immediately
            # on this normal risk-monitor cycle, subject to session/account/quote guards below.

            mode = str(LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or CURRENT_MODE).upper().strip()
            now = datetime.now(ZoneInfo("Asia/Seoul"))

            # ★ 한국장 15:20 이후에는 손절 스레드 자체를 정지.
            # 장마감 청산 함수가 담당한다. stale balance 재조회도 금지.
            if mode == "KOR":
                kst_hm = now.hour * 100 + now.minute
                if 1520 <= kst_hm < 1530:
                    time.sleep(10)
                    continue

            if mode == "AUTO":
                ny = now.astimezone(ZoneInfo("America/New_York"))
                kst_hm = now.strftime("%H%M")
                if "0900" <= kst_hm < "1520":
                    bal_mode = "KOR"
                else:
                    _auto_usa_session = get_usa_session(now)
                    if _auto_usa_session in ("DAY", "PREMARKET", "REGULAR", "AFTER", "GAP"):
                        bal_mode = "USA"
                    else:
                        time.sleep(10)
                        continue
            else:
                bal_mode = mode if mode in ("KOR", "USA") else CURRENT_MODE

            if bal_mode not in ("KOR", "USA"):
                time.sleep(10)
                continue

            _market_close_state = (LIVE_CONFIG.get("MARKET_CLOSE_LIQUIDATION") or {}).get(bal_mode) or {}
            if bool(_market_close_state.get("active")):
                time.sleep(5)
                continue

            # 10.21.15: 보유 포지션 손절 감시는 모든 자동거래 가능 USA 세션에서 수행한다.
            # CLOSED에서는 감시하지 않으며, AFTER에서는 매 회 현재가를 강제로 갱신한다.
            usa_session = ""
            if bal_mode == "USA":
                usa_session = get_usa_session()
                if usa_session not in ("DAY", "PREMARKET", "REGULAR", "AFTER", "GAP"):
                    time.sleep(10)
                    continue
            _stop_monitor_session = f"{bal_mode}:{usa_session or 'REGULAR'}"
            if LIVE_CONFIG.get("_STOP_LOSS_MONITOR_SESSION") != _stop_monitor_session:
                LIVE_CONFIG["_STOP_LOSS_MONITOR_SESSION"] = _stop_monitor_session
                log_to_file(
                    f"🛡️ [STOP_MONITOR_SESSION] 활성 | {_stop_monitor_session} | "
                    "비상 Hard Stop 감시 가능"
                )

            _, _, holdings = account_balance(mode=bal_mode, force=False)
            if not holdings:
                time.sleep(5)
                continue

            target_tickers = [str(t).strip().upper() for t in [CURRENT_LEV, CURRENT_INV] if t]
            _manual_guard_positions = _manual_position_get_state().get("positions") or {}
            _manual_guard_tickers = {str(k).upper().strip() for k in _manual_guard_positions}
            norm_holdings = {str(k).strip().upper(): v for k, v in holdings.items()}

            if bal_mode == "USA":
                hard_stop_value = LIVE_CONFIG.get("HARD_STOP_PERCENT_USA", 3.00)
                if hard_stop_value is None or str(hard_stop_value).strip() == "":
                    hard_stop_value = 3.00
                hard_stop_pct = -abs(float(hard_stop_value))
                hard_stop_enabled = hard_stop_pct < 0.0
            else:
                hard_stop_pct = -abs(float(LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.50) or 1.50))
                hard_stop_enabled = True
            hard_stop_text = f"{hard_stop_pct:.2f}%" if hard_stop_enabled else "DISABLED"
            # _execute_stop_loss_order의 기존 인자 호환을 위해 유지한다.
            max_daily_loss = 0
            cooldown_sec = float(LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 150.0))

            for ticker in target_tickers:
                if ticker in _manual_guard_tickers:
                    continue
                if ticker in RANGE_GUARD_PENDING_TICKERS:
                    continue
                if ticker not in norm_holdings:
                    continue

                # ★ 해당 시장의 CLOSE 청산이 시작된 순간에만 감시를 중단한다.
                _market_close_state = (LIVE_CONFIG.get("MARKET_CLOSE_LIQUIDATION") or {}).get(bal_mode) or {}
                if bool(_market_close_state.get("active")):
                    break

                fail_until = float(
                    (LIVE_CONFIG.get("_STOP_FAIL_UNTIL") or {}).get(ticker, 0) or 0
                )
                if fail_until and time.time() < fail_until:
                    continue

                info = norm_holdings[ticker]
                qty = float(info.get("qty", 0) or 0)
                kis_avg_price = float(info.get("avg_price", 0) or 0)
                pprice = kis_avg_price
                balance_cprice = float(info.get("current_price", 0) or 0)
                cprice = balance_cprice
                basis_source = "KIS_BALANCE"
                price_source = "KIS_BALANCE"
                quote_age_sec = None

                if qty <= 0:
                    continue

                # Use recorded real fills only when the journal's open quantity matches
                # KIS holdings. Otherwise keep the account's average purchase price.
                if bal_mode == "USA":
                    try:
                        _stop_journal = _trade_journal_load()
                        _stop_positions = _stop_journal.get("open_positions") or {}
                        _stop_pos = _stop_positions.get(f"USA:{ticker}")
                        if isinstance(_stop_pos, dict):
                            _journal_qty = float(_stop_pos.get("open_qty", 0) or 0)
                            _journal_avg = float(_stop_pos.get("entry_avg_price", 0) or 0)
                            _journal_known = bool(_stop_pos.get("cost_basis_known", False))
                            _qty_match = abs(_journal_qty - qty) <= max(0.01, qty * 0.001)
                            if _journal_known and _journal_avg > 0 and _qty_match:
                                pprice = _journal_avg
                                basis_source = "TRADE_JOURNAL_FILL"
                                if kis_avg_price > 0 and abs(_journal_avg - kis_avg_price) / kis_avg_price > 0.005:
                                    log_event_keepalive(
                                        f"STOP_BASIS_DIFF_{ticker}",
                                        f"⚠️ [STOP BASIS] {ticker} 실제체결 저널 평균가와 KIS 잔고 평균가 차이 "
                                        f"| journal={_journal_avg:.4f} KIS={kis_avg_price:.4f} "
                                        f"| 수량 일치({qty:g}주)로 실제체결 저널 기준 사용",
                                        interval_sec=60,
                                    )
                            elif _journal_avg > 0 and _journal_qty > 0 and not _qty_match:
                                log_event_keepalive(
                                    f"STOP_BASIS_QTY_MISMATCH_{ticker}",
                                    f"⚠️ [STOP BASIS] {ticker} 저널수량({_journal_qty:g})과 "
                                    f"KIS 보유수량({qty:g}) 불일치 — KIS 평균가 기준",
                                    interval_sec=60,
                                )
                    except Exception as _journal_basis_error:
                        log_event_keepalive(
                            f"STOP_BASIS_READ_{ticker}",
                            f"⚠️ [STOP BASIS] {ticker} 실제체결 저널 확인 실패: "
                            f"{type(_journal_basis_error).__name__}: {_journal_basis_error}",
                            interval_sec=60,
                        )

                if pprice <= 0:
                    log_event_keepalive(
                        f"STOP_BASIS_MISSING_{ticker}",
                        f"⏳ [STOP BASIS WAIT] {ticker} 유효한 매수 평균가 없음 — 손절 계산/주문 보류",
                        interval_sec=60,
                    )
                    continue

                if bal_mode == "USA":
                    # The balance API can return a stale or nighttime current price in DAY.
                    # Always use a live session-correct price; never fall back to cached balance.
                    try:
                        _live_stop_price = float(fetch_current_price(ticker, mode="USA") or 0.0)
                    except Exception as _live_price_error:
                        _live_stop_price = 0.0
                        log_event_keepalive(
                            f"STOP_LIVE_PRICE_ERROR_{ticker}",
                            f"⚠️ [STOP PRICE] {ticker} 실시간 시세 조회 예외: "
                            f"{type(_live_price_error).__name__}: {_live_price_error}",
                            interval_sec=30,
                        )
                    if _live_stop_price <= 0:
                        log_event_keepalive(
                            f"STOP_LIVE_PRICE_WAIT_{ticker}",
                            f"⏳ [STOP PRICE WAIT] {ticker} 실시간 현재가 조회 실패 — "
                            f"잔고 캐시 가격으로 손절하지 않고 다음 주기에 재시도",
                            interval_sec=30,
                        )
                        continue

                    _quote_snapshot = USA_LIVE_QUOTE.get(ticker, {}) or {}
                    _quote_ts = float(_quote_snapshot.get("ts", 0) or 0)
                    quote_age_sec = max(0.0, time.time() - _quote_ts) if _quote_ts > 0 else 99999.0
                    if _quote_ts <= 0 or quote_age_sec > 30:
                        log_event_keepalive(
                            f"STOP_LIVE_PRICE_STALE_{ticker}",
                            f"⏳ [STOP PRICE WAIT] {ticker} 실시간 시세가 없거나 오래됨 "
                            f"(age={quote_age_sec:.1f}s) — 손절 판정/주문 보류",
                            interval_sec=30,
                        )
                        continue

                    cprice = _live_stop_price
                    price_source = (
                        "KIS_DAYTIME_BAA"
                        if usa_session == "DAY" and ticker in ("SOXL", "SOXS")
                        else "KIS_LIVE_QUOTE"
                    )
                else:
                    if cprice <= 0:
                        try:
                            cprice = float(fetch_current_price(ticker, mode=bal_mode) or 0.0)
                            price_source = "KIS_PRICE_API"
                        except Exception:
                            cprice = 0.0

                if cprice <= 0 or cprice < (pprice * 0.1) or cprice > (pprice * 3.0):
                    log_to_file(
                        f"⚠️ [STOP PRICE INVALID] {bal_mode}/{usa_session or '-'} {ticker} "
                        f"avg={pprice:.4f} current={cprice:.4f} balance_current={balance_cprice:.4f} → 스킵"
                    )
                    continue

                current_ret = ((cprice - pprice) / pprice) * 100.0
                _quote_age_text = f"{quote_age_sec:.1f}s" if quote_age_sec is not None else "n/a"
                log_event_keepalive(
                    f"STOP_CALC_{bal_mode}_{ticker}",
                    f"🧮 [STOP_CALC] {bal_mode}/{usa_session or '-'} {ticker} qty={qty:g} "
                    f"| KIS_avg={kis_avg_price:.4f} basis={pprice:.4f}({basis_source}) "
                    f"| current={cprice:.4f}({price_source}) balance_current={balance_cprice:.4f} "
                    f"| return={current_ret:+.2f}% hard={hard_stop_text} "
                    f"| quote_age={_quote_age_text}",
                    interval_sec=60,
                )

                def _stop_and_cool(why: str):
                    _execution_ret = current_ret
                    _execution_price = cprice
                    if bal_mode == "USA":
                        try:
                            _execution_price = float(fetch_current_price(ticker, mode="USA") or 0.0)
                        except Exception as _recheck_error:
                            _execution_price = 0.0
                            log_to_file(
                                f"⚠️ [STOP ORDER RECHECK] {ticker} 시세 재조회 예외: "
                                f"{type(_recheck_error).__name__}: {_recheck_error}"
                            )
                        _execution_quote = USA_LIVE_QUOTE.get(ticker, {}) or {}
                        _execution_quote_ts = float(_execution_quote.get("ts", 0) or 0)
                        _execution_quote_age = (
                            max(0.0, time.time() - _execution_quote_ts)
                            if _execution_quote_ts > 0 else 99999.0
                        )
                        if _execution_price <= 0 or _execution_quote_ts <= 0 or _execution_quote_age > 30:
                            log_event_keepalive(
                                f"STOP_ORDER_RECHECK_WAIT_{ticker}",
                                f"⏳ [STOP ORDER RECHECK] {ticker} 주문 직전 유효한 실시간 가격 없음 "
                                f"(age={_execution_quote_age:.1f}s) — 매도 주문 보류",
                                interval_sec=30,
                            )
                            return False

                        _execution_ret = ((_execution_price - pprice) / pprice) * 100.0
                        log_to_file(
                            f"🔎 [STOP ORDER RECHECK] {bal_mode}/{usa_session} {ticker} "
                            f"basis={pprice:.4f} current={_execution_price:.4f} "
                            f"return={_execution_ret:+.2f}% hard={hard_stop_pct:.2f}%"
                        )
                        if why == "range":
                            _range_min_recheck = LIVE_CONFIG.get("EXIT_RANGE_MIN")
                            _range_max_recheck = LIVE_CONFIG.get("EXIT_RANGE_MAX")
                            try:
                                _range_min_recheck = float(_range_min_recheck)
                                _range_max_recheck = float(_range_max_recheck)
                            except (TypeError, ValueError, OverflowError):
                                _range_min_recheck = None
                                _range_max_recheck = None
                            if (
                                _range_min_recheck is not None
                                and _range_max_recheck is not None
                                and _range_min_recheck < _execution_price < _range_max_recheck
                            ):
                                log_event_keepalive(
                                    f"STOP_RANGE_RECHECK_CANCEL_{ticker}",
                                    f"🛡️ [RANGE RECHECK CANCEL] {ticker} 최신 가격 "
                                    f"{_execution_price:.4f}가 {_range_min_recheck:.4f}~"
                                    f"{_range_max_recheck:.4f} 안으로 복귀해 매도 취소",
                                    interval_sec=30,
                                )
                                return False

                        if why == "hard" and hard_stop_enabled and _execution_ret > hard_stop_pct:
                            log_event_keepalive(
                                f"STOP_HARD_RECHECK_CANCEL_{ticker}",
                                f"🛡️ [STOP RECHECK CANCEL] {ticker} 최신 수익률 "
                                f"{_execution_ret:+.2f}%가 하드스탑 {hard_stop_pct:.2f}%보다 양호해 "
                                "오주문 방지를 위해 긴급매도 취소",
                                interval_sec=30,
                            )
                            return False

                    ok = _execute_stop_loss_order(
                        ticker,
                        qty,
                        bal_mode,
                        max_daily_loss,
                        current_ret=_execution_ret,
                    )
                    if ok:
                        order_result = get_current_order_result()
                        fully_filled = bool(order_result.get("fully_filled", False))
                        # 소프트스탑은 추세 악화에 따른 포지션 정리다.
                        # 청산 직후 동일 방향 신호가 재확인되면 정상 Risk Gate를 거쳐 재진입할 수 있도록
                        # 180초 티커 쿨다운을 적용하지 않는다. Hard Stop / Trend Exit 보호는 유지한다.
                        if why in ("hard", "trend_exit") and fully_filled:
                            with STATE_LOCK:
                                STOP_LOSS_COOLDOWN_DICT[ticker] = time.time() + cooldown_sec
                            log_to_all(
                                COL_SUMM,
                                f"⏱️ [COOLDOWN] {ticker} {why} 전량체결 후 "
                                f"{cooldown_sec:.0f}초간 재매수 금지",
                            )
                            save_daily_risk_state(reason="STOP_COOLDOWN")
                        elif not fully_filled:
                            log_to_file(
                                f"⏳ [COOLDOWN_SKIP] {ticker} 주문 접수/부분체결 상태 "
                                "→ 전량 청산 확인 전 쿨다운 시작 안 함"
                            )
                        elif why == "range":
                            log_to_file(
                                f"🔄 [RANGE_EXIT_REENTRY] {ticker} 가격 범위 청산 완료 "
                                "— 다음 신호는 기존 EMA/Risk Gate로 재평가"
                            )
                    return ok

                # /range 또는 /rg로 등록한 절대 가격 범위는 USA 전략 보유 종목에만 적용한다.
                # 가격이 하단 이하 또는 상단 이상이면 기존 STOP 주문 경로로 전량 청산한다.
                _range_exit_active = (
                    bal_mode == "USA"
                    and bool(LIVE_CONFIG.get("EXIT_CONTROL_ACTIVE", False))
                    and bool(LIVE_CONFIG.get("EXIT_RANGE_HISTORY", False))
                )
                if _range_exit_active:
                    try:
                        _range_min = float(LIVE_CONFIG.get("EXIT_RANGE_MIN"))
                        _range_max = float(LIVE_CONFIG.get("EXIT_RANGE_MAX"))
                    except (TypeError, ValueError, OverflowError):
                        _range_min = 0.0
                        _range_max = 0.0

                    if (
                        _range_min > 0
                        and _range_max > _range_min
                        and _range_min != float("inf")
                        and _range_max != float("inf")
                        and (cprice <= _range_min or cprice >= _range_max)
                    ):
                        _range_side = "하단 이탈" if cprice <= _range_min else "상단 돌파"
                        log_to_all(
                            COL_SUMM,
                            f"🚨 [RANGE_EXIT] {ticker} {_range_side} — "
                            f"현재가 ${cprice:.4f} | 허용범위 ${_range_min:.4f}~${_range_max:.4f} "
                            f"| 수량 {qty:g}주 → 전량 청산",
                        )
                        _stop_and_cool("range")
                        continue

                # Hard Stop은 EMA 방향/일반적인 가격 흔들림과 무관한 최후의 비상 안전장치다.
                if hard_stop_enabled and current_ret <= hard_stop_pct:
                    log_to_all(
                        COL_SUMM,
                        f"🚨 [HARD_STOP] {ticker} 하드스탑 도달 ({current_ret:.2f}% <= {hard_stop_pct}%) → 즉시 긴급 매도!",
                    )
                    _stop_and_cool("hard")
                    continue


        except Exception as e:
            log_to_file(
                f"❌ [RISK GUARD] 보호장치 예외: {e}\n{traceback.format_exc()}"
            )

        time.sleep(15)

def _execute_stop_loss_order(ticker, qty, bal_mode, max_daily_loss, current_ret=0.0):
    """손절 주문 실행 및 전역 상태 업데이트"""
    global TODAY_LOSS_COUNT, TRADING_SHUTDOWN_TODAY
    global BALANCE_REFRESH_REQUESTED, STOP_LOSS_IN_PROGRESS, TODAY_CUMULATIVE_LOSS_PCT

    with STATE_LOCK:
        STOP_LOSS_IN_PROGRESS = True

    try:
        sell_qty = int(qty) if bal_mode == "KOR" else qty
        # execute_order is the single final AUTO gate for automatic KIS orders.
        success = execute_order(ticker, "SELL", sell_qty, is_manual=False, mode=bal_mode)

        if success:
            fails = LIVE_CONFIG.get("_STOP_FAIL_UNTIL") or {}
            fails.pop(str(ticker).upper(), None)
            LIVE_CONFIG["_STOP_FAIL_UNTIL"] = fails
            BALANCE_REFRESH_REQUESTED = True
            order_result=get_current_order_result()
            if bool(order_result.get("fully_filled",False)):
                record_full_sell_pnl(ticker, source="STOP")
            else:
                log_to_file(f"⚠️ [STOP] {ticker} 부분체결 → 전량 청산 전 손익 확정하지 않음")
            return True
        else:
            order_result = get_current_order_result() or {}
            if (
                str(order_result.get("status") or "").upper() == "BLOCKED"
                and "AUTO_OFF" in str(order_result.get("reason") or "").upper()
            ):
                log_event_keepalive(
                    f"STOP_LOSS_AUTO_OFF_{bal_mode}_{ticker}",
                    f"🟡 [손절 신호 유지] [{bal_mode}] {ticker} | "
                    "손절 조건·호가·잔고 감시는 계속, AUTO OFF로 KIS 주문만 미전송",
                    interval_sec=60,
                )
                return False
            fails = LIVE_CONFIG.get("_STOP_FAIL_UNTIL") or {}
            fails[str(ticker).upper()] = time.time() + 30
            LIVE_CONFIG["_STOP_FAIL_UNTIL"] = fails
            log_to_all(COL_SUMM, f"❌ [STOP_LOSS_FAIL] {ticker} 손절 주문 실패 — 30초 후 재시도")
            return False
    finally:
        with STATE_LOCK:
            STOP_LOSS_IN_PROGRESS = False


def install_position_guard_runtime(namespace):
    """Install position_guard_runtime functions into the shared server namespace."""
    names = (
        "_range_guard_blocks_non_guard_sell",
        "_manual_position_default_state",
        "_manual_position_load_state",
        "_manual_position_save_state",
        "_manual_position_get_state",
        "_manual_position_session",
        "_manual_position_remove",
        "_range_guard_default_state",
        "_range_guard_load_state",
        "_range_guard_save_state",
        "_range_guard_get_state",
        "_range_guard_remove_ticker",
        "range_guard_thread",
        "manual_position_guard_thread",
        "stop_loss_thread",
        "_execute_stop_loss_order",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
