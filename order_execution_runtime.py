"""KIS BUY/SELL and order decision execution functions extracted from server.py."""
from __future__ import annotations

from server_runtime_binding import bind_server_function
from trading_time_policy import is_trade_time_allowed, get_trade_allowed_windows
from usa_market_time import is_usa_daytime_handoff_kst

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
        if price <= 0 and mode != "USA":
            log_to_all(COL_SUMM, f"❌ [BUY] {target_symbol} 현재가 조회 실패 ({attempt}차) → 매수 중단")
            break
        if price <= 0 and mode == "USA":
            # 미국 매수는 last trade를 주문가로 사용하지 않는다. 유효한 Ask1만 허용한다.
            log_to_file(
                f"⚠️ [USA BUY QUOTE] {target_symbol} 현재가(last) 조회 불가 "
                "| 실시간 양방향 호가 검증으로만 주문가 결정"
            )

        order_price = price
        passive_limit = False
        passive_reference_ask = None
        passive_spread_pct = None
        try:
            if mode == "USA":
                bid, ask = fetch_usa_bid_ask(target_symbol)
                try:
                    bid = float(bid or 0.0)
                    ask = float(ask or 0.0)
                except (TypeError, ValueError):
                    bid, ask = 0.0, 0.0

                # 수동/자동 모두 양방향 실시간 호가가 없으면 매수 금지.
                # 특히 Ask1 누락 시 last trade(오래된 가격)로 대체하던 경로를 제거한다.
                if not (bid > 0 and ask > bid):
                    log_to_file(
                        f"🛑 [USA BUY QUOTE BLOCK] {target_symbol} 유효한 실시간 Bid1/Ask1 없음 "
                        f"| last={price:.2f} bid1={bid:.2f} ask1={ask:.2f} "
                        "| 이전 현재가/매도 가격으로 대체하지 않고 주문 중단"
                    )
                    break

                midpoint = (bid + ask) / 2.0
                spread_pct = ((ask - bid) / midpoint) * 100.0
                if is_manual:
                    # 수동 BUY도 직전 KIS Ask1을 사용한다. last trade는 참고 로그일 뿐 주문가가 아니다.
                    order_price = ask
                    log_to_file(
                        f"💹 [USA BUY QUOTE] {target_symbol} MANUAL "
                        f"| last={price:.2f} bid1={bid:.2f} ask1={ask:.2f} "
                        f"| order=ASK1:{order_price:.2f} | spread={spread_pct:.4f}%"
                    )
                else:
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
                            f"| bid={bid:.2f} ask={ask:.2f} "
                            f"| spread={spread_pct:.4f}% > max={max_spread_pct:.4f}%"
                        )
                        break

                    # 자동 매수는 좁은 스프레드일 때만 Ask1 아래의 midpoint 지정가를 허용한다.
                    order_price = ask
                    if (
                        bool(LIVE_CONFIG.get("USA_ENTRY_MIDPOINT_LIMIT_ENABLED", True))
                        and (ask - bid) >= 0.02
                    ):
                        midpoint_limit = int(midpoint * 100.0 + 1e-8) / 100.0
                        midpoint_limit = min(midpoint_limit, ask - 0.01)
                        if bid <= midpoint_limit < ask:
                            order_price = midpoint_limit
                            passive_limit = True
                            passive_reference_ask = ask
                            passive_spread_pct = spread_pct
                            log_to_file(
                                f"🎯 [SLIPPAGE GUARD] USA {target_symbol} midpoint limit "
                                f"| last={price:.2f} bid={bid:.2f} ask={ask:.2f} "
                                f"| limit={order_price:.2f} "
                                f"| saving_vs_ask={ask-order_price:.2f}/share "
                                f"| spread={spread_pct:.4f}%"
                            )
                    if not passive_limit:
                        log_to_file(
                            f"ℹ️ [SLIPPAGE GUARD] USA {target_symbol} Ask1 limit "
                            f"| last={price:.2f} bid={bid:.2f} ask={ask:.2f} "
                            f"| order={order_price:.2f} | spread={spread_pct:.4f}%"
                        )
            else:
                _, ask = fetch_kor_bid_ask(target_symbol)
                if ask and ask > 0:
                    order_price = float(ask)
        except Exception as e:
            log_to_file(f"⚠️ [BUY] {target_symbol} 호가 조회 실패: {e}")
            if mode == "USA":
                log_to_file(
                    f"🛑 [USA BUY QUOTE BLOCK] {target_symbol} 호가 조회 예외 "
                    "| stale last fallback 금지 — 주문 중단"
                )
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

