"""Telegram command handler extracted from server.py; installed with server globals."""
from __future__ import annotations

from server_runtime_binding import bind_server_function

MARKET_SCOPED_TELEGRAM_COMMANDS = frozenset({
    "/b", "/bu", "/buy", "/se", "/sell", "/sw", "/switch", "/swich",
})


def resolve_telegram_command_market(parts, live_config):
    """Resolve command market from an explicit override or worksheet selection.

    Never infer a market from CURRENT_MODE when the worksheet says AUTO: the
    runtime CURRENT_MODE is only AUTO's current routing result, not a fixed
    account/command selection.
    """
    normalized_parts = list(parts or [])
    if not normalized_parts:
        return "NONE", normalized_parts, ""

    config = live_config if isinstance(live_config, dict) else {}
    override = str(config.get("MANUAL_MODE_OVERRIDE") or "").strip().upper()
    sheet_mode = str(config.get("SHEET_CURRENT_MODE") or "").strip().upper()
    raw_mode = str(
        config.get("RAW_CURRENT_MODE")
        or config.get("MarketType")
        or ""
    ).strip().upper()

    if override in ("KOR", "USA", "NONE"):
        mode = override
    elif sheet_mode in ("KOR", "USA", "NONE"):
        mode = sheet_mode
    elif sheet_mode == "WAIT" or raw_mode == "WAIT":
        mode = "NONE"
    elif sheet_mode == "AUTO":
        # The worksheet's AUTO is authoritative; CURRENT_MODE may only be
        # AUTO's temporary runtime route and must never silently select a country.
        mode = "AUTO"
    elif raw_mode in ("KOR", "USA", "NONE"):
        mode = raw_mode
    else:
        mode = "AUTO"

    command = str(normalized_parts[0] or "").lower()
    if command not in MARKET_SCOPED_TELEGRAM_COMMANDS:
        return mode, normalized_parts, ""

    # In AUTO, accept an explicit country as the first argument:
    # /bu usa inv, /se kor, /sw usa lev.
    if mode == "AUTO":
        if len(normalized_parts) > 1:
            requested_market = str(normalized_parts[1] or "").strip().upper()
            if requested_market in ("KOR", "USA"):
                return requested_market, [normalized_parts[0], *normalized_parts[2:]], ""
        return (
            "AUTO",
            normalized_parts,
            "현재 워크시트 모드가 AUTO입니다. 국가를 명시해 주세요. 예: /bu usa inv, /bu kor inv, /se usa, /se kor",
        )

    if mode == "NONE":
        return (
            "NONE",
            normalized_parts,
            "현재 시장 모드가 NONE입니다. 워크시트에서 KOR/USA를 지정하거나 AUTO 명령에 국가를 명시해 주세요.",
        )

    return mode, normalized_parts, ""


