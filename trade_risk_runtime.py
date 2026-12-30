"""SnowBall runtime extracted from server.py; shared globals preserve existing behavior."""
from __future__ import annotations

VERSION = "12.14.05"

from server_runtime_binding import bind_server_function

def get_buy_possible_qty(ticker, current_price, mode="KOR", reserve_cash=0):
    """종목별 매수가능수량 조회"""
    if current_price is None or current_price <= 0:
        return 0

    ticker = str(ticker).upper().strip()
    mode = str(mode).upper().strip()

    if mode == "KOR":
        tr_id = "VTTC8908R" if "openapivts" in CONFIG.get("URL_BASE", "") else "TTTC8908R"
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-psbl-order"
        params = {
            "CANO": CONFIG["CANO"],
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "PDNO": ticker,
            "ORD_UNPR": "0",
            "ORD_DVSN": "01",
            "CMA_EVLU_AMT_ICLD_YN": "Y",
            "OVRS_ICLD_YN": "Y",
        }
    elif mode == "USA":
        tr_id = "VTTS3007R" if "openapivts" in CONFIG.get("URL_BASE", "") else "TTTS3007R"
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-psamount"
        exchange = "AMEX" if ticker in ("SOXL", "SOXS") else "NASD"
        params = {
            "CANO": CONFIG["CANO"],
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "OVRS_EXCG_CD": exchange,
            "OVRS_ORD_UNPR": f"{current_price:.4f}",
            "ITEM_CD": ticker,
        }
    else:
        log_to_file(f"⚠️ [ORDER_QTY] 지원하지 않는 mode: {mode}")
        return 0

    headers = build_headers(tr_id)
    if not headers:
        return 0

    try:
        res = kis_request("GET", url, headers=headers, params=params, timeout=5).json()
        if res.get("rt_cd") != "0":
            log_to_file(f"⚠️ [ORDER_QTY] {ticker} 매수가능조회 실패: {res.get('msg_cd')} / {res.get('msg1')}")
            return 0

        out = res.get("output", {}) or {}

        if mode == "KOR":
            nrcvb = int(float(out.get("nrcvb_buy_qty") or 0))
            max_buy = int(float(out.get("max_buy_qty") or 0))
            original_qty = max(nrcvb, 0)
            if original_qty <= 0 and max_buy > 0:
                original_qty = max_buy
            reserve_amt = max(0.0, float(reserve_cash or 0))
            usable = max(0.0, original_qty * float(current_price) - reserve_amt)
            final_qty = int(usable // current_price) if current_price > 0 else 0
            log_to_file(
                f"📊 [ORDER_QTY][KOR] {ticker} nrcvb={nrcvb} max_buy={max_buy} "
                f"reserve=₩{reserve_amt:,.0f} final={final_qty}"
            )
            return max(0, final_qty)

        # USA: max order quantity alone does not guarantee that the orderable cash amount is sufficient.
        integrated_margin = bool(LIVE_CONFIG.get("INTEGRATED_MARGIN", True))
        if integrated_margin:
            original_qty = _safe_int(out.get("ovrs_max_ord_psbl_qty"))
            qty_field = "ovrs_max_ord_psbl_qty"
            amount_field = "frcr_ord_psbl_amt1"  # App's integrated-currency orderable amount
            amount_raw = out.get(amount_field)
        else:
            original_qty = _safe_int(out.get("max_ord_psbl_qty"))
            qty_field = "max_ord_psbl_qty"
            amount_field = "ovrs_ord_psbl_amt"
            amount_raw = out.get(amount_field)
            if amount_raw in (None, ""):
                amount_field = "ord_psbl_frcr_amt"
                amount_raw = out.get(amount_field)

        # Unknown buying power must not be treated as unlimited buying power.
        if amount_raw in (None, ""):
            log_to_file(
                f"🛑 [ORDER_QTY][USA] {ticker} 주문가능금액 필드 누락 "
                f"| qty_field={qty_field} qty={original_qty} → 안전을 위해 매수 차단"
            )
            return 0

        orderable_amount = max(0.0, _safe_float(amount_raw))
        reserve_base = (
            LIVE_CONFIG.get("RESERVE_CASH_USD", 0)
            if reserve_cash is None else reserve_cash
        )
        reserve_usd = max(0.0, float(reserve_base or 0))
        fx = float(LIVE_CONFIG.get("EXCHANGE_RATE", 1420) or 1420)
        if fx <= 0:
            fx = 1420.0
        reserve_krw = max(0.0, float(LIVE_CONFIG.get("RESERVE_CASH", 0) or 0))
        reserve_usd += reserve_krw / fx

        # Leave a small cushion for fees/rounding so an order at the exact API
        # limit is not rejected by KIS as exceeding the orderable amount.
        try:
            buffer_pct = float(LIVE_CONFIG.get("USA_BUY_AMOUNT_BUFFER_PCT", 0.5))
        except (TypeError, ValueError):
            buffer_pct = 0.5
        buffer_pct = min(5.0, max(0.0, buffer_pct))
        try:
            buffer_usd = max(0.0, float(LIVE_CONFIG.get("USA_BUY_AMOUNT_BUFFER_USD", 1.0)))
        except (TypeError, ValueError):
            buffer_usd = 1.0
        amount_buffer = max(buffer_usd, orderable_amount * buffer_pct / 100.0)

        usable_amount = max(0.0, orderable_amount - reserve_usd - amount_buffer)
        amount_qty = int((usable_amount / float(current_price)) + 1e-8)
        qty_cap = max(0, int(original_qty))
        final_qty = min(qty_cap, max(0, amount_qty))

        log_to_file(
            f"🔎 [ORDER_QTY][USA] {ticker} | {qty_field}={qty_cap} | "
            f"{amount_field}=${orderable_amount:,.2f} | amount_qty={amount_qty} | "
            f"reserve_usd=${reserve_usd:,.2f} | buffer=${amount_buffer:,.2f} | "
            f"final={final_qty}"
        )
        return max(0, final_qty)

    except Exception as e:
        log_to_file(f"❌ [ORDER_QTY] 매수가능수량 계산 예외 ({ticker}): {e}")
        return 0

def get_buy_qty_with_retry(ticker, price, mode, reserve_cash, retries=3, gap=0.4):
    """매수가능수량이 0이면 짧게 재시도"""
    for _ in range(retries):
        qty = get_buy_possible_qty(ticker, price, mode=mode, reserve_cash=reserve_cash)
        if qty and qty > 0:
            return int(qty)
        time.sleep(gap)
    return 0

def wait_until_sold(
    ticker, mode, timeout=25.0, interval=0.4, after_ts=None,
    expected_remaining_qty=None,
):
    """매도 체결 이후 실제로 새로 조회된 잔고만으로 청산/부분잔여를 판정한다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    if mode not in ("KOR", "USA") or not ticker:
        return {"status": "UNVERIFIED", "remaining_qty": None, "samples": 0}

    filled_at = float(after_ts or time.time())
    min_interval = max(1.0, float(BALANCE_MIN_REQUEST_INTERVAL_SEC or 5.0))
    rate_backoffs = LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL_BY_MODE") or {}
    empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
    try:
        initial_backoff_until = max(
            float(rate_backoffs.get(mode, 0.0) or 0.0),
            float(empty_backoffs.get(mode, 0.0) or 0.0),
        )
    except (AttributeError, TypeError, ValueError, OverflowError):
        initial_backoff_until = 0.0
    try:
        timeout = max(float(timeout or 25.0), min_interval * 2.0 + 2.0)
    except (TypeError, ValueError):
        timeout = max(25.0, min_interval * 2.0 + 2.0)
    # Allow one fresh post-fill balance request after an active KIS rate-limit window.
    timeout = min(
        180.0,
        max(timeout, max(0.0, initial_backoff_until - time.time()) + min_interval + 3.0),
    )
    deadline = time.time() + timeout
    verification_state = {}
    last_result = {"status": "UNVERIFIED", "remaining_qty": None, "samples": 0}

    while time.time() < deadline:
        try:
            account_balance(mode=mode, force=True)
        except Exception as exc:
            log_to_file(
                f"⚠️ [SWITCH VERIFY] {ticker} 잔고 새로고침 예외: "
                f"{type(exc).__name__}: {exc}"
            )

        # force=True bypasses the 45s cache TTL, but not the minimum ledger
        # request interval. A skipped refresh returns old cached holdings.
        request_ts = float(BALANCE_LAST_REQUEST_TS.get(mode, 0.0) or 0.0)
        balance_cache = BALANCE_CACHE.get(mode, {}) or {}
        cache_ts = float(balance_cache.get("timestamp", 0.0) or 0.0)
        holdings = balance_cache.get("holdings") or {}
        ticker_info = holdings.get(ticker) or holdings.get(ticker.upper()) or {}
        try:
            remaining_qty = max(0.0, float(ticker_info.get("qty", 0) or 0))
        except (TypeError, ValueError):
            remaining_qty = 0.0

        status, verification_state = observe_sell_balance_snapshot(
            verification_state,
            request_ts=request_ts,
            cache_timestamp=cache_ts,
            filled_at=filled_at,
            remaining_qty=remaining_qty,
            min_interval=min_interval,
            expected_remaining_qty=expected_remaining_qty,
        )
        last_result = {
            "status": status,
            "remaining_qty": verification_state.get("remaining_qty"),
            "samples": int(verification_state.get("samples", 0) or 0),
        }
        if status in ("SOLD", "PARTIAL"):
            return last_result

        now_ts = time.time()
        if now_ts >= deadline:
            break
        rate_backoffs = LIVE_CONFIG.get("_BALANCE_BACKOFF_UNTIL_BY_MODE") or {}
        empty_backoffs = LIVE_CONFIG.get("_BALANCE_EMPTY_RESPONSE_BACKOFF_UNTIL") or {}
        try:
            market_backoff = float(rate_backoffs.get(mode, 0.0) or 0.0)
            empty_backoff = float(empty_backoffs.get(mode, 0.0) or 0.0)
        except (AttributeError, TypeError, ValueError, OverflowError):
            market_backoff = 0.0
            empty_backoff = 0.0
        next_allowed = max(
            request_ts + min_interval if request_ts > 0 else now_ts,
            market_backoff,
            empty_backoff,
        )
        wait_for_slot = max(0.0, next_allowed - now_ts)
        sleep_for = max(float(interval or 0.4), wait_for_slot)
        time.sleep(min(sleep_for, max(0.0, deadline - now_ts)))

    # One positive/stale/failed snapshot is not enough to call a sell partial.
    last_result["status"] = "UNVERIFIED"
    return last_result

def build_trade_intent(
    mode, ticker, side, qty=0, signal="NEUTRAL",
    confidence=0, source="AUTO", reason="", is_manual=False
):
    """실제 주문 전에 기록할 표준 Trade Intent를 생성한다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    signal = _ai_norm_direction(signal)

    try:
        qty_value = float(qty or 0)
    except Exception:
        qty_value = 0.0
    try:
        confidence_value = float(confidence or 0)
    except Exception:
        confidence_value = 0.0

    intent = {
        "intent_id": f"{mode}-{ticker}-{side}-{int(time.time() * 1000)}",
        "created_ts": time.time(),
        "created_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
        "mode": mode,
        "ticker": ticker,
        "side": side,
        "qty": qty_value,
        "signal": signal,
        "confidence": confidence_value,
        "source": str(source or "AUTO")[:40],
        "reason": str(reason or "")[:240],
        "is_manual": bool(is_manual),
        "ai_final_direction": _ai_norm_direction(
            LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL")
        ),
        "trend_direction": _ai_norm_direction(
            LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
        ),
        "engine": str(
            LIVE_CONFIG.get("RESOLVED_ENGINE")
            or LIVE_CONFIG.get("CURRENT_RESOLVED_MARKET_TYPE")
            or ""
        ),
    }

    if bool(LIVE_CONFIG.get("TRADE_INTENT_TRACE", True)):
        LIVE_CONFIG["LAST_TRADE_INTENT"] = intent
        log_to_file(
            f"🧾 [TRADE INTENT] {mode} {ticker} {side} "
            f"qty={qty_value:g} signal={signal} conf={confidence_value:.0f} "
            f"source={intent['source']}"
        )
    return intent

def risk_gate(mode, ticker, side, qty=0, is_manual=False, intent=None, is_market_close=False, check_equity=False, existing_position=False):
    """주문 직전 중앙 Risk Gate. 상세 차단 사유를 반환한다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    try:
        qty_value = float(qty or 0)
    except Exception:
        qty_value = 0.0

    checks = []
    blocks = []

    def check(name, passed, detail=""):
        item = {
            "name": name,
            "passed": bool(passed),
            "detail": str(detail or "")[:180],
        }
        checks.append(item)
        if not passed:
            blocks.append(item)

    check("MODE", mode in ("KOR", "USA"), f"mode={mode}")
    check("TICKER", bool(ticker), f"ticker={ticker}")
    check("SIDE", side in ("BUY", "SELL"), f"side={side}")
    check("QTY", qty_value > 0, f"qty={qty_value:g}")
    check(
        "ENGINE_RUNNING",
        bool(IS_ENGINE_RUNNING) or bool(is_manual),
        f"running={IS_ENGINE_RUNNING}",
    )

    if side == "BUY":
        check(
            "BUY_DISABLED",
            not bool(BUY_DISABLED) or bool(is_manual),
            f"BUY_DISABLED={BUY_DISABLED}",
        )

        # 9.29.2: 당일 Equity 손실한도는 실제 자동매매 직전에만 확인한다.
        # stop_loss_thread의 주기적 계좌 감시는 제거하고, BUY 주문 시점의
        # KIS 실제 계좌 평가금액으로 한도를 판단한다.
        # SELL/청산은 Equity 손실한도 때문에 막지 않는다.
        if check_equity and not is_manual and mode in ("KOR", "USA"):
            try:
                equity_risk = update_daily_equity_risk(
                    mode=mode,
                    force=True,
                    reason="PRE_TRADE",
                )
                equity_shutdown = bool(equity_risk.get("shutdown", False))
                equity_loss = float(equity_risk.get("loss_pct", 0) or 0)
                equity_limit = float(equity_risk.get("limit_pct", 0) or 0)
                check(
                    "DAILY_EQUITY_LOSS_LIMIT",
                    not equity_shutdown,
                    f"loss={equity_loss:.2f}%/{equity_limit:.2f}%",
                )
            except Exception as equity_e:
                check(
                    "DAILY_EQUITY_LOSS_LIMIT",
                    False,
                    f"계좌 Equity 확인 실패: {type(equity_e).__name__}",
                )

        check(
            "TRADING_SHUTDOWN",
            not bool(TRADING_SHUTDOWN_TODAY) or bool(is_manual),
            f"shutdown={TRADING_SHUTDOWN_TODAY}",
        )
        if not is_manual:
            now = time.time()
            check(
                "STOP_LOSS_IN_PROGRESS",
                not bool(STOP_LOSS_IN_PROGRESS),
                "손절 진행 중" if STOP_LOSS_IN_PROGRESS else "clear",
            )
            global_cd = float(STOP_LOSS_COOLDOWN_UNTIL or 0.0)
            check(
                "STOP_LOSS_GLOBAL_COOLDOWN",
                now >= global_cd,
                f"remaining={max(0, int(global_cd - now))}s"
                if now < global_cd else "clear",
            )
            ticker_cd = float(STOP_LOSS_COOLDOWN_DICT.get(ticker, 0.0) or 0.0)
            check(
                "STOP_LOSS_TICKER_COOLDOWN",
                now >= ticker_cd,
                f"remaining={max(0, int(ticker_cd - now))}s"
                if now < ticker_cd else "clear",
            )
            max_day_trades = int(
                LIVE_CONFIG.get("MAX_DAILY_TRADES", 6) or 6
            )
            check(
                "MAX_DAILY_TRADES",
                bool(existing_position) or TODAY_TRADE_COUNT < max_day_trades,
                (
                    f"{TODAY_TRADE_COUNT}/{max_day_trades} | existing position transaction"
                    if existing_position
                    else f"{TODAY_TRADE_COUNT}/{max_day_trades}"
                ),
            )

    _market_close_state = (LIVE_CONFIG.get("MARKET_CLOSE_LIQUIDATION") or {}).get(mode) or {}
    _market_close_active = bool(_market_close_state.get("active"))
    if not is_manual and not is_market_close:
        check(
            "MARKET_CLOSE_IN_PROGRESS",
            not _market_close_active,
            f"{mode} 장마감 청산 진행 중" if _market_close_active else "clear",
        )

    # execute_order()가 이미 ORDER_LOCK을 보유한 경우에는 재검사하지 않는다.
    if not is_manual and not bool(LIVE_CONFIG.get("_EXECUTE_ORDER_LOCK_HELD", False)):
        acquired = ORDER_LOCK.acquire(timeout=0.05)
        if acquired:
            ORDER_LOCK.release()
        check(
            "ORDER_LOCK_AVAILABLE",
            acquired,
            "다른 주문 실행 중" if not acquired else "clear",
        )

    # Legacy AI_FINAL_DIRECTION is saved-state metadata only; it is not an AI or order gate.
    allowed = not blocks
    result = {
        "allowed": allowed,
        "mode": mode,
        "ticker": ticker,
        "side": side,
        "qty": qty_value,
        "checks": checks,
        "blocks": blocks,
        "intent_id": (intent or {}).get("intent_id", ""),
        "timestamp": time.time(),
    }
    LIVE_CONFIG["LAST_RISK_GATE"] = result

    if allowed:
        log_to_file(
            f"🛡️ [RISK GATE] ALLOW {mode} {ticker} {side} qty={qty_value:g}"
        )
    else:
        reasons = " | ".join(
            f"{x['name']}={x['detail']}" for x in blocks
        )
        log_to_file(
            f"🛑 [RISK GATE] BLOCK {mode} {ticker} {side} "
            f"qty={qty_value:g} | {reasons}"
        )
    return result

def preflight_trade(
    mode, ticker, side, qty=0, signal="NEUTRAL",
    confidence=0, source="AUTO", reason="", is_manual=False, df=None,
    is_market_close=False, check_equity=False, existing_position=False
):
    """주문 전 기본검사 + Risk Gate. 주문 API는 호출하지 않는다."""
    mode = str(mode or "").upper().strip()
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()

    if ticker in (USA_LEV, USA_INV):
        mode = "USA"
    elif ticker in (KOR_LEV, KOR_INV):
        mode = "KOR"

    checks = []
    blocks = []

    def check(name, passed, detail=""):
        item = {
            "name": name,
            "passed": bool(passed),
            "detail": str(detail or "")[:180],
        }
        checks.append(item)
        if not passed:
            blocks.append(item)

    check("MODE", mode in ("KOR", "USA"), f"mode={mode}")
    check("TICKER", bool(ticker), f"ticker={ticker}")
    check("SIDE", side in ("BUY", "SELL"), f"side={side}")

    try:
        qty_value = float(qty or 0)
    except Exception:
        qty_value = 0.0
    check("QTY", qty_value > 0, f"qty={qty_value:g}")
    check(
        "ENGINE_RUNNING",
        bool(IS_ENGINE_RUNNING) or bool(is_manual),
        f"running={IS_ENGINE_RUNNING}",
    )

    _market_close_state = (LIVE_CONFIG.get("MARKET_CLOSE_LIQUIDATION") or {}).get(mode) or {}
    _market_close_active = bool(_market_close_state.get("active"))
    if not is_manual and not is_market_close:
        check(
            "MARKET_CLOSE_IN_PROGRESS",
            not _market_close_active,
            f"{mode} 장마감 청산 진행 중" if _market_close_active else "clear",
        )

    if not is_manual and df is not None:
        try:
            rows = len(df)
        except Exception:
            rows = 0
        check("MARKET_DATA", rows >= 3, f"bars={rows}")

    intent = build_trade_intent(
        mode=mode,
        ticker=ticker,
        side=side,
        qty=qty_value,
        signal=signal,
        confidence=confidence,
        source=source,
        reason=reason,
        is_manual=is_manual,
    )

    if blocks:
        result = {
            "allowed": False,
            "stage": "PREFLIGHT",
            "mode": mode,
            "ticker": ticker,
            "side": side,
            "qty": qty_value,
            "checks": checks,
            "blocks": blocks,
            "intent": intent,
            "timestamp": time.time(),
        }
        LIVE_CONFIG["LAST_PREFLIGHT"] = result
        reasons = " | ".join(
            f"{x['name']}={x['detail']}" for x in blocks
        )
        log_to_file(
            f"🛑 [PRE-FLIGHT] BLOCK {mode} {ticker} {side} "
            f"qty={qty_value:g} | {reasons}"
        )
        return result

    if bool(LIVE_CONFIG.get("RISK_GATE_ENABLED", True)):
        gate = risk_gate(
            mode=mode,
            ticker=ticker,
            side=side,
            qty=qty_value,
            is_manual=is_manual,
            intent=intent,
            is_market_close=is_market_close,
            check_equity=check_equity,
            existing_position=existing_position,
        )
    else:
        gate = {
            "allowed": True,
            "checks": [
                {
                    "name": "RISK_GATE_ENABLED",
                    "passed": True,
                    "detail": "disabled",
                }
            ],
            "blocks": [],
            "intent_id": intent.get("intent_id", ""),
        }
    result = {
        "allowed": bool(gate.get("allowed")),
        "stage": "RISK_GATE",
        "mode": mode,
        "ticker": ticker,
        "side": side,
        "qty": qty_value,
        "checks": checks + (gate.get("checks") or []),
        "blocks": gate.get("blocks") or [],
        "intent": intent,
        "risk_gate": gate,
        "timestamp": time.time(),
    }
    LIVE_CONFIG["LAST_PREFLIGHT"] = result

    if result["allowed"]:
        log_to_file(
            f"✅ [PRE-FLIGHT] ALLOW {mode} {ticker} {side} qty={qty_value:g}"
        )
    else:
        reasons = " | ".join(
            f"{x['name']}={x['detail']}" for x in result["blocks"]
        )
        log_to_file(
            f"🛑 [PRE-FLIGHT] BLOCK {mode} {ticker} {side} "
            f"qty={qty_value:g} | {reasons}"
        )
    return result

def _apply_trade_chop_breaker(mode, signal, quant_result=None, entry_allowed=True):
    """Pause new entries for the rest of the market trade date after two actionable flips inside 45 minutes."""
    mode = str(mode or "").upper().strip()
    direction = _ai_norm_direction(signal)
    if (
        mode not in ("KOR", "USA")
        or direction not in ("BULLISH", "BEARISH")
        or not bool(LIVE_CONFIG.get("CHOP_BREAKER_ENABLED", True))
    ):
        return bool(entry_allowed)

    state_map = LIVE_CONFIG.get("_CHOP_BREAKER_STATE") or {}
    if not isinstance(state_map, dict):
        state_map = {}
    date_key = _session_date(mode)
    now_ts = time.time()
    state = state_map.get(mode) or {}
    if not isinstance(state, dict) or str(state.get("session_date") or "") != date_key:
        baseline = _ai_norm_direction(LIVE_CONFIG.get("LAST_EXECUTED_SIGNAL") or "")
        state = {
            "session_date": date_key,
            "last_direction": baseline if baseline in ("BULLISH", "BEARISH") else "",
            "last_transition_bar_key": "",
            "transitions": [],
            "paused": False,
            "pause_reason": "",
            "paused_at": 0.0,
        }

    window_sec = max(
        5 * 60.0,
        float(LIVE_CONFIG.get("CHOP_BREAKER_WINDOW_MINUTES", 45) or 45) * 60.0,
    )
    transitions = state.get("transitions") or []
    if not isinstance(transitions, list):
        transitions = []
    transitions = [
        item for item in transitions
        if isinstance(item, dict)
        and 0 <= now_ts - float(item.get("ts", 0) or 0) <= window_sec
    ]
    state["transitions"] = transitions
    state_map[mode] = state
    LIVE_CONFIG["_CHOP_BREAKER_STATE"] = state_map

    if bool(state.get("paused", False)):
        log_event_keepalive(
            f"{mode}_CHOP_BREAKER_PAUSED",
            f"🛑 [CHOP CIRCUIT BREAKER] {mode} 당일 신규진입 중단 유지 "
            f"| {state.get('pause_reason') or '45분 내 방향전환 반복'} "
            "| 기존 포지션 청산·손절은 허용",
            interval_sec=300,
        )
        return False

    # A blocked/WAIT candidate is not an attempted trade and does not count toward the breaker.
    # AUTO state is irrelevant here; confirmed strategy decisions remain observable.
    if not bool(entry_allowed):
        return bool(entry_allowed)

    bar_key = ""
    if isinstance(quant_result, dict):
        bar_key = str(
            quant_result.get("EMA520_BAR_KEY")
            or quant_result.get("MAJOR_SWING_3M_BAR_KEY")
            or quant_result.get("MAJOR_SWING_3M_TRIGGER_BAR_KEY")
            or ""
        ).strip()
    if not bar_key:
        _bar_now_kst = _as_kst_datetime()
        bar_key = (
            _bar_now_kst.strftime("%Y%m%d%H%M")
            if mode == "KOR"
            else _bar_now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d%H%M")
        )

    last_direction = str(state.get("last_direction") or "").upper().strip()
    if last_direction not in ("BULLISH", "BEARISH"):
        state["last_direction"] = direction
        state["last_seen_bar_key"] = bar_key
        state_map[mode] = state
        LIVE_CONFIG["_CHOP_BREAKER_STATE"] = state_map
        return bool(entry_allowed)

    if direction != last_direction:
        last_transition_bar_key = str(state.get("last_transition_bar_key") or "")
        state["last_direction"] = direction
        if bar_key != last_transition_bar_key:
            transitions.append({
                "ts": now_ts,
                "from": last_direction,
                "to": direction,
                "bar_key": bar_key,
            })
            transitions = transitions[-20:]
            state["transitions"] = transitions
            state["last_transition_bar_key"] = bar_key
            limit = max(2, int(LIVE_CONFIG.get("CHOP_BREAKER_SWITCH_LIMIT", 2) or 2))
            if len(transitions) >= limit:
                state["paused"] = True
                state["paused_at"] = now_ts
                state["pause_reason"] = (
                    f"{len(transitions)}회 방향전환/{window_sec / 60:.0f}분"
                )
                log_to_file(
                    f"🛑 [CHOP CIRCUIT BREAKER] {mode} 당일 신규진입 중단 "
                    f"| {state['pause_reason']} | 마지막 {last_direction}→{direction} "
                    f"| bar={bar_key} | 청산·손절은 계속 허용"
                )
                try:
                    send_telegram_message(
                        f"🛑 [CHOP CIRCUIT BREAKER] {mode}\\n"
                        f"• {state['pause_reason']} 감지\\n"
                        "• 오늘 남은 시간 신규 자동진입을 중단합니다.\\n"
                        "• 기존 포지션 청산·하드/소프트스탑은 계속 허용합니다.\\n"
                        "• 다음 거래일에 자동 초기화됩니다."
                    )
                except Exception as send_error:
                    log_to_file(
                        f"⚠️ [CHOP CIRCUIT BREAKER] Telegram 실패: "
                        f"{type(send_error).__name__}: {send_error}"
                    )
                try:
                    save_engine_state()
                except Exception as save_error:
                    log_to_file(
                        f"⚠️ [CHOP CIRCUIT BREAKER] 상태 저장 실패: "
                        f"{type(save_error).__name__}: {save_error}"
                    )
        state_map[mode] = state
        LIVE_CONFIG["_CHOP_BREAKER_STATE"] = state_map

    return not bool(state.get("paused", False))

def update_rapid_move_guard(mode, source_df=None):
    """Pause new automatic BUYs after a sharp completed-bar move; never block exits/stops."""
    mode = str(mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return {"active": False}
    states = LIVE_CONFIG.setdefault("_RAPID_MOVE_GUARD_STATE", {})
    st = states.setdefault(mode, {
        "active": False, "until": 0.0, "bar": "", "stable": 0, "reason": "", "alert": 0.0,
        "direction": "NEUTRAL", "direction_icon": "🟡", "direction_label": "방향 판정 보류", "direction_basis": "",
    })
    now = time.time()
    if not LIVE_CONFIG.get("RAPID_MOVE_GUARD_ENABLED", True):
        st.update({"active": False, "until": 0.0, "stable": 0, "reason": ""})
        return dict(st)
    if source_df is None or getattr(source_df, "empty", True):
        return dict(st)
    try:
        raw = source_df.copy()
        def nums(names):
            for name in names:
                if name in raw.columns:
                    v = pd.to_numeric(raw[name].astype(str).str.replace(",", "", regex=False), errors="coerce")
                    if v.notna().any():
                        return v.reset_index(drop=True)
            return pd.Series([float("nan")] * len(raw))
        c = nums(["stck_prpr", "close", "Close", "last"])
        h = nums(["stck_hgpr", "high", "High"])
        l = nums(["stck_lwpr", "low", "Low"])
        h = h.fillna(c); l = l.fillna(c)
        source_tz = ZoneInfo("America/New_York" if mode == "USA" else "Asia/Seoul")
        now_min = _as_kst_datetime().replace(second=0, microsecond=0, tzinfo=None)
        stamps = []
        for i in range(len(raw)):
            row = raw.iloc[i]; stamp = pd.NaT
            digits = re.sub(r"\D", "", str(row.get("minute_key", "") or ""))
            if len(digits) >= 12:
                stamp = pd.to_datetime(digits[:12], format="%Y%m%d%H%M", errors="coerce")
            if pd.isna(stamp):
                d = re.sub(r"\D", "", str(row.get("stck_bsop_date", "") or ""))[:8]
                t = re.sub(r"\D", "", str(row.get("stck_cntg_hour", "") or ""))
                if len(d) == 8 and t:
                    if len(t) <= 4:
                        stamp = pd.to_datetime(d + t.zfill(4), format="%Y%m%d%H%M", errors="coerce")
                    else:
                        stamp = pd.to_datetime(d + t.zfill(6)[-6:], format="%Y%m%d%H%M%S", errors="coerce")
            if pd.isna(stamp):
                for col in ("datetime", "timestamp", "time"):
                    v = row.get(col)
                    if v is not None and not isinstance(v, (int, float)):
                        stamp = pd.to_datetime(v, errors="coerce")
                        if pd.notna(stamp):
                            # Normalize the source timestamp to KST after parsing.
                            break
            if pd.isna(stamp) and isinstance(source_df.index[i], (datetime, pd.Timestamp)):
                stamp = pd.to_datetime(source_df.index[i], errors="coerce")
                # Normalize the source timestamp to KST after parsing.
            if pd.notna(stamp):
                stamp = pd.Timestamp(stamp)
                if stamp.tzinfo is None:
                    stamp = stamp.tz_localize(
                        source_tz, ambiguous="NaT", nonexistent="shift_forward"
                    )
                if pd.notna(stamp) and stamp.tzinfo is not None:
                    stamp = stamp.tz_convert(ZoneInfo("Asia/Seoul")).tz_localize(None)
            stamps.append(stamp)
        w = pd.DataFrame({"ts": pd.to_datetime(stamps, errors="coerce"), "c": c, "h": h, "l": l})
        w = w.dropna(subset=["ts", "c", "h", "l"])
        if not w.empty:
            w["ts"] = w["ts"].dt.floor("min")
            w = w[w["ts"] < now_min].sort_values("ts").drop_duplicates("ts", keep="last").reset_index(drop=True)
        if len(w) < 6:
            return dict(st)
        key = w["ts"].iloc[-1].strftime("%Y%m%d%H%M")
        closes = w["c"].astype(float).reset_index(drop=True)
        prev, cur, c3, c5 = map(float, (closes.iloc[-2], closes.iloc[-1], closes.iloc[-4], closes.iloc[-6]))
        if min(prev, cur, c3, c5) <= 0:
            return dict(st)
        m1 = (cur / prev - 1) * 100
        m3 = (cur / c3 - 1) * 100
        m5 = (cur / c5 - 1) * 100
        rng = max(0.0, (float(w["h"].iloc[-1]) - float(w["l"].iloc[-1])) / prev * 100)
        suf = "USA" if mode == "USA" else "KOR"
        dflt = (1.50, 2.50, 3.50, 2.00) if mode == "USA" else (0.60, 1.00, 1.50, 0.90)
        t1, t3, t5, tr = [
            max(0.01, float(LIVE_CONFIG.get(f"RAPID_MOVE_GUARD_{k}_PCT_{suf}", d) or d))
            for k, d in zip(("1M", "3M", "5M", "RANGE"), dflt)
        ]
        ratios = [("1분 변화", abs(m1) / t1, abs(m1), t1), ("3분 변화", abs(m3) / t3, abs(m3), t3),
                  ("5분 변화", abs(m5) / t5, abs(m5), t5), ("1분 고저폭", rng / tr, rng, tr)]
        worst = max(ratios, key=lambda x: x[1])
        shock = worst[1] >= 1
        reason = f"{worst[0]} {worst[2]:.2f}% (기준 {worst[3]:.2f}%)" if shock else ""
        direction_info = classify_rapid_move_direction(worst[0], m1, m3, m5) if shock else None
        prior_active = bool(st.get("active"))
        if key != st.get("bar", ""):
            st["bar"] = key
            if shock:
                pause = max(30.0, float(LIVE_CONFIG.get("RAPID_MOVE_GUARD_PAUSE_SEC", 180.0) or 180.0))
                prior_direction = str(st.get("direction") or "NEUTRAL").upper()
                direction_changed = prior_direction != direction_info["direction"]
                st.update({
                    "active": True,
                    "until": max(float(st.get("until", 0) or 0), now + pause),
                    "stable": 0,
                    "reason": reason,
                    "direction": direction_info["direction"],
                    "direction_icon": direction_info["icon"],
                    "direction_label": direction_info["label"],
                    "direction_basis": direction_info["basis"],
                    "direction_move_pct": direction_info["move_pct"],
                })
                _direction_value = direction_info.get("move_pct")
                _direction_detail = (
                    f"{_direction_value:+.2f}% / {direction_info['basis']}"
                    if _direction_value is not None else direction_info["basis"]
                )
                if not prior_active or direction_changed or now - float(st.get("alert", 0) or 0) >= pause:
                    st["alert"] = now
                    log_to_file(
                        f"🚨 [RAPID MOVE GUARD] {mode} ON | "
                        f"{direction_info['icon']} {direction_info['label']} ({_direction_detail}) | "
                        f"{reason} | 1m={m1:+.2f}% 3m={m3:+.2f}% 5m={m5:+.2f}% range={rng:.2f}%"
                    )
                    try:
                        send_telegram_message(
                            f"{direction_info['icon']} [RAPID MOVE GUARD] {mode}\n"
                            f"• 급변동 방향: {direction_info['icon']} {direction_info['label']} ({_direction_detail})\n"
                            f"• 1분 {m1:+.2f}% / 3분 {m3:+.2f}% / 5분 {m5:+.2f}%\n"
                            f"• 최근 1분 고저폭: {rng:.2f}% | 감지 기준: {reason}\n"
                            f"• 신규 자동매수 최소 {pause:.0f}초 차단, 이후 완료봉 안정 확인\n"
                            "• 기존 보유·청산·하드/소프트스탑 감시는 계속합니다.\n"
                            "• 방향 표시는 급변동 방향이며 BOS 최종 방향 신호와는 별개입니다."
                        )
                    except Exception as e:
                        log_to_file(f"⚠️ [RAPID MOVE GUARD] Telegram 실패: {e}")
            elif st.get("active"):
                calm = abs(m1) < t1 * 0.5 and rng < tr * 0.6 and abs(m3) < t3 and abs(m5) < t5
                st["stable"] = int(st.get("stable", 0) or 0) + 1 if calm else 0
        required = max(1, int(LIVE_CONFIG.get("RAPID_MOVE_GUARD_STABLE_BARS", 2) or 2))
        if st.get("active") and now >= float(st.get("until", 0) or 0) and int(st.get("stable", 0) or 0) >= required:
            st.update({"active": False, "until": 0.0, "stable": 0, "reason": ""})
            try:
                send_telegram_message(
                    f"✅ [RAPID MOVE GUARD] {mode} 정상화\n"
                    f"• 최소 차단시간 경과 + 완료봉 {required}개 안정 확인 → 신규 자동매수 차단 해제\n"
                    "• 기존 추세·주문 필터는 그대로 적용됩니다."
                )
            except Exception as e:
                log_to_file(f"⚠️ [RAPID MOVE GUARD] 복구 알림 실패: {e}")
            log_to_file(f"✅ [RAPID MOVE GUARD] {mode} OFF | stable_bars={required}")
        states[mode] = st
        return {**st, "move_1m_pct": m1, "move_3m_pct": m3, "move_5m_pct": m5, "candle_range_pct": rng}
    except Exception as exc:
        log_event_keepalive(f"RAPID_MOVE_GUARD_ERROR_{mode}", f"⚠️ [RAPID MOVE GUARD] {mode} 계산 실패: {type(exc).__name__}: {exc}", interval_sec=120)
        return dict(st)

def _extract_order_number(response_json):
    output=response_json.get("output") or response_json.get("output1") or {}
    if isinstance(output,list): output=output[0] if output else {}
    if not isinstance(output,dict): return "", ""
    order_no=str(output.get("ODNO") or output.get("odno") or output.get("order_no") or output.get("ORD_NO") or "").strip()
    order_org=str(output.get("KRX_FWDG_ORD_ORGNO") or output.get("ord_orgno") or output.get("ORD_ORGNO") or "").strip()
    return order_no, order_org

def _num_from_row(row, exact=(), tokens=()):
    if not isinstance(row,dict): return None
    data={str(k).lower():v for k,v in row.items()}
    for k in exact:
        if k.lower() in data:
            try:
                v=float(str(data[k.lower()]).replace(",","").strip())
                if np.isfinite(v): return v
            except Exception: pass
    for k,v0 in data.items():
        if all(t.lower() in k for t in tokens):
            try:
                v=float(str(v0).replace(",","").strip())
                if np.isfinite(v): return v
            except Exception: pass
    return None

def _query_order_fill(ticker, side, mode, order_no, requested_qty):
    """KIS 주문체결조회에서 실제 체결수량/가격을 조회한다."""
    ticker=str(ticker or "").upper().strip(); side=str(side or "").upper().strip(); mode=str(mode or "").upper().strip()
    order_no=str(order_no or "").strip(); requested_qty=float(requested_qty or 0)
    if not order_no or mode not in ("KOR","USA"): return {"status":"UNKNOWN","filled_qty":0.0,"avg_fill_price":0.0}
    if mode=="KOR":
        url=f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-daily-ccld"
        is_mock="openapivts" in CONFIG.get("URL_BASE","")
        tr_ids=["VTTC0081R","VTTC8001R"] if is_mock else ["TTTC0081R","TTTC8001R"]
        today=datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d")
    else:
        url=f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-ccnl"
        is_mock="openapivts" in CONFIG.get("URL_BASE","")
        tr_ids=["VTTS3035R"] if is_mock else ["TTTS3035R"]
        today=_as_kst_datetime().astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d")
    for tr_id in tr_ids:
        try:
            if mode=="KOR":
                params={"CANO":CONFIG.get("CANO"),"ACNT_PRDT_CD":CONFIG.get("ACNT_CD","01"),"INQR_STRT_DT":today,"INQR_END_DT":today,"SLL_BUY_DVSN_CD":"01" if side=="SELL" else "02","INQR_DVSN":"00","PDNO":ticker,"CCLD_DVSN":"00","ORD_GNO_BRNO":"","ODNO":order_no,"INQR_DVSN_3":"00","INQR_DVSN_1":"","INQR_DVSN_2":"","CTX_AREA_FK100":"","CTX_AREA_NK100":""}
            else:
                exchange=_usa_exchange_for_ticker(ticker)
                params={"CANO":CONFIG.get("CANO"),"ACNT_PRDT_CD":CONFIG.get("ACNT_CD","01"),"PDNO":ticker,"ORD_STRT_DT":today,"ORD_END_DT":today,"SLL_BUY_DVSN":"01" if side=="SELL" else "02","CCLD_NCCS_DVSN":"00","OVRS_EXCG_CD":exchange,"SORT_SQN":"DS","ORD_DT":"","ORD_GNO_BRNO":"","ODNO":order_no,"CTX_AREA_NK200":"","CTX_AREA_FK200":""}
            res=kis_request("GET",url,headers=build_headers(tr_id),params=params,timeout=7).json()
            if res.get("rt_cd")!="0": continue
            output=res.get("output1") if res.get("output1") is not None else res.get("output")
            rows=output if isinstance(output,list) else ([output] if isinstance(output,dict) else [])
            matched=[]
            for row in rows:
                if not isinstance(row,dict): continue
                ro=str(row.get("odno") or row.get("ODNO") or row.get("order_no") or "").strip()
                rt=str(row.get("pdno") or row.get("PDNO") or row.get("ovrs_pdno") or "").strip().upper()
                if ro and ro!=order_no: continue
                if rt and rt!=ticker: continue
                matched.append(row)
            if not matched: continue
            filled=0.0; value=0.0; price_found=False
            for row in matched:
                if mode=="KOR":
                    fq=_num_from_row(row,("tot_ccld_qty","tot_ccld_qty1","ccld_qty","cntg_qty","exec_qty"),("ccld","qty"))
                    fp=_num_from_row(row,("avg_prvs","avg_ccld_unpr","ccld_unpr","exec_price","fill_price"),("ccld","unpr"))
                else:
                    fq=_num_from_row(row,("ft_ccld_qty","ovrs_ccld_qty","ccld_qty","exec_qty","filled_qty"),("ccld","qty"))
                    fp=_num_from_row(row,("ft_ccld_unpr3","ft_ccld_unpr","ovrs_ccld_unpr","ccld_unpr","exec_price","fill_price"),("ccld","unpr"))
                if fq is None: continue
                fq=max(0.0,float(fq)); filled+=fq
                if fp is not None and fp>0: value+=fq*float(fp); price_found=True
            avg=(value/filled) if price_found and filled>0 else 0.0
            status="FILLED" if filled>=requested_qty and requested_qty>0 else ("PARTIAL" if filled>0 else "NO_FILL")
            return {"status":status,"filled_qty":filled,"avg_fill_price":avg,"order_no":order_no,"source":f"KIS_CCLD:{tr_id}"}
        except Exception as e:
            log_to_file(f"⚠️ [ORDER_VERIFY] {mode} {ticker} 체결조회 실패 ({tr_id}): {e}")
    return {"status":"UNKNOWN","filled_qty":0.0,"avg_fill_price":0.0,"order_no":order_no,"source":"UNVERIFIED"}

def verify_order_fill(ticker, side, mode, requested_qty, order_no="", pre_snapshot=None):
    """Wait up to 30 seconds for the exact BUY/SELL order and track partial fills."""
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    mode = str(mode or "").upper().strip()
    requested_qty = max(0.0, float(requested_qty or 0))
    pre_snapshot = pre_snapshot or _get_position_snapshot(mode, ticker)

    timeout = max(1.0, float(LIVE_CONFIG.get("ORDER_RETRY_TIMEOUT_SEC", 30.0) or 30.0))
    interval = max(0.5, float(LIVE_CONFIG.get("ORDER_FILL_VERIFY_INTERVAL_SEC", 2.0) or 2.0))
    balance_interval = max(
        2.0, float(LIVE_CONFIG.get("ORDER_BALANCE_VERIFY_INTERVAL_SEC", 5.0) or 5.0)
    )
    deadline = time.time() + timeout
    next_balance_check = 0.0
    last = {
        "status": "PENDING",
        "filled_qty": 0.0,
        "avg_fill_price": 0.0,
        "order_no": order_no,
        "source": "UNVERIFIED",
    }

    while True:
        now = time.time()
        if order_no:
            try:
                query = _query_order_fill(ticker, side, mode, order_no, requested_qty) or {}
                query_status = str(query.get("status") or "UNKNOWN").upper()
                query_filled = min(
                    requested_qty,
                    max(0.0, float(query.get("filled_qty", 0) or 0)),
                )
                if query_status == "FILLED" and query_filled >= requested_qty - 1e-6:
                    return {
                        **query,
                        "status": "FILLED",
                        "filled_qty": query_filled,
                        "order_no": order_no,
                    }
                if query_filled > float(last.get("filled_qty", 0) or 0):
                    last = {
                        **query,
                        "status": "PARTIAL",
                        "filled_qty": query_filled,
                        "order_no": order_no,
                    }
            except Exception as query_error:
                log_to_file(
                    f"⚠️ [ORDER_VERIFY] {mode} {ticker} {side} 체결조회 실패: "
                    f"{type(query_error).__name__}: {query_error}"
                )

        # Account snapshots are refreshed every five seconds, not on every
        # order-status poll, to avoid excessive KIS balance API traffic.
        if now >= next_balance_check:
            try:
                _, post_cash, post_holdings = account_balance(mode=mode, force=True)
                post_info = (post_holdings or {}).get(ticker) or {}
                post_qty = float(post_info.get("qty", 0) or 0)
                post_avg = float(post_info.get("avg_price", 0) or 0)
                pre_qty = float(pre_snapshot.get("qty", 0) or 0)
                pre_avg = float(pre_snapshot.get("avg_price", 0) or 0)
                pre_cash = float(pre_snapshot.get("cash", 0) or 0)

                if side == "BUY":
                    balance_filled = max(0.0, post_qty - pre_qty)
                    balance_avg = 0.0
                    if balance_filled > 0 and post_avg > 0:
                        balance_avg = (
                            (post_avg * post_qty - pre_avg * pre_qty) / balance_filled
                            if pre_qty > 0 and pre_avg > 0
                            else post_avg
                        )
                else:
                    balance_filled = max(0.0, pre_qty - post_qty)
                    balance_avg = 0.0
                    cash_delta = float(post_cash or 0) - pre_cash
                    if balance_filled > 0 and cash_delta > 0:
                        balance_avg = cash_delta / balance_filled

                if balance_filled >= requested_qty and requested_qty > 0:
                    return {
                        "status": "FILLED",
                        "filled_qty": min(requested_qty, balance_filled),
                        "avg_fill_price": balance_avg,
                        "order_no": order_no,
                        "source": "BALANCE_DELTA",
                    }
                if balance_filled > float(last.get("filled_qty", 0) or 0):
                    last = {
                        "status": "PARTIAL",
                        "filled_qty": min(requested_qty, balance_filled),
                        "avg_fill_price": balance_avg,
                        "order_no": order_no,
                        "source": "BALANCE_DELTA",
                    }
            except Exception as balance_error:
                log_to_file(
                    f"⚠️ [ORDER_VERIFY] {mode} {ticker} 잔고 변화 확인 실패: "
                    f"{type(balance_error).__name__}: {balance_error}"
                )
            next_balance_check = time.time() + balance_interval

        if time.time() >= deadline:
            break
        time.sleep(min(interval, max(0.1, deadline - time.time())))

    if float(last.get("filled_qty", 0) or 0) > 0:
        last["status"] = "PARTIAL"
        return last
    return {
        "status": "PENDING",
        "filled_qty": 0.0,
        "avg_fill_price": 0.0,
        "order_no": order_no,
        "source": last.get("source", "UNVERIFIED"),
    }

def query_working_order_presence(ticker, side, mode, order_no):
    """Check whether this exact order remains cancellable in KIS open-order listings."""
    ticker = str(ticker or "").upper().strip()
    side = str(side or "").upper().strip()
    mode = str(mode or "").upper().strip()
    order_no = str(order_no or "").strip()
    if not ticker or side not in ("BUY", "SELL") or mode not in ("KOR", "USA") or not order_no:
        return {"status": "UNKNOWN", "source": "INVALID_ARGUMENT"}

    is_mock = "openapivts" in str(CONFIG.get("URL_BASE", "")).lower()
    if mode == "KOR":
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/inquire-psbl-rvsecncl"
        tr_id = "VTTC0084R" if is_mock else "TTTC0084R"
        params = {
            "CANO": CONFIG.get("CANO"),
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "INQR_DVSN_1": "0",
            "INQR_DVSN_2": "1" if side == "SELL" else "2",
            "CTX_AREA_FK100": "",
            "CTX_AREA_NK100": "",
        }
        order_fields = ("odno", "ODNO", "ord_no", "order_no")
        ticker_fields = ("pdno", "PDNO", "mksc_shrn_iscd")
        next_fields = ("ctx_area_nk100", "ctx_area_fk100")
    else:
        url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/inquire-nccs"
        # KIS documents TTTS3018R for the unfilled-overseas-order inquiry.
        tr_id = "TTTS3018R"
        params = {
            "CANO": CONFIG.get("CANO"),
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "OVRS_EXCG_CD": _usa_exchange_for_ticker(ticker),
            "SORT_SQN": "DS",
            "CTX_AREA_FK200": "",
            "CTX_AREA_NK200": "",
        }
        order_fields = ("odno", "ODNO", "order_no")
        ticker_fields = ("pdno", "PDNO", "ovrs_pdno")
        next_fields = ("ctx_area_nk200", "ctx_area_fk200")

    try:
        response = kis_request(
            "GET", url, headers=build_headers(tr_id), params=params, timeout=7
        )
        payload = response.json()
        if str(payload.get("rt_cd")) != "0":
            return {
                "status": "UNKNOWN",
                "source": f"KIS_OPEN_ORDERS:{tr_id}",
                "reason": str(payload.get("msg1") or payload.get("msg_cd") or "KIS_QUERY_FAILED"),
            }

        if "output" in payload:
            output = payload.get("output")
        elif "output1" in payload:
            output = payload.get("output1")
        else:
            return {
                "status": "UNKNOWN",
                "source": f"KIS_OPEN_ORDERS:{tr_id}",
                "reason": "OPEN_ORDER_RESPONSE_MISSING_OUTPUT",
            }
        rows = output if isinstance(output, list) else ([output] if isinstance(output, dict) else [])
        for row in rows:
            if not isinstance(row, dict):
                continue
            row_order_no = next(
                (str(row.get(key) or "").strip() for key in order_fields if row.get(key) not in (None, "")),
                "",
            )
            row_ticker = next(
                (str(row.get(key) or "").strip().upper() for key in ticker_fields if row.get(key) not in (None, "")),
                ticker,
            )
            if row_order_no == order_no and row_ticker == ticker:
                return {
                    "status": "OPEN",
                    "source": f"KIS_OPEN_ORDERS:{tr_id}",
                    "order_no": order_no,
                }

        if any(str(payload.get(key) or "").strip() for key in next_fields):
            return {
                "status": "UNKNOWN",
                "source": f"KIS_OPEN_ORDERS:{tr_id}",
                "reason": "OPEN_ORDER_LIST_HAS_MORE_PAGES",
            }
        return {
            "status": "CLOSED",
            "source": f"KIS_OPEN_ORDERS:{tr_id}",
            "order_no": order_no,
        }
    except Exception as exc:
        log_to_file(
            f"⚠️ [ORDER OPEN VERIFY] {mode} {ticker} 미체결 주문 조회 실패 "
            f"| ODNO={order_no} | {type(exc).__name__}: {exc}"
        )
        return {
            "status": "UNKNOWN",
            "source": f"KIS_OPEN_ORDERS:{tr_id}",
            "reason": f"{type(exc).__name__}: {exc}",
        }



def _cancel_passive_entry_order(ticker, mode, order_no, order_orgno=""):
    """Cancel the unfilled remainder of a KIS U.S. limit order (BUY or SELL)."""
    ticker = str(ticker or "").upper().strip()
    mode = str(mode or "").upper().strip()
    order_no = str(order_no or "").strip()
    if mode != "USA" or not ticker or not order_no:
        return False
    try:
        _cancel_session = get_usa_session()
        _cancel_daytime = _cancel_session == "DAY"
        _cancel_mock = "openapivts" in str(CONFIG.get("URL_BASE", "")).lower()
        if _cancel_daytime and _cancel_mock:
            log_to_file(
                f"🛑 [USA DAY CANCEL] 모의 URL에서는 주간정정취소 TR ID가 확인되지 않아 취소 요청 차단 "
                f"| ticker={ticker} | ODNO={order_no}"
            )
            return False
        if _cancel_daytime:
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/daytime-order-rvsecncl"
            tr_id = "TTTS6038U"
        else:
            url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order-rvsecncl"
            tr_id = "TTTT1004U"
        exchange = "AMEX" if ticker in (USA_LEV, USA_INV) else "NASD"
        data = {
            "CANO": CONFIG.get("CANO"),
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "OVRS_EXCG_CD": exchange,
            "PDNO": ticker,
            "ORGN_ODNO": order_no,
            "RVSE_CNCL_DVSN_CD": "02",
            "ORD_QTY": "0",
            "OVRS_ORD_UNPR": "0",
            "ORD_SVR_DVSN_CD": "0",
        }
        res = kis_request("POST", url, headers=build_headers(tr_id), json=data, timeout=10).json()
        if str(res.get("rt_cd")) == "0":
            log_to_file(
                f"🧹 [SLIPPAGE GUARD] USA {ticker} 지정가 잔량 취소 접수 "
                f"| ODNO={order_no}"
            )
            return True
        log_to_file(
            f"⚠️ [SLIPPAGE GUARD] USA {ticker} 지정가 취소 실패 "
            f"| ODNO={order_no} | {res.get('msg1') or res.get('msg_cd') or 'unknown'}"
        )
        return False
    except Exception as e:
        log_to_file(
            f"⚠️ [SLIPPAGE GUARD] USA {ticker} 지정가 취소 예외 "
            f"| ODNO={order_no} | {type(e).__name__}: {e}"
        )
        return False

def cancel_working_order(ticker, mode, order_no, order_orgno=""):
    """Cancel the confirmed unfilled remainder of an automatic or market-close order."""
    ticker = str(ticker or "").upper().strip()
    mode = str(mode or "").upper().strip()
    order_no = str(order_no or "").strip()
    order_orgno = str(order_orgno or "").strip()
    if not ticker or not order_no:
        return False

    if mode == "USA":
        return _cancel_passive_entry_order(ticker, mode, order_no, order_orgno)

    if mode != "KOR" or not order_orgno:
        return False

    try:
        is_mock = "openapivts" in str(CONFIG.get("URL_BASE", "")).lower()
        url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-rvsecncl"
        tr_id = "VTTC0803U" if is_mock else "TTTC0803U"
        data = {
            "CANO": CONFIG.get("CANO"),
            "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
            "KRX_FWDG_ORD_ORGNO": order_orgno,
            "ORGN_ODNO": order_no,
            "ORD_DVSN": "01",
            "RVSE_CNCL_DVSN_CD": "02",
            "ORD_QTY": "0",
            "ORD_UNPR": "0",
            "QTY_ALL_ORD_YN": "Y",
        }
        response = kis_request(
            "POST", url, headers=build_headers(tr_id), json=data, timeout=8
        ).json()
        if str(response.get("rt_cd")) == "0":
            log_to_file(
                f"🧹 [MARKET CLOSE CANCEL] KOR {ticker} 미체결 잔량 취소 접수 "
                f"| ODNO={order_no}"
            )
            return True
        log_to_file(
            f"⚠️ [MARKET CLOSE CANCEL] KOR {ticker} 취소 실패 "
            f"| ODNO={order_no} | {response.get('msg1') or response.get('msg_cd')}"
        )
        return False
    except Exception as exc:
        log_to_file(
            f"⚠️ [MARKET CLOSE CANCEL] KOR {ticker} 취소 예외 "
            f"| ODNO={order_no} | {type(exc).__name__}: {exc}"
        )
        return False

def get_current_order_result():
    """Return only this thread's order result; never borrow another market's last order."""
    local_result = getattr(ORDER_RESULT_LOCAL, "last_result", None)
    if isinstance(local_result, dict):
        return dict(local_result)
    # Some accounting helpers run inside _execute_order_impl before the wrapper
    # has captured its thread-local result. Shared state is safe only in that
    # serialized transaction window.
    if bool(getattr(ORDER_RESULT_LOCAL, "transaction_active", False)):
        current = LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
        return dict(current) if isinstance(current, dict) else {}
    return {}


def install_trade_risk_runtime(namespace):
    """Install trade_risk_runtime functions into the shared server namespace."""
    names = (
        "get_buy_possible_qty",
        "get_buy_qty_with_retry",
        "wait_until_sold",
        "build_trade_intent",
        "risk_gate",
        "preflight_trade",
        "_apply_trade_chop_breaker",
        "update_rapid_move_guard",
        "_extract_order_number",
        "_num_from_row",
        "_query_order_fill",
        "verify_order_fill",
        "_cancel_passive_entry_order",
        "cancel_working_order",
        "query_working_order_presence",
        "get_current_order_result",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