def execute_decision(
    signal: str,
    df=None,
    quant_result=None,
    initial_entry_signal=None,
    initial_entry_allowed=True,
    ignore_open_quiet=False,
    entry_filter_allowed=True,
    exit_only: bool = False,
) -> bool:
    """
    자동매매용 단일 포지션 스위칭 실행기 (시장별 LEV/INV 중 하나만 운용).

    핵심 원칙:
        1) 확정 BULLISH는 LEV, 확정 BEARISH는 INV를 목표 포지션으로 선택한다.
        2) 반대 ETF가 있으면 전략 보유분을 먼저 매도하고 KIS 체결 및 최신 잔고 0을 확인한다.
        3) 전량 매도와 잔고 0 확인이 끝난 경우에만 목표 ETF를 매수한다.
        4) 목표 ETF를 이미 보유하면 추가매수하지 않고 유지한다.
        5) NEUTRAL/미확정 방향은 어느 한쪽으로 추정하지 않으며 기존 포지션을 유지한다.
        6) BOS_CHOCH_5M 확정 방향이 활성화되면 5분 BOS/CHoCH가 목표 ETF 방향을 결정하고, 1분 EMA20·완료봉 지속성이 신규진입을 허용한다.
        7) BOS 방향이 확정되기 전에는 기존 EMA 방향을 대체 기준으로 사용한다. EMA 반전 감시는 신규진입을 막을 수 있지만 BOS 방향을 뒤집지 않는다.
        8) 수동 보호 종목은 자동 매도하지 않으며, 반대 잔량이 남으면 새 매수를 차단한다.

    수동 /sw 명령도 기존 전량 매도·잔고 검증 후 목표 ETF 매수 절차를 사용한다.
    """
    global STOP_LOSS_IN_PROGRESS, STOP_LOSS_COOLDOWN_UNTIL, STOP_LOSS_COOLDOWN_DICT
    global TRADING_SHUTDOWN_TODAY, TODAY_LOSS_COUNT

    mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")
    if mode not in ("KOR", "USA"):
        mode = CURRENT_MODE if CURRENT_MODE in ("KOR", "USA") else "KOR"

    exit_only = bool(
        exit_only
        or (
            isinstance(quant_result, dict)
            and quant_result.get("EMA_PRIMARY_BOS_EXIT_ONLY", False)
        )
    )
    if not exit_only:
        log_event_keepalive(
            f"LEGACY_DIRECTION_SWITCH_DISABLED_{mode}",
            f"🛡️ [DAILY TRADE ONLY] {mode} 일반 EMA/BOS 방향전환 주문 비활성 "
            "| 고정시각 1회 진입과 보유 ETF 3분봉 BOS 청산만 사용",
            interval_sec=300,
        )
        return False
    previous_final_direction = _ai_norm_direction(
        (
            quant_result.get("EMA_PRIMARY_BOS_EXIT_DIRECTION")
            if isinstance(quant_result, dict) else None
        )
        or signal
        or LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
        or LIVE_CONFIG.get("TREND_DIRECTION")
    )
    if exit_only:
        # An exit-only call must never derive a BUY from the current EMA direction.
        initial_entry_signal = "NEUTRAL"
        initial_entry_allowed = False
        entry_filter_allowed = False

    decision_block_codes = []
    decision_block_reasons = []
    if isinstance(quant_result, dict):
        quant_result.pop("TRADE_BLOCK_CODE", None)
        quant_result.pop("TRADE_BLOCK_REASON", None)
        quant_result.pop("TRADE_BLOCK_REASONS", None)

    def _mark_trade_block(code, reason):
        code_text = str(code or "TRADE_WAIT").strip().upper()
        reason_text = " ".join(str(reason or "").split()).strip()
        if not reason_text:
            return
        if code_text and code_text not in decision_block_codes:
            decision_block_codes.append(code_text)
        if reason_text not in decision_block_reasons:
            decision_block_reasons.append(reason_text)
        if isinstance(quant_result, dict):
            quant_result["TRADE_BLOCK_CODE"] = "+".join(decision_block_codes[:3])
            quant_result["TRADE_BLOCK_REASON"] = " / ".join(decision_block_reasons[:2])[:320]
            quant_result["TRADE_BLOCK_REASONS"] = list(decision_block_reasons[:5])

    def _order_failure_reason(ticker):
        order_result = get_current_order_result()
        if not isinstance(order_result, dict):
            order_result = {}
        detail = (
            order_result.get("reason")
            or order_result.get("msg1")
            or order_result.get("message")
            or order_result.get("error")
            or order_result.get("msg_cd")
        )
        status = str(order_result.get("status") or "").upper().strip()
        if detail:
            return f"{ticker} 주문 실패: {str(detail).strip()[:160]}"
        if status:
            return f"{ticker} 주문 처리 결과={status}"
        return f"{ticker} 주문 실행 실패 (상세 응답 미기록)"

    if (
        isinstance(quant_result, dict)
        and bool(quant_result.get("EMA520_WHIPSAW_SHUTDOWN", False))
        and not exit_only
    ):
        _mark_trade_block("EMA_WHIPSAW_SHUTDOWN", "EMA5/EMA20 휩소 보호 발동 — 당일 신규 자동주문 중단")
        log_event_keepalive(
            f"EMA520_WHIPSAW_ORDER_BLOCK_{mode}",
            f"🛑 [EMA WHIPSAW] {mode} 당일 자동매매 중단 — 전략 신규 주문 차단, 손절/위험관리 별도 유지",
            interval_sec=120,
        )
        return False

    # 10.13.06: 개장 10분은 Quant 계산만 수행하고 매매 의사결정/주문 실행은 유예한다.
    _kor_gap_open_exec = bool(
        mode == "KOR"
        and isinstance(quant_result, dict)
        and quant_result.get("KOR_GAP_OPEN_ENTRY", False)
    )
    trigger_signal = _ai_norm_direction(signal)
    if trigger_signal not in ("BULLISH", "BEARISH", "NEUTRAL"):
        trigger_signal = "NEUTRAL"

    entry_signal = _ai_norm_direction(
        initial_entry_signal if initial_entry_signal is not None else trigger_signal
    )
    entry_allowed = bool(initial_entry_allowed)
    entry_filter_allowed = bool(entry_filter_allowed)
    if (
        not exit_only
        and isinstance(quant_result, dict)
        and bool(quant_result.get("EMA_TREND_PERSISTENCE_ENABLED", False))
        and trigger_signal in ("BULLISH", "BEARISH")
    ):
        _bos_authority_active = bool(
            quant_result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False)
        )
        _reversal_watch_active = bool(quant_result.get("EMA_REVERSAL_WATCH_ACTIVE", False))
        _reversal_watch_reason = str(
            quant_result.get("EMA_REVERSAL_WATCH_REASON")
            or "1분 반전 감시 중 — 완료 5분 BOS/CHoCH 방향 유지"
        )
        if _bos_authority_active:
            _persistence_status = str(quant_result.get("BOS_EMA_ENTRY_STATUS") or "WAIT").upper().strip()
            _persistence_candidate = str(quant_result.get("BOS_EMA_ENTRY_DIRECTION") or "NEUTRAL").upper().strip()
            _persistence_allowed = bool(
                quant_result.get("BOS_EMA_ENTRY_ALLOWED", False)
                and _persistence_candidate == entry_signal
                and not _reversal_watch_active
            )
        else:
            _persistence_status = str(quant_result.get("EMA_TREND_PERSISTENCE_STATUS") or "WAIT").upper().strip()
            _persistence_candidate = str(quant_result.get("EMA_TREND_PERSISTENCE_CANDIDATE_DIRECTION") or "NEUTRAL").upper().strip()
            _persistence_allowed = bool(
                not _reversal_watch_active
                and _persistence_status == "CONFIRMED"
                and _persistence_candidate == entry_signal
                and str(quant_result.get("EMA_TREND_DIRECTION_ALIGNMENT") or "DATA_WAIT").upper().strip() == "ALIGNED"
                and str(quant_result.get("EMA20_1M_DIRECTION") or "NEUTRAL").upper().strip() == entry_signal
                and quant_result.get("EMA_TREND_PERSISTENCE_ENTRY_ALLOWED", False)
            )
        if not _persistence_allowed:
            entry_filter_allowed = False
            quant_result["MAJOR_SWING_ENTRY_FILTER_ALLOWED"] = False
            _persistence_reason = (
                f"REVERSAL_WATCH: {_reversal_watch_reason}"
                if _reversal_watch_active else
                str(
                    quant_result.get("BOS_EMA_ENTRY_REASON")
                    if _bos_authority_active
                    else quant_result.get("EMA_TREND_DIRECTION_ALIGNMENT_REASON")
                    or quant_result.get("EMA_TREND_PERSISTENCE_REASON")
                    or "추세 지속성 확인 대기"
                )
            )
            quant_result["MAJOR_SWING_ENTRY_FILTER_REASON"] = (
                f"추세 지속성 {_persistence_status} (후보={_persistence_candidate}, 진입={entry_signal}) | {_persistence_reason}"
            )
            _mark_trade_block("EMA_TREND_PERSISTENCE", str(quant_result.get("MAJOR_SWING_ENTRY_FILTER_REASON") or _persistence_reason))
    if not exit_only and trigger_signal not in ("BULLISH", "BEARISH"):
        # Do not interpret NEUTRAL/unknown as BEARISH (the previous implicit else target).
        # Keep any current ETF position and block both a switch sell and a new entry.
        entry_signal = "NEUTRAL"
        entry_allowed = False
        entry_filter_allowed = False
        _mark_trade_block(
            "DIRECTION_NEUTRAL_HOLD",
            "상승/하락 주 추세 미확정 — 기존 포지션 유지, 신규 스위칭·진입 없음",
        )
        log_event_keepalive(
            f"{mode}_NEUTRAL_DIRECTION_HOLD",
            f"🟡 [SWITCH HOLD] {mode} 방향 미확정 — 기존 LEV/INV 보유 유지, 신규 주문 없음",
            interval_sec=60,
        )
    if not entry_allowed:
        _mark_trade_block(
            "INITIAL_ENTRY_NOT_ALLOWED",
            str((quant_result or {}).get("REASON") or "상위 방향/신규진입 판정에서 주문 실행을 허용하지 않음"),
        )
    usa_day_after_filter_status = None
    usa_day_after_filter_approved = False
    usa_day_after_filter_signal_alerted = False
    _rapid_state = update_rapid_move_guard(mode, df)
    if _rapid_state.get("active") and entry_allowed:
        _mark_trade_block("RAPID_MOVE_GUARD", f"급변동 보호 대기 — {str(_rapid_state.get('reason') or '안정 완료봉 확인 필요')}")
        entry_allowed = False
        log_event_keepalive(
            f"RAPID_MOVE_ENTRY_BLOCK_{mode}",
            f"🛡️ [RAPID MOVE ENTRY BLOCK] {mode} 신규 자동매수 보류 "
            f"| {str(_rapid_state.get('reason') or '급변 안정화 대기')} "
            f"| 안정 완료봉={int(_rapid_state.get('stable', 0) or 0)} "
            "| 보유 포지션 청산·손절 감시는 계속 허용",
            interval_sec=180.0,
        )
    # 10.13.09: 파라미터와 quant_result가 다를 때도 WAIT를 놓치지 않도록
    # 두 값 중 하나라도 False이면 신규진입 차단으로 취급한다.
    if isinstance(quant_result, dict):
        entry_filter_allowed = entry_filter_allowed and bool(
            quant_result.get(
                "MAJOR_SWING_ENTRY_FILTER_ALLOWED",
                entry_filter_allowed,
            )
        )
        # 11.07.04: A confirmed BOS is mandatory for new entries when BOS owns final direction.
        # Strategy exit signals remain independent of the entry filter, but KIS execution still requires AUTO ON.
        _bos_authority_enabled = bool(
            quant_result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False)
            or (
                MAIN_SIGNAL_SOURCE in ("SWING_BOS_5M", "EMA520")
                and LIVE_CONFIG.get("SWING_BOS_5M_FINAL_DIRECTION_ENABLED", True)
                and quant_result.get("BOS_FINAL_DIRECTION_ENABLED", True)
            )
        )
        _bos_filter_enabled = bool(
            MAIN_SIGNAL_SOURCE != "SESSION_EMA"
            and MAIN_SIGNAL_SOURCE in ("SWING_BOS_5M", "EMA520")
            and LIVE_CONFIG.get("SWING_BOS_5M_FILTER_ENABLED", False)
            and quant_result.get("SWING_BOS_5M_FILTER_ENABLED", False)
        )
        _bos_direction = normalize_bos_direction(
            quant_result.get("SWING_BOS_5M_DIRECTION")
        )
        _bos_status = str(
            quant_result.get("SWING_BOS_5M_STATUS") or "WAIT"
        ).upper().strip()
        _bos_entry_match = is_bos_entry_allowed(
            _bos_status, _bos_direction, entry_signal
        )
        if (
            _bos_authority_enabled
            and bool(quant_result.get("BOS_ENTRY_TRIGGER_REQUIRED", False))
            and not bool(quant_result.get("BOS_ENTRY_TRIGGERED", False))
        ):
            _mark_trade_block("BOS_EVENT_REQUIRED", "완료 5분봉 신규 BOS/CHoCH 이벤트 미확인")
            entry_allowed = False
            entry_filter_allowed = False
            log_event_keepalive(
                f"SWING_BOS_5M_FRESH_EVENT_REQUIRED_{mode}",
                f"🛡️ [BOS ENTRY WAIT] {mode} 완료 5분봉 신규 BOS/CHoCH 이벤트 없음 "
                "| 기존 포지션 청산·손절·익절 관리는 계속 허용",
                interval_sec=60,
            )
        if (
            _bos_filter_enabled
            and entry_signal in ("BULLISH", "BEARISH")
            and (
                (_bos_authority_enabled and not _bos_entry_match)
                or (
                    not _bos_authority_enabled
                    and _bos_direction in ("BULLISH", "BEARISH")
                    and entry_signal != _bos_direction
                )
            )
        ):
            _bos_reason = str(
                quant_result.get("SWING_BOS_5M_REASON") or "BOS 방향/확정 상태 미충족"
            )
            _mark_trade_block("BOS_DIRECTION_FILTER", f"5분봉 BOS 방향/확정 조건 미충족 — BOS={_bos_direction} status={_bos_status}; {_bos_reason}")
            entry_allowed = False
            entry_filter_allowed = False
            log_event_keepalive(
                f"SWING_BOS_5M_ENTRY_BLOCK_{mode}_{entry_signal}",
                f"🛡️ [5M BOS ENTRY BLOCK] {mode} {entry_signal} 신규진입 보류 "
                f"| BOS={_bos_direction} status={_bos_status} "
                f"| authority={'FINAL' if _bos_authority_enabled else 'FILTER'} "
                f"| {_bos_reason} | 보유 포지션의 손절/익절 관리는 계속 허용",
                interval_sec=60,
            )
        if bool(quant_result.get("EMA520_WARMUP_ACTIVE", False)):
            _mark_trade_block("EMA520_WARMUP", f"EMA 완료봉 워밍업 — {quant_result.get('EMA520_COMPLETED_BARS', 0)}/{quant_result.get('EMA520_REQUIRED_BARS', 24)}개 확보 전")
            entry_allowed = False
            entry_filter_allowed = False
            log_event_keepalive(
                "EMA520_WARMUP_ENTRY_BLOCK",
                f"⏳ [EMA520 WARMUP] {mode} 신규진입 보류 — "
                f"{quant_result.get('EMA520_COMPLETED_BARS', 0)}/"
                f"{quant_result.get('EMA520_REQUIRED_BARS', 24)} 완료봉 확보 전",
                interval_sec=60,
            )

    # AUTO controls only the final automatic KIS order submission gate.

    # 10.30.08: USA DAY AFTER signal detection/Telegram is independent of AUTO state.
    # AUTO OFF still reports the setup; AUTO ON alone may use it for real BUY orders.
    if (
        mode == "USA"
        and get_usa_session() == "DAY"
        and bool(LIVE_CONFIG.get("USA_DAYMARKET_AFTER_FILTER_ENABLED", True))
        and entry_signal in ("BULLISH", "BEARISH")
    ):
        usa_day_after_filter_status = _get_usa_daymarket_after_filter_status()
        _after_ready = bool(usa_day_after_filter_status.get("ready", False))
        _after_pct = usa_day_after_filter_status.get("after_move_pct")
        _after_threshold = float(
            usa_day_after_filter_status.get(
                "threshold_pct",
                LIVE_CONFIG.get("USA_DAYMARKET_AFTER_DROP_THRESHOLD_PCT", 1.50),
            )
            or 1.50
        )
        _after_drop_ok = (
            _after_ready
            and _after_pct is not None
            and float(_after_pct) <= -abs(_after_threshold)
        )
        _quant_bearish = (
            entry_signal == "BEARISH"
            and trigger_signal == "BEARISH"
        )
        usa_day_after_filter_approved = bool(_after_drop_ok and _quant_bearish)

        if usa_day_after_filter_approved:
            log_event_keepalive(
                "USA_DAYMARKET_AFTER_FILTER_PASS",
                f"🟢 [USA DAY AFTER FILTER PASS] AFTER={float(_after_pct):+.2f}% "
                f"≤ -{abs(_after_threshold):.2f}% | QUANT=BEARISH "
                "| DAY SOXS 진입 후보 확인",
                interval_sec=120,
            )
            # Exactly once per session/date key; retry if Telegram delivery fails.
            _day_alert_now_kst = _as_kst_datetime()
            _day_alert_ny_date = _day_alert_now_kst.astimezone(
                ZoneInfo("America/New_York")
            ).strftime("%Y-%m-%d")
            _day_alert_key = (
                f"{_day_alert_ny_date}:"
                f"{usa_day_after_filter_status.get('session_date') or 'AFTER'}:BEARISH"
            )
            _day_alert_state = LIVE_CONFIG.setdefault(
                "_USA_DAYMARKET_AFTER_SPECIAL_ALERTS", {}
            )
            _day_auto_label = "/auto ON" if not is_observation_mode() else "/auto OFF"
            _day_alert_text = (
                "🚨🚨🚨 🇺🇸 [USA DAY 특별 진입 신호] 🚨🚨🚨\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "🌙 전일 애프터마켓 강한 하락 + QUANT BEARISH 확인\n"
                f"• AFTER 변동률: {float(_after_pct):+.2f}%\n"
                f"• 기준: -{abs(_after_threshold):.2f}% 이하\n"
                "• 방향: 🔴 BEARISH\n"
                "• 대상 종목: SOXS\n"
                f"• 자동매매: {_day_auto_label}\n"
                + (
                    "• 주문 상태: 🔔 신호만 감지 — 실제 주문 미실행\n"
                    if is_observation_mode()
                    else "• 주문 상태: 자동매매 경로에서 실행 여부 별도 판정\n"
                )
                + f"• 감지 시각: {datetime.now(ZoneInfo('Asia/Seoul')).strftime('%Y-%m-%d %H:%M:%S')} KST\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "⚡ 일반 QUANT 알림과 구분되는 DAY 전용 AFTER 하락 신호입니다."
            )
            if _day_alert_state.get(_day_alert_key) != "SENT":
                if send_telegram_message(_day_alert_text):
                    _day_alert_state[_day_alert_key] = "SENT"
                    usa_day_after_filter_signal_alerted = True
                    log_to_file(
                        f"🚨 [USA DAY AFTER SIGNAL ALERT] sent | "
                        f"AUTO={'OFF' if is_observation_mode() else 'ON'} "
                        f"AFTER={float(_after_pct):+.2f}% | key={_day_alert_key}"
                    )
                else:
                    log_to_file(
                        f"⚠️ [USA DAY AFTER SIGNAL ALERT] Telegram delivery failed "
                        f"| key={_day_alert_key}"
                    )
            else:
                usa_day_after_filter_signal_alerted = True
        else:
            if not _after_ready:
                _after_reason = str(usa_day_after_filter_status.get("reason") or "AFTER 데이터 미확보")
                _after_detail = str(usa_day_after_filter_status.get("detail") or "")
                _after_text = f"데이터={_after_reason}" + (f" ({_after_detail})" if _after_detail else "")
            elif not _after_drop_ok:
                _after_text = f"AFTER={float(_after_pct):+.2f}% (기준 ≤ -{abs(_after_threshold):.2f}%)"
            else:
                _after_text = f"AFTER={float(_after_pct):+.2f}% 충족"
            log_event_keepalive(
                "USA_DAYMARKET_AFTER_FILTER_ADVISORY",
                f"ℹ️ [USA DAY AFTER CONTEXT] 특별 AFTER 조건 미충족(참고 전용) "
                f"| {_after_text} | QUANT={entry_signal}/{trigger_signal} "
                "| 일반 DAY BUY는 이 조건으로 차단하지 않음",
                interval_sec=120,
            )

        # DAY AFTER 특수 조건은 참고/알림 전용이며, 일반 DAY QUANT/GainzAlgo 매매를 차단하지 않는다.

    # AUTO state is not consulted during signal qualification or position analysis.
    # The shared KIS order executor is the only automatic-order ON/OFF boundary.

    # 10.13.09: KOR/USA 모두 Entry Filter WAIT이면 실제 신규진입을 차단한다.
    # 이 값은 entry_allowed에만 반영하므로, 반대 포지션 청산/리스크 관리는 계속 허용한다.
    # 관망모드는 위에서 주문 없이 반환하고, 이 블록은 실주문 경로에 적용된다.
    if (
        mode in ("KOR", "USA")
        and trigger_signal in ("BULLISH", "BEARISH")
        and not entry_filter_allowed
    ):
        _filter_data_for_block = quant_result if isinstance(quant_result, dict) else {}
        _mark_trade_block(
            "ENTRY_FILTER",
            str(_filter_data_for_block.get("MAJOR_SWING_ENTRY_FILTER_REASON") or "신규진입 필터 조건 미충족"),
        )
        entry_allowed = False
        _filter_data = quant_result if isinstance(quant_result, dict) else {}
        _filter_score = _filter_data.get("MAJOR_SWING_ENTRY_FILTER_SCORE", "N/A")
        _filter_min_score = _filter_data.get("MAJOR_SWING_ENTRY_FILTER_MIN_SCORE", "N/A")
        _filter_reason = str(
            _filter_data.get("MAJOR_SWING_ENTRY_FILTER_REASON") or "기준 미충족"
        ).strip()
        log_to_file(
            f"🛡️ [ENTRY FILTER WAIT] {mode} {trigger_signal} "
            f"| score={_filter_score}/{_filter_min_score} WAIT "
            f"| {_filter_reason} "
            f"| 반대 포지션 청산 허용 / 신규진입 차단"
        )

    fast_until = float(LIVE_CONFIG.get("FAST_SWITCH_LOCK_UNTIL", 0) or 0)
    fast_dir = _ai_norm_direction(LIVE_CONFIG.get("FAST_SWITCH_DIRECTION", ""))
    if fast_dir in ("BULLISH", "BEARISH") and time.time() < fast_until and not exit_only:
        if trigger_signal == fast_dir:
            LIVE_CONFIG["FAST_SWITCH_LOCK_UNTIL"] = 0.0
            LIVE_CONFIG["FAST_SWITCH_DIRECTION"] = ""
        else:
            _mark_trade_block("FAST_SWITCH_HOLD", f"빠른 방향 재전환 잠금 — {fast_dir} 유지, {max(0, int(fast_until - time.time()))}초 후 재평가")
            log_event_keepalive(
                "FAST_SWITCH_HOLD",
                f"⚡ [FAST SWITCH] {fast_dir} 유지 | Quant={trigger_signal} "
                f"| 잔여 {int(fast_until - time.time())}초 | 엔진 재전환 보류",
            )
            return True

    update_trading_status(state="READY", side="BUY", attempt=0, filled_qty=0, force=True)

    # 9.20.7: 중앙 PRE-FLIGHT / RISK GATE
    if bool(LIVE_CONFIG.get("PREFLIGHT_ENABLED", True)):
        preflight_ticker = (
                USA_LEV if mode == "USA" and entry_signal == "BULLISH" else
                USA_INV if mode == "USA" and entry_signal == "BEARISH" else
                KOR_LEV if mode == "KOR" and entry_signal == "BULLISH" else
                KOR_INV if mode == "KOR" and entry_signal == "BEARISH" else
                (USA_LEV if mode == "USA" else KOR_LEV)
        )
        preflight_side = "BUY"
        pf = preflight_trade(
            mode=mode,
            ticker=preflight_ticker,
            side=preflight_side,
            qty=1,
            signal=entry_signal,
            confidence=0,
            source="EXECUTE_DECISION",
            reason=str((quant_result or {}).get("REASON", ""))[:240]
            if isinstance(quant_result, dict) else "",
            is_manual=False,
            df=df,
        )
        if not pf.get("allowed", False):
            block_names = {
                str(b.get("name") or "")
                for b in (pf.get("blocks") or [])
                if isinstance(b, dict)
            }
            hard_blocks = block_names & {
                "ENGINE_RUNNING",
                "MARKET_CLOSE_IN_PROGRESS",
                "MODE",
                "MARKET_DATA",
                "ORDER_LOCK_AVAILABLE",
            }
            # 전역 안전 차단은 기존과 같이 주문 실행을 중단한다.
            # 그 외 PRE-FLIGHT 차단은 신규 BUY만 제한한다. 특히 Entry Filter WAIT로
            # entry_allowed=False인 경우, 여기서 조기 반환하면 반대 포지션 청산까지
            # 건너뛸 수 있으므로 보유 포지션 관리 경로를 계속 진행한다.
            if hard_blocks:
                _mark_trade_block("PREFLIGHT_HARD_BLOCK", "PRE-FLIGHT 전역 안전 차단 — " + ", ".join(sorted(hard_blocks)))
                return False

            if entry_allowed:
                _mark_trade_block("PREFLIGHT_ENTRY_BLOCK", "PRE-FLIGHT 신규진입 차단 — " + ", ".join(sorted(block_names or {"안전 조건 미충족"})))
                entry_allowed = False
                log_to_file(
                    "🟡 [DECISION] PRE-FLIGHT 차단 → 신규진입만 보류, "
                    "반대 포지션 청산은 계속"
                )
            else:
                log_to_file(
                    "🟡 [DECISION] PRE-FLIGHT 신규진입 차단 확인 "
                    "| 신규 BUY 대기 상태 유지 / 기존 포지션 청산 경로 계속"
                )

    # 시초 관망 시간에 따른 신규진입 제한은 비활성화한다.

    if bool(LIVE_CONFIG.get("DAILY_RISK_STATE_RESTORE_ERROR")) and not exit_only:
        _mark_trade_block("DAILY_RISK_STATE_INVALID", "당일 위험상태 복원/저장 오류 — 신규 자동진입 차단")
        log_to_file("🛑 [DECISION] 당일 위험상태를 확인할 수 없어 신규 자동진입 차단")
        return False
    if TRADING_SHUTDOWN_TODAY and not exit_only:
        _mark_trade_block("DAILY_SHUTDOWN", "당일 거래 셧다운 발동 — /reset 전까지 신규 자동진입 중단")
        log_to_file(
            "🚫 [DECISION] 당일 셧다운 — 자동 진입 생략 (/reset 으로 해제)"
        )
        return False

    # 10.03.23: 매도 후 기존 방향이 유지되는 동안은 자동 재진입하지 않는다.
    reentry_state = REENTRY_WAIT_STATE.get(mode) or {}
    if bool(reentry_state.get("active", False)) and not exit_only:
        blocked_direction = _ai_norm_direction(reentry_state.get("blocked_direction", ""))
        if (
            trigger_signal in ("BULLISH", "BEARISH")
            and blocked_direction in ("BULLISH", "BEARISH")
            and trigger_signal != blocked_direction
        ):
            clear_reentry_wait(mode, reason=f"{blocked_direction}->{trigger_signal}")
        else:
            _mark_trade_block("REENTRY_WAIT", f"매도 후 동일 방향 재진입 잠금 — 기존 매도 방향={blocked_direction or '-'} / 현재={trigger_signal}")
            log_event_keepalive(
                "REENTRY_WAIT",
                f"🛡️ [REENTRY WAIT] {mode} 기존 매도방향={blocked_direction or '-'} "
                f"| 현재={trigger_signal} → 새로운 방향 확정 전 자동 신규매수 대기",
            )
            entry_allowed = False

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV

    # 손절 진행 / 쿨다운 검사
    if STOP_LOSS_IN_PROGRESS:
        _mark_trade_block("STOP_LOSS_IN_PROGRESS", "손절 주문 진행 중 — 신규매수 잠금")
        log_to_file(
            "🛑 [DECISION] 손절 진행 중 — 신규 진입 신호 무시"
        )
        return False

    now_time = time.time()
    if now_time < STOP_LOSS_COOLDOWN_UNTIL and not exit_only:
        _mark_trade_block("STOP_LOSS_COOLDOWN", f"손절 후 쿨다운 진행 중 — {max(0, int(STOP_LOSS_COOLDOWN_UNTIL - now_time))}초 남음")
        log_to_file(
            "🛑 [DECISION] 손절 쿨다운 진행 중 — 신규 진입 신호 무시"
        )
        return False

    # 무포지션에서 최초 신규진입을 허용할 방향의 종목 쿨다운 검사.
    if entry_signal in ("BULLISH", "BEARISH"):
        target_entry_ticker = (
            target_lev if entry_signal == "BULLISH" else target_inv
        )
        ticker_cooldown = STOP_LOSS_COOLDOWN_DICT.get(
            target_entry_ticker,
            0,
        )
        if now_time < ticker_cooldown:
            _mark_trade_block("TICKER_STOP_COOLDOWN", f"{target_entry_ticker} 손절 쿨다운 — {max(0, int(ticker_cooldown - now_time))}초 남음")
            log_to_file(
                f"🛑 [DECISION] {target_entry_ticker} 종목 쿨다운 진행 중 "
                f"({int(ticker_cooldown - now_time)}초 남음)"
            )
            return False

    # 10.24.01: If confirmed direction changes churn twice in 45 minutes, pause all new entries for this market date.
    # This gate only changes entry_allowed; opposite-position exits, hard/soft stops and risk monitoring still run.
    _entry_allowed_before_chop = entry_allowed
    entry_allowed = _apply_trade_chop_breaker(
        mode=mode,
        signal=entry_signal,
        quant_result=quant_result,
        entry_allowed=entry_allowed,
    )
    if _entry_allowed_before_chop and not entry_allowed:
        _mark_trade_block(
            "TRADE_CHOP_BREAKER",
            str((quant_result or {}).get("TRADE_CHOP_BREAKER_REASON") or "최근 방향 전환이 잦아 당일 신규진입이 일시 중단됨"),
        )

    base_wait = 0.5 if mode == "KOR" else 1.0

    # 현재 보유량을 강제로 읽는다.
    _, _, holdings = account_balance(mode=mode, force=True)
    holdings = holdings or {}

    lev_info = (
        holdings.get(target_lev, {})
        if isinstance(holdings, dict)
        else {}
    )
    inv_info = (
        holdings.get(target_inv, {})
        if isinstance(holdings, dict)
        else {}
    )

    raw_lev_qty = float(lev_info.get("qty", 0) or 0)
    raw_inv_qty = float(inv_info.get("qty", 0) or 0)
    lev_qty = int(raw_lev_qty) if mode == "KOR" else raw_lev_qty
    inv_qty = int(raw_inv_qty) if mode == "KOR" else raw_inv_qty


    # 11.21.08: 확정된 5분 EMA 방향 전환은 기존 포지션을 매도하고 반대 ETF로 전환한다.
    # 과거 USA 전용 12분 anti-reflip 및 장기손실/상대모멘텀 전환차단은 제거했다.
    # 휩소 쿨다운, MAX_DAILY_TRADES, Hard Stop, 주문체결·잔고검증은 그대로 유지한다.

    # /auto on 직후 기존 포지션을 즉시 뒤집지 않는다.
    # 3분 유예 동안 최신 QUANT 방향이 유지되는지 재확인한 뒤 스위칭한다.
    switch_arm_ts = float(LIVE_CONFIG.get("AUTO_SWITCH_ARM_TS", 0) or 0)
    if switch_arm_ts and time.time() < switch_arm_ts and not exit_only:
        opposite_qty = inv_qty if trigger_signal == "BULLISH" else lev_qty
        if (
            trigger_signal in ("BULLISH", "BEARISH")
            and opposite_qty > 0
            and not _kor_gap_open_exec
        ):
            remain = max(0, int(switch_arm_ts - time.time()))
            _mark_trade_block(
                "AUTO_ON_GRACE",
                f"/auto on 직후 전환 유예 중 — 반대 포지션 유지, {remain}초 후 재평가",
            )
            log_to_file(
                f"🛡️ [AUTO ON GRACE] {mode} FINAL={trigger_signal} "
                f"반대 포지션 유지 중 | {remain}s 후 재평가, 자동청산 보류"
            )
            return True

    # ----------------------------------------------------------
    # 2) 현재 방향과 같은 대표 포지션만 보유 → 유지.
    #    단, 양쪽 동시 보유는 아래 청산 안전경로로 보낸다.
    # ----------------------------------------------------------
    if (
        not exit_only
        and trigger_signal == "BULLISH"
        and lev_qty > 0
        and inv_qty <= 0
    ):
        _mark_trade_block("POSITION_ALREADY_HELD", f"이미 {target_lev} {lev_qty:g}주 보유 — 중복매수하지 않고 유지")
        log_to_file(
            f"ℹ️ [DECISION] BULLISH → 이미 {target_lev} "
            f"{lev_qty}주 보유, 유지"
        )
        return True

    if (
        not exit_only
        and trigger_signal == "BEARISH"
        and inv_qty > 0
        and lev_qty <= 0
    ):
        _mark_trade_block("POSITION_ALREADY_HELD", f"이미 {target_inv} {inv_qty:g}주 보유 — 중복매수하지 않고 유지")
        log_to_file(
            f"ℹ️ [DECISION] BEARISH → 이미 {target_inv} "
            f"{inv_qty}주 보유, 유지"
        )
        return True

    # ----------------------------------------------------------
    # 3) 무포지션: 최초 AI FINAL이 허용한 경우에만 1회 진입.
    #    여기서는 이미 상위 AI 판단을 거쳤으므로 즉시 매수한다.
    # ----------------------------------------------------------
    if lev_qty <= 0 and inv_qty <= 0:
        if exit_only:
            if previous_final_direction in ("BULLISH", "BEARISH"):
                LIVE_CONFIG["AI_FINAL_DIRECTION"] = previous_final_direction
            if isinstance(quant_result, dict):
                quant_result["EMA_PRIMARY_BOS_EXIT_SOLD_TICKERS"] = []
            log_to_file(
                f"ℹ️ [RISK EXIT] {mode} 매도 대상 전략 포지션 없음 "
                "| EMA 최종 방향 유지, 신규 반대 ETF 매수 없음"
            )
            return True
        if (
            entry_allowed
            and entry_signal in ("BULLISH", "BEARISH")
        ):
            buy_ticker = (
                target_lev
                if entry_signal == "BULLISH"
                else target_inv
            )

            log_to_file(
                f"🎯 [ENTRY] {mode} 무포지션 → "
                f"{buy_ticker} 신규 진입 | FINAL={entry_signal}"
            )

            buy_ok = execute_buy(
                buy_ticker,
                mode=mode,
            )

            if buy_ok:
                if usa_day_after_filter_approved and buy_ticker == USA_INV:
                    _send_usa_daymarket_after_filter_entry_alert(
                        buy_ticker,
                        usa_day_after_filter_status,
                        entry_path="DAY 최초 진입",
                    )
                LIVE_CONFIG["LAST_AI_SWITCH_TS"] = time.time()
                LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = entry_signal
                _set_ai_final_direction(entry_signal)
                return True

            _mark_trade_block("INITIAL_BUY_FAILED", _order_failure_reason(buy_ticker))
            log_to_all(
                COL_SUMM,
                f"❌ [ENTRY FAIL] {mode} {buy_ticker} 매수 실패"
            )
            return False

        if not entry_allowed:
            _mark_trade_block(
                "ENTRY_NOT_ALLOWED",
                "무포지션 신규진입 대기 — " + (
                    " / ".join(decision_block_reasons[:2])
                    if decision_block_reasons else
                    str((quant_result or {}).get("MAJOR_SWING_ENTRY_FILTER_REASON") or "진입 허용 조건 미충족")
                ),
            )
        log_to_file(
            f"⏸️ [ENTRY WAIT] {mode} 무포지션 → "
            f"FINAL={entry_signal if entry_signal in ('BULLISH','BEARISH') else 'WAIT'} "
            f"→ 현금 유지"
        )
        LIVE_CONFIG["AI_FINAL_DIRECTION"] = (
            entry_signal
            if entry_allowed and entry_signal in ("BULLISH", "BEARISH")
            else "NEUTRAL"
        )
        return True

    # ----------------------------------------------------------
    # 4) 전환 청산 또는 5분 반대 BOS 전량청산.
    #    BOS exit-only는 전략 보유 포지션만 매도하고 반대 ETF를 매수하지 않는다.
    #    수동 보호 종목은 수량을 전략/수동으로 분리할 수 없으므로 종목 전체를 제외한다.
    # ----------------------------------------------------------
    positions = []
    if lev_qty > 0:
        positions.append((target_lev, lev_info, lev_qty))
    if inv_qty > 0:
        positions.append((target_inv, inv_info, inv_qty))

    manual_protected = {
        str(ticker).upper().strip()
        for ticker in (MANUAL_PROTECTED_TICKERS or set())
        if str(ticker or "").strip()
    }
    protected_positions = [
        p for p in positions if str(p[0]).upper().strip() in manual_protected
    ]
    positions = [
        p for p in positions if str(p[0]).upper().strip() not in manual_protected
    ]

    if exit_only:
        sell_positions = list(positions)
        if protected_positions:
            log_to_file(
                f"🛡️ [RISK EXIT MANUAL PROTECTION] {mode} "
                f"수동 보호 종목 제외={','.join(str(p[0]) for p in protected_positions)} "
                "| 계좌 합산잔고에서 전략/수동 수량 분리 불가 — 해당 종목은 매도하지 않음"
            )
        if not sell_positions:
            reason_text = (
                "전략 청산 대상은 없고 수동 보호 종목만 보유"
                if protected_positions else "청산 대상 전략 포지션 없음"
            )
            log_to_file(
                f"ℹ️ [RISK EXIT] {mode} {reason_text} "
                "| 신규 반대방향 매수 없음"
            )
            if isinstance(quant_result, dict):
                quant_result["EMA_PRIMARY_BOS_EXIT_SOLD_TICKERS"] = []
                quant_result["EMA_PRIMARY_BOS_EXIT_SKIPPED_MANUAL"] = [
                    str(p[0]) for p in protected_positions
                ]
            return True
    elif trigger_signal not in ("BULLISH", "BEARISH"):
        # Direction is not confirmed: never let the former "else = INV" rule
        # sell a valid LEV holding or implicitly select the inverse ETF.
        sell_positions = []
        if positions:
            log_to_file(
                f"🟡 [SWITCH HOLD] {mode} 방향 미확정 "
                f"| 기존 포지션 유지={','.join(str(p[0]) for p in positions)}"
            )
    else:
        desired_ticker = (
            target_lev if trigger_signal == "BULLISH" else target_inv
        )
        sell_positions = [
            p for p in positions
            if p[0] != desired_ticker
        ]
        if len(sell_positions) < len(positions):
            log_to_file(
                f"ℹ️ [SWITCH] {mode} FINAL={trigger_signal} "
                f"→ 목표 {desired_ticker} 유지 / 반대 포지션만 청산"
            )
        elif protected_positions:
            log_to_file(
                f"🛡️ [SWITCH MANUAL PROTECTION] {mode} "
                f"수동 보호 종목은 자동 전환 매도에서 제외: "
                f"{','.join(str(p[0]) for p in protected_positions)}"
            )

    _exit_only_sold_tickers = []
    for sell_ticker, sell_info, sell_qty in sell_positions:
        avg_p = float(sell_info.get("avg_price", 0) or 0)
        cur_p = float(sell_info.get("current_price", 0) or 0)
        order_qty = int(sell_qty) if mode == "KOR" else sell_qty

        if exit_only:
            log_to_file(
                f"🛡️ [RISK EXIT SELL] {mode} {sell_ticker} 전략 보유분 {order_qty}주 전량 매도 요청 "
                f"| EMA 방향={trigger_signal} 유지 | 반대 ETF 매수 없음"
            )
        else:
            log_to_file(
                f"🔄 [SWITCH SELL] {mode} {sell_ticker} {order_qty}주 "
                f"→ FINAL={trigger_signal}"
            )

        sell_ok = execute_order(
            sell_ticker,
            "SELL",
            order_qty,
            mode=mode,
        )

        # 9.24.20: 매도 주문은 정상 접수됐지만 KIS 체결조회가
        # 몇 초 늦게 반영되는 경우가 있다. execute_order()의 1차 확인이
        # PENDING으로 끝나더라도 동일 주문번호를 최대 30초까지 재확인한다.
        # 중요: 기존 주문을 다시 전송하지 않는다.
        if not sell_ok:
            pending = get_current_order_result()
            pending_no = str(pending.get("order_no") or "").strip()
            pending_status = str(pending.get("status") or "").upper()
            pending_side = str(pending.get("side") or "SELL").upper()

            if (
                pending_side == "SELL"
                and pending_status == "PENDING"
                and pending_no
            ):
                verify_deadline = time.time() + max(
                    5.0,
                    float(LIVE_CONFIG.get("ORDER_SWITCH_SELL_WAIT_SEC", 30.0) or 30.0),
                )
                recovered = False

                log_to_all(
                    COL_SUMM,
                    f"⏳ [SWITCH] {sell_ticker} 매도 주문은 접수됨 "
                    f"| ODNO={pending_no} "
                    f"| 기존 주문 유지, 최대 30초 추가 체결 확인"
                )
                send_telegram_message(
                    f"⏳ [SWITCH] {sell_ticker} 매도 주문 접수됨\n"
                    f"• 주문번호: {pending_no}\n"
                    f"• 기존 주문을 유지하며 최대 30초 체결 확인 중\n"
                    + (
                        "• BOS 청산은 매도만 수행하며 반대 ETF 신규매수는 하지 않습니다."
                        if exit_only else
                        f"• 체결 전에는 {target_inv if trigger_signal == 'BULLISH' else target_lev} 매수를 하지 않습니다."
                    )
                )

                while time.time() < verify_deadline:
                    q = _query_order_fill(
                        sell_ticker,
                        "SELL",
                        mode,
                        pending_no,
                        order_qty,
                    )
                    if q.get("status") == "FILLED":
                        recovered = True
                        LIVE_CONFIG["LAST_ORDER_RESULT"].update({
                            "status": "FILLED",
                            "filled_qty": float(q.get("filled_qty", 0) or 0),
                            "avg_fill_price": float(q.get("avg_fill_price", 0) or 0),
                            "fully_filled": True,
                            "verify_source": q.get("source", ""),
                        })
                        log_to_file(
                            f"✅ [SWITCH] {sell_ticker} 지연 체결 확인 "
                            f"| ODNO={pending_no} | "
                            f"filled={float(q.get('filled_qty', 0) or 0):g}"
                        )
                        break

                    # KIS 주문체결조회가 늦거나 주문번호 조회 결과가
                    # 일시적으로 누락되어도 실제 잔고가 0이면 매도 체결로 인정한다.
                    # 기존 주문을 다시 보내지 않고, 동일 주문의 체결 여부만 확인한다.
                    try:
                        _, _, current_holdings = account_balance(mode=mode, force=True)
                        current_qty = float(
                            (current_holdings or {}).get(sell_ticker, {}).get("qty", 0) or 0
                        )
                        if current_qty <= 0:
                            recovered = True
                            LIVE_CONFIG["LAST_ORDER_RESULT"].update({
                                "status": "FILLED",
                                "filled_qty": float(order_qty),
                                "avg_fill_price": float(q.get("avg_fill_price", 0) or 0),
                                "fully_filled": True,
                                "verify_source": "BALANCE_ZERO",
                            })
                            log_to_file(
                                f"✅ [SWITCH] {sell_ticker} 잔고 0 확인 → "
                                f"기존 매도 주문 체결 인정 | ODNO={pending_no}"
                            )
                            break
                    except Exception as balance_e:
                        log_to_file(
                            f"⚠️ [SWITCH] {sell_ticker} 지연 체결 잔고 확인 실패: {balance_e}"
                        )

                    time.sleep(
                        max(
                            0.4,
                            float(LIVE_CONFIG.get("ORDER_FILL_VERIFY_INTERVAL_SEC", 0.8) or 0.8),
                        )
                    )

                if not recovered:
                    _mark_trade_block("SWITCH_SELL_FILL_UNCONFIRMED", f"{sell_ticker} 매도 체결 확인 실패 — 체결 확인 전 반대 ETF 매수 금지")
                    log_to_all(
                        COL_DECI,
                        f"🛑 [SWITCH BLOCK] {mode} {sell_ticker} "
                        f"매도 체결 확인 실패\n"
                        f"→ 기존 주문은 유지되며 신규 매수 보류"
                    )
                    send_telegram_message(
                        f"🛑 [SWITCH] {sell_ticker} 매도 체결 확인 실패\n"
                        f"• 주문번호: {pending_no}\n"
                        f"• 기존 주문은 중복전송하지 않습니다.\n"
                        f"• 체결 확인 전 {target_inv if trigger_signal == 'BULLISH' else target_lev} 매수 보류"
                    )
                    return False

                sell_ok = True

            if not sell_ok:
                _mark_trade_block("SWITCH_SELL_FAILED", f"{sell_ticker} 매도 주문 실패 — {_order_failure_reason(sell_ticker)}")
                log_to_all(
                    COL_DECI,
                    f"❌ [SWITCH SELL FAIL] {mode} {sell_ticker} 매도 실패\n"
                    f"→ 신규 매수 중단"
                )
                send_telegram_message(
                    f"❌ [SWITCH SELL FAIL] {mode} {sell_ticker} 매도 실패\n"
                    f"→ 신규 매수 중단"
                )
                return False

        # 매도 직후 account_balance(force=True)는 5초 최소 호출 간격 때문에
        # 이전 잔고 캐시를 반환할 수 있다. 매도 이후 완료된 새 잔고조회만 인정한다.
        _sell_fill_confirmed_ts = time.time()
        _sell_balance_verification = wait_until_sold(
            sell_ticker,
            mode,
            timeout=25.0,
            interval=0.4,
            after_ts=_sell_fill_confirmed_ts,
        )
        _sell_verify_status = str(
            _sell_balance_verification.get("status") or "UNVERIFIED"
        ).upper()
        _sell_remaining_qty = _sell_balance_verification.get("remaining_qty")

        if _sell_verify_status == "PARTIAL":
            remaining_qty = max(0.0, float(_sell_remaining_qty or 0.0))
            _mark_trade_block(
                "SWITCH_PARTIAL_SELL",
                f"{sell_ticker} 매도 후 잔여 {remaining_qty:g}주 — 새 잔고 2회 확인, 반대 ETF 매수 잠금",
            )
            log_to_file(
                f"🟡 [SWITCH PARTIAL] {mode} {sell_ticker} 매도 후 잔여수량 2회 확인 "
                f"| 잔여={remaining_qty:g}주 "
                f"| fresh_samples={_sell_balance_verification.get('samples', 0)} "
                "→ 추가 매수 보류"
            )
            send_telegram_message(
                f"🟡 [SWITCH 부분매도] {sell_ticker}\n"
                f"• 매도 후 잔여: {remaining_qty:g}주 (새 잔고 2회 확인)\n"
                f"• 반대방향 신규매수는 보류합니다."
            )
            return False

        if _sell_verify_status != "SOLD":
            _mark_trade_block(
                "SWITCH_SELL_BALANCE_UNVERIFIED",
                f"{sell_ticker} 매도 후 최신 잔고 검증 미완료 — 잔여수량 확인 전 반대 ETF 매수 잠금",
            )
            log_to_file(
                f"🛑 [SWITCH VERIFY PENDING] {mode} {sell_ticker} "
                "매도 이후 최신 잔고 확인이 완료되지 않음 "
                f"| last_qty={_sell_remaining_qty} "
                f"| fresh_samples={_sell_balance_verification.get('samples', 0)} "
                "→ 신규매수 보류"
            )
            send_telegram_message(
                f"⏳ [SWITCH 잔고확인 지연] {sell_ticker}\n"
                "• 매도 주문은 체결 확인됐지만 최신 잔고 응답이 아직 확인되지 않았습니다.\n"
                "• 잔여 수량을 부분매도로 단정하지 않고 반대방향 신규매수는 보류합니다."
            )
            return False

        record_full_sell_pnl(
            sell_ticker,
            avg_p=avg_p,
            cur_p=cur_p,
            source="BOS_STRUCTURE_EXIT" if exit_only else "AI_SWITCH",
        )
        if exit_only:
            _exit_only_sold_tickers.append(str(sell_ticker).upper().strip())
        time.sleep(base_wait)

        if exit_only:
            send_telegram_message(
                f"✅ [위험관리 청산 체결 확인] {mode} {sell_ticker} "
                f"{order_qty}주 매도 완료\n"
                f"• 1분 EMA 최종 방향: {trigger_signal} 유지\n"
                "• 반대 ETF 신규매수: 없음"
            )
        else:
            send_telegram_message(
                f"🔄 [SWITCH SELL] {mode} {sell_ticker} 매도 완료\n"
                f"→ {trigger_signal} 방향 매수 진행"
            )

        if bool(LIVE_CONFIG.get("DAILY_RISK_STATE_RESTORE_ERROR")) and not exit_only:
            _mark_trade_block("DAILY_RISK_STATE_INVALID_AFTER_SELL", "당일 위험상태 복원/저장 오류 — 신규매수 차단")
            log_to_file("🛑 [SWITCH] 당일 위험상태를 확인할 수 없어 신규매수 차단")
            _set_ai_final_direction("NEUTRAL")
            return True
        if TRADING_SHUTDOWN_TODAY and not exit_only:
            _mark_trade_block("DAILY_SHUTDOWN_AFTER_SELL", "청산 손익 반영 후 당일 셧다운 발동 — 신규매수 중단")
            log_to_file(
                "🚫 [SWITCH] 청산으로 당일 셧다운 발동 → 신규매수 중단"
            )
            _set_ai_final_direction("NEUTRAL")
            return True

    if exit_only:
        # The BOS liquidation is intentionally one-way: flat the strategy
        # position, wait for a later EMA direction event, and never reverse-buy here.
        for _sold_ticker in _exit_only_sold_tickers:
            arm_reentry_wait(
                mode,
                blocked_direction=trigger_signal,
                ticker=_sold_ticker,
                reason="BOS_STRUCTURE_EXIT",
            )
        if isinstance(quant_result, dict):
            quant_result["EMA_PRIMARY_BOS_EXIT_SOLD_TICKERS"] = list(_exit_only_sold_tickers)
        if previous_final_direction in ("BULLISH", "BEARISH"):
            LIVE_CONFIG["AI_FINAL_DIRECTION"] = previous_final_direction
        log_to_file(
            f"✅ [RISK EXIT COMPLETE] {mode} sold={_exit_only_sold_tickers or 'NONE'} "
            f"| 30-bar swing final direction preserved={previous_final_direction} "
            "| opposite BUY skipped"
        )
        try:
            save_engine_state()
        except Exception as _bos_exit_state_error:
            log_to_file(
                f"⚠️ [BOS EXIT ONLY STATE] {mode} 저장 실패: "
                f"{type(_bos_exit_state_error).__name__}: {_bos_exit_state_error}"
            )
        return True

    # ----------------------------------------------------------
    # 5) 청산 체결 확인 후 즉시 Local AI FINAL 방향으로 신규매수.
    #    여기서는 다시 Quant/Local AI를 호출하지 않는다.
    # ----------------------------------------------------------
    if (
        entry_allowed
        and trigger_signal in ("BULLISH", "BEARISH")
    ):
        # 실제 잔고를 한 번 더 확인해 반대 포지션이 남아 있지 않은지 검증한다.
        _, _, post_holdings = account_balance(mode=mode, force=True)
        post_holdings = post_holdings or {}

        post_lev_qty = float(
            (post_holdings.get(target_lev) or {}).get("qty", 0) or 0
        )
        post_inv_qty = float(
            (post_holdings.get(target_inv) or {}).get("qty", 0) or 0
        )

        # 목표 포지션이 이미 있으면 중복매수하지 않는다.
        target_qty = (
            post_lev_qty
            if trigger_signal == "BULLISH"
            else post_inv_qty
        )
        opposite_qty = (
            post_inv_qty
            if trigger_signal == "BULLISH"
            else post_lev_qty
        )

        if opposite_qty > 0:
            _mark_trade_block("OPPOSITE_POSITION_REMAINS", f"반대 ETF 잔량 {opposite_qty:g}주 — 잔고 0 확인 전 신규매수 금지")
            log_to_file(
                f"🛑 [SWITCH BLOCK] {mode} 반대 포지션이 아직 "
                f"남아 있음 → 신규매수 중단"
            )
            return False

        if target_qty > 0:
            _mark_trade_block("POSITION_ALREADY_HELD", f"목표 종목 이미 {target_qty:g}주 보유 — 중복매수 생략")
            log_to_file(
                f"ℹ️ [SWITCH] {mode} 목표 포지션 {trigger_signal} "
                f"이미 보유 → 추가매수하지 않음"
            )
            LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = trigger_signal
            _set_ai_final_direction(trigger_signal)
            LIVE_CONFIG["LAST_AI_SWITCH_TS"] = time.time()
            return True

        buy_ticker = (
            target_lev if trigger_signal == "BULLISH" else target_inv
        )

        log_to_file(
            f"🎯 [SWITCH BUY] {mode} {buy_ticker} 신규진입 "
            f"| QUANT FINAL={trigger_signal}"
        )

        buy_ok = execute_buy(
            buy_ticker,
            mode=mode,
        )

        if buy_ok:
            LIVE_CONFIG["LAST_AI_SWITCH_TS"] = time.time()
            LIVE_CONFIG["LAST_EXECUTED_SIGNAL"] = trigger_signal
            if mode == "USA":
                # 실제 반대 포지션 청산 후 신규 방향 매수까지 완료된 경우만
                # FLIP 시각을 기록한다. 최초 신규진입과는 분리한다.
                LIVE_CONFIG["USA_LAST_EXECUTED_FLIP_TS"] = time.time()
                LIVE_CONFIG["USA_LAST_EXECUTED_FLIP_DIRECTION"] = trigger_signal
            _set_ai_final_direction(trigger_signal)

            if usa_day_after_filter_approved and buy_ticker == USA_INV:
                _send_usa_daymarket_after_filter_entry_alert(
                    buy_ticker,
                    usa_day_after_filter_status,
                    entry_path="DAY 방향 전환",
                )
            else:
                send_telegram_message(
                    f"✅ [SWITCH COMPLETE] {mode}\n"
                    f"🎯 QUANT FINAL={trigger_signal}\n"
                    f"→ {buy_ticker} 매수 완료"
                )
            return True

        _mark_trade_block("SWITCH_BUY_FAILED", _order_failure_reason(buy_ticker))
        log_to_all(
            COL_SUMM,
            f"❌ [SWITCH BUY FAIL] {mode} {buy_ticker} 매수 실패"
        )
        return False

    # Local AI가 WAIT/NEUTRAL 또는 Risk Gate가 신규매수를 막은 경우:
    # 기존 포지션은 이미 필요한 경우 청산했지만, 신규매수는 하지 않는다.
    if not entry_allowed and not decision_block_reasons:
        _mark_trade_block(
            "ENTRY_WAIT",
            str((quant_result or {}).get("MAJOR_SWING_ENTRY_FILTER_REASON") or "진입 안전조건 미충족 — 신규매수 대기"),
        )
    log_to_file(
        f"⏸️ [SWITCH WAIT] {mode} FINAL={trigger_signal} "
        f"entry_allowed={entry_allowed} → 신규매수 없음"
    )
    LIVE_CONFIG["AI_FINAL_DIRECTION"] = (
        trigger_signal if trigger_signal in ("BULLISH", "BEARISH") else "NEUTRAL"
    )
    return True