def handle_telegram_command(text, chat_id):
    global IS_ENGINE_RUNNING, TRADING_SHUTDOWN_TODAY, TODAY_LOSS_COUNT, LIVE_CONFIG
    global CURRENT_MODE, CURRENT_LEV, CURRENT_INV
    global MANUAL_PROTECTED_TICKERS, STOP_LOSS_COOLDOWN_UNTIL
    global TODAY_TRADE_COUNT, BUY_DISABLED, TODAY_CUMULATIVE_LOSS_PCT

    parts = text.strip().split()
    if not parts:
        return
    cmd = parts[0].lower()

    log_to_file(f"📥 [TELEGRAM] 명령 수신: {text}")

    try:
        sync_sheet_settings()
        log_to_file("🔄 [TELEGRAM] 메시지 수신에 따른 구글 시트 자동 동기화 완료")
    except Exception as e:
        log_to_file(f"⚠️ [TELEGRAM] 구글 싱크 중 오류: {e}")

    # Telegram trading commands follow the explicit manual override or the
    # worksheet market selection. CURRENT_MODE is only AUTO's resolved runtime
    # market and must not override a fixed worksheet selection or silently pick
    # a country while the worksheet is set to AUTO.
    mode, parts, _market_selection_error = resolve_telegram_command_market(
        parts, LIVE_CONFIG
    )

    # Explicit manual-order commands are allowed through the server's temporary
    # thread-local KIS scope; internal pending reconciliation remains AUTO ON-only.
    if is_observation_mode() and (
        cmd in {"/clearpending"}
    ):
        send_telegram_message(
            "🔒 AUTO OFF — 일반 KIS 계좌/거래 API가 차단되어 있습니다.\n"
            "• 자동 잔고조회·자동주문·자동 체결/미체결 대조·자동주문 취소는 중단되어 있습니다.\n"
            "• 내부 미체결 대조/초기화는 /auto on 이후에 사용할 수 있습니다."
        )
        log_to_file(f"⛔ [AUTO OFF COMMAND GATE] 일반 KIS 명령 미실행 | {cmd}")
        return

    # 11.12.19: Persist manual trading/control commands even when validation,
    # position checks, or execution gates prevent an actual broker order.
    _trade_audit_commands = {
        "/manual", "/man", "/b", "/buy", "/bu", "/sell", "/se", "/sw", "/switch", "/swich",
        "/auto", "/at", "/exit",
        "/stop", "/start", "/mode", "/mo",
        "/reset", "/re",
    }
    _auto_toggle_command = (
        cmd in ("/auto", "/at")
        and len(parts) >= 2
        and parts[1].lower() in ("on", "off", "true", "false", "1", "0", "auto", "자동", "관망")
    )
    if cmd in _trade_audit_commands and (cmd not in ("/auto", "/at") or _auto_toggle_command):
        _trade_command_time = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S")
        _trade_command_action = ""
        if cmd in ("/auto", "/at"):
            _auto_requested_on = parts[1].lower() in ("on", "true", "1", "auto", "자동")
            _trade_command_action = (
                "• 동작: AUTO ON — 자동 KIS 주문 허용 요청"
                if _auto_requested_on
                else "• 동작: AUTO OFF — 자동 KIS 주문 차단 요청"
            )
        _trade_command_message = (
            f"🕹️ [{mode}] [TRADE COMMAND] {text.strip()}\n"
            f"• 명령 수신: {_trade_command_time} KST\n"
            + (_trade_command_action + "\n" if _trade_command_action else "")
            + "• 구분: 사용자 명령 기록이며 실제 주문·체결 결과는 별도 행에 기록"
        )
        log_to_sheet_col(COL_DECI, _trade_command_message, dedup_sec=0)
        log_to_file(
            f"📝 [TRADE COMMAND SHEET] {mode} {cmd} 시트 기록 요청"
        )

    if _market_selection_error:
        send_telegram_message(f"🛑 [MARKET SELECTION] {_market_selection_error}")
        return

    target_lev = USA_LEV if mode == "USA" else KOR_LEV
    target_inv = USA_INV if mode == "USA" else KOR_INV

    if cmd == "/clearpending":
        # This command never contacts the order endpoint or submits a trade.
        # The operator must explicitly confirm the broker has no live order.
        if len(parts) != 3 or str(parts[1]).upper() != "USA" or str(parts[2]).lower() != "confirm":
            send_telegram_message(
                "사용법: /clearpending usa confirm\n"
                "• 증권사 주문내역에 실제 미체결 주문이 없음을 확인한 뒤에만 실행하세요.\n"
                "• 내부 USA SOXL SELL 대기/청산요청만 초기화하며 보유수량은 잔고로 보정합니다."
            )
            return
        state = _decision_engine_trade_state_load()
        if not isinstance(state, dict) or state.get("state_load_error"):
            send_telegram_message("🛑 [PENDING 초기화 거부] 주문 상태 파일을 안전하게 읽지 못했습니다.")
            return
        holdings = _decision_engine_market_holdings("USA")
        if holdings is None:
            send_telegram_message("🛑 [PENDING 초기화 거부] KIS USA 잔고 확인 실패 — 상태를 변경하지 않았습니다.")
            return
        actual_qty = _decision_engine_holding_qty("USA", holdings, "SOXL")
        previous_pending = (state.get("pending_orders") or {}).get("USA")
        previous_position = (state.get("positions") or {}).get("USA")
        previous_position = dict(previous_position) if isinstance(previous_position, dict) else previous_position
        result = _decision_engine_clear_stale_sell_pending("USA", "SOXL", state, actual_qty)
        if result != "CLEARED":
            send_telegram_message(
                f"🛑 [PENDING 초기화 거부] {result}\n"
                "• USA SOXL SELL 대기건과 실제 보유상태를 확인하세요. 상태는 변경하지 않았습니다."
            )
            return
        if not _decision_engine_trade_state_save():
            state["pending_orders"]["USA"] = previous_pending
            state["positions"]["USA"] = previous_position
            send_telegram_message("❌ [PENDING 초기화 실패] 상태 저장 실패 — 기존 내부 대기상태를 메모리에서도 복원했습니다.")
            return
        log_to_file(
            f"🧹 [STALE PENDING CLEARED] USA SOXL SELL | verified_balance_qty={actual_qty} "
            "| pending SELL 및 exit latch 초기화 | 보유 포지션 유지 | 주문 미전송"
        )
        send_telegram_message(
            "✅ [내부 대기 상태 초기화 완료] USA SOXL\n"
            f"• KIS 실제 보유수량: {actual_qty:,}주 (보유 포지션 유지)\n"
            "• 내부 SELL 대기기록: 삭제\n"
            "• 오래된 자동청산 요청: 초기화\n"
            "• 실제 주문 취소/매도 주문: 전송하지 않음\n"
            "• 다음 새 확정 매도 신호부터 정상 처리"
        )
        return

    if cmd in ["/help"]:
        msg = (
            f"🤖 SnowBall 텔레그램 명령어 ({VERSION})\n\n"
            "📊 상태 / 설정\n"
            "• /help : 명령어 안내\n"
            "• /status 또는 /st : 시스템 상태, 계좌 잔고, 보유 포지션 조회\n"
            "• /sync, /sy, /sheet : Google Sheet 설정 동기화\n"
            "• /reset 또는 /re : 당일 위험관리/셧다운 상태 초기화\n"
            "• /clearpending usa confirm : 증권사 미체결 주문이 없음을 확인한 뒤 내부 USA SOXL SELL 대기만 초기화\n\n"
            "⚙️ 자동매매 / 엔진 제어\n"
            "• /auto 또는 /at : 자동매매 ON/OFF 상태 조회\n"
            "• /auto on : 자동매매 ON (설정된 세션/위험관리 조건에서 자동주문 허용)\n"
            "• /auto off : 자동 잔고조회·자동주문·자동 체결대조 차단 (수동 주문은 허용)\n"
            "• /stop : 엔진 전체 정지\n"
            "• /start : 엔진 재개\n"
            "• /exit : 신규 자동매수 차단 상태 조회\n"
            "• /exit on 또는 /exit off : 신규 자동매수 차단/허용\n\n"
            "🧭 자동 방향 알고리즘\n"
            "• USA: SOXL 완료 1분봉 기반 Vertex Detection V3만 사용\n"
            "• 상승 역피봇 고점 확인 = BULLISH, 하락 정피봇 저점 확인 = BEARISH\n"
            "• KOR 자동 방향 알고리즘은 비활성화되어 있으며 수동 주문 기능은 유지됩니다.\n\n"
            "💳 수동 주문 (AUTO OFF에서도 허용)\n"
            "• /buy 또는 /b : 현재 방향에 대응하는 종목 매수\n"
            "• /sell 또는 /se : 현재 시장 보유 종목 전량 매도\n"
            "• /switch 또는 /sw : 보유 포지션 반대 종목으로 전환\n"
            "• AUTO 모드에서는 /buy usa, /buy kor, /sell usa, /switch usa처럼 국가를 명시하세요.\n"
            "• /manual 또는 /man : 수동 포지션 상태/설정\n"
            "• /b 등록 포지션 자동 손절/익절 감시는 AUTO ON에서만 동작\n\n"
            "⚠️ 안전\n"
            "• 모든 주문은 AUTO/세션/계좌/중복주문/수량/손절/일일 위험관리 검사를 통과해야 합니다.\n"
            "• /buy, /sell, /switch는 실제 주문을 발생시킬 수 있으므로 시장과 종목을 확인하세요."
        )
        send_telegram_message(msg)

    elif cmd in ("/bullish", "/bull", "/buillish", "/bearish", "/bear", "/be"):
        send_telegram_message(
            "🧭 수동 방향 덮어쓰기 명령은 제거되었습니다.\n"
            "• 자동 방향은 USA SOXL Vertex Detection V3만 판정합니다.\n"
            "• 매수/매도는 기존 /buy, /sell 수동 주문 명령을 사용할 수 있습니다."
        )
        return

    elif cmd in ["/re", "/reset"] and len(parts) >= 2:
        send_telegram_message(
            "⚠️ 시장별 초기화 명령은 제거되었습니다.\n"
            "KOR·USA 전체를 초기화하려면 /reset 을 단독으로 입력하세요."
        )

    elif cmd in ["/re", "/reset"] and len(parts) == 1:
        reset_daily_variables()
        for _reset_mode in ("KOR", "USA"):
            reset_market_signal_state(
                _reset_mode,
                reason="Telegram /reset ALL",
                notify=False,
            )
        BUY_DISABLED = False
        LIVE_CONFIG["EXIT_CONTROL_ACTIVE"] = False
        STOP_LOSS_COOLDOWN_UNTIL = 0
        MANUAL_PROTECTED_TICKERS.clear()
        for _risk_mode in ("KOR", "USA"):
            save_daily_risk_state(
                mode=_risk_mode,
                reason="TELEGRAM_RESET_ALL",
                reset_invalid=True,
            )
        LIVE_CONFIG["_LAST_FLAT_FILL"] = None
        LIVE_CONFIG["_LAST_OBS_DECISION"] = None

        try:
            account_balance(mode="ALL", force=True)
        except Exception:
            pass

        max_p = float(LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5) or 1.5)
        log_to_file("🔄 [RESET] 텔레그램 /reset — 공통 세션 상태·당일 위험관리 초기화")
        send_telegram_message(
            "🔄 /reset 완료 — KOR·USA 전체 상태 초기화\n\n"
            "• 양 시장 방향/신호/보호 상태: 초기화\n"
            "• 당일 셧다운/연속손실/누적손실: 초기화\n"
            + "• 자동매매 상태: 기존 설정 유지 — 재개가 필요하면 /auto on\n"
            + "• 연속 손실 누적 카운터: 0\n"
            + f"• 누적 손실률: 0.00% / {max_p:.2f}%\n"
            + "• 당일 손절·매매 횟수: 0\n"
            + "• 손절 쿨다운·보호종목: 초기화"
        )

    elif cmd in ["/sy","/sync", "/sheet"]:
        send_telegram_message("🔄 구글 시트 설정 동기화를 시작합니다...")
        try:
            sync_sheet_settings()
            send_telegram_message("✅ 구글 시트 설정값 동기화 완료")
        except Exception as e:
            send_telegram_message(f"❌ 구글 시트 동기화 실패:\n<code>{e}</code>")

    elif cmd in ["/auto", "/at"]:
        # AUTO controls only automatic KIS order submission. Server starts with AUTO OFF.
        global OBSERVATION_MODE
        arg = parts[1].lower() if len(parts) >= 2 else ""

        def _auto_on_direction_light():
            direction_value = _confirmed_v3_direction(mode)
            direction = str(direction_value or "UNKNOWN").upper().strip()
            return {
                "BULLISH": "🟢",
                "BEARISH": "🔴",
                "NEUTRAL": "🟡",
            }.get(direction, "⚪")

        def _auto_on_market_notice(selected_modes):
            selected_set = {
                str(candidate or "").upper().strip()
                for candidate in (selected_modes or ())
            }
            selected = [
                market for market in ("KOR", "USA")
                if market in selected_set
            ]
            lines = [
                "자동매매 대상: " + (" + ".join(selected) if selected else "선택된 시장 없음")
            ]
            if "KOR" in selected:
                lines.extend([
                    "[KOR] 자동주문: SETTING 허용 시간 + KRX 정규장 시간에서 실행",
                    "[KOR] 대상 종목: KODEX 200(069500) / KODEX 인버스(114800)",
                    "[KOR] 포지션: SETTING CLOSE 시각 + 10분 청산 규칙 적용",
                ])
            if "USA" in selected:
                lines.extend([
                    "[USA] 자동주문: SETTING 허용 시간 + DAY/PREMARKET/REGULAR/AFTER 세션에서 실행",
                    "[USA] GAP: KST 09:00~10:00 (서머타임) / 10:00~11:00 (표준시) 자동주문 중단",
                    "[USA] 청산1: KST 05:50~06:00 보유분 전량 청산",
                    "[USA] AFTER 매매: KST 06:00~09:50 (표준시) / 05:00~08:50 (서머타임)",
                    "[USA] 청산2: KST 09:50~10:00 (표준시) / 08:50~09:00 (서머타임) 보유분 전량 청산 (실제 자동청산은 /auto ON 필요)",
                ])
            if not selected:
                lines.append("⚠️ SETTING의 CURRENT_MODE 및 DUAL_MARKET_MONITOR_ENABLED를 확인하세요.")
            lines.extend([
                "[공통] 자동 KIS 잔고조회·자동주문·자동 체결대조는 AUTO ON 상태에서만 허용",
                "[공통] AUTO OFF에서도 명시적 수동 /b·/buy·/sell·/switch 및 해당 주문의 잔고/체결 확인은 허용",
                "[공통] 기존 보유분은 AUTO ON 직후 최신 잔고와 대조하며, 방향이 일치하면 유지하고 반대면 3분간 유지 후 방향이 계속 반대일 때만 전환",
                "[공통] 모든 주문은 시장별 SETTING 허용 시간과 잔고·주문·위험관리 검증을 거쳐 실행",
            ])
            return "\n".join(lines)

        if arg in ("on", "true", "1", "auto", "자동"):
            # Do not enable live orders unless the explicit choice is durable.
            if not save_auto_mode_state(AUTO_MODE_STATE_PATH, True):
                OBSERVATION_MODE = True
                LIVE_CONFIG["OBSERVATION_MODE"] = True
                LIVE_CONFIG["AUTO_SWITCH_ARM_TS"] = 0
                log_to_file(
                    "❌ [/auto on] AUTO 상태 저장 실패 — 안전을 위해 자동매매 OFF 유지"
                )
                send_telegram_message(
                    "❌ 자동매매 ON을 저장하지 못했습니다.\n"
                    "• 저장 파일(auto_mode_state.json) 쓰기 실패\n"
                    "• 실수로 재시작 후 ON/OFF가 달라지지 않도록 이번 ON 요청은 적용하지 않았습니다."
                )
                return
            # Serialize the switch with any in-flight broker order, balance read,
            # or KIS request. Invalidate old snapshots so AUTO ON starts from a
            # new account read rather than an AUTO OFF cache.
            with ORDER_TRANSACTION_LOCK:
                with BALANCE_QUERY_LOCK:
                    with KIS_API_LOCK:
                        reset_account_balance_cache()
                        OBSERVATION_MODE = False
                        LIVE_CONFIG["OBSERVATION_MODE"] = False

            # Determine the actual worksheet/Telegram-selected markets once.
            # The same selection drives position reconciliation and the AUTO ON notice.
            _auto_selected_modes = []
            _auto_reconcile_modes = []
            try:
                _auto_selected_modes = [
                    _candidate
                    for _candidate in ("KOR", "USA")
                    if callable(_market_regime_mode_selected)
                    and _market_regime_mode_selected(_candidate)
                ]
                _auto_reconcile_modes = list(_auto_selected_modes)
                if not _auto_reconcile_modes and str(CURRENT_MODE or "").upper() in ("KOR", "USA"):
                    _auto_reconcile_modes = [str(CURRENT_MODE).upper()]

                # AUTO ON immediately opens the account reader and takes one fresh
                # balance snapshot per selected market before strategy reconciliation.
                for _candidate in _auto_reconcile_modes:
                    try:
                        account_balance(mode=_candidate, force=True)
                    except Exception as _balance_error:
                        log_to_file(
                            f"⚠️ [/auto on] {_candidate} 최초 잔고조회 실패: "
                            f"{type(_balance_error).__name__}: {_balance_error} "
                            "| 잔고 검증 전 신규 주문은 기존 PRE-FLIGHT가 차단"
                        )

                _auto_reconcile_pending = LIVE_CONFIG.get(
                    "_AUTO_ON_POSITION_RECONCILE_PENDING"
                )
                if not isinstance(_auto_reconcile_pending, dict):
                    _auto_reconcile_pending = {}
                for _candidate in _auto_reconcile_modes:
                    _auto_reconcile_pending[_candidate] = time.time()
                if _auto_reconcile_pending:
                    LIVE_CONFIG["_AUTO_ON_POSITION_RECONCILE_PENDING"] = (
                        _auto_reconcile_pending
                    )
                    log_to_file(
                        "🔎 [/auto on] 기존 보유분 방향 대조 예약 "
                        f"| markets={','.join(_auto_reconcile_modes)} "
                        "| 다음 유효 방향 표본에서 계좌 방향 일치 여부 확인; 반대 보유분은 3분 유예 후에도 불일치할 때 매도"
                    )
            except Exception as _auto_reconcile_error:
                log_to_file(
                    f"⚠️ [/auto on] 기존 보유분 방향 대조 예약 실패: "
                    f"{type(_auto_reconcile_error).__name__}: {_auto_reconcile_error}"
                )

            # Emergency Hard Stop starts immediately; account/quote/session guards remain active.
            # Keep the 180s startup grace for an opposite ETF holding; matching holdings remain invested.
            LIVE_CONFIG["AUTO_SWITCH_ARM_TS"] = time.time() + 180
            try:
                _auto_on_kst = _as_kst_datetime()
                _auto_on_session = get_usa_session(_auto_on_kst)
                if _auto_on_session in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
                    LIVE_CONFIG["MARKET_CLOSE_DONE"] = False
                    LIVE_CONFIG["MARKET_CLOSE_NOTIFIED"] = False
                    LIVE_CONFIG["MARKET_CLOSE_IN_PROGRESS"] = False
            except Exception as _auto_on_session_error:
                log_to_file(
                    f"⚠️ [/auto on] 세션 상태 초기화 실패: "
                    f"{type(_auto_on_session_error).__name__}: {_auto_on_session_error}"
                )
            send_telegram_message(
                f"🤖{_auto_on_direction_light()} 자동매매 ON\n"
                + _auto_on_market_notice(_auto_selected_modes),
                apply_direction_light=False,
            )
        elif arg in ("off", "false", "0", "관망"):
            # Wait for any in-flight order, balance query, and KIS request to
            # finish. Once this block completes, no /trading/ API can be sent.
            with ORDER_TRANSACTION_LOCK:
                with BALANCE_QUERY_LOCK:
                    with KIS_API_LOCK:
                        _auto_off_saved = save_auto_mode_state(AUTO_MODE_STATE_PATH, False)
                        OBSERVATION_MODE = True
                        LIVE_CONFIG["OBSERVATION_MODE"] = True
                        LIVE_CONFIG["AUTO_SWITCH_ARM_TS"] = 0
            _auto_off_warning = (
                ""
                if _auto_off_saved
                else "\n⚠️ AUTO OFF는 현재 프로세스에는 적용됐지만 상태 파일 저장에 실패했습니다. "
                     "재시작 전에 저장 경로를 확인하세요."
            )
            if not _auto_off_saved:
                log_to_file(
                    "⚠️ [/auto off] KIS 자동주문 차단은 적용됐지만 AUTO OFF 영구저장 실패"
                )
            send_telegram_message(
                f"{_auto_on_direction_light()} 자동매매 OFF — 자동 KIS 계좌/거래 작업 차단"
                + _auto_off_warning + "\n"
                "자동 잔고조회·자동주문·자동 체결/미체결 대조·자동주문 취소를 중단합니다.\n"
                "수동 /b·/buy·/sell·/switch는 AUTO OFF에서도 해당 명령의 잔고조회·주문·체결확인을 허용합니다.\n"
                "시장 시세/분봉 수집, 방향 분석, Telegram 알림과 워크시트 진단은 계속됩니다.",
                apply_direction_light=False,
            )
        else:
            auto_on = not is_observation_mode()
            auto_header = (
                f"🤖{_auto_on_direction_light()} 자동매매: ON"
                if auto_on else f"{_auto_on_direction_light()} 자동매매: OFF"
            )
            send_telegram_message(
                f"{auto_header}\n"
                f"• 현재 모드: {'AUTO' if auto_on else 'KIS 자동주문 차단'}\n"
                "• 변경: /auto on 또는 /auto off",
                apply_direction_light=False,
            )
    elif cmd in ["/st","/status"]:
        if is_observation_mode():
            _account_status_lines = (
                "🇰🇷 국내 (KOR)\n• KIS 계좌: AUTO OFF — 조회하지 않음\n\n"
                "🇺🇸 해외 (USA)\n• KIS 계좌: AUTO OFF — 조회하지 않음\n\n"
            )
        else:
            k_tot, k_cash, k_hold, u_tot, u_cash, u_hold = account_balance(mode="ALL", force=True)

            def _fmt_holdings(holdings, currency_prefix=""):
                lines = []
                for tk, data in holdings.items():
                    lines.append(f"   └ {tk}: {data['qty']}주 (평단: {currency_prefix}{data['avg_price']:,.2f})")
                return "\n".join(lines) if lines else "   └ 보유 종목 없음"

            _account_status_lines = (
                f"🇰🇷 국내 (KOR)\n"
                f"• 총 평가금: ₩{k_tot:,.0f}\n"
                f"• 예수금: ₩{k_cash:,.0f} (예비금 ₩{float(LIVE_CONFIG.get('RESERVE_CASH', 0) or 0):,.0f} 제외하고 매수)\n"
                f"• 보유:\n{_fmt_holdings(k_hold, '₩')}\n\n"
                f"🇺🇸 해외 (USA)\n"
                f"• 총 평가금: USD {u_tot:,.2f}\n"
                f"• 외화 예수금: USD {u_cash:,.2f}\n"
                f"• 보유:\n{_fmt_holdings(u_hold, 'USD ')}\n\n"
            )

        if not IS_ENGINE_RUNNING:
            buy_status_str = "🔴 전체 정지 (/stop)"
        elif BUY_DISABLED:
            buy_status_str = "🟠 신규 매수 금지 중 (/exit)"
        else:
            buy_status_str = "🟢 정상 작동"

        msg = (
            f"📊 SnowBall 시스템 상태 보고\n\n"
            f"• 시장 모드: {CURRENT_MODE}\n"
            f"• 자동매매: {'🟢 ON (자동 KIS 계좌/주문 허용)' if not is_observation_mode() else '🔴 OFF (자동 KIS 접근 차단 / 수동주문 허용)'}\n"
            f"• 엔진 상태: {'🟢 가동 중' if IS_ENGINE_RUNNING else '🔴 일시 정지'}\n"
            f"• 매수 상태: {buy_status_str}\n"
            f"• 적용 엔진: {LIVE_CONFIG.get('CURRENT_RESOLVED_MARKET_TYPE', 'UNKNOWN')}\n"
            f"• 당일 셧다운: {'🔴 발동됨 (매매불가, /reset 으로 해제)' if TRADING_SHUTDOWN_TODAY else '🟢 정상'}\n"
            f"{_account_status_lines}"
            f"💰 매매\n"
            f"• 당일 매매 횟수: {TODAY_TRADE_COUNT} 회\n"
            f"• 당일 손절 횟수: {TODAY_LOSS_COUNT} 회\n"
            f"• 연속 손실 누적 카운터: {CONSECUTIVE_LOSS_COUNT} 회\n"
            f"• 실제 Equity 손실률: {float((LIVE_CONFIG.get('DAILY_EQUITY_LOSS_PCT') or {}).get(mode, 0) or 0):.2f}% / {float(LIVE_CONFIG.get('MAX_DAILY_LOSS_PERCENT', 1.5) or 1.5):.2f}%"
        )
        send_telegram_message(msg)

    elif cmd in ["/mo","/mode"]:
        if len(parts) > 1:
            target_mode = parts[1].upper()
            if target_mode in ["KOR", "USA", "NONE", "WAIT"]:
                target_mode = "NONE" if target_mode == "WAIT" else target_mode
                LIVE_CONFIG["MANUAL_MODE_OVERRIDE"] = target_mode
                LIVE_CONFIG["RAW_CURRENT_MODE"] = target_mode
                LIVE_CONFIG["CURRENT_MODE"] = target_mode
                update_hybrid_market_mode()
                _mode_msg = f"🔄 [MODE] 사용자 명령어에 의해 매매 모드가 {target_mode}로 변경됨"
                log_to_file(_mode_msg)
                log_to_sheet_col(COL_SUMM, _mode_msg)
                send_telegram_message(
                    f"✅ 매매 모드가 수동 [{target_mode}] 모드로 변경되었습니다.\n"
                    f"• Target LEV: {CURRENT_LEV}\n"
                    f"• Target INV: {CURRENT_INV}"
                )
            elif target_mode == "AUTO":
                LIVE_CONFIG["MANUAL_MODE_OVERRIDE"] = ""
                LIVE_CONFIG["RAW_CURRENT_MODE"] = "AUTO"
                LIVE_CONFIG["CURRENT_MODE"] = "AUTO"
                update_hybrid_market_mode()
                _mode_msg = "🔄 [MODE] 사용자 명령어에 의해 매매 모드가 AUTO로 전환됨"
                log_to_file(_mode_msg)
                log_to_sheet_col(COL_SUMM, _mode_msg)
                send_telegram_message(
                    f"🔄 매매 모드가 [AUTO]로 전환되었습니다.\n"
                    f"• 현재 판정 모드: {CURRENT_MODE}\n"
                    f"• Target LEV: {CURRENT_LEV}\n"
                    f"• Target INV: {CURRENT_INV}"
                )
            else:
                send_telegram_message("❌ 올바른 모드를 입력하세요 (예: /mode kor, /mode usa, /mode none, /mode auto)")
        else:
            raw_m = str(LIVE_CONFIG.get("RAW_CURRENT_MODE", LIVE_CONFIG.get("CURRENT_MODE", "NONE")) or "NONE").upper()
            display_m = raw_m
            if display_m == "AUTO":
                resolved_m = str(
                    LIVE_CONFIG.get("CURRENT_MODE")
                    or CURRENT_MODE
                    or "NONE"
                ).upper()
                if resolved_m not in ("KOR", "USA", "NONE"):
                    try:
                        _raw_mode, _resolved_mode = resolve_session_mode()
                        resolved_m = str(_resolved_mode or "NONE").upper()
                    except Exception:
                        resolved_m = "NONE"
                display_m = resolved_m if resolved_m in ("KOR", "USA", "NONE") else "NONE"
            send_telegram_message(f"ℹ️ 현재 실행 모드: {CURRENT_MODE}\n• 실제 적용 시장: {display_m}")

    elif cmd in ["/stop"]:
        IS_ENGINE_RUNNING = False
        log_to_file("⛔ [ENGINE] 텔레그램 명령으로 자동 매매 엔진 일시 정지")
        send_telegram_message("⛔ 자동 매매 엔진이 일시 정지되었습니다. (매수/매도 전체 중지)")

    elif cmd in ["/start"]:
        IS_ENGINE_RUNNING = True
        BUY_DISABLED = False
        LIVE_CONFIG["EXIT_CONTROL_ACTIVE"] = False
        TRADING_SHUTDOWN_TODAY = False
        TODAY_LOSS_COUNT = 0
        save_daily_risk_state(
            mode=str(LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "KOR"),
            reason="TELEGRAM_START_OVERRIDE",
        )
        log_to_file("▶️ [ENGINE] 텔레그램 명령으로 매매 엔진 재개 및 당일 셧다운 해제")
        send_telegram_message("▶️ 자동 매매 엔진 재개, 신규 매수 허용 및 당일 셧다운 상태가 해제되었습니다.")

    elif cmd in ("/manual", "/man"):
        if len(parts) == 1:
            manual_enabled = bool(LIVE_CONFIG.get("MANUAL_TRADING_ENABLED", False))
            manual_state = _manual_position_get_state()
            tracked = manual_state.get("positions") or {}
            lines = [
                f"🧭 [MANUAL LEGACY SETTING] {'ON' if manual_enabled else 'OFF'} | 직접 주문 허가와 무관",
                "• /b, /bu, /buy 직접 매수: 별도 ON/OFF 없이 명령 입력 시 처리",
                f"• 기존 포지션 손절/익절 감시: {'감시 중' if tracked else '감시 포지션 없음'}",
                f"• PROFIT_PCT: {float(LIVE_CONFIG.get('PROFIT_PCT', 0.0) or 0.0):g}%",
                f"• 미국 손절 기본값: -{abs(float(LIVE_CONFIG.get('HARD_STOP_PERCENT_USA', 3.0) or 3.0)):g}%",
            ]
            for tracked_ticker, tracked_position in tracked.items():
                if isinstance(tracked_position, dict):
                    lines.append(
                        f"• {tracked_ticker}: {float(tracked_position.get('qty', 0) or 0):g}주 "
                        f"| 손절 -{tracked_position.get('stop_loss_pct', 0)}% "
                        f"| 익절 +{tracked_position.get('profit_pct', 0)}%"
                    )
            lines.append("• /manual on/off는 구버전 호환 설정이며 직접 주문 권한을 바꾸지 않습니다.")
            send_telegram_message("\n".join(lines), apply_direction_light=False)
            return

        manual_arg = parts[1].lower()
        if len(parts) != 2 or manual_arg not in ("on", "off"):
            send_telegram_message("❌ 사용법: /manual 또는 /manual on 또는 /manual off")
            return

        LIVE_CONFIG["MANUAL_TRADING_ENABLED"] = manual_arg == "on"
        tracked_count = len((_manual_position_get_state().get("positions") or {}))
        if manual_arg == "on":
            send_telegram_message(
                "ℹ️ [MANUAL LEGACY SETTING] ON 기록 완료\n"
                "• /manual 설정은 자동매매 권한과 별개입니다.\n"
                "• AUTO OFF에서도 명시적 수동 /b·/buy·/sell·/switch 주문은 허용됩니다.\n"
                "• /auto 상태는 변경하지 않았습니다.",
                apply_direction_light=False,
            )
        else:
            send_telegram_message(
                "ℹ️ [MANUAL LEGACY SETTING] OFF 기록 완료\n"
                "• /manual 설정과 관계없이 자동 KIS 계좌/주문 기능은 /auto on에서만 허용됩니다.\n"
                f"• 기존 수동 포지션 {tracked_count}개는 AUTO ON에서 KIS 손절/익절 감시를 재개합니다.\n"
                "• /auto 상태는 변경하지 않았습니다.",
                apply_direction_light=False,
            )
        log_to_file(
            f"🧭 [MANUAL MODE] {'ON' if manual_arg == 'on' else 'OFF'} "
            f"| tracked_positions={tracked_count}"
        )
        return

    elif cmd in ("/b", "/bu", "/buy"):
        # Explicit Telegram BUY commands are user authorization themselves.
        # AUTO controls strategy-originated orders; the legacy MANUAL toggle
        # must not gate a directly requested /b, /bu, or /buy order.
        manual_side = ""
        selection_reason = "사용자 명시 선택"
        if len(parts) == 1:
            current_direction = _confirmed_v3_direction(mode)
            if current_direction == "BULLISH":
                manual_side = "lev"
            elif current_direction == "BEARISH":
                manual_side = "inv"
            else:
                send_telegram_message(
                    "🛑 [MANUAL BUY] 현재 시장의 Vertex V3 확정 방향이 없어 자동 종목 선택을 중단했습니다.\n"
                    f"• 현재 모드: {mode} | V3 방향: {current_direction}\n"
                    "• USA는 V3 피봇 방향 확정 후 /b를 다시 입력하거나, 수동 선택은 /b lev 또는 /b inv를 명시하세요.\n"
                    "• KOR은 자동 방향 알고리즘이 없으므로 /b lev 또는 /b inv를 반드시 명시해야 합니다."
                )
                return
            selection_reason = f"Vertex Detection V3 확정 방향 {current_direction} → {manual_side.upper()}"
        elif len(parts) == 2 and parts[1].lower() in ("lev", "inv"):
            manual_side = parts[1].lower()
        else:
            send_telegram_message("❌ 사용법: /b (현재 방향 자동 선택), /b lev 또는 /b inv")
            return

        profit_pct = float(LIVE_CONFIG.get("PROFIT_PCT", 0.0) or 0.0)
        stop_key = "HARD_STOP_PERCENT_USA" if mode == "USA" else "HARD_STOP_PERCENT"
        stop_default = 3.0 if mode == "USA" else 1.50
        stop_loss_pct = abs(float(LIVE_CONFIG.get(stop_key, stop_default) or stop_default))
        if not (math.isfinite(profit_pct) and 0.1 <= profit_pct <= 100.0):
            send_telegram_message(
                "🛑 [MANUAL BUY] Google Sheets SETTING에 PROFIT_PCT를 설정하세요.\n"
                "• 허용 범위: 0.1~100 (%)\n"
                "• 값이 없으면 자동 익절 기준이 없어 매수하지 않습니다."
            )
            return
        if not (math.isfinite(stop_loss_pct) and 0.1 <= stop_loss_pct <= 50.0):
            send_telegram_message(
                f"🛑 [MANUAL BUY] {stop_key} 손절 값이 유효하지 않습니다. (0.1~50 필요)"
            )
            return

        ticker = target_lev if manual_side == "lev" else target_inv
        label = "레버리지" if manual_side == "lev" else "인버스"
        allowed, session = _manual_position_session(mode)
        if not allowed:
            mode_hint = (
                f"• 미국 종목(SOXL/SOXS) 매수는 /mode usa 후 /bu {manual_side} 를 입력하세요."
                if mode == "KOR"
                else f"• 한국 종목(069500/114800) 매수는 /mode kor 후 /bu {manual_side} 를 입력하세요."
            )
            send_telegram_message(
                f"⏸️ [MANUAL BUY] 현재 세션에서는 매수할 수 없습니다: {session}\n"
                f"• 현재 선택 모드: {mode} | 대상 종목: {ticker}\n"
                "• USA: DAY/PREMARKET/REGULAR/AFTER\n"
                "• KOR: 정규장 09:00~15:20\n"
                f"{mode_hint}"
            )
            return

        manual_state = _manual_position_get_state()
        positions = manual_state.setdefault("positions", {})
        if isinstance(positions.get(ticker), dict):
            send_telegram_message(
                f"🛑 [{ticker}] 이미 수동 매매 감시가 등록되어 있습니다.\n"
                "• 기존 손절/익절 감시가 끝날 때까지 중복 진입은 차단합니다."
            )
            return

        try:
            account_balance(mode=mode, force=True)
        except Exception as balance_error:
            send_telegram_message(f"❌ [{ticker}] 매수 전 계좌 확인 실패: {balance_error}")
            return
        pre_cache = BALANCE_CACHE.get(mode, {}) or {}
        pre_ts = float(pre_cache.get("timestamp", 0) or 0)
        if pre_ts <= 0 or time.time() - pre_ts > 15.0:
            send_telegram_message(f"🛑 [{ticker}] 최신 잔고를 확인할 수 없어 매수하지 않았습니다.")
            return
        pre_holdings = {
            str(key).upper().strip(): value
            for key, value in (pre_cache.get("holdings") or {}).items()
            if isinstance(value, dict)
        }
        pre_info = pre_holdings.get(ticker) or {}
        pre_qty = max(0.0, float(pre_info.get("qty", 0) or 0))
        if pre_qty > 0:
            send_telegram_message(
                f"🛑 [{ticker}] 기존 보유 {pre_qty:g}주가 있습니다.\n"
                "• 기존 수량을 /b 자동 손절/익절 대상으로 잘못 포함하지 않도록 신규 매수를 차단했습니다."
            )
            return

        # Persist a lock/state marker before any BUY request to prevent duplicate Telegram commands.
        positions[ticker] = {
            "ticker": ticker,
            "mode": mode,
            "status": "BUY_SUBMITTING",
            "qty": 0.0,
            "pre_buy_qty": pre_qty,
            "profit_pct": profit_pct,
            "stop_loss_pct": stop_loss_pct,
            "pending_side": "BUY",
            "pending_order_no": "",
            "pending_since_ts": time.time(),
            "last_attempt_ts": 0.0,
        }
        _manual_position_save_state(manual_state)
        send_telegram_message(
            f"🛒 [MANUAL BUY] {ticker} {label} 최대 매수 시작\n"
            f"• 선택 근거: {selection_reason}\n"
            f"• 세션: {session} | 직접 주문: 사용자 명령 승인\n"
            "• 주문가능금액: 예약금 0, 가능한 최대 수량\n"
            f"• 손절: -{stop_loss_pct:g}% ({stop_key})\n"
            f"• 익절: +{profit_pct:g}% (SETTING PROFIT_PCT)"
        )

        ORDER_RESULT_LOCAL.last_result = {}
        try:
            buy_ok = execute_buy(
                ticker, mode=mode, reserve_cash=0.0, is_manual=True, fast=False
            )
        except Exception as buy_error:
            buy_ok = False
            log_to_file(
                f"❌ [MANUAL BUY] {ticker} 실행 예외: "
                f"{type(buy_error).__name__}: {buy_error}"
            )

        order_result = dict(get_current_order_result())
        order_status = str(order_result.get("status") or "UNKNOWN").upper()
        order_no = str(order_result.get("order_no") or "").strip()
        requested_qty = float(order_result.get("requested_qty", 0) or 0)

        try:
            BALANCE_REFRESH_REQUESTED = True
            account_balance(mode=mode, force=True)
        except Exception as balance_error:
            log_to_file(f"⚠️ [MANUAL BUY] {ticker} 사후 잔고 갱신 실패: {balance_error}")

        post_cache = BALANCE_CACHE.get(mode, {}) or {}
        post_ts = float(post_cache.get("timestamp", 0) or 0)
        if post_ts > 0 and time.time() - post_ts <= 15.0:
            post_holdings = {
                str(key).upper().strip(): value
                for key, value in (post_cache.get("holdings") or {}).items()
                if isinstance(value, dict)
            }
            post_info = post_holdings.get(ticker) or {}
            post_qty = max(0.0, float(post_info.get("qty", 0) or 0))
            post_avg = max(0.0, float(post_info.get("avg_price", 0) or 0))
        else:
            post_qty = 0.0
            post_avg = 0.0

        if post_qty > pre_qty and post_avg > 0:
            target_price = post_avg * (1.0 + profit_pct / 100.0)
            stop_price = post_avg * (1.0 - stop_loss_pct / 100.0)
            positions[ticker] = {
                "ticker": ticker,
                "mode": mode,
                "status": "ACTIVE",
                "qty": post_qty,
                "avg_price": post_avg,
                "profit_pct": profit_pct,
                "stop_loss_pct": stop_loss_pct,
                "target_price": target_price,
                "stop_price": stop_price,
                "opened_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
                "pending_side": "",
                "pending_order_no": "",
                "last_attempt_ts": 0.0,
            }
            _manual_position_save_state(manual_state)
            MANUAL_PROTECTED_TICKERS.add(ticker)
            send_telegram_message(
                f"✅ [MANUAL BUY] {ticker} 매수·자동보호 등록 완료\n"
                f"• KIS 보유: {post_qty:g}주 | 평균단가: {post_avg:.2f}\n"
                f"• 손절 목표: {stop_price:.2f} (-{stop_loss_pct:g}%)\n"
                f"• 익절 목표: {target_price:.2f} (+{profit_pct:g}%)\n"
                "• AUTO OFF에서는 KIS 잔고/손절/익절 감시를 중단하고, AUTO ON 이후 다시 시작합니다.",
                apply_direction_light=False,
            )
            log_to_file(
                f"✅ [MANUAL BUY] {ticker} tracked | qty={post_qty:g} "
                f"avg={post_avg:.4f} stop={stop_price:.4f} target={target_price:.4f} "
                f"| execute_buy={bool(buy_ok)}"
            )
        elif order_no and order_status not in (
            "REJECTED", "FAILED", "NOT_SENT", "BLOCKED", "CANCELLED", "CANCELED"
        ):
            positions[ticker].update({
                "status": "BUY_PENDING",
                "pending_side": "BUY",
                "pending_order_no": order_no,
                "requested_qty": requested_qty,
                "pending_since_ts": time.time(),
            })
            _manual_position_save_state(manual_state)
            send_telegram_message(
                f"🟡 [MANUAL BUY] {ticker} 주문 접수 — 실제 체결 확인 대기\n"
                f"• 주문번호: {order_no} | 상태: {order_status}\n"
                "• 잔고 반영 후 자동 손절/익절 감시를 시작합니다. 중복 주문은 금지합니다."
            )
        else:
            positions.pop(ticker, None)
            _manual_position_save_state(manual_state)
            send_telegram_message(
                f"❌ [MANUAL BUY] {ticker} 매수 체결 확인 실패 | 상태={order_status}\n"
                "• 자동 손절/익절 감시는 등록하지 않았습니다."
            )
        return

    elif cmd in ["/exit", "/ex"]:
        # Bare /exit is status-only. State changes require explicit on/off.
        if len(parts) == 1:
            _exit_is_on = bool(LIVE_CONFIG.get("EXIT_CONTROL_ACTIVE", False))
            _exit_status_label = "🟢 ON" if _exit_is_on else "🔴 OFF"
            _exit_buy_label = "신규 자동매수 차단" if BUY_DISABLED else "신규 자동매수 허용"
            _exit_protection_label = "공통 계좌·손절·일일 위험관리만 적용"
            _exit_status_message = (
                f"📊 [EXIT STATUS] {_exit_status_label}\n"
                f"• 신규 매수: {_exit_buy_label}\n"
                f"• 청산 보호: {_exit_protection_label}\n"
                "• 상태 변경: /exit on 또는 /exit off"
            )
            log_to_file(
                f"ℹ️ [EXIT STATUS] {'ON' if _exit_is_on else 'OFF'} "
                f"| BUY_DISABLED={BUY_DISABLED}"
            )
            send_telegram_message(_exit_status_message)
            return

        _exit_action = parts[1].lower()
        if len(parts) > 2 or _exit_action not in ("on", "off"):
            send_telegram_message("❌ 사용법: /exit 는 상태 조회, /exit on 은 활성화, /exit off 는 비활성화")
            return

        if _exit_action == "on":
            LIVE_CONFIG["EXIT_CONTROL_ACTIVE"] = True
            BUY_DISABLED = True
    
            log_to_file(
                f"🟠 [ENGINE] /exit on | 신규 자동매수 차단 "
            )
            send_telegram_message(
                "🟠 [/exit ON] 신규 자동 매수가 차단되었습니다.\n"
                "• 공통 계좌·손절·위험관리 감시는 계속 작동합니다.\n"
                "<i>※ 기존 청산·손절 감시는 계속 작동합니다.</i>"
            )
        else:
            LIVE_CONFIG["EXIT_CONTROL_ACTIVE"] = False
            BUY_DISABLED = False
    
            log_to_file(
                "🔵 [ENGINE] /exit off | 신규 자동매수 허용"
            )
            send_telegram_message(
                "🔵 [/exit OFF] 신규 자동매수를 허용했습니다.\n"
                "• 신규 자동매수: 허용\n"
                "• 기존 기본 하드/소프트 스탑 감시는 계속 작동합니다."
            )

    elif cmd in ["/se", "/sell"]:
        # 수동 청산은 관망모드/자동매매 OFF에서도 항상 허용한다.
        _, _, holdings = account_balance(mode=mode, force=True)
        holdings = holdings or {}

        # /se 또는 /sell → 현재 시장모드의 보유 종목 전량 시장가 청산
        if len(parts) == 1:
            if not holdings:
                # /se stays scoped to the selected market. Read the other account
                # only to explain where an existing position is; never sell it here.
                other_mode = "USA" if mode == "KOR" else "KOR"
                other_holdings = {}
                other_verified = False
                current_cache = (BALANCE_CACHE or {}).get(mode) or {}
                try:
                    current_age = time.time() - float(current_cache.get("timestamp", 0) or 0)
                except (TypeError, ValueError, OverflowError):
                    current_age = float("inf")
                current_verified = bool(0.0 <= current_age <= 90.0)
                try:
                    _, _, fetched_other = account_balance(mode=other_mode, force=True)
                    other_holdings = fetched_other if isinstance(fetched_other, dict) else {}
                    other_cache = (BALANCE_CACHE or {}).get(other_mode) or {}
                    other_age = time.time() - float(other_cache.get("timestamp", 0) or 0)
                    other_verified = bool(0.0 <= other_age <= 90.0)
                except Exception:
                    other_holdings = {}
                    other_verified = False

                if not current_verified:
                    send_telegram_message(
                        f"⏳ [{mode}] KIS 잔고 조회가 확인되지 않았습니다.\n"
                        "• 보유 종목 없음으로 단정하지 않고 재조회합니다."
                    )
                elif other_holdings and other_verified:
                    other_summary = ", ".join(
                        f"{ticker} {float(data.get('qty', 0) or 0):g}주"
                        for ticker, data in other_holdings.items()
                        if isinstance(data, dict) and float(data.get("qty", 0) or 0) > 0
                    ) or "보유 내역 확인 중"
                    send_telegram_message(
                        f"⚪ [{mode}] 현재 시장에는 보유 종목이 없습니다.\n"
                        f"• 다른 시장 [{other_mode}] 보유: {other_summary}\n"
                        f"• {other_mode} 보유분을 매도하려면 /mode {other_mode.lower()} 후 /se 를 실행하세요.\n"
                        "• 이번 /se 명령은 현재 선택 시장만 대상으로 합니다."
                    )
                elif other_verified:
                    send_telegram_message(
                        f"⚪ [{mode}/{other_mode}] KIS 잔고 확인 결과 보유 종목이 없습니다."
                    )
                else:
                    send_telegram_message(
                        f"⚠️ [{mode}] 현재 시장 보유 종목은 없지만, "
                        f"다른 시장 [{other_mode}] 잔고는 아직 확인되지 않았습니다."
                    )
                return

            send_telegram_message(f"🚨 [{mode}] 보유 종목 전체 매도(전량 청산)를 시작합니다.")
            success_count = 0
            fail_count = 0

            for ticker, data in list(holdings.items()):
                raw_qty = float(data.get("qty", 0) or 0)
                sell_qty = int(raw_qty)

                if sell_qty <= 0:
                    continue

                # order_price=None → KIS 시장가 매도
                res = execute_order(
                    ticker,
                    "SELL",
                    sell_qty,
                    order_price=None,
                    is_manual=True,
                    mode=mode,
                )

                if res:
                    success_count += 1
                    MANUAL_PROTECTED_TICKERS.discard(ticker)
                    arm_reentry_wait(
                        mode,
                        blocked_direction=_confirmed_v3_direction(mode),
                        ticker=ticker,
                        reason="MANUAL_SELL",
                    )
                else:
                    fail_count += 1

            send_telegram_message(
                f"📋 [{mode}] 수동 전량 청산 결과\n"
                f"• 성공: {success_count}건\n"
                f"• 실패: {fail_count}건"
            )
            return

        # /se lev 가격 / /se inv 가격 → 해당 전략 종목 지정가 전량 매도
        if len(parts) != 3:
            send_telegram_message(
                "❌ 사용법: /se 또는 /sell\n"
                "• 전량 시장가 청산: /se\n"
                "• 지정가 전량 매도: /se lev 가격 또는 /se inv 가격"
            )
            return

        symbol_arg = parts[1].lower()
        if symbol_arg in ("lev", "leverage", "레버리지"):
            ticker = target_lev
            label = "레버리지"
        elif symbol_arg in ("inv", "inverse", "인버스"):
            ticker = target_inv
            label = "인버스"
        else:
            send_telegram_message("❌ 종목은 lev 또는 inv만 사용할 수 있습니다.")
            return

        position = holdings.get(ticker) or {}
        raw_qty = float(position.get("qty", 0) or 0)
        sell_qty = int(raw_qty)

        if sell_qty <= 0:
            send_telegram_message(f"⚠️ [{mode}] {ticker} 보유 수량이 없습니다.")
            return

        try:
            limit_price = float(str(parts[2]).replace(",", "").strip())
        except (TypeError, ValueError):
            send_telegram_message(f"❌ 지정가가 올바르지 않습니다: {parts[2]}")
            return

        if limit_price <= 0:
            send_telegram_message("❌ 지정가는 0보다 커야 합니다.")
            return

        limit_price = int(round(limit_price)) if mode == "KOR" else round(limit_price, 2)
        price_text = f"₩{limit_price:,.0f}" if mode == "KOR" else f"${limit_price:,.2f}"

        if ticker in MANUAL_PENDING_SELL_ORDERS:
            if not _cancel_pending_manual_sell(ticker, mode):
                return

        send_telegram_message(
            f"🎯 [{ticker}] {label} 지정가 전량 매도 주문\n"
            f"• 가격: {price_text}\n"
            f"• 수량: {sell_qty}주"
        )

        res = execute_order(
            ticker,
            "SELL",
            sell_qty,
            order_price=limit_price,
            is_manual=True,
            mode=mode,
        )

        order_result = get_current_order_result()
        order_status = str(order_result.get("status") or "").upper()

        if order_status == "PENDING" and order_result.get("order_no"):
            arm_reentry_wait(
                mode,
                blocked_direction=_confirmed_v3_direction(mode),
                ticker=ticker,
                reason="MANUAL_SELL_PENDING",
            )
            MANUAL_PENDING_SELL_ORDERS[ticker] = {
                "order_no": str(order_result.get("order_no") or ""),
                "order_orgno": str(order_result.get("order_orgno") or ""),
                "mode": mode,
                "qty": sell_qty,
                "price": float(limit_price),
                "ts": time.time(),
            }
            send_telegram_message(
                f"✅ [{ticker}] 지정가 매도 주문 접수됨 (미체결 대기)\n"
                f"• {price_text} × {sell_qty}주\n"
                f"• 주문번호: {order_result.get('order_no')}"
            )
        else:
            MANUAL_PENDING_SELL_ORDERS.pop(ticker, None)
            MANUAL_PROTECTED_TICKERS.discard(ticker)
            if res:
                arm_reentry_wait(
                    mode,
                    blocked_direction=_confirmed_v3_direction(mode),
                    ticker=ticker,
                    reason="MANUAL_SELL",
                )
            send_telegram_message(
                f"{'✅' if res else '❌'} [{ticker}] 지정가 매도 주문 "
                f"{'성공' if res else '실패'}\n"
                f"• {price_text} × {sell_qty}주"
            )

    # --------------------------------------------------------------------------
    # 🔄 스위칭: 전량 매도 후 lev/inv 매수 (/sw, /switch, /swich)
    # --------------------------------------------------------------------------
    elif cmd in ["/sw", "/switch", "/swich"]:
        _, _, holdings = account_balance(mode=mode, force=True)
        holdings = holdings or {}
        lev_qty = float((holdings.get(target_lev) or {}).get("qty", 0) or 0)
        inv_qty = float((holdings.get(target_inv) or {}).get("qty", 0) or 0)

        if len(parts) < 2:
            # /sw 만 치면 보유 포지션의 반대로 스위칭
            if inv_qty > 0 and lev_qty <= 0:
                buy_ticker, label = target_lev, "레버리지"
            elif lev_qty > 0 and inv_qty <= 0:
                buy_ticker, label = target_inv, "인버스"
            elif lev_qty > 0 and inv_qty > 0:
                send_telegram_message(
                    f"⚠️ [{mode}] 레버리지/인버스 둘 다 보유 중입니다.\n"
                    f"• {target_lev} {lev_qty}주 / {target_inv} {inv_qty}주\n"
                    f"/sw lev 또는 /sw inv 로 지정해 주세요."
                )
                return
            else:
                send_telegram_message(
                    f"⚠️ [{mode}] 전환할 보유 포지션이 없습니다.\n"
                    f"/sw lev 또는 /sw inv 로 신규 진입하세요."
                )
                return
        else:
            symbol_arg = parts[1].lower()
            if symbol_arg in ("lev", "leverage", "레버리지"):
                buy_ticker = target_lev
                label = "레버리지"
            elif symbol_arg in ("inv", "inverse", "인버스"):
                buy_ticker = target_inv
                label = "인버스"
            else:
                return

        run_switch(mode, buy_ticker, label, source="SWITCH")

    else:
        if cmd.startswith("/"):
            send_telegram_message(
                f"❌ 알 수 없는 명령어입니다: <code>{cmd}</code>\n\n"
                f"💡 사용 가능한 명령어를 확인하려면 /help을 입력하세요."
            )



# ====================


def install_telegram_commands(namespace):
    return {
        "handle_telegram_command": bind_server_function(handle_telegram_command, namespace),
        "resolve_telegram_command_market": resolve_telegram_command_market,
    }
