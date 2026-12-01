"""KIS BUY/SELL and order decision execution functions extracted from server.py."""
from __future__ import annotations

from server_runtime_binding import bind_server_function

def execute_buy(target_symbol, mode=None, reserve_cash=None, is_manual=False, fast=False, expected_signal=None, max_total_qty=None, is_daily_strategy=False, single_attempt=False):
    """매수 실행.

    자동/수동 모두 전체 목표수량을 먼저 계산한 후 실제 체결수량과
    잔여 예수금을 다시 확인하면서 최대 6회까지 보충 매수한다.
    """
    global BALANCE_REFRESH_REQUESTED

    if mode is None:
        mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    if reserve_cash is None:
        reserve_cash = (
            LIVE_CONFIG.get("RESERVE_CASH_USD", 0)
            if mode == "USA"
            else LIVE_CONFIG.get("RESERVE_CASH", 0)
        )

    target_symbol = str(target_symbol).strip().upper()
    if (not is_manual) and is_session_open_quiet(mode):
        qmin = int(LIVE_CONFIG.get("OPEN_QUIET_MINUTES", 10) or 10)
        log_to_file(f"⏳ [BUY] 시초 {qmin}분 관망 — 자동 매수 생략 {target_symbol}")
        return False

    bought_any = False
    accumulated_bought_qty = 0
    update_trading_status(state="BUYING", ticker=target_symbol, side="BUY", attempt=0, filled_qty=0, force=True)

    # 전체 목표수량을 계산한 뒤, 잔여 예수금/실제 체결수량을 다시 확인하면서
    # 최대 6회까지 반복 주문하여 가능한 한 100% 목표수량을 채운다.
    # /buy, /sw 수동주문도 동일한 보충 매수 경로를 사용한다.

    max_attempts = 1 if single_attempt else 6
    qty_retries = 3 if fast else 4
    qty_gap = 0.35 if fast else 0.5
    pause = 0.8 if fast else 1.5

    for attempt in range(1, max_attempts + 1):
        update_trading_status(state="BUYING", ticker=target_symbol, side="BUY", attempt=attempt, filled_qty=accumulated_bought_qty, force=True)
        try:
            price = float(fetch_current_price(target_symbol, mode=mode) or 0)
        except Exception:
            price = 0.0
        if price <= 0:
            log_to_all(COL_SUMM, f"❌ [BUY] {target_symbol} 현재가 조회 실패 ({attempt}차) → 매수 중단")
            break

        order_price = price
        passive_limit = False
        passive_reference_ask = None
        passive_spread_pct = None
        try:
            if mode == "USA":
                bid, ask = fetch_usa_bid_ask(target_symbol)
                if is_manual:
                    # 수동 주문은 기존 호가 기준 체결 방식을 유지한다.
                    if ask and ask > 0:
                        order_price = float(ask)
                else:
                    if not (bid > 0 and ask > bid):
                        log_to_file(
                            f"🛑 [SLIPPAGE GUARD] USA {target_symbol} 유효한 양방향 호가 없음 "
                            "→ 자동 신규매수 보류"
                        )
                        break

                    midpoint = (float(bid) + float(ask)) / 2.0
                    spread_pct = ((float(ask) - float(bid)) / midpoint) * 100.0
                    try:
                        max_spread_pct = max(
                            0.0,
                            float(LIVE_CONFIG.get("USA_AUTO_ENTRY_MAX_SPREAD_PCT", 0.10) or 0.10),
                        )
                    except (TypeError, ValueError):
                        max_spread_pct = 0.10

                    if spread_pct > max_spread_pct:
                        log_to_file(
                            f"🛑 [SLIPPAGE GUARD] USA {target_symbol} 신규매수 보류 "
                            f"| bid={float(bid):.2f} ask={float(ask):.2f} "
                            f"| spread={spread_pct:.4f}% > max={max_spread_pct:.4f}%"
                        )
                        break

                    # 최소 2센트 스프레드일 때만 중간호가를 사용한다.
                    # 매수 지정가는 매도 1호가보다 낮게 설정하고, 가격을 추격하지 않는다.
                    order_price = float(ask)
                    if (
                        bool(LIVE_CONFIG.get("USA_ENTRY_MIDPOINT_LIMIT_ENABLED", True))
                        and (float(ask) - float(bid)) >= 0.02
                    ):
                        midpoint_limit = int(midpoint * 100.0 + 1e-8) / 100.0
                        midpoint_limit = min(midpoint_limit, float(ask) - 0.01)
                        if float(bid) <= midpoint_limit < float(ask):
                            order_price = midpoint_limit
                            passive_limit = True
                            passive_reference_ask = float(ask)
                            passive_spread_pct = spread_pct
                            log_to_file(
                                f"🎯 [SLIPPAGE GUARD] USA {target_symbol} midpoint limit "
                                f"| bid={float(bid):.2f} ask={float(ask):.2f} "
                                f"| limit={order_price:.2f} "
                                f"| saving_vs_ask={float(ask)-order_price:.2f}/share "
                                f"| spread={spread_pct:.4f}%"
                            )
                    if not passive_limit:
                        log_to_file(
                            f"ℹ️ [SLIPPAGE GUARD] USA {target_symbol} narrow spread "
                            f"| bid={float(bid):.2f} ask={float(ask):.2f} "
                            f"| spread={spread_pct:.4f}% → Ask1 limit"
                        )
            else:
                _, ask = fetch_kor_bid_ask(target_symbol)
                if ask and ask > 0:
                    order_price = float(ask)
        except Exception as e:
            log_to_file(f"⚠️ [BUY] {target_symbol} 호가 조회 실패, 현재가 기준 사용: {e}")
            if mode == "USA" and not is_manual:
                break

        try:
            buy_qty = int(get_buy_qty_with_retry(
                target_symbol, order_price, mode=mode, reserve_cash=reserve_cash,
                retries=qty_retries, gap=qty_gap,
            ) or 0)
        except Exception as e:
            log_to_file(f"❌ [BUY] 수량 계산 중 오류: {e}")
            break

        if max_total_qty is not None:
            try:
                _remaining_scale_qty = max(
                    0, int(max_total_qty) - int(accumulated_bought_qty)
                )
            except (TypeError, ValueError, OverflowError):
                _remaining_scale_qty = 0
            buy_qty = min(int(buy_qty), _remaining_scale_qty)
            if buy_qty <= 0:
                log_to_file(
                    f"ℹ️ [BUY SCALE CAP] {target_symbol} 추가매수 목표 수량 도달 "
                    f"| cap={int(max_total_qty)} filled={int(accumulated_bought_qty)}"
                )
                break

        if buy_qty <= 0:
            if attempt == 1:
                log_to_all(COL_DECI, f"⚠️ [BUY] {target_symbol} 매수 가능 수량이 0주 → 매수 불가")
            else:
                log_to_all(
                    COL_DECI,
                    f"ℹ️ [BUY] {target_symbol} 잔여 소진 ({attempt-1}차, 누적 {accumulated_bought_qty}주)",
                )
            break

        log_to_all(
            COL_DECI,
            f"📈 [BUY {attempt}/{max_attempts}차] {target_symbol} {buy_qty}주 매수 실행 ({mode}) "
            f"(누적 {accumulated_bought_qty}주)",
        )

        if execute_order(target_symbol, "BUY", buy_qty, order_price=order_price, is_manual=is_manual, mode=mode, passive_limit=passive_limit, passive_reference_ask=passive_reference_ask, passive_spread_pct=passive_spread_pct, is_daily_strategy=is_daily_strategy):
            order_result=get_current_order_result()
            filled_now=float(order_result.get("filled_qty",0) or 0)
            if filled_now<=0:
                log_to_all(COL_SUMM,f"⚠️ [BUY {attempt}차] {target_symbol} 실제 체결수량 확인 안 됨 → 추가주문 중단")
                break
            bought_any=True
            accumulated_bought_qty += filled_now
            update_trading_status(state="BUYING", ticker=target_symbol, side="BUY", attempt=attempt, filled_qty=accumulated_bought_qty, force=True)
            BALANCE_REFRESH_REQUESTED = True
            try:
                account_balance(mode=mode, force=True)
            except Exception:
                pass
            time.sleep(pause)
        else:
            if not is_observation_mode():
                log_to_all(COL_SUMM, f"❌ [BUY {attempt}차] {target_symbol} 매수 주문 실패 → 추가 분할 매수 중단")
            break

    update_trading_status(state="READY" if bought_any else "WAIT", ticker=target_symbol, side="BUY", attempt=max_attempts if bought_any else 0, filled_qty=accumulated_bought_qty, force=True)
    return bought_any