def _auto_sell_cancel_pending_state():
    """Load the persistent fail-closed registry for uncertain AUTO SELL orders."""
    with AUTO_SELL_CANCEL_UNCERTAIN_STATE_LOCK:
        state = LIVE_CONFIG.get("_AUTO_SELL_CANCEL_UNCERTAIN_STATE")
        if not isinstance(state, dict):
            try:
                if os.path.exists(AUTO_SELL_CANCEL_UNCERTAIN_STATE_PATH):
                    state = read_json_state_file(AUTO_SELL_CANCEL_UNCERTAIN_STATE_PATH)
                else:
                    state = None
            except Exception as exc:
                log_to_file(
                    f"⚠️ [ORDER CANCEL PENDING] 상태 파일 읽기 실패: "
                    f"{type(exc).__name__}: {exc}"
                )
                # An unreadable state file must fail closed, not authorize a fresh SELL.
                state = {"version": 1, "orders": {}, "state_file_unreadable": True}
            if not isinstance(state, dict):
                state = {
                    "version": 1,
                    "orders": {},
                    "state_file_unreadable": os.path.exists(
                        AUTO_SELL_CANCEL_UNCERTAIN_STATE_PATH
                    ),
                }
            if not isinstance(state.get("orders"), dict):
                # A malformed but readable document must not silently erase a
                # possibly-live broker order from the safety registry.
                state["orders"] = {}
                state["state_file_unreadable"] = True
            LIVE_CONFIG["_AUTO_SELL_CANCEL_UNCERTAIN_STATE"] = state
        return state


def _auto_sell_cancel_pending_save():
    """Atomically persist uncertain orders so restarts cannot forget a live SELL."""
    with AUTO_SELL_CANCEL_UNCERTAIN_STATE_LOCK:
        state = LIVE_CONFIG.get("_AUTO_SELL_CANCEL_UNCERTAIN_STATE")
        if not isinstance(state, dict):
            state = {"version": 1, "orders": {}}
        if bool(state.get("state_file_unreadable", False)):
            raise RuntimeError("AUTO_SELL_CANCEL_STATE_UNREADABLE")
        state["version"] = 1
        state["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
        try:
            write_json_state_file_atomic(
                AUTO_SELL_CANCEL_UNCERTAIN_STATE_PATH,
                state,
                ensure_ascii=False,
                indent=2,
                fsync=True,
            )
        except Exception:
            state["state_file_unreadable"] = True
            LIVE_CONFIG["_AUTO_SELL_CANCEL_UNCERTAIN_STATE"] = state
            raise
        LIVE_CONFIG["_AUTO_SELL_CANCEL_UNCERTAIN_STATE"] = state
        return True


def _auto_sell_cancel_pending_record(
    mode, ticker, order_no, order_orgno, requested_qty, filled_qty, reason,
    side="SELL",
):
    """Persist a BUY/SELL order whose cancellation or final fill is uncertain."""
    state = _auto_sell_cancel_pending_state()
    mode_key = str(mode or "").upper().strip()
    ticker_key = str(ticker or "").upper().strip()
    side_key = str(side or "SELL").upper().strip()
    # One unresolved order per ticker, regardless of side. This blocks an
    # opposite-side order while an earlier BUY/SELL may still be working.
    key = f"{mode_key}:{ticker_key}"
    state.setdefault("orders", {})[key] = {
        "mode": mode_key,
        "ticker": ticker_key,
        "side": side_key,
        "order_no": str(order_no or "").strip(),
        "order_orgno": str(order_orgno or "").strip(),
        "requested_qty": max(0.0, float(requested_qty or 0)),
        "known_filled_qty": max(0.0, float(filled_qty or 0)),
        "reason": str(reason or "ORDER_CANCEL_UNCERTAIN")[:160],
        "status": "PENDING_CANCEL_UNCERTAIN",
        "updated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
    }
    _auto_sell_cancel_pending_save()
    return key


def _auto_sell_cancel_pending_clear(mode, ticker, side="SELL"):
    state = _auto_sell_cancel_pending_state()
    mode_key = str(mode or "").upper().strip()
    ticker_key = str(ticker or "").upper().strip()
    side_key = str(side or "SELL").upper().strip()
    key = f"{mode_key}:{ticker_key}"
    removed = state.setdefault("orders", {}).pop(key, None) is not None
    if removed:
        _auto_sell_cancel_pending_save()
    return removed


def _auto_sell_cancel_pending_reconcile(mode, ticker, side="SELL"):
    """Re-cancel and re-query an uncertain BUY/SELL order before any new order."""
    state = _auto_sell_cancel_pending_state()
    mode_key = str(mode or "").upper().strip()
    ticker_key = str(ticker or "").upper().strip()
    side_key = str(side or "SELL").upper().strip()
    key = f"{mode_key}:{ticker_key}"
    record = (state.get("orders") or {}).get(key)
    if not isinstance(record, dict):
        return {"pending": False, "resolved": True}

    # State files created before this release contained SELL records only.
    # Treat their missing side field as SELL even when the next caller is BUY.
    side_key = str(record.get("side") or "SELL").upper().strip()
    order_no = str(record.get("order_no") or "").strip()
    requested_qty = float(record.get("requested_qty", 0) or 0)
    if not order_no or requested_qty <= 0:
        return {"pending": True, "resolved": False, "reason": "INVALID_PENDING_RECORD"}

    try:
        cancel_ack = bool(
            cancel_working_order(
                ticker, mode, order_no, str(record.get("order_orgno") or "")
            )
        )
    except Exception as exc:
        cancel_ack = False
        log_to_file(
            f"⚠️ [ORDER CANCEL PENDING] {mode} {ticker} {side_key} 재취소 예외 "
            f"| ODNO={order_no} | {type(exc).__name__}: {exc}"
        )

    _reconcile_deadline = time.time() + max(
        2.0,
        float(LIVE_CONFIG.get("ORDER_CANCEL_VERIFY_TIMEOUT_SEC", 8.0) or 8.0),
    )
    query = {"status": "UNKNOWN", "filled_qty": 0.0, "avg_fill_price": 0.0, "source": ""}
    presence = {"status": "UNKNOWN", "source": ""}
    query_source = ""
    query_status = "UNKNOWN"
    while time.time() < _reconcile_deadline:
        presence = query_working_order_presence(ticker, side_key, mode, order_no)
        query = _query_order_fill(ticker, side_key, mode, order_no, requested_qty)
        query_source = str((query or {}).get("source") or "")
        query_status = str((query or {}).get("status") or "UNKNOWN").upper()
        if (
            query_source.startswith("KIS_CCLD:")
            and query_status == "FILLED"
            and float(query.get("filled_qty", 0) or 0) >= requested_qty - 1e-6
        ):
            _auto_sell_cancel_pending_clear(mode, ticker, side_key)
            return {
                "pending": True,
                "resolved": True,
                "status": "FILLED",
                "filled_qty": float(query.get("filled_qty", 0) or 0),
                "avg_fill_price": float(query.get("avg_fill_price", 0) or 0),
                "order_no": order_no,
                "requested_qty": requested_qty,
            }
        if (
            str((presence or {}).get("status") or "UNKNOWN").upper() == "CLOSED"
            and query_source.startswith("KIS_CCLD:")
            and query_status in ("PARTIAL", "NO_FILL")
        ):
            _auto_sell_cancel_pending_clear(mode, ticker, side_key)
            log_to_file(
                f"✅ [ORDER CANCEL PENDING] {mode} {ticker} {side_key} "
                f"KIS 미체결 목록에서 기존 주문 종료 확인 "
                f"| ODNO={order_no} | status={query_status} "
                f"| filled={float(query.get('filled_qty', 0) or 0):g}"
            )
            return {
                "pending": True,
                "resolved": True,
                "status": "CANCELLED" if query_status == "NO_FILL" else "PARTIAL",
                "filled_qty": float(query.get("filled_qty", 0) or 0),
                "avg_fill_price": float(query.get("avg_fill_price", 0) or 0),
                "order_no": order_no,
                "requested_qty": requested_qty,
            }
        time.sleep(
            max(0.3, float(LIVE_CONFIG.get("ORDER_SELL_CANCEL_VERIFY_INTERVAL_SEC", 0.75) or 0.75))
        )

    log_event_keepalive(
        f"ORDER_CANCEL_PENDING_BLOCK_{mode}_{ticker}_{side_key}",
        f"🛑 [ORDER CANCEL PENDING] {mode} {ticker} {side_key} 신규 주문 차단 "
        f"| 기존 ODNO={order_no} | 재취소응답={'OK' if cancel_ack else '미확인'} "
        f"| 미체결목록={str((presence or {}).get('status') or 'UNKNOWN')} "
        f"| 체결조회={query_status}/{query_source or 'NO_SOURCE'} "
        "| 취소 및 미체결 잔량 0 확인 전 중복 주문 금지",
        interval_sec=60,
    )
    return {
        "pending": True,
        "resolved": False,
        "status": "PENDING_CANCEL_UNCERTAIN",
        "filled_qty": float(query.get("filled_qty", 0) or 0),
        "order_no": order_no,
    }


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

    # No automatic or explicit manual order may race the initial AUTO ON account snapshot.
    if bool(LIVE_CONFIG.get("AUTO_ON_ACCOUNT_SYNC_PENDING", False)):
        LIVE_CONFIG["LAST_ORDER_RESULT"] = {
            "ticker": ticker,
            "side": side,
            "requested_qty": float(qty or 0),
            "filled_qty": 0.0,
            "avg_fill_price": 0.0,
            "order_no": "",
            "status": "BLOCKED",
            "fully_filled": False,
            "reason": "AUTO_ON_ACCOUNT_SYNC_PENDING",
        }
        log_to_file(
            f"⏳ [ACCOUNT SNAPSHOT GATE] 최초 계좌 동기화 중 주문 보류 | {mode} {side} {ticker}"
        )
        return False

    # AUTO OFF blocks background/automatic orders. Explicit Telegram manual
    # commands pass only while their thread-local KIS scope is active.
    if is_observation_mode() and not _manual_kis_access_active():
        _off_result = LIVE_CONFIG.get("LAST_ORDER_RESULT")
        if not isinstance(_off_result, dict):
            _off_result = {}
        _off_result.update({
            "ticker": ticker,
            "side": side,
            "requested_qty": float(qty or 0),
            "filled_qty": 0.0,
            "avg_fill_price": 0.0,
            "order_no": "",
            "status": "BLOCKED",
            "fully_filled": False,
            "reason": "AUTO_OFF",
        })
        LIVE_CONFIG["LAST_ORDER_RESULT"] = _off_result
        log_to_file(
            f"⛔ [KIS ORDER GATE] AUTO OFF — 자동/백그라운드 KIS {side} 주문 차단 "
            f"| manual={bool(is_manual)} | {ticker}"
        )
        return False

    def _auto_off_blocks_kis_submit(stage):
        if is_observation_mode() and not _manual_kis_access_active():
            LIVE_CONFIG["LAST_ORDER_RESULT"].update({
                "status": "BLOCKED",
                "reason": "AUTO_OFF",
            })
            log_to_file(
                f"⛔ [AUTO ORDER GATE] AUTO OFF — KIS 자동 {side} 주문 차단 "
                f"| stage={stage} | {ticker}"
            )
            return True
        return False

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

    # One non-bypassable allow-list for AUTO/manual BUY/SELL, stops and exits.
    # From the worksheet CLOSE time, BUY is blocked while SELL remains allowed
    # only during the following ten-minute liquidation interval.
    _trade_time_now = _as_kst_datetime()
    _trade_windows = get_trade_allowed_windows(LIVE_CONFIG)
    if not is_trade_time_allowed(mode, _trade_time_now, LIVE_CONFIG, side=side):
        _window = _trade_windows[mode]
        _phase_label = (
            _window.get("label", "")
            if side == "BUY"
            else f"{_window.get('label', '')} / SELL cutoff {_window.get('sell_end'):%H:%M}"
        )
        _reason = (
            "BUY_DISABLED_AT_OR_AFTER_WORKSHEET_CLOSE"
            if side == "BUY" and is_trade_time_allowed(mode, _trade_time_now, LIVE_CONFIG, side="SELL")
            else f"OUTSIDE_ALLOWED_TRADE_TIME: {_phase_label}"
        )
        LIVE_CONFIG["LAST_ORDER_RESULT"] = {
            "ticker": ticker, "side": side,
            "requested_qty": float(qty or 0), "filled_qty": 0.0,
            "avg_fill_price": 0.0, "order_no": "", "status": "BLOCKED",
            "fully_filled": False, "reason": _reason,
        }
        log_event_keepalive(
            f"ORDER_OUTSIDE_ALLOWED_TIME_{mode}_{side}",
            f"⏰ [{mode} TRADE WINDOW] 주문 차단 | {side} {ticker} "
            f"| 현재 KST={_trade_time_now:%H:%M:%S} "
            f"| 정규={_window['label']} | 청산전용={_window.get('liquidation_label', '')}",
            interval_sec=30,
        )
        return False

    _close_state = (LIVE_CONFIG.get("MARKET_CLOSE_LIQUIDATION") or {}).get(mode) or {}
    if side == "SELL" and bool(_close_state.get("active")) and not is_market_close:
        LIVE_CONFIG["LAST_ORDER_RESULT"] = {
            "ticker": ticker, "side": side, "requested_qty": float(qty or 0),
            "filled_qty": 0.0, "avg_fill_price": 0.0, "order_no": "",
            "status": "BLOCKED", "fully_filled": False,
            "reason": "MARKET_CLOSE_LIQUIDATION_HAS_ORDER_PRIORITY",
        }
        log_event_keepalive(
            f"MARKET_CLOSE_PRIORITY_{mode}_{ticker}",
            f"🛡️ [{mode} MARKET CLOSE] 전량청산 진행 중 — 별도 SELL 주문 대기",
            interval_sec=30,
        )
        return False

    try:
        qty = int(qty)
    except (ValueError, TypeError):
        qty = 0

    if qty <= 0:
        log_to_file(f"⚠️ [EXECUTE] 수량 미달로 주문 취소: {ticker} ({qty}주)")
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

    _snapshot_verifier = globals().get("account_snapshot_is_verified")
    if callable(_snapshot_verifier) and not _snapshot_verifier(mode, max_age_sec=90.0):
        LIVE_CONFIG["LAST_ORDER_RESULT"].update({
            "status": "BLOCKED",
            "fully_filled": False,
            "reason": "ACCOUNT_SNAPSHOT_NOT_VERIFIED",
        })
        log_to_file(
            f"🛑 [ACCOUNT SNAPSHOT GATE] {mode} {ticker} {side} 차단 "
            "| KIS 최신 계좌 스냅샷 또는 직전 체결 재대조가 확인되지 않았습니다."
        )
        return False

    # Freeze the verified pre-order ledger once per serialized order transaction.
    # Balance polling may race the fill; reconciliation must always apply the
    # aggregate fill to this immutable pre-order baseline exactly once.
    if not isinstance(LIVE_CONFIG.get("_ORDER_PRE_ACCOUNT_SNAPSHOT"), dict):
        _account_cache = (BALANCE_CACHE or {}).get(mode) or {}
        _account_snapshot = dict(_account_cache)
        _account_holdings = _account_snapshot.get("holdings")
        _account_snapshot["holdings"] = {
            str(_key).upper().strip(): dict(_value)
            for _key, _value in (_account_holdings or {}).items()
            if isinstance(_value, dict)
        } if isinstance(_account_holdings, dict) else {}
        LIVE_CONFIG["_ORDER_PRE_ACCOUNT_SNAPSHOT"] = {
            "mode": mode,
            "snapshot": _account_snapshot,
        }

    # ★ 장마감 강제청산 진행 중 일반 자동 주문 차단
    # 장마감 청산 주문(is_market_close=True)은 이 함수 자체가 강제청산 호출임을 명시하므로 예외 허용.
    # 수동 Telegram 주문(is_manual=True)도 기존대로 허용한다.
    _market_close_active = bool(_close_state.get("active"))
    if (
        _market_close_active
        and not is_manual
        and not is_market_close
    ):
        log_to_file(
            f"🛑 [EXECUTE] {mode} 청산 우선 처리 중 — 자동 {side} 차단: {ticker}"
        )
        return False

    # General automatic orders also require a supported open USA/KOR session.
    if (
        not is_manual
        and not is_regular_auto_trade_session(mode, side)
    ):
        log_to_file(
            f"🛑 [EXECUTE] 거래 가능 세션 밖 자동주문 차단: {ticker} {side} "
            f"| mode={mode} session={LIVE_CONFIG.get('USA_SESSION', '-')}"
        )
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
        if bool(LIVE_CONFIG.get("DAILY_RISK_STATE_RESTORE_ERROR")) and not is_manual:
            log_to_file(f"🛑 [EXECUTE] 당일 위험상태 저장/복원 오류로 자동 매수 불가: {ticker}")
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
        _market_close_state = (LIVE_CONFIG.get("MARKET_CLOSE_LIQUIDATION") or {}).get(mode) or {}
        _market_close_active = bool(_market_close_state.get("active"))
        if (
            _market_close_active
            and not is_manual
            and not is_market_close
        ):
            log_to_file(
                f"🛑 [EXECUTE] 락 획득 후 {mode} 장마감 청산 중 자동 주문 차단: {ticker} {side}"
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

        # AUTO OFF is checked again at the final KIS POST boundary to catch
        # a concurrent toggle after the preflight checks.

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

            # During the KIS-only standard-time 10:00~11:00 daytime handoff,
            # the legacy NYSE/Nasdaq order-book endpoint may still expose an
            # old/empty book while the BAA/BAQ DAY quote route is active. Never
            # let an automatic SOXL/SOXS sell fall back to a stale last price.
            _early_daytime_handoff = bool(
                _usa_order_session == "DAY"
                and not is_manual
                and ticker in {USA_LEV, USA_INV, "SOXL", "SOXS"}
                and is_usa_daytime_handoff_kst(_as_kst_datetime())
            )
            if _early_daytime_handoff:
                _day_reference_price = float(fetch_current_price(ticker, mode="USA") or 0.0)
                _valid_two_sided_book = bool(bid > 0 and ask > bid)
                _quote_deviation_pct = (
                    abs(((float(bid) + float(ask)) / 2.0) - _day_reference_price)
                    / _day_reference_price * 100.0
                    if _valid_two_sided_book and _day_reference_price > 0 else float("inf")
                )
                try:
                    _max_daytime_quote_deviation = max(
                        0.0,
                        float(LIVE_CONFIG.get("USA_DAYTIME_MAX_BOOK_DEVIATION_PCT", 0.50) or 0.50),
                    )
                except (TypeError, ValueError, OverflowError):
                    _max_daytime_quote_deviation = 0.50
                if (
                    not _valid_two_sided_book
                    or _day_reference_price <= 0
                    or _quote_deviation_pct > _max_daytime_quote_deviation
                ):
                    _reason = (
                        "USA_DAYTIME_TWO_SIDED_QUOTE_UNAVAILABLE"
                        if not _valid_two_sided_book or _day_reference_price <= 0
                        else "USA_DAYTIME_BOOK_PRICE_MISMATCH"
                    )
                    LIVE_CONFIG["LAST_ORDER_RESULT"].update({
                        "status": "BLOCKED", "reason": _reason,
                    })
                    log_event_keepalive(
                        f"USA_DAYTIME_QUOTE_BLOCK_{ticker}_{side}",
                        f"🛑 [USA DAYTIME QUOTE GATE] 자동 {side} 차단 {ticker} "
                        f"| KIS DAY last=${_day_reference_price:.4f} "
                        f"| bid1=${float(bid or 0):.4f} ask1=${float(ask or 0):.4f} "
                        f"| midpoint deviation={_quote_deviation_pct:.3f}% "
                        f"| max={_max_daytime_quote_deviation:.3f}% "
                        f"| reason={_reason} — stale price fallback 금지",
                        interval_sec=15,
                    )
                    return False
                log_to_file(
                    f"✅ [USA DAYTIME QUOTE GATE] {ticker} {side} "
                    f"| DAY last=${_day_reference_price:.4f} "
                    f"| bid1=${float(bid):.4f} ask1=${float(ask):.4f} "
                    f"| midpoint deviation={_quote_deviation_pct:.3f}%"
                )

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

        # AUTO OFF is checked only after session, balance, price, risk and final
        # PRE-FLIGHT validation; it prevents the KIS order request itself.
        if _auto_off_blocks_kis_submit("after-preflight"):
            return False

        max_retries = 1 if single_attempt else 3
        usa_funds_retry_done = False

        for attempt in range(1, max_retries + 1):
            try:
                # Recheck immediately before recording/sending the KIS request so
                # a concurrent /auto off cannot pass an earlier check.
                if _auto_off_blocks_kis_submit("before-kis-post"):
                    return False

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

                    # Keep every BUY/SELL order active for 30 seconds. Then cancel
                    # the unfilled remainder and verify this exact order's fills and
                    # absence from KIS open orders before the retry wrapper may resubmit.
                    _order_verify_status = str((verify or {}).get("status") or "PENDING").upper()
                    if (
                        order_no
                        and _order_verify_status in ("PENDING", "PARTIAL")
                    ):
                        _initial_order_verify = dict(verify or {})
                        try:
                            _order_cancel_ack = bool(
                                cancel_working_order(
                                    ticker, mode, order_no, order_orgno
                                )
                            )
                        except Exception as _order_cancel_error:
                            _order_cancel_ack = False
                            log_to_file(
                                f"⚠️ [ORDER CANCEL] {mode} {ticker} {side} 취소 요청 예외 "
                                f"| ODNO={order_no} | {_order_cancel_error}"
                            )

                        _cancel_verify_deadline = time.time() + max(
                            2.0,
                            float(
                                LIVE_CONFIG.get("ORDER_CANCEL_VERIFY_TIMEOUT_SEC", 8.0) or 8.0
                            ),
                        )
                        _cancel_verified_order = None
                        while time.time() < _cancel_verify_deadline:
                            _cancel_query = _query_order_fill(
                                ticker, side, mode, order_no, qty
                            )
                            _cancel_query_source = str(
                                (_cancel_query or {}).get("source") or ""
                            )
                            _cancel_query_status = str(
                                (_cancel_query or {}).get("status") or "UNKNOWN"
                            ).upper()
                            _cancel_query_filled = max(
                                0.0,
                                min(
                                    float(qty),
                                    float((_cancel_query or {}).get("filled_qty", 0) or 0),
                                ),
                            )
                            _open_order_status = str(
                                (
                                    query_working_order_presence(
                                        ticker, side, mode, order_no
                                    ) or {}
                                ).get("status") or "UNKNOWN"
                            ).upper()

                            if (
                                _cancel_query_source.startswith("KIS_CCLD:")
                                and _cancel_query_status == "FILLED"
                                and _cancel_query_filled >= float(qty) - 1e-6
                            ):
                                _cancel_verified_order = dict(_cancel_query)
                                _cancel_verified_order["open_order_status"] = "CLOSED"
                                break
                            if (
                                _open_order_status == "CLOSED"
                                and _cancel_query_source.startswith("KIS_CCLD:")
                                and _cancel_query_status in ("PARTIAL", "NO_FILL")
                            ):
                                _cancel_verified_order = dict(_cancel_query)
                                _cancel_verified_order["open_order_status"] = "CLOSED"
                                break
                            time.sleep(
                                max(
                                    0.3,
                                    float(
                                        LIVE_CONFIG.get(
                                            "ORDER_SELL_CANCEL_VERIFY_INTERVAL_SEC", 0.75
                                        ) or 0.75
                                    ),
                                )
                            )

                        if _cancel_verified_order is not None:
                            _after_cancel_filled = max(
                                0.0,
                                float(_cancel_verified_order.get("filled_qty", 0) or 0),
                            )
                            _before_cancel_filled = max(
                                0.0,
                                float(_initial_order_verify.get("filled_qty", 0) or 0),
                            )
                            # Cumulative fills cannot move backwards if KIS returns
                            # a stale response after the cancellation request.
                            if _before_cancel_filled > _after_cancel_filled:
                                _cancel_verified_order = dict(_initial_order_verify)
                                _cancel_verified_order["filled_qty"] = _before_cancel_filled
                                _cancel_verified_order["open_order_status"] = "CLOSED"

                            _after_cancel_filled = max(
                                0.0,
                                float(_cancel_verified_order.get("filled_qty", 0) or 0),
                            )
                            if (
                                _after_cancel_filled >= float(qty) - 1e-6
                                and str(_cancel_verified_order.get("status") or "").upper()
                                == "FILLED"
                            ):
                                verify = dict(_cancel_verified_order)
                                verify["status"] = "FILLED"
                                verify["cancel_confirmed"] = True
                            elif str(
                                _cancel_verified_order.get("open_order_status") or ""
                            ) == "CLOSED":
                                if _after_cancel_filled <= 0:
                                    verify = {
                                        "status": "CANCELLED",
                                        "filled_qty": 0.0,
                                        "avg_fill_price": 0.0,
                                        "order_no": order_no,
                                        "source": _cancel_verified_order.get("source", ""),
                                        "cancel_confirmed": True,
                                    }
                                else:
                                    verify = dict(_cancel_verified_order)
                                    verify["status"] = "PARTIAL"
                                    verify["cancel_confirmed"] = True
                            else:
                                _cancel_verified_order = None

                        if _cancel_verified_order is None:
                            _initial_filled = max(
                                0.0,
                                float(_initial_order_verify.get("filled_qty", 0) or 0),
                            )
                            LIVE_CONFIG["LAST_ORDER_RESULT"] = {
                                "ticker": ticker,
                                "side": side,
                                "requested_qty": float(qty),
                                "filled_qty": _initial_filled,
                                "avg_fill_price": float(
                                    _initial_order_verify.get("avg_fill_price", 0) or 0
                                ),
                                "order_no": order_no,
                                "order_orgno": order_orgno,
                                "status": "PENDING_CANCEL_UNCERTAIN",
                                "fully_filled": False,
                                "cancel_confirmed": False,
                                "pending_cancel_uncertain": True,
                                "reason": (
                                    "ORDER_CANCEL_NOT_CONFIRMED"
                                    if not _order_cancel_ack
                                    else "ORDER_FILL_STATUS_NOT_CONFIRMED_AFTER_CANCEL"
                                ),
                                "verify_source": _initial_order_verify.get("source", "UNVERIFIED"),
                            }
                            BALANCE_REFRESH_REQUESTED = True
                            log_to_all(
                                COL_SUMM,
                                f"🛑 [ORDER CANCEL UNCERTAIN] {mode} {ticker} {side} "
                                f"| ODNO={order_no} | 취소/체결 상태 불명 "
                                "| 기존 주문 종료 확인 전 재주문 중단"
                            )
                            send_telegram_message(
                                f"🛑 [{side} 주문 확인 필요] {ticker}\n"
                                f"• 주문번호: {order_no}\n"
                                "• 기존 주문 취소 또는 체결 상태가 확인되지 않았습니다.\n"
                                "• 중복 주문 방지를 위해 새 주문은 보내지 않았습니다."
                            )
                            return False

                    # 중간호가 신규매수는 기존 체결확인 시간 내 미체결/부분체결이면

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
                        and not bool(_initial_verify.get("cancel_confirmed", False))
                        and not bool(_initial_verify.get("pending_cancel_uncertain", False))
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
                        "cancel_confirmed":bool(verify.get("cancel_confirmed", False)),
                        "pending_cancel_uncertain":bool(verify.get("pending_cancel_uncertain", False)),
                    }
                    BALANCE_REFRESH_REQUESTED=True

                    if status == "CANCELLED":
                        log_to_all(
                            COL_SUMM,
                            f"🟡 [SELL CANCELLED] {mode} {ticker} {qty}주 "
                            "| 미체결 주문 취소 및 체결상태 확인 완료"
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
                        log_to_all(
                            COL_SUMM,
                            f"⚠️ [ORDER_PENDING] {ticker} {side} {qty}주 "
                            f"| {float(LIVE_CONFIG.get('ORDER_RETRY_TIMEOUT_SEC', 30.0) or 30.0):.0f}초 내 체결 미확인 "
                            f"| ODNO={pending_odno} → 주문 상태 재확인 필요"
                        )
                        return False
                    if bool(verify.get("pending_cancel_uncertain", False)):
                        log_to_all(
                            COL_SUMM,
                            f"🛑 [ORDER CANCEL UNCERTAIN] {mode} {ticker} "
                            f"| 확인된 체결={filled_qty:g}주 | 기존 미체결 잔량 확인 전 추가주문 차단"
                        )
                        send_telegram_message(
                            f"🛑 [주문 잔량 확인 필요] {ticker}\n"
                            f"• 확인된 체결: {filled_qty:g}주\n"
                            "• 기존 주문의 미체결 잔량 취소가 확인되지 않아 재주문하지 않았습니다."
                        )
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
                        save_daily_risk_state(mode=mode, reason="TRADE_COUNT")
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
                        journal_remaining_qty = None
                        if isinstance(open_after, dict) and "open_qty" in open_after:
                            try:
                                journal_remaining_qty = max(0.0, float(open_after.get("open_qty") or 0))
                            except (TypeError, ValueError, OverflowError):
                                journal_remaining_qty = None
                        journal_remaining_text = (
                            f"{journal_remaining_qty:g}주"
                            if journal_remaining_qty is not None
                            else "내부 기록 미확인"
                        )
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
                            f"• 내부 거래기록 잔여: {journal_remaining_text}\n"
                            "• KIS 실제 잔고: 매도 후 신규 잔고로 별도 확인"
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
    """Serialize BUY/SELL execution; retry only after confirmed cancel/fill reconciliation."""
    global OBSERVATION_MODE
    with ORDER_TRANSACTION_LOCK:
        LIVE_CONFIG.pop("_ORDER_PRE_ACCOUNT_SNAPSHOT", None)
        ORDER_RESULT_LOCAL.last_result = None
        ORDER_RESULT_LOCAL.transaction_active = True
        try:
            requested_qty = max(0.0, float(qty or 0))
        except (TypeError, ValueError, OverflowError):
            requested_qty = 0.0

        ticker_key = str(ticker or "").upper().strip()
        side_key = str(side or "").upper().strip()
        mode_key = str(mode or LIVE_CONFIG.get("CURRENT_MODE", CURRENT_MODE) or "").upper().strip()
        if ticker_key in (USA_LEV, USA_INV):
            mode_key = "USA"
        elif ticker_key in (KOR_LEV, KOR_INV):
            mode_key = "KOR"

        LIVE_CONFIG["LAST_ORDER_RESULT"] = {
            "ticker": ticker_key,
            "side": side_key,
            "requested_qty": requested_qty,
            "filled_qty": 0.0,
            "avg_fill_price": 0.0,
            "order_no": "",
            "status": "NOT_SENT",
            "fully_filled": False,
        }

        order_retry_enabled = side_key in {"BUY", "SELL"}
        try:
            configured_attempts = int(
                LIVE_CONFIG.get("ORDER_MAX_ATTEMPTS", 3) or 3
            )
        except (TypeError, ValueError, OverflowError):
            configured_attempts = 3
        max_attempts = (
            min(3, max(1, configured_attempts))
            if order_retry_enabled and not single_attempt
            else 1
        )

        attempt_qty = requested_qty
        total_filled = 0.0
        total_fill_value = 0.0
        order_numbers = []
        last_result = {}
        result_ok = False
        attempts_used = 0

        try:
            if order_retry_enabled:
                _pending_state = _auto_sell_cancel_pending_state()
                if bool(_pending_state.get("state_file_unreadable", False)):
                    LIVE_CONFIG["LAST_ORDER_RESULT"] = {
                        "ticker": ticker_key,
                        "side": side_key,
                        "requested_qty": requested_qty,
                        "filled_qty": 0.0,
                        "avg_fill_price": 0.0,
                        "order_no": "",
                        "status": "PENDING_CANCEL_UNCERTAIN",
                        "fully_filled": False,
                        "reason": "AUTO_SELL_CANCEL_STATE_UNREADABLE",
                    }
                    log_to_all(
                        COL_SUMM,
                        f"🛑 [ORDER CANCEL STATE] {mode_key} {ticker_key} "
                        "| 미확인 주문 상태 파일을 읽을 수 없어 신규 주문 차단"
                    )
                    return False

                _prior_order = _auto_sell_cancel_pending_reconcile(
                    mode_key, ticker_key, side_key
                )
                if bool(_prior_order.get("pending", False)):
                    _prior_status = str(
                        _prior_order.get("status") or "PENDING_CANCEL_UNCERTAIN"
                    ).upper()
                    if not bool(_prior_order.get("resolved", False)):
                        LIVE_CONFIG["LAST_ORDER_RESULT"] = {
                            "ticker": ticker_key,
                            "side": side_key,
                            "requested_qty": requested_qty,
                            "filled_qty": float(_prior_order.get("filled_qty", 0) or 0),
                            "avg_fill_price": float(_prior_order.get("avg_fill_price", 0) or 0),
                            "order_no": str(_prior_order.get("order_no") or ""),
                            "status": "PENDING_CANCEL_UNCERTAIN",
                            "fully_filled": False,
                            "pending_cancel_uncertain": True,
                            "reason": "PREVIOUS_ORDER_STILL_UNCERTAIN",
                        }
                        log_to_all(
                            COL_SUMM,
                            f"🛑 [ORDER RETRY BLOCK] {mode_key} {ticker_key} {side_key} "
                            f"| 기존 주문={_prior_order.get('order_no') or '-'} "
                            "| 취소·체결 재확인 불가 — 새 주문 차단"
                        )
                        return False

                    if _prior_status == "FILLED":
                        _prior_filled = float(_prior_order.get("filled_qty", 0) or 0)
                        _prior_requested = float(_prior_order.get("requested_qty", 0) or 0)
                        LIVE_CONFIG["LAST_ORDER_RESULT"] = {
                            "ticker": ticker_key,
                            "side": side_key,
                            "requested_qty": _prior_requested,
                            "filled_qty": max(_prior_filled, _prior_requested),
                            "avg_fill_price": float(_prior_order.get("avg_fill_price", 0) or 0),
                            "order_no": str(_prior_order.get("order_no") or ""),
                            "status": "FILLED",
                            "fully_filled": True,
                            "cancel_confirmed": True,
                            "verify_source": "PERSISTED_ORDER_RECONCILIATION",
                        }
                        return True

                    # The prior order is terminal; wait for a new verified account
                    # snapshot before using any remaining BUY cash or SELL shares.
                    LIVE_CONFIG["LAST_ORDER_RESULT"] = {
                        "ticker": ticker_key,
                        "side": side_key,
                        "requested_qty": requested_qty,
                        "filled_qty": float(_prior_order.get("filled_qty", 0) or 0),
                        "avg_fill_price": float(_prior_order.get("avg_fill_price", 0) or 0),
                        "order_no": str(_prior_order.get("order_no") or ""),
                        "status": "PENDING_RECONCILED",
                        "fully_filled": False,
                        "cancel_confirmed": True,
                        "reason": "WAIT_FOR_FRESH_BALANCE_BEFORE_RETRY",
                    }
                    log_to_all(
                        COL_SUMM,
                        f"✅ [ORDER RECONCILED] {mode_key} {ticker_key} {side_key} "
                        f"| 기존 주문={_prior_order.get('order_no') or '-'} "
                        "| 종료 확인 — 최신 잔고 재조회 후 다음 주문 시도"
                    )
                    return False

            while attempts_used < max_attempts and attempt_qty > 0:
                attempts_used += 1
                # Auto retries refresh the quote. Preserve a manually entered
                # explicit limit so the bot never silently changes operator pricing.
                current_order_price = (
                    order_price if (is_manual or attempts_used == 1) else None
                )
                call_ok = _execute_order_impl(
                    ticker=ticker_key,
                    side=side_key,
                    qty=attempt_qty,
                    order_price=current_order_price,
                    is_manual=is_manual,
                    mode=mode_key,
                    is_market_close=is_market_close,
                    is_early_reversal_exit=is_early_reversal_exit,
                    passive_limit=passive_limit if attempts_used == 1 else False,
                    passive_reference_ask=passive_reference_ask if attempts_used == 1 else None,
                    passive_spread_pct=passive_spread_pct if attempts_used == 1 else None,
                    single_attempt=bool(single_attempt or attempts_used > 1),
                    is_range_guard=is_range_guard,
                    is_daily_strategy=is_daily_strategy,
                )
                raw_result = LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
                last_result = dict(raw_result) if isinstance(raw_result, dict) else {}
                status = str(last_result.get("status") or "UNKNOWN").upper()
                order_no = str(last_result.get("order_no") or "").strip()
                if order_no and order_no not in order_numbers:
                    order_numbers.append(order_no)

                try:
                    attempt_filled = max(
                        0.0,
                        min(attempt_qty, float(last_result.get("filled_qty", 0) or 0)),
                    )
                    attempt_avg = max(
                        0.0, float(last_result.get("avg_fill_price", 0) or 0)
                    )
                except (TypeError, ValueError, OverflowError):
                    attempt_filled, attempt_avg = 0.0, 0.0

                total_filled += attempt_filled
                if attempt_avg > 0:
                    total_fill_value += attempt_filled * attempt_avg

                if total_filled >= requested_qty - 1e-6:
                    result_ok = True
                    break

                if (
                    not order_retry_enabled
                    or status == "PENDING_CANCEL_UNCERTAIN"
                    or bool(last_result.get("pending_cancel_uncertain", False))
                    or not bool(last_result.get("cancel_confirmed", False))
                    or status not in ("CANCELLED", "PARTIAL")
                    or attempts_used >= max_attempts
                ):
                    result_ok = bool(total_filled > 0 or call_ok)
                    break

                attempt_qty = max(0.0, requested_qty - total_filled)
                if attempt_qty <= 1e-6:
                    result_ok = True
                    break

                log_to_all(
                    COL_SUMM,
                    f"🔁 [ORDER REPRICE] {mode_key} {ticker_key} "
                    f"| 취소 확인된 주문={order_no or '-'} "
                    f"| 누적 체결={total_filled:g}/{requested_qty:g}주 "
                    f"| 잔여={attempt_qty:g}주 "
                    f"| {attempts_used + 1}/{max_attempts}차 새 호가로 재주문"
                )
                send_telegram_message(
                    f"🔁 [{side_key} 재주문] {ticker_key}\n"
                    f"• 기존 주문 취소 및 체결 확인 완료\n"
                    f"• 누적 체결: {total_filled:g}/{requested_qty:g}주\n"
                    f"• 재주문 수량: {attempt_qty:g}주\n"
                    + (
                        "• 최신 Ask1/Bid1을 조회해 잔량을 다시 주문합니다."
                        if mode_key == "USA"
                        else "• 최신 호가/시장가 경로로 잔량을 다시 주문합니다."
                    )
                )
                time.sleep(0.25)

            if total_filled >= requested_qty - 1e-6:
                final_status = "FILLED"
                result_ok = True
            elif total_filled > 0:
                final_status = "PARTIAL"
            elif str(last_result.get("status") or "").upper() in (
                "PENDING_CANCEL_UNCERTAIN",
                "REJECTED",
                "BLOCKED",
                "SUBMISSION_UNKNOWN",
            ):
                final_status = str(last_result.get("status")).upper()
            elif str(last_result.get("status") or "").upper() == "CANCELLED":
                final_status = "CANCELLED"
            else:
                final_status = str(last_result.get("status") or "FAILED").upper()

            final_result = dict(last_result)
            final_result.update({
                "ticker": ticker_key,
                "side": side_key,
                "requested_qty": requested_qty,
                "filled_qty": total_filled,
                "avg_fill_price": (
                    total_fill_value / total_filled if total_filled > 0 else 0.0
                ),
                "order_no": str(last_result.get("order_no") or ""),
                "order_numbers": order_numbers,
                "status": final_status,
                "fully_filled": bool(
                    requested_qty > 0 and total_filled >= requested_qty - 1e-6
                ),
                "retry_attempts": max(0, attempts_used - 1),
                "cancel_confirmed": bool(last_result.get("cancel_confirmed", False)),
                "pending_cancel_uncertain": bool(
                    last_result.get("pending_cancel_uncertain", False)
                    or final_status == "PENDING_CANCEL_UNCERTAIN"
                ),
            })
            if (
                order_retry_enabled
                and attempts_used >= max_attempts
                and total_filled < requested_qty - 1e-6
                and final_result.get("cancel_confirmed", False)
            ):
                final_result["reason"] = "ORDER_RETRY_ATTEMPTS_EXHAUSTED"
                log_to_all(
                    COL_SUMM,
                    f"🟡 [ORDER RETRY LIMIT] {mode_key} {ticker_key} "
                    f"| 체결={total_filled:g}/{requested_qty:g}주 "
                    "| 남은 수량은 추가 주문 없이 보류"
                )

            LIVE_CONFIG["LAST_ORDER_RESULT"] = final_result
            if (
                order_retry_enabled
                and bool(final_result.get("pending_cancel_uncertain", False))
                and str(final_result.get("order_no") or "").strip()
            ):
                try:
                    _auto_sell_cancel_pending_record(
                        mode_key,
                        ticker_key,
                        final_result.get("order_no"),
                        final_result.get("order_orgno", ""),
                        requested_qty,
                        total_filled,
                        final_result.get("reason") or "ORDER_CANCEL_UNCERTAIN",
                        side=side_key,
                    )
                except Exception as _persist_pending_error:
                    LIVE_CONFIG["LAST_ORDER_RESULT"]["pending_cancel_uncertain"] = True
                    LIVE_CONFIG["LAST_ORDER_RESULT"]["reason"] = (
                        "ORDER_CANCEL_UNCERTAIN_STATE_SAVE_FAILED"
                    )
                    # A failed durable write means a restart could forget the
                    # possibly-live order. Disable AUTO immediately as a final
                    # process-wide fail-safe until the state file is repaired.
                    LIVE_CONFIG["AUTO_ENABLED"] = False
                    OBSERVATION_MODE = True
                    log_to_all(
                        COL_SUMM,
                        f"🛑 [ORDER CANCEL STATE] {mode_key} {ticker_key} "
                        f"| 미확인 주문 저장 실패: {_persist_pending_error} "
                        "| 추가 주문은 중단합니다."
                    )
                    result_ok = False
            result_ok = bool(result_ok or total_filled > 0)

            # Update the shared cash/holdings snapshot once per final order result.
            # The update is provisional; a fresh complete KIS balance response is
            # required before any subsequent manual or automatic order can proceed.
            if side_key == "SELL" and total_filled > 0.0:
                _last_sell_times = LIVE_CONFIG.setdefault("_LAST_SELL_FILL_TS", {})
                _last_sell_times[mode_key] = time.time()

            _snapshot_record_order = globals().get("account_snapshot_apply_order_result")
            _final_status_for_snapshot = str(final_result.get("status") or "").upper()
            if callable(_snapshot_record_order) and (
                total_filled > 0.0
                or _final_status_for_snapshot in (
                    "PENDING", "SUBMISSION_UNKNOWN", "PENDING_CANCEL_UNCERTAIN"
                )
            ):
                try:
                    _snapshot_update = _snapshot_record_order(
                        mode_key,
                        ticker_key,
                        side_key,
                        filled_qty=total_filled,
                        avg_fill_price=(
                            total_fill_value / total_filled if total_filled > 0.0 else 0.0
                        ),
                        status=_final_status_for_snapshot,
                        order_no=str(final_result.get("order_no") or ""),
                        pending_cancel_uncertain=bool(
                            final_result.get("pending_cancel_uncertain", False)
                        ),
                        pre_order_snapshot=(
                            (LIVE_CONFIG.get("_ORDER_PRE_ACCOUNT_SNAPSHOT") or {}).get("snapshot")
                            if (LIVE_CONFIG.get("_ORDER_PRE_ACCOUNT_SNAPSHOT") or {}).get("mode") == mode_key
                            else None
                        ),
                        requested_qty=requested_qty,
                        order_terminal_confirmed=(
                            _final_status_for_snapshot == "FILLED"
                            or bool(final_result.get("cancel_confirmed", False))
                        ),
                        pending_order_requested_qty=(
                            attempt_qty
                            if _final_status_for_snapshot in (
                                "PENDING", "SUBMISSION_UNKNOWN", "PENDING_CANCEL_UNCERTAIN"
                            ) or (
                                _final_status_for_snapshot == "PARTIAL"
                                and not bool(final_result.get("cancel_confirmed", False))
                            )
                            else 0.0
                        ),
                        already_confirmed_qty=max(
                            0.0,
                            total_filled - float(locals().get("attempt_filled", 0.0) or 0.0),
                        ),
                    )
                    log_to_file(
                        f"🔄 [ACCOUNT SNAPSHOT] {mode_key} {ticker_key} {side_key} "
                        f"| status={_final_status_for_snapshot} | fill={total_filled:g} "
                        f"| provisional={bool(_snapshot_update.get('updated'))} "
                        "| 다음 KIS 잔고 재조회 전 추가 주문 보류"
                    )
                except Exception as _snapshot_update_error:
                    try:
                        _cache = BALANCE_CACHE.setdefault(mode_key, {})
                        _cache["timestamp"] = 0.0
                        _cache["verified"] = False
                        _cache["reconcile_required"] = True
                    except Exception:
                        pass
                    log_to_file(
                        f"🛑 [ACCOUNT SNAPSHOT] {mode_key} 주문 후 원장 반영 예외 — "
                        f"추가 주문은 잔고 재검증 전까지 보류: {_snapshot_update_error}"
                    )
            return result_ok
        finally:
            result = LIVE_CONFIG.get("LAST_ORDER_RESULT") or {}
            ORDER_RESULT_LOCAL.last_result = (
                dict(result) if isinstance(result, dict) else {}
            )
            ORDER_RESULT_LOCAL.transaction_active = False
            LIVE_CONFIG.pop("_ORDER_PRE_ACCOUNT_SNAPSHOT", None)

def install_order_execution_runtime(namespace):
    names = (
        "execute_buy",
        "execute_decision",
        "_execute_order_impl",
        "execute_order",
        "_auto_sell_cancel_pending_state",
        "_auto_sell_cancel_pending_save",
        "_auto_sell_cancel_pending_record",
        "_auto_sell_cancel_pending_clear",
        "_auto_sell_cancel_pending_reconcile",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