def _execute_order_impl(ticker, side, qty, order_price=None, is_manual=False, mode=None, is_market_close=False, is_early_reversal_exit=False, passive_limit=False, passive_reference_ask=None, passive_spread_pct=None, single_attempt=False, is_range_guard=False, is_daily_strategy=False):
    """국내/미국 매수/매도 통합 주문 실행"""
    global TODAY_TRADE_COUNT, LAST_ORDER_TIMESTAMP
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_DICT
    global BALANCE_REFRESH_REQUESTED, BUY_DISABLED

    ticker = str(ticker).upper().strip()
    side = str(side).upper().strip()
    if mode is None:
        mode = LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE)
    if _range_guard_blocks_non_guard_sell(side, ticker, is_range_guard):
        try:
            _blocked_requested_qty = float(qty or 0)
        except (TypeError, ValueError, OverflowError):
            _blocked_requested_qty = 0.0
        LIVE_CONFIG["LAST_ORDER_RESULT"] = {
            "ticker": ticker,
            "side": side,
            "requested_qty": _blocked_requested_qty,
            "filled_qty": 0.0,
            "avg_fill_price": 0.0,
            "order_no": "",
            "status": "BLOCKED",
            "fully_filled": False,
            "reason": "RANGE_GUARD_PENDING: existing range-guard SELL must be reconciled first",
        }
        log_event_keepalive(
            f"RANGE_GUARD_DUPLICATE_SELL_BLOCK_{ticker}",
            f"🛡️ [USA RANGE GUARD] {ticker} 매도 중복 방지 — 기존 범위 청산 주문 확인 대기",
            interval_sec=30,
        )
        return False


    mode = str(mode or "").upper().strip()

    if side == "BUY" and not is_manual and not bool(is_daily_strategy):
        blocked_result = dict(LIVE_CONFIG.get("LAST_ORDER_RESULT") or {})
        blocked_result.update({
            "ticker": ticker, "side": side, "status": "BLOCKED",
            "fully_filled": False,
            "reason": "DAILY_SINGLE_TRADE_ONLY: legacy automatic BUY path disabled",
        })
        LIVE_CONFIG["LAST_ORDER_RESULT"] = blocked_result
        log_event_keepalive(
            f"DAILY_SINGLE_TRADE_LEGACY_BUY_BLOCK_{mode}_{ticker}",
            f"🛡️ [DAILY TRADE GATE] {mode} {ticker} 자동 BUY 차단 "
            "| KOR 10:30 / USA NY 10:00 고정 판단 경로만 허용",
            interval_sec=300,
        )
        return False

    # 중간호가 주문의 취소 상태가 불확실하면 중복 BUY 주문을 방지한다.
    if mode == "USA" and side == "BUY":
        _uncertain_entries = LIVE_CONFIG.get("_USA_PASSIVE_ENTRY_CANCEL_UNCERTAIN") or {}
        if ticker in _uncertain_entries:
            log_to_file(
                f"🛑 [SLIPPAGE GUARD] {ticker} 이전 지정가 주문 취소 미확인 "
                "→ 주문 상태를 확인할 때까지 BUY 차단"
            )
            return False

    # ★ USA 핵심 보호
    # SOXL/SOXS는 CURRENT_MODE가 일시적으로 잘못되어도
    # 종목 자체로 USA 주문임을 확정한다.
    if ticker in (USA_LEV, USA_INV):
        mode = "USA"
    elif mode not in ("KOR", "USA"):
        mode = "KOR"

    try:
        qty = int(qty)
    except (ValueError, TypeError):
        qty = 0

    if qty <= 0:
        log_to_file(f"⚠️ [EXECUTE] 수량 미달로 주문 취소: {ticker} ({qty}주)")
        return False

    # 10.13.06: 개장 워밍업 구간은 계산 전용. 명시적 /rg 전량청산은 예외로 허용한다.
    if is_market_opening_warmup_active(mode) and not is_market_close and not is_range_guard:
        _warmup_order_window = (
            "NY 09:30~09:39 / KST 22:30~22:39 (서머타임) · 23:30~23:39 (표준시)" if mode == "USA"
            else "KST 09:00~09:09"
        )
        log_to_file(
            f"⏳ [{mode} OPEN WARMUP ORDER BLOCK] {_warmup_order_window} | "
            f"{'MANUAL' if is_manual else 'AUTO'} {side} {ticker} 주문 보류"
        )
        return False

    update_trading_status(state="BUYING" if side=="BUY" else "SELLING", ticker=ticker, side=side, force=True, mode=mode)

    # 주문 전 잔고 스냅샷. 오래된 캐시이면 1회 강제 동기화한다.
    pre_snapshot=_get_position_snapshot(mode,ticker)
    if (pre_snapshot.get("timestamp",0)<=0 or
        time.time()-float(pre_snapshot.get("timestamp",0) or 0) > max(0.0,float(LIVE_CONFIG.get("ORDER_VERIFY_PREFETCH_MAX_AGE_SEC",15) or 15))):
        try:
            account_balance(mode=mode,force=True)
            pre_snapshot=_get_position_snapshot(mode,ticker)
        except Exception as e:
            log_to_file(f"⚠️ [ORDER_VERIFY] {mode} {ticker} 주문 전 잔고 동기화 실패: {e}")
    LIVE_CONFIG["LAST_ORDER_RESULT"]={"ticker":ticker,"side":side,"requested_qty":float(qty),"filled_qty":0.0,"avg_fill_price":0.0,"order_no":"","status":"NOT_SENT","fully_filled":False}

    # ★ 장마감 강제청산 진행 중 일반 자동 주문 차단
    # 장마감 청산 주문(is_market_close=True)은 이 함수 자체가 강제청산 호출임을 명시하므로 예외 허용.
    # 수동 Telegram 주문(is_manual=True)도 기존대로 허용한다.
    if (
        bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False))
        and not is_manual
        and not is_market_close
    ):
        log_to_file(
            f"🛑 [EXECUTE] 장마감 청산 진행 중 — 자동 {side} 차단: {ticker}"
        )
        return False

    # 10.21.14: 자동주문은 세션별 is_regular_auto_trade_session() 정책을 따른다.
    # 수동 Telegram 주문(is_manual=True)은 시간 게이트를 우회하며, 손절/위험 게이트는 그대로 유지한다.
    # 장마감 강제청산(is_market_close=True)은 마지막 거래 세션 종료 10분 구간에서 실행한다.
    if (
        not is_manual
        and not is_observation_mode()
        and not is_regular_auto_trade_session(mode, side)
    ):
        log_to_file(
            f"🛑 [EXECUTE] 정규장 이외 자동주문 차단: {ticker} {side} "
            f"| mode={mode} session={LIVE_CONFIG.get('USA_SESSION', '-')} "
            "| 자동 BUY/SELL/강제청산 모두 차단, 시장 감시만 유지"
        )
        return False

    # 관망 모드 최우선 차단: 자동/손절/장마감은 절대 실주문 금지
    # 텔레그램 /buy /sell /sw 만 is_manual=True 로 통과
    if is_observation_mode() and not is_manual:
        if ticker in (KOR_LEV, USA_LEV):
            _atype = "레버리지"
        elif ticker in (KOR_INV, USA_INV):
            _atype = "인버스"
        else:
            _atype = "일반"
        log_to_file(f"👁️ [관망 모드] 자동 {side} 차단 ({ticker} [{_atype}])")
        return False

    # 손절 진행 중 / 쿨다운 중 신규 매수 차단 (수동 주문 제외)
    if side == "BUY" and not is_manual:
        if STOP_LOSS_IN_PROGRESS:
            log_to_file(f"🛑 [EXECUTE] 손절 진행 중 — 매수 차단: {ticker}")
            return False
        if ticker in STOP_LOSS_COOLDOWN_DICT and time.time() < STOP_LOSS_COOLDOWN_DICT[ticker]:
            remain = int(STOP_LOSS_COOLDOWN_DICT[ticker] - time.time())
            log_to_file(f"🛑 [EXECUTE] {ticker} 손절 쿨다운 {remain}s 남음 — 매수 차단")
            return False

    is_usa = mode == "USA"

    # 세션 종료 10분 전에는 일반 자동 BUY/SELL을 막고 전량 청산 주문만 허용한다.
    # KOR: 15:20~15:30 KST, USA DAY 종료 전 10분, USA AFTER: KST 06:50~07:00.
    if not is_manual and not is_market_close:
        close_window = False
        close_label = ""
        try:
            if mode == "USA":
                _close_now_kst = _as_kst_datetime()
                if is_usa_after_market_close_window_kst(_close_now_kst):
                    close_window = True
                    close_label = usa_after_market_close_window_label_kst(_close_now_kst)
                else:
                    close_window = is_usa_daymarket_close_window_kst(_close_now_kst)
                    close_label = usa_daymarket_close_window_label_kst(_close_now_kst)
            else:
                _kst_now = _as_kst_datetime()
                _kst_hm = _kst_now.hour * 100 + _kst_now.minute
                close_window = 1520 <= _kst_hm < 1530
                close_label = f"KST {_kst_now.strftime('%H:%M')} (15:20~15:30)"
        except Exception as _close_gate_error:
            log_to_file(f"⚠️ [CLOSE_GATE] 시간 확인 실패 — 자동 주문 안전 차단: {_close_gate_error}")
            return False

        if close_window:
            log_to_file(
                f"🛑 [CLOSE_GATE] 장 종료 전 10분 구간 일반 자동주문 차단: "
                f"{ticker} {side} | {close_label} | 강제청산 주문만 허용"
            )
            return False

    max_day_tr = int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 6))

    if side == "BUY":
        if side == "BUY" and not is_manual:
            _whipsaw_state_map = LIVE_CONFIG.get("_EMA520_WHIPSAW_GUARD_STATE") or {}
            _whipsaw_market_state = (
                _whipsaw_state_map.get(mode) or {}
                if isinstance(_whipsaw_state_map, dict) else {}
            )
            try:
                _whipsaw_cooldown_until_ts = float(
                    _whipsaw_market_state.get("cooldown_until_ts", 0.0) or 0.0
                )
            except (TypeError, ValueError, OverflowError):
                _whipsaw_cooldown_until_ts = 0.0
            _whipsaw_cooldown_remaining = max(
                0.0, _whipsaw_cooldown_until_ts - time.time()
            )
            if _whipsaw_cooldown_remaining > 0:
                _whipsaw_remaining_minutes = _whipsaw_cooldown_remaining / 60.0
                _whipsaw_cooldown_stage = int(
                    _whipsaw_market_state.get("cooldown_stage", 0) or 0
                )
                log_event_keepalive(
                    f"EMA520_WHIPSAW_COOLDOWN_{mode}_{ticker}",
                    f"⏳ [EMA WHIPSAW COOLDOWN] {mode} 신규 자동 BUY 대기 "
                    f"| 완료 왕복 단계={_whipsaw_cooldown_stage} "
                    f"| 남은 시간={_whipsaw_remaining_minutes:.1f}분 "
                    f"| 수동 BUY/SELL/손절은 별도 허용",
                    interval_sec=15,
                )
                return False
        if not is_manual and bool(LIVE_CONFIG.get("EMA520_WHIPSAW_BUY_BLOCK", False)):
            log_event_keepalive(
                f"EMA520_WHIPSAW_BUY_BLOCK_{mode}_{ticker}",
                f"🛡️ [EMA WHIPSAW SELL-ONLY] {mode} 신규 자동 BUY 차단: {ticker} "
                "| 기존 포지션 SELL/손절 보호는 계속 허용",
                interval_sec=30,
            )
            return False
        if not is_manual:
            _rapid_states = LIVE_CONFIG.get("_RAPID_MOVE_GUARD_STATE") or {}
            _rapid_state = _rapid_states.get(mode) or {}
            if _rapid_state.get("active"):
                log_event_keepalive(
                    f"RAPID_MOVE_ORDER_BLOCK_{mode}_{ticker}",
                    f"🛡️ [RAPID MOVE ORDER BLOCK] {mode} 자동 BUY 차단: {ticker} "
                    f"| {str(_rapid_state.get('reason') or '급변 안정화 대기')} "
                    "| SELL/손절 주문은 차단하지 않음",
                    interval_sec=15,
                )
                return False
        if BUY_DISABLED and not is_manual:
            log_to_file(f"🛑 [EXECUTE] 신규 자동 매수 차단 상태 — 자동 매수 취소: {ticker}")
            return False
        if TRADING_SHUTDOWN_TODAY and not is_manual:
            log_to_file(f"🛑 [EXECUTE] 당일 셧다운 상태로 자동 매수 불가: {ticker}")
            return False
        if TRADING_SHUTDOWN_TODAY and is_manual:
            log_to_file(f"👤 [EXECUTE] 당일 셧다운 중이지만 수동 주문이므로 매수 허용: {ticker}")
        if not is_usa and _as_kst_datetime().time() >= dtime(15, 20) and not is_manual:
            log_to_file("⏳ [EXECUTE] 장 마감 직전(15:20 이후) 매수 제한")
            return False
        _has_existing_position = float(pre_snapshot.get("qty", 0) or 0) > 0
        if TODAY_TRADE_COUNT >= max_day_tr and not _has_existing_position:
            log_to_file(f"🛑 [EXECUTE] 당일 최대 신규 거래 횟수 초과 ({TODAY_TRADE_COUNT}/{max_day_tr})")
            return False
        elif TODAY_TRADE_COUNT >= max_day_tr and _has_existing_position:
            log_to_file(
                f"ℹ️ [TRADE LIMIT] 기존 포지션의 동일 거래 트랜잭션 연속 주문 허용 "
                f"({TODAY_TRADE_COUNT}/{max_day_tr})"
            )

    if not ORDER_LOCK.acquire(timeout=10):
        log_to_file(f"⚠️ [EXECUTE] 주문 락 획득 실패(timeout): {ticker} {side}")
        return False

    try:
        LIVE_CONFIG["_EXECUTE_ORDER_LOCK_HELD"] = True
        # ★ Lock 획득 후 장마감 상태 재검사
        # 장마감 강제청산 주문(is_market_close=True)은 예외.
        if (
            bool(LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False))
            and not is_manual
            and not is_market_close
        ):
            log_to_file(
                f"🛑 [EXECUTE] 락 획득 후 장마감 청산 중 자동 주문 차단: {ticker} {side}"
            )
            return False

        # 락 획득 후 재검사: /auto off가 대기 중 주문과 경합해도 자동 실주문은 차단한다.
        if is_observation_mode() and not is_manual:
            LIVE_CONFIG["LAST_ORDER_RESULT"].update({
                "status": "BLOCKED",
                "reason": "AUTO_OFF_AFTER_ORDER_LOCK",
            })
            log_to_file(
                f"👁️ [관망 모드] 락 획득 후 AUTO OFF 확인 — 자동 {side} 차단: {ticker}"
            )
            return False

        if side == "BUY" and not is_manual:
            if STOP_LOSS_IN_PROGRESS:
                log_to_file(f"🛑 [EXECUTE] 락 획득 후 재검사 — 손절 진행 중 매수 차단: {ticker}")
                return False
            if ticker in STOP_LOSS_COOLDOWN_DICT and time.time() < STOP_LOSS_COOLDOWN_DICT[ticker]:
                remain = int(STOP_LOSS_COOLDOWN_DICT[ticker] - time.time())
                log_to_file(f"🛑 [EXECUTE] 락 획득 후 재검사 — {ticker} 손절 쿨다운 {remain}s 남음")
                return False

        if ticker in (KOR_LEV, USA_LEV):
            asset_type = "레버리지"
        elif ticker in (KOR_INV, USA_INV):
            asset_type = "인버스"
        else:
            asset_type = "일반"

        # 관망 모드 + 텔레그램 수동만 여기까지 도달
        if is_observation_mode() and is_manual:
            log_to_file(f"👁️ [관망 모드] 텔레그램 수동 주문이므로 실주문 허용: {ticker} {side} {qty}주")

        # 실시간 주문 파라미터
        if not is_usa:
            url = f"{CONFIG['URL_BASE']}/uapi/domestic-stock/v1/trading/order-cash"
            tr_id = "TTTC0802U" if side == "BUY" else "TTTC0801U"

            if side == "SELL":                # 국내 매도:
                # - order_price가 없으면 기존 시장가
                # - order_price가 있으면 사용자가 지정한 가격의 지정가
                explicit_price = 0.0
                if order_price is not None and float(order_price) > 0:
                    explicit_price = float(order_price)

                if explicit_price > 0:
                    price = int(round(explicit_price))
                    log_to_file(f"🎯 [EXECUTE] 국내 SELL {ticker} 지정가 ₩{price:,} {qty}주")
                    data = {
                        "CANO": CONFIG.get("CANO"),
                        "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                        "PDNO": ticker,
                        "ORD_DVSN": "00",
                        "ORD_QTY": str(qty),
                        "ORD_UNPR": str(price),
                    }
                else:
                    log_to_file(f"🎯 [EXECUTE] 국내 SELL {ticker} 시장가 {qty}주")
                    data = {
                        "CANO": CONFIG.get("CANO"),
                        "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                        "PDNO": ticker,
                        "ORD_DVSN": "01",
                        "ORD_QTY": str(qty),
                        "ORD_UNPR": "0",
                    }
            else:
                bid, ask = fetch_kor_bid_ask(ticker)
                explicit_price = 0.0
                if order_price is not None and float(order_price) > 0:
                    explicit_price = float(order_price)
                if explicit_price > 0:
                    price = explicit_price
                    src = "지정가"
                else:
                    last = float(fetch_current_price(ticker, mode="KOR") or 0)
                    price = ask if ask > 0 else last
                    src = "Ask1" if ask > 0 else "last"
                if price <= 0:
                    log_to_file(f"❌ [EXECUTE] 시세/호가 조회 실패로 국내주식 매수 취소: {ticker}")
                    return False
                price = int(round(price))
                log_to_file(
                    f"🎯 [EXECUTE] 국내 BUY {ticker} 지정가 ₩{price:,} ({src}"
                    f"{'' if bid <= 0 and ask <= 0 else f' bid={bid:.0f} ask={ask:.0f}'})"
                )
                data = {
                    "CANO": CONFIG.get("CANO"),
                    "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                    "PDNO": ticker,
                    "ORD_DVSN": "00",
                    "ORD_QTY": str(qty),
                    "ORD_UNPR": str(price),
                }
        else:
            _usa_order_session = get_usa_session()
            _is_usa_day_order = _usa_order_session == "DAY"
            _is_kis_mock = "openapivts" in str(CONFIG.get("URL_BASE", "")).lower()
            if _is_usa_day_order:
                # KIS has a dedicated U.S. daytime-order API and TR IDs.
                # Do not silently fall back to the overnight endpoint in DAY session.
                if _is_kis_mock:
                    LIVE_CONFIG["LAST_ORDER_RESULT"].update({"status": "BLOCKED", "reason": "USA_DAY_MOCK_UNSUPPORTED"})
                    log_to_file(
                        f"🛑 [USA_ORDER_ROUTE] DAY 주문은 모의 URL에서 지원 TR ID가 확인되지 않아 차단 "
                        f"| ticker={ticker} side={side}"
                    )
                    return False
                url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/daytime-order"
                tr_id = "TTTS6036U" if side == "BUY" else "TTTS6037U"
                _usa_order_endpoint = "daytime-order"
            else:
                url = f"{CONFIG['URL_BASE']}/uapi/overseas-stock/v1/trading/order"
                tr_id = "TTTT1002U" if side == "BUY" else "TTTT1006U"
                _usa_order_endpoint = "order"
            exchange = _usa_exchange_for_ticker(ticker)

            log_to_file(
                f"🇺🇸 [USA_ORDER_ROUTE] ticker={ticker} "
                f"| side={side} | session={_usa_order_session} | endpoint={_usa_order_endpoint} "
                f"| exchange={exchange} | tr_id={tr_id}"
            )

            bid, ask = fetch_usa_bid_ask(ticker)
            explicit_price = 0.0
            if order_price is not None and float(order_price) > 0:
                explicit_price = float(order_price)

            if explicit_price > 0:
                # Telegram 수동 지정가 주문은 사용자가 입력한 가격을 절대 변경하지 않는다.
                price = explicit_price
                src = "지정가"
            elif side == "BUY":
                # 자동 주문 등 가격 미지정 시 Ask1 지정가
                price = ask if ask > 0 else 0.0
                src = "Ask1" if ask > 0 else "last"
            else:
                # 자동 주문 등 가격 미지정 시 Bid1 지정가
                price = bid if bid > 0 else 0.0
                src = "Bid1" if bid > 0 else "last"

            if price <= 0:
                price = fetch_current_price(ticker, mode="USA")
                src = "last"

            if price <= 0:
                log_to_file(f"❌ [EXECUTE] 시세/호가 조회 실패로 미국주식 주문 취소: {ticker}")
                return False

            log_to_file(
                f"🎯 [EXECUTE] 미국 {side} {ticker} 지정가 ${price:.2f} ({src}"
                f"{'' if bid <= 0 and ask <= 0 else f' bid={bid:.2f} ask={ask:.2f}'})"
            )

            data = {
                "CANO": CONFIG.get("CANO"),
                "ACNT_PRDT_CD": CONFIG.get("ACNT_CD", "01"),
                "OVRS_EXCG_CD": exchange,
                "PDNO": ticker,
                "ORD_QTY": str(qty),
                "OVRS_ORD_UNPR": f"{price:.2f}",
                "ORD_SVR_DVSN_CD": "0",
                "ORD_DVSN": "00",
            }

        headers = build_headers(tr_id)

        # 9.20.7: KIS 전송 직전 마지막 PRE-FLIGHT / RISK GATE
        if bool(LIVE_CONFIG.get("PREFLIGHT_ENABLED", True)):
            pf = preflight_trade(
                mode=mode,
                ticker=ticker,
                side=side,
                qty=qty,
                signal=LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL"),
                confidence=0,
                source="EXECUTE_ORDER",
                reason="KIS 주문 직전 최종 안전검사",
                is_manual=is_manual,
                df=None,
                is_market_close=is_market_close,
                check_equity=True,
                existing_position=float(pre_snapshot.get("qty", 0) or 0) > 0,
            )
            if not pf.get("allowed", False):
                LIVE_CONFIG["LAST_ORDER_RESULT"].update({"status": "BLOCKED", "reason": "PREFLIGHT"})
                log_to_file(
                    f"🛑 [EXECUTE] PRE-FLIGHT 차단 → KIS 주문 전송하지 않음: "
                    f"{mode} {ticker} {side} {qty}주"
                )
                return False

        # Final non-bypassable USA event gate, even when global PRE-FLIGHT is disabled.
        # Only automatic BUYs are blocked; SELL/exit orders and manual commands remain available.
        if side == "BUY" and mode == "USA" and not is_manual:
            _usa_order_blackout = _usa_soxx_orb_current_event_blackout()
            if _usa_order_blackout:
                LIVE_CONFIG["LAST_ORDER_RESULT"].update({
                    "status": "BLOCKED",
                    "reason": "USA_EVENT_BLACKOUT",
                    "event": _usa_order_blackout.get("name", "US EVENT"),
                })
                log_event_keepalive(
                    f"USA_EVENT_BLACKOUT_ORDER_{_usa_order_blackout.get('name', 'EVENT')}",
                    f"🛡️ [USA EVENT BLACKOUT] 자동 BUY 차단 | "
                    f"{_usa_order_blackout.get('name')} "
                    f"| {_usa_order_blackout.get('start')}~{_usa_order_blackout.get('end')} ET",
                    interval_sec=60,
                )
                return False

        max_retries = 1 if single_attempt else 3
        usa_funds_retry_done = False

        for attempt in range(1, max_retries + 1):
            try:
                # 11.12.19: This is written only after all safety/preflight gates pass,
                # immediately before a real KIS order POST. Failed/blocked signals are
                # not misrepresented as broker-submitted orders.
                _order_request_time = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S")
                _order_price_raw = str(
                    data.get("OVRS_ORD_UNPR") or data.get("ORD_UNPR") or ""
                ).strip()
                _order_price_text = (
                    _order_price_raw
                    if _order_price_raw not in ("", "0", "0.00")
                    else "시장가"
                )
                _order_request_message = (
                    f"📤 [ORDER REQUEST] {mode} {'MANUAL' if is_manual else 'AUTO'} "
                    f"{side} {ticker} {qty}주 | 시도 {attempt}/{max_retries} "
                    f"| 가격 {_order_price_text} | {_order_request_time} KST"
                )
                log_to_sheet_col(COL_DECI, _order_request_message, dedup_sec=0)
                log_to_file(
                    f"📤 [ORDER REQUEST SHEET] {mode} {'MANUAL' if is_manual else 'AUTO'} "
                    f"{side} {ticker} {qty}주 | attempt={attempt}/{max_retries}"
                )
                res = kis_request("POST", url, headers=headers, json=data, timeout=10).json()
                if res.get("rt_cd") == "0":
                    order_no, order_orgno = _extract_order_number(res)
                    verify = verify_order_fill(ticker,side,mode,qty,order_no=order_no,pre_snapshot=pre_snapshot)

                    # 중간호가 신규매수는 기존 체결확인 시간 내 미체결/부분체결이면
                    # 잔량을 취소한다. 미체결 주문을 방치한 채 같은 종목을 재주문하지 않는다.
                    _initial_verify = dict(verify or {})
                    _initial_status = str(_initial_verify.get("status") or "PENDING").upper()
                    if (
                        bool(passive_limit)
                        and mode == "USA"
                        and side == "BUY"
                        and not is_manual
                        and _initial_status in ("PENDING", "PARTIAL")
                    ):
                        _cancel_ok = _cancel_passive_entry_order(
                            ticker, mode, order_no, order_orgno
                        )
                        if _cancel_ok:
                            # 취소 직전 경합으로 체결됐거나 일부 체결됐는지 다시 확인한다.
                            _final_verify = verify_order_fill(
                                ticker, side, mode, qty,
                                order_no=order_no, pre_snapshot=pre_snapshot
                            )
                            _final_status = str(
                                (_final_verify or {}).get("status") or "PENDING"
                            ).upper()
                            _final_source = str(
                                (_final_verify or {}).get("source") or "UNVERIFIED"
                            )
                            if (
                                _final_status not in ("FILLED", "PARTIAL")
                                and not _final_source.startswith("KIS_CCLD:")
                            ):
                                # 취소 API는 접수됐지만 체결 상태까지 확인되지 않으면,
                                # 뒤늦은 체결을 배제할 수 없으므로 자동 BUY 잠금.
                                _uncertain = LIVE_CONFIG.setdefault(
                                    "_USA_PASSIVE_ENTRY_CANCEL_UNCERTAIN", {}
                                )
                                _uncertain[ticker] = {
                                    "order_no": order_no,
                                    "time": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
                                    "price": float(order_price or 0),
                                }
                                LIVE_CONFIG["LAST_ORDER_RESULT"] = {
                                    "ticker": ticker, "side": side,
                                    "requested_qty": float(qty), "filled_qty": 0.0,
                                    "avg_fill_price": 0.0, "order_no": order_no,
                                    "order_orgno": order_orgno,
                                    "status": "PENDING_CANCEL_UNCERTAIN",
                                    "fully_filled": False,
                                    "verify_source": _final_source,
                                    "order_price": float(order_price or 0),
                                    "passive_limit": True,
                                    "reference_ask": float(passive_reference_ask or 0),
                                    "spread_pct": float(passive_spread_pct or 0),
                                }
                                BALANCE_REFRESH_REQUESTED = True
                                log_to_all(
                                    COL_SUMM,
                                    f"🛑 [SLIPPAGE GUARD] {ticker} 취소 후 체결 재확인 실패 "
                                    f"| ODNO={order_no} → 주문 상태 확인 전 자동 BUY 차단"
                                )
                                return False
                            elif _final_status in ("FILLED", "PARTIAL"):
                                verify = _final_verify
                            elif (
                                _initial_status == "PARTIAL"
                                and float(_initial_verify.get("filled_qty", 0) or 0) > 0
                            ):
                                # 잔량은 취소됐지만 이미 확인된 부분체결은 유지한다.
                                verify = _initial_verify
                            else:
                                verify = {
                                    "status": "CANCELLED",
                                    "filled_qty": 0.0,
                                    "avg_fill_price": 0.0,
                                    "order_no": order_no,
                                    "source": "PASSIVE_LIMIT_CANCELLED",
                                }
                        else:
                            _uncertain = LIVE_CONFIG.setdefault(
                                "_USA_PASSIVE_ENTRY_CANCEL_UNCERTAIN", {}
                            )
                            _uncertain[ticker] = {
                                "order_no": order_no,
                                "time": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
                                "price": float(order_price or 0),
                            }
                            LIVE_CONFIG["LAST_ORDER_RESULT"] = {
                                "ticker": ticker, "side": side,
                                "requested_qty": float(qty), "filled_qty": 0.0,
                                "avg_fill_price": 0.0, "order_no": order_no,
                                "order_orgno": order_orgno,
                                "status": "PENDING_CANCEL_UNCERTAIN",
                                "fully_filled": False,
                                "verify_source": _initial_verify.get("source", ""),
                                "order_price": float(order_price or 0),
                                "passive_limit": True,
                                "reference_ask": float(passive_reference_ask or 0),
                                "spread_pct": float(passive_spread_pct or 0),
                            }
                            BALANCE_REFRESH_REQUESTED = True
                            log_to_all(
                                COL_SUMM,
                                f"🛑 [SLIPPAGE GUARD] {ticker} 지정가 취소 여부 미확인 "
                                f"| ODNO={order_no} → 자동 BUY를 차단했습니다. 주문 상태 확인 필요"
                            )
                            return False

                    filled_qty=float(verify.get("filled_qty",0) or 0)
                    avg_fill_price=float(verify.get("avg_fill_price",0) or 0)
                    status=str(verify.get("status") or "PENDING").upper()
                    fully_filled=(status=="FILLED" and filled_qty>=float(qty))
                    LIVE_CONFIG["LAST_ORDER_RESULT"]={
                        "ticker":ticker,"side":side,"requested_qty":float(qty),
                        "filled_qty":filled_qty,"avg_fill_price":avg_fill_price,
                        "order_no":order_no,"order_orgno":order_orgno,"status":status,
                        "fully_filled":fully_filled,"verify_source":verify.get("source",""),
                        "order_price":float(order_price or 0) if order_price else 0.0,
                        "passive_limit":bool(passive_limit),
                        "reference_ask":float(passive_reference_ask or 0),
                        "spread_pct":float(passive_spread_pct or 0),
                    }
                    BALANCE_REFRESH_REQUESTED=True

                    if status == "CANCELLED":
                        log_to_all(
                            COL_SUMM,
                            f"🟡 [ORDER_CANCELLED] {mode} {ticker} {side} {qty}주 "
                            "| USA 중간호가 미체결 → 지정가 취소, 가격 추격 없이 진입 보류"
                        )
                        return False

                    if bool(passive_limit) and filled_qty > 0 and avg_fill_price > 0:
                        _reference_ask = float(passive_reference_ask or 0)
                        if _reference_ask > 0:
                            _saved_per_share = max(0.0, _reference_ask - avg_fill_price)
                            _saved_total = _saved_per_share * filled_qty
                            log_to_file(
                                f"💸 [SLIPPAGE IMPROVEMENT] USA {ticker} BUY "
                                f"| reference_ask={_reference_ask:.2f} "
                                f"| avg_fill={avg_fill_price:.2f} "
                                f"| estimated_entry_saving_per_share={_saved_per_share:.4f} "
                                f"| estimated_total_saving={_saved_total:.2f} "
                                f"| spread={float(passive_spread_pct or 0):.4f}%"
                            )

                    # 실제 체결이 확인된 경우에만 AI Trade Journal에 반영한다.
                    # 9.29.30: 매수/매도 체결 시 실제 매수 시각/평단을 추적한다.
                    journal_before = None
                    entry_before = None
                    if status in ("FILLED", "PARTIAL") and filled_qty > 0 and avg_fill_price > 0:
                        try:
                            journal_before = _trade_journal_load()
                            jkey = f"{mode}:{ticker}"
                            p_before = (journal_before.get("open_positions") or {}).get(jkey) or {}
                            if isinstance(p_before, dict) and float(p_before.get("open_qty", 0) or 0) > 0:
                                entry_before = {
                                    "entry_time": str(p_before.get("entry_time") or ""),
                                    "entry_qty": float(p_before.get("entry_qty", 0) or 0),
                                    "open_qty": float(p_before.get("open_qty", 0) or 0),
                                    "entry_avg_price": float(p_before.get("entry_avg_price", 0) or 0),
                                    "position_cycle_id": str(p_before.get("position_cycle_id") or ""),
                                    "daily_sell_counted": bool(p_before.get("daily_sell_counted", False)),
                                }
                        except Exception as journal_read_e:
                            log_to_file(
                                f"⚠️ [TRADE JOURNAL] {mode}/{ticker} 체결 전 진입정보 조회 실패: {journal_read_e}"
                            )
                        try:
                            _journal_count_event = record_trade_journal_fill(
                                mode=mode,
                                ticker=ticker,
                                side=side,
                                filled_qty=filled_qty,
                                fill_price=avg_fill_price,
                                is_manual=is_manual,
                                order_no=order_no,
                                order_price=order_price or 0.0,
                                pre_position_qty=float(pre_snapshot.get("qty", 0) or 0),
                            )
                        except Exception as journal_e:
                            log_to_file(
                                f"⚠️ [TRADE JOURNAL] {mode}/{ticker} {side} 반영 실패: {journal_e}"
                            )

                    if status=="PENDING":
                        pending_odno = order_no or "-"
                        if side == "SELL":
                            log_to_all(
                                COL_SUMM,
                                f"⚠️ [ORDER_PENDING] {ticker} SELL {qty}주 주문은 정상 접수되었지만 "
                                f"{float(LIVE_CONFIG.get('ORDER_SELL_VERIFY_TIMEOUT_SEC', 6.0) or 6.0):.1f}초 내 체결 확인이 안 됨 "
                                f"| ODNO={pending_odno} → 동일 주문 중복전송 금지 / 전환 매수 보류"
                            )
                        else:
                            log_to_all(
                                COL_SUMM,
                                f"⚠️ [ORDER_PENDING] {ticker} {side} {qty}주 주문 접수됨 but 실제 체결 미확인 | ODNO={pending_odno} → 추가주문 중단"
                            )
                        return False
                    if (
                        status in ("FILLED", "PARTIAL")
                        and filled_qty > 0
                        and avg_fill_price > 0
                        and bool(locals().get("_journal_count_event", False))
                    ):
                        with STATE_LOCK:
                            TODAY_TRADE_COUNT += 1
                            _trade_count_after = TODAY_TRADE_COUNT
                        log_to_file(
                            f"🧮 [TRADE COUNT] {mode} {ticker} {side} transaction +1 "
                            f"| one count per position cycle | daily={_trade_count_after}"
                        )
                    else:
                        log_to_file(
                            f"ℹ️ [TRADE COUNT] {mode} {ticker} {side} split fill/retry "
                            "or same position transaction — additional count ignored"
                        )
                    LAST_ORDER_TIMESTAMP=time.time()
                    LIVE_CONFIG["LAST_ORDER_TIME"]=LAST_ORDER_TIMESTAMP
                    if side=="BUY":
                        LIVE_CONFIG["CURRENT_POSITION"]="BULLISH" if asset_type=="레버리지" else ("BEARISH" if asset_type=="인버스" else "LONG")
                    elif fully_filled:
                        LIVE_CONFIG["CURRENT_POSITION"]="NEUTRAL"
                    side_kor=("🟢▶️ [수동] 매수" if side=="BUY" else "🔴◀️ [수동] 매도") if is_manual else ("🟢▶️ 매수" if side=="BUY" else "🔴◀️ 매도")
                    status_text="전량체결" if fully_filled else "부분체결"
                    currency_symbol = "₩" if not is_usa else "$"
                    fill_price_text = f" @ {currency_symbol}{avg_fill_price:,.2f}" if avg_fill_price > 0 else " (체결가 미확인)"

                    # 9.29.30: 실제 매수 체결을 매도 판단의 기준으로 바로 볼 수 있게 한다.
                    fill_now_kst = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S")
                    journal_after = None
                    open_after = None
                    if status in ("FILLED", "PARTIAL") and filled_qty > 0 and avg_fill_price > 0:
                        try:
                            journal_after = _trade_journal_load()
                            jkey = f"{mode}:{ticker}"
                            open_after = (journal_after.get("open_positions") or {}).get(jkey)
                        except Exception as journal_after_e:
                            log_to_file(
                                f"⚠️ [TRADE JOURNAL] {mode}/{ticker} 체결 후 진입정보 조회 실패: {journal_after_e}"
                            )

                    if side == "BUY":
                        if isinstance(open_after, dict):
                            open_qty = float(open_after.get("open_qty", 0) or 0)
                            entry_avg = float(open_after.get("entry_avg_price", 0) or 0)
                            entry_time = str(open_after.get("entry_time") or fill_now_kst)
                            fill_msg = (
                                f"{side_kor} {status_text}: {ticker} [{asset_type}]\n"
                                f"• 매수 체결시각: {fill_now_kst} KST\n"
                                f"• 이번 체결: {filled_qty:g}주{fill_price_text}\n"
                                f"• 현재 누적 보유: {open_qty:g}주\n"
                                f"• 현재 매수 평단: {currency_symbol}{entry_avg:,.2f}\n"
                                f"• 최초 매수시각: {entry_time}"
                            )
                        else:
                            fill_msg = (
                                f"{side_kor} {status_text}: {ticker} [{asset_type}]\n"
                                f"• 매수 체결시각: {fill_now_kst} KST\n"
                                f"• 체결: {filled_qty:g}주{fill_price_text}"
                            )
                    else:
                        entry_avg = float((entry_before or {}).get("entry_avg_price", 0) or 0)
                        entry_time = str((entry_before or {}).get("entry_time") or "")
                        remain_qty = float((open_after or {}).get("open_qty", 0) or 0) if isinstance(open_after, dict) else 0.0
                        pnl_pct = (
                            ((avg_fill_price - entry_avg) / entry_avg) * 100.0
                            if entry_avg > 0 and avg_fill_price > 0
                            else None
                        )
                        entry_lines = (
                            f"• 최초 매수시각: {entry_time}\n"
                            f"• 매수 평단: {currency_symbol}{entry_avg:,.2f}\n"
                            if entry_avg > 0
                            else "• 최초 매수정보: 저널에 기록된 진입정보 없음\n"
                        )
                        # 10.26.03: Daily percentage is reported once at the KOR observation close, not per fill.
                        pnl_line = ""
                        fill_msg = (
                            f"{side_kor} {status_text}: {ticker} [{asset_type}]\n"
                            f"• 매도 체결시각: {fill_now_kst} KST\n"
                            f"• 이번 체결: {filled_qty:g}주{fill_price_text}\n"
                            f"{entry_lines}"
                            f"{pnl_line}"
                            f"• 매도 후 잔여: {remain_qty:g}주"
                        )

                    # 10.24.03: Report actual gross fill amounts regardless of /auto state.
                    try:
                        _fill_gross_amount = float(filled_qty or 0) * float(avg_fill_price or 0)
                        if side == "BUY":
                            fill_msg += f"\n• 이번 매수금액: {_trade_currency_amount(mode, _fill_gross_amount)}"
                            if isinstance(open_after, dict):
                                _current_open_qty = float(open_after.get("open_qty", 0) or 0)
                                _current_entry_avg = float(open_after.get("entry_avg_price", 0) or 0)
                                if _current_open_qty > 0 and _current_entry_avg > 0:
                                    fill_msg += (
                                        f"\n• 현재 잔여 포지션 매수원가(평단 기준): "
                                        f"{_trade_currency_amount(mode, _current_open_qty * _current_entry_avg)}"
                                    )
                        else:
                            if _fill_gross_amount > 0:
                                fill_msg += f"\n• 이번 청산금액: {_trade_currency_amount(mode, _fill_gross_amount)}"
                            else:
                                fill_msg += "\n• 이번 청산금액: 체결가 확인 불가 (금액 집계 보류)"
                            # 10.26.03: Do not repeat daily percentage on each SELL fill; aggregate at market close.
                    except Exception as _daily_report_error:
                        log_to_file(
                            f"⚠️ [DAILY REALIZED RETURN] {mode}/{ticker} 요약 생성 실패: "
                            f"{type(_daily_report_error).__name__}: {_daily_report_error}"
                        )

                    log_to_all(COL_DECI,fill_msg)
                    send_telegram_message(fill_msg, execution_fill=True)
                    if side=="SELL":
                        try: BALANCE_CACHE["USA" if is_usa else "KOR"]["timestamp"]=0
                        except Exception: pass
                    return True
                else:
                    msg = res.get("msg1", "")
                    LIVE_CONFIG["LAST_ORDER_RESULT"].update({
                        "status": "REJECTED",
                        "error": str(msg or res.get("msg_cd") or "KIS_ORDER_REJECTED"),
                        "requested_qty": float(qty),
                    })
                    qty_over = side == "SELL" and any(
                        k in str(msg) for k in ("가능수량", "수량을 초과", "주문수량")
                    )
                    if qty_over:
                        try:
                            bal_mode = "USA" if is_usa else "KOR"
                            BALANCE_CACHE[bal_mode]["timestamp"] = 0
                            _, _, hol = account_balance(mode=bal_mode, force=True)
                            left = float(
                                ((hol or {}).get(ticker) or (hol or {}).get(str(ticker).upper()) or {}).get("qty", 0)
                                or 0
                            )
                            if bal_mode == "KOR":
                                left = int(left)
                            if left <= 0:
                                log_to_file(
                                    f"ℹ️ [EXECUTE] {ticker} 매도 수량초과 → 잔고 0, 이미 청산된 것으로 처리"
                                )
                                return True
                            if left < qty and attempt < max_retries:
                                qty = left
                                data["ORD_QTY"] = str(int(left) if bal_mode == "KOR" else left)
                                log_to_file(
                                    f"ℹ️ [EXECUTE] {ticker} 매도수량 {left}주로 재시도"
                                )
                                time.sleep(0.3)
                                continue
                            # 잔고가 남아 있으면 실제 청산 성공이 아니므로 성공 처리하지 않는다.
                            log_to_file(
                                f"⚠️ [EXECUTE] {ticker} 매도 수량초과·잔고 {left}주 남음 → 성공 처리 보류"
                            )
                            return False
                        except Exception as qe:
                            log_to_file(f"⚠️ [EXECUTE] 수량초과 잔고재조회 실패: {qe}")
                            return False
                    log_to_all(COL_SUMM, f"❌ [ORDER_FAIL] 주문 전송 실패 ({ticker}) ({attempt}/{max_retries}차): {msg}")

                    # KIS may reject a BUY even when the quantity field looks sufficient.
                    # Re-query the amount/quantity endpoint and retry once at a smaller size.
                    funds_error = side == "BUY" and is_usa and any(
                        key in str(msg)
                        for key in (
                            "주문가능금액", "주문가능 금액", "매수가능금액",
                            "가능금액을 초과", "증거금", "외화주문가능금액",
                        )
                    )
                    if funds_error and attempt < max_retries and not usa_funds_retry_done:
                        usa_funds_retry_done = True
                        try:
                            time.sleep(0.5)
                            refreshed_qty = int(
                                get_buy_possible_qty(
                                    ticker, float(price), mode="USA", reserve_cash=None
                                ) or 0
                            )
                            # Even if KIS returns the same stale quantity, reduce the
                            # retry size by 10%; never resend the original rejected size.
                            retry_qty = min(refreshed_qty, int(qty * 0.90))
                            if 0 < retry_qty < qty:
                                old_qty = qty
                                qty = retry_qty
                                data["ORD_QTY"] = str(qty)
                                log_to_all(
                                    COL_SUMM,
                                    f"🔁 [USA BUY AMOUNT RETRY] {ticker} "
                                    f"{old_qty}주 → {qty}주 "
                                    f"| fresh_orderable_qty={refreshed_qty} "
                                    "| KIS 금액초과 응답 후 재조회·감량 재시도"
                                )
                                time.sleep(0.3)
                                continue
                            log_to_all(
                                COL_SUMM,
                                f"🛑 [USA BUY AMOUNT RETRY] {ticker} 재조회 후 안전한 매수수량 없음 "
                                f"| fresh_orderable_qty={refreshed_qty} | 기존 {qty}주 "
                                "→ 재주문 중단"
                            )
                        except Exception as funds_retry_error:
                            log_to_file(
                                f"❌ [USA BUY AMOUNT RETRY] {ticker} 주문가능금액 재조회 실패: "
                                f"{funds_retry_error} → 재주문 중단"
                            )
                        break

                    if any(k in msg for k in ("초당", "유량", "건수")) and attempt < max_retries:
                        time.sleep(0.5)
                        continue
                    break
            except Exception as e:
                if single_attempt:
                    LIVE_CONFIG["LAST_ORDER_RESULT"].update({
                        "status": "SUBMISSION_UNKNOWN",
                        "error": f"{type(e).__name__}: {e}",
                        "requested_qty": float(qty),
                    })
                log_to_all(
                    COL_SUMM,
                    f"❌ [ORDER_EXCEPT] {mode} {side} {ticker} {qty}주 "
                    f"주문 실행 예외 ({attempt}/{max_retries}차): {type(e).__name__}: {e}"
                )
                if attempt < max_retries:
                    time.sleep(0.5)
                    continue
                break
        return False

    finally:
        LIVE_CONFIG["_EXECUTE_ORDER_LOCK_HELD"] = False
        ORDER_LOCK.release()

def execute_order(
    ticker,
    side,
    qty,
    order_price=None,
    is_manual=False,
    mode=None,
    is_market_close=False,
    is_early_reversal_exit=False,
    passive_limit=False,
    passive_reference_ask=None,
    passive_spread_pct=None,
    single_attempt=False,
    is_range_guard=False,
    is_daily_strategy=False,
):
    """Serialize broker execution and retain its result per calling market thread."""
    with ORDER_TRANSACTION_LOCK:
        ORDER_RESULT_LOCAL.last_result = None
        ORDER_RESULT_LOCAL.transaction_active = True
        try:
            requested_qty = float(qty or 0)
        except (TypeError, ValueError, OverflowError):
            requested_qty = 0.0
        LIVE_CONFIG["LAST_ORDER_RESULT"] = {
            "ticker": str(ticker or "").upper().strip(),
            "side": str(side or "").upper().strip(),
            "requested_qty": requested_qty,
            "filled_qty": 0.0,
            "avg_fill_price": 0.0,
            "order_no": "",
            "status": "NOT_SENT",
            "fully_filled": False,
        }
        try:
            return _execute_order_impl(
                ticker=ticker,
                side=side,
                qty=qty,
                order_price=order_price,
                is_manual=is_manual,
                mode=mode,
                is_market_close=is_market_close,
                is_early_reversal_exit=is_early_reversal_exit,
                passive_limit=passive_limit,
                passive_reference_ask=passive_reference_ask,
                passive_spread_pct=passive_spread_pct,
                single_attempt=single_attempt,
                is_range_guard=is_range_guard,
                is_daily_strategy=is_daily_strategy,
            )
        finally:
            result = LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
            ORDER_RESULT_LOCAL.last_result = (
                dict(result) if isinstance(result, dict) else {}
            )
            ORDER_RESULT_LOCAL.transaction_active = False

def install_order_execution_runtime(namespace):
    names = (
        "execute_buy",
        "_execute_order_impl",
        "execute_order",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
