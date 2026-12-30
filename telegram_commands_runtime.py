"""Telegram command handler extracted from server.py; installed with server globals."""
from __future__ import annotations

from server_runtime_binding import bind_server_function

MARKET_SCOPED_TELEGRAM_COMMANDS = frozenset({
    "/b", "/bu", "/buy", "/se", "/sell", "/sw", "/switch", "/swich",
    "/range", "/rg",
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
    # /bu usa inv, /se kor, /sw usa lev, /rg usa <low> <high>.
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

    if cmd in {"/auto1", "/auto2"}:
        send_telegram_message("⚙️ AUTO 명령이 통합되었습니다. 이제 /auto on 또는 /auto off만 사용하세요.")
        log_to_file(f"⚠️ [TELEGRAM] 제거된 AUTO 별칭 거부: {cmd}")
        return

    if cmd == "/ai":
        if len(parts) != 1:
            send_telegram_message("사용법: /ai")
            return
        manual_runner = globals().get("_semiconductor_news_run_manual")
        if not callable(manual_runner):
            log_to_file("⚠️ [SOXX AI MANUAL] Gemini SOXX 상태 분석기가 설치되지 않았습니다.")
            return
        manual_runner()
        return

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

    # AUTO OFF blocks background reconciliation and range-guard controls.
    # /clearpending uses the server wrapper's narrow read-only KIS balance scope:
    # it requires explicit operator confirmation and never calls a broker order API.
    # Range management remains AUTO ON-only.
    if is_observation_mode() and (
        cmd in ("/range", "/rg") and len(parts) >= 3
    ):
        send_telegram_message(
            "🔒 AUTO OFF — 일반 KIS 계좌/거래 API가 차단되어 있습니다.\n"
            "• 자동 잔고조회·자동주문·자동 체결/미체결 대조·자동주문 취소는 중단되어 있습니다.\n"
            "• /clearpending usa confirm은 KIS 잔고 GET만 사용해 내부 오래된 대기기록을 정리할 수 있습니다.\n"
            "• 가격범위 자동청산은 /auto on 이후에만 사용할 수 있습니다."
        )
        log_to_file(f"⛔ [AUTO OFF COMMAND GATE] 일반 KIS 명령 미실행 | {cmd}")
        return

    # 11.12.19: Persist manual trading/control commands even when validation,
    # position checks, or execution gates prevent an actual broker order.
    _trade_audit_commands = {
        "/manual", "/man", "/b", "/buy", "/bu", "/sell", "/se", "/sw", "/switch", "/swich",
        "/auto", "/exit", "/range", "/rg",
        "/stop", "/start", "/mode", "/mo",
        "/bullish", "/bull", "/buillish", "/bearish", "/bear", "/be",
        "/reset", "/re",
    }
    _auto_toggle_command = (
        cmd == "/auto"
        and len(parts) >= 2
        and parts[1].lower() in ("on", "off", "true", "false", "1", "0", "auto", "자동", "관망")
    )
    if cmd in _trade_audit_commands and (cmd != "/auto" or _auto_toggle_command):
        _trade_command_time = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S")
        _trade_command_action = ""
        if cmd == "/auto":
            _auto_requested_on = parts[1].lower() in ("on", "true", "1", "auto", "자동")
            _trade_target = "AUTO / KIS GATE"
            _trade_command_action = (
                f"• 동작: {_trade_target} ON 요청"
                if _auto_requested_on
                else f"• 동작: {_trade_target} OFF 요청"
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
            f"🤖 SnowBall 텔레그램 명령어 전체 안내 ({VERSION})\n\n"
            "📊 상태 / 설정\n"
            "• /help : 이 명령어 안내\n"            "• /ai : 오늘 SOXX 시세·추세를 Gemini가 BULLISH/BEARISH/NEUTRAL 한 단어로 판정 (뉴스 검색 없음)\n"
            "• /status 또는 /st : 시스템 상태 조회\n"
            "• /balance 또는 /bal : AUTO OFF에서도 KIS 잔고 읽기 전용 조회 (주문 없음)\n"
            "• /sync, /sy, /sheet : Google Sheet 설정 동기화\n"
            "• /reset 또는 /re : 당일 리스크/셧다운/보호 상태 초기화 (주의: 리스크 제한 재설정)\n"
            "• /reset kor 또는 /re kor : KOR 신호·보호·타이밍 상태 초기화\n"
            "• /reset usa 또는 /re usa : USA 신호·레거시 추세엔진 후보 상태 초기화\n"
            "• /clearpending usa confirm : 증권사에 미체결 주문이 없음을 확인한 뒤 내부 USA SOXL SELL 대기만 초기화\n\n"
            "⚙️ 자동매매 / 엔진 제어\n"
            "• /auto : 단일 자동매매 스위치(현재 상태 조회)\n"
            "• /auto on : 시장별 자동매매 및 공통 KIS 자동주문 게이트 활성화\n"
            "• /auto off : 자동 KIS 잔고조회·자동주문·자동 체결대조 차단\n"
            "• USA 공식 방향: SOXL PATTERN DETECTION ENGINE; ETF 점수는 참고값\n"
            "• /auto1 및 /auto2 명령은 제거되었습니다.\n"
            "• /fast : 빠른 반대 방향 자동 스위칭 설정 조회\n"
            "• /fast on : FAST SWITCH 경고 시 자동 /sw 전환\n"
            "• /fast off : FAST SWITCH 자동 전환 해제, 경고만 표시\n"
            "• /stop : 엔진 전체 정지 (자동 매수·매도 중지)\n"
            "• /start : 엔진 재개, 신규 매수 허용 및 당일 셧다운 해제\n"
            "• /exit : EXIT 현재 ON/OFF 상태 조회 (상태 변경 없음)\n"
            "• /exit on : 신규 자동매수 차단 + 등록된 USA 가격 범위 청산 감시 시작\n"
            "• /exit off : 사용자 범위 감시 종료, 범위 초기화 및 신규 자동매수 허용\n"
            "• /range 하한 상한 또는 /rg 하한 상한 : 하한 이하/상한 이상에서 전략 보유 종목 전량 청산 (실행 중에만 유지)\n"
            "• AUTO에서는 /rg usa 하한 상한 또는 /rg kor 하한 상한으로 국가를 지정하세요.\n\n"
            "🌐 시장 모드\n"
            "• /mode 또는 /mo : 현재 모드/실제 적용 시장 조회\n"
            "• /mode kor 또는 /mo kor : KOR 모드 수동 지정\n"
            "• /mode usa 또는 /mo usa : USA 모드 수동 지정\n"
            "• /mode auto 또는 /mo auto : 수동 지정 해제, 시간 기준 AUTO 전환\n"
            "• /mode none 또는 /mo none : 시장 모드 NONE으로 지정\n"
            "• /mode wait 또는 /mo wait : NONE으로 지정 (WAIT 별칭)\n\n"
            "🧭 방향 기준 설정 (신호 기준만 변경, 주문하지 않음)\n"
            "• /bullish, /bull, /buillish : BULLISH 기준 설정\n"
            "• /bearish, /bear, /be : BEARISH 기준 설정\n"
            "※ /bu 는 매수 별칭입니다. 방향 기준 설정에는 /bull 또는 /bear 를 사용하세요.\n\n"
            "🧭 사용자 직접 주문 (AUTO OFF에서도 수동주문 가능)\n"
            "• KOR/USA 고정 모드: /bu inv, /bu lev, /se (국가를 생략하고 현재 시장 사용)\n"
            "• AUTO 모드: /bu usa inv, /bu kor lev, /se usa, /se kor (국가 필수)\n"
            "• /b, /buy : 고정 모드에서는 현재 방향으로 종목 선택; AUTO에서는 /b usa 또는 /b kor로 지정\n"
            "• AUTO OFF에서도 /b·/buy·/sell·/switch 직접 주문을 허용하며, 해당 주문의 잔고·주문·체결 확인만 임시 수행합니다.\n"
            "• /manual 설정은 자동매매 KIS 권한을 변경하지 않습니다.\n"
            "• 거래시간, 세션, 잔고, 중복진입, 주문 및 위험 검사는 수동주문에도 계속 적용됩니다.\n"
            "• /b 등록 포지션의 KIS 자동 손절/익절 감시는 AUTO ON 상태에서만 작동\n"
            "• /manual 또는 /man은 구버전 호환 상태 조회/설정이며 직접 주문 권한에 영향 없음\n\n"
            "💰 기존 수동 매도\n"
            "• /sell 또는 /se : 고정 KOR/USA 모드의 보유 종목 전량 시장가 청산\n"
            "• /sell lev 가격 또는 /se lev 가격 : 보유 레버리지 종목 지정가 전량 매도\n"
            "• /sell inv 가격 또는 /se inv 가격 : 보유 인버스 종목 지정가 전량 매도\n"
            "• AUTO에서는 /se usa 또는 /se kor, 지정가는 /se usa inv 가격처럼 국가를 먼저 입력하세요.\n"
            "• 지정가 매도 동일 종목의 대기주문 재입력 시 기존 대기주문 교체 처리\n\n"
            "🔄 포지션 전환\n"
            "• /sw, /switch, /swich : 고정 모드에서 단일 보유 포지션을 반대 방향으로 전환\n"
            "• /sw lev 또는 /switch lev : 전량 정리 후 레버리지 방향으로 전환/진입\n"
            "• /sw inv 또는 /switch inv : 전량 정리 후 인버스 방향으로 전환/진입\n"
            "• AUTO에서는 /sw usa inv 또는 /sw kor lev처럼 국가를 먼저 입력하세요.\n"
            "※ 레버리지와 인버스를 모두 보유한 경우 /sw lev 또는 /sw inv 로 대상을 지정하세요.\n\n"
            "📈 DAY / AFTER 연구\n"
            "• /daybt 또는 /afterbt : 애프터마켓 방향에 따른 다음 DAY SOXL/SOXS 매매 성과 비교\n"
            "• /daybt 0.5 : 애프터마켓 ±0.5% 이상일 때만 진입하는 기준으로 분석\n\n"
            "⚠️ 주의\n"
            "• /exit는 신규 자동매수를 차단합니다. /rg 범위가 저장되어 있으면 USA 전략 보유 종목의 가격이 범위 밖일 때 추가 청산합니다.\n"
            "• /rg 범위는 파일에 저장하지 않습니다. 서버 재시작 또는 /exit off 시 초기화되며, 미설정 시 기본 하드/소프트 스탑을 사용합니다.\n"
            "• /stop 은 엔진을 정지시킵니다. /start 는 엔진을 재개하고 당일 셧다운 상태도 해제합니다.\n"
            "• 수동 /buy, /sell, /sw 명령은 실제 주문을 발생시킬 수 있습니다. 주문 전 시장 모드와 종목을 확인하세요.\n"
        )
        send_telegram_message(msg)

    elif cmd in ("/daybt", "/afterbt"):
        if len(parts) >= 2:
            try:
                _daybt_threshold = max(0.0, min(5.0, float(parts[1].replace("%", ""))))
                _daybt_thresholds = (_daybt_threshold,)
            except (TypeError, ValueError):
                send_telegram_message("사용법: /daybt 또는 /daybt 0.5  (단위: %)")
                return
        else:
            _daybt_thresholds = (0.0, 0.2, 0.5, 1.0)
        _daybt_report = build_usa_after_to_day_backtest(_daybt_thresholds)
        log_to_file(
            f"📊 [AFTER→DAY BACKTEST] command={cmd} "
            f"| thresholds={_daybt_thresholds} | report_chars={len(_daybt_report)}"
        )
        send_telegram_message(_daybt_report)

    elif cmd in ("/bullish", "/bull", "/buillish", "/bearish", "/bear", "/be"):
        # Direction commands define the signal baseline only; they never place orders.
        manual_direction = (
            "BULLISH" if cmd in ("/bullish", "/bull", "/buillish") else "BEARISH"
        )
        manual_session_date = str(_session_date(mode) or "").strip()
        manual_now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
        manual_now_iso = manual_now_kst.isoformat()

        # Read the latest calculated completed-bar snapshot so the command baseline
        # starts from the current bar rather than replaying an already-processed bar.
        snapshots = LIVE_CONFIG.get("_QUANT_SNAPSHOT_BY_MODE") or {}
        manual_snapshot = snapshots.get(mode) if isinstance(snapshots, dict) else {}
        if not isinstance(manual_snapshot, dict):
            manual_snapshot = {}
        snapshot_session_date = str(
            manual_snapshot.get("EMA520_SESSION_DATE") or ""
        ).strip()
        snapshot_bar_key = str(
            manual_snapshot.get("EMA520_BAR_KEY") or ""
        ).strip()
        snapshot_close = None
        try:
            _snapshot_close_value = float(manual_snapshot.get("EMA520_CLOSE"))
            if pd.notna(_snapshot_close_value) and _snapshot_close_value > 0 and _snapshot_close_value < float("inf"):
                snapshot_close = _snapshot_close_value
        except (TypeError, ValueError):
            snapshot_close = None
        snapshot_is_current_session = bool(
            snapshot_session_date in ("", manual_session_date)
        )
        if not snapshot_is_current_session:
            snapshot_bar_key = ""
            snapshot_close = None

        ema_states = LIVE_CONFIG.setdefault("_EMA520_CROSS_STATE", {})
        if not isinstance(ema_states, dict):
            ema_states = {}
            LIVE_CONFIG["_EMA520_CROSS_STATE"] = ema_states
        ema_state = ema_states.get(mode)
        if not isinstance(ema_state, dict):
            ema_state = {}
        if str(ema_state.get("session_date") or "").strip() != manual_session_date:
            ema_state = {}

        manual_baseline_bar_key = snapshot_bar_key or str(
            ema_state.get("last_bar_key") or ""
        ).strip()
        ema_state.update({
            "session_date": manual_session_date,
            "direction": manual_direction,
            "pending_direction": "",
            "pending_count": 0,
            "pending_bar_key": "",
            "last_trigger": f"TELEGRAM_MANUAL_BASELINE_{manual_direction}",
            "last_bar_key": manual_baseline_bar_key,
            "last_signal_bar_key": manual_baseline_bar_key,
            "ema510_candidate_direction": "NEUTRAL",
            "ema510_candidate_age_bars": 0,
            "ema510_candidate_bar_key": "",
            "manual_baseline_direction": manual_direction,
            "manual_baseline_at": manual_now_iso,
            "manual_baseline_bar_key": manual_baseline_bar_key,
        })
        ema_state.pop("pending_required_count", None)
        ema_states[mode] = ema_state

        # Synchronize the authoritative direction and legacy-compatible state fields.
        LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = manual_direction
        LIVE_CONFIG["TREND_DIRECTION"] = manual_direction
        LIVE_CONFIG["PRICE_PATTERN_DIRECTION"] = manual_direction
        _manual_bos_states = LIVE_CONFIG.setdefault("_SWING_BOS_5M_ALERT_STATE", {})
        if not isinstance(_manual_bos_states, dict):
            _manual_bos_states = {}
        _manual_baseline_key = f"MANUAL_BASELINE:{mode}:{manual_now_iso}:{manual_direction}"
        _manual_bos_states[mode] = {
            "direction": manual_direction,
            "event_key": _manual_baseline_key,
            "bos_direction": manual_direction,
            "bos_event_key": _manual_baseline_key,
            "bos_last_confirmed_bar_key": "",
            "bos_last_confirmed_bar_close_key": "",
            "price_action_active": False,
            "price_action_event_key": "",
            "price_action_direction": "NEUTRAL",
            "price_action_bar_key": "",
            "price_action_confirm_bar_key": "",
        }
        LIVE_CONFIG["_SWING_BOS_5M_ALERT_STATE"] = _manual_bos_states
        LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = manual_direction
        LIVE_CONFIG["PENDING_SIGNAL"] = ""
        LIVE_CONFIG["PENDING_COUNT"] = 0
        LIVE_CONFIG["PENDING_BAR_KEY"] = ""
        LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = manual_direction

        # The first new reversal must be compared with the manual baseline, not stale
        # Telegram-deduplication state from the direction that existed before the command.
        timing_alerts = LIVE_CONFIG.setdefault("_LAST_TIMING_ALERT_DIRECTION", {})
        if not isinstance(timing_alerts, dict):
            timing_alerts = {}
            LIVE_CONFIG["_LAST_TIMING_ALERT_DIRECTION"] = timing_alerts
        timing_alerts[mode] = manual_direction

        if mode == "KOR":
            action_alerts = LIVE_CONFIG.setdefault("_LAST_KOR_ACTIONABLE_SIGNAL", {})
            if not isinstance(action_alerts, dict):
                action_alerts = {}
                LIVE_CONFIG["_LAST_KOR_ACTIONABLE_SIGNAL"] = action_alerts
            action_key = (
                f"KOR:{manual_now_kst.strftime('%Y-%m-%d')}:REGULAR"
            )
            action_alerts[action_key] = manual_direction
            LIVE_CONFIG.pop("_KOR_FINAL_DIRECTION_RECONCILIATION_LAST_KEY", None)

        # Rebase the KOR fixed-close change guard to the manual baseline's current
        # completed close, when available. Missing data is explicit and will be
        # initialized safely by the normal engine before allowing a reversal.
        anchors = LIVE_CONFIG.get("_CLOSE_CHANGE_ANCHOR_STATE")
        if not isinstance(anchors, dict):
            anchors = {}
        anchors = dict(anchors)
        anchors[mode] = {
            "price": snapshot_close,
            "bar_key": manual_baseline_bar_key,
            "direction": manual_direction,
            "session_date": manual_session_date,
        }
        LIVE_CONFIG["_CLOSE_CHANGE_ANCHOR_STATE"] = anchors

        # Persist the baseline under the actual resolved market key. The resolver
        # may use AUTO for the raw setting, so temporarily select the effective mode.
        _manual_original_mode = LIVE_CONFIG.get("CURRENT_MODE")
        try:
            LIVE_CONFIG["CURRENT_MODE"] = mode
            save_engine_state()
        except Exception as _manual_save_error:
            log_to_file(
                f"⚠️ [MANUAL DIRECTION BASELINE] 저장 실패 | {mode} {manual_direction} "
                f"| {type(_manual_save_error).__name__}: {_manual_save_error}"
            )
        finally:
            if _manual_original_mode not in ("KOR", "USA"):
                LIVE_CONFIG["CURRENT_MODE"] = _manual_original_mode

        log_to_file(
            f"🧭 [MANUAL DIRECTION BASELINE] mode={mode} direction={manual_direction} "
            f"| completed_bar={manual_baseline_bar_key or 'NA'} "
            f"| close={snapshot_close if snapshot_close is not None else 'NA'} "
            "| signal baseline only; no order submitted"
        )
        send_telegram_message(
            f"🧭 [수동 방향 기준 설정] {manual_direction}\n"
            f"• 적용 시장: {mode}\n"
            f"• 기준 방향과 EMA 내부 상태를 {manual_direction}으로 동기화했습니다.\n"
            "• 다음 새 완료봉부터 해당 방향을 기준으로 Quant가 반대 전환을 계산합니다.\n"
            "• 같은 방향 조건이면 그대로 유지하고, 반대 방향은 완료봉 확인 후 전환합니다.\n"
            "• 이 명령은 기준 방향 설정만 수행하며 실제 매수·매도 주문은 내지 않습니다."
        )

    elif cmd == "/fast":
        arg = parts[1].lower() if len(parts) >= 2 else ""
        if arg in ("on", "off"):
            enabled = arg == "on"
            LIVE_CONFIG["FAST_SWITCH_ENABLED"] = enabled
            state_text = "ON — 경고 발생 시 자동 스위칭" if enabled else "OFF — 경고만 표시"
            send_telegram_message(
                f"⚡ [FAST SWITCH] {state_text}\n"
                f"• 시장: {mode}\n"
                f"• 대상: {target_lev} ↔ {target_inv}"
            )
            log_to_file(f"⚡ [FAST SWITCH] {'ON' if enabled else 'OFF'} | mode={mode}")
        else:
            enabled = bool(LIVE_CONFIG.get("FAST_SWITCH_ENABLED", False))
            send_telegram_message(
                f"⚡ [FAST SWITCH] {'ON' if enabled else 'OFF'}\n"
                f"• /fast on : 경고 발생 시 자동 /sw 전환\n"
                f"• /fast off : 경고만 표시"
            )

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
        max_w = int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 6) or 6)
        whipsaw_pending = bool(LIVE_CONFIG.get("EMA520_WHIPSAW_LIQUIDATION_PENDING") or {})
        log_to_file("🔄 [RESET] 텔레그램 /reset — 양 시장 신호·당일 리스크·휩소 누적/중단 상태 초기화")
        send_telegram_message(
            "🔄 /reset 완료 — KOR·USA 전체 상태 초기화\n\n"
            "• 양 시장 방향/신호/보호 상태: 초기화\n"
            "• 당일 휩소 누적: 0 / " + str(max_w) + "\n"
            + ("• 미확인 청산 잔량이 있어 신규 BUY 잠금 유지\n" if whipsaw_pending
               else "• 휩소 당일 거래중단 잠금: 해제\n")
            + "• 당일 셧다운/연속손실/누적손실: 초기화\n"
            + "• 신규 자동진입: " + ("🔴 잔여 청산 확인 전까지 차단" if whipsaw_pending else "🟢 휩소 잠금 해제") + "\n"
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

    elif cmd == "/auto":
        # One explicit switch owns the shared KIS gate and USA STR+PROB orders.
        global OBSERVATION_MODE
        arg = parts[1].lower() if len(parts) >= 2 else ""
        target_label = "AUTO / KIS GATE"
        current_enabled = bool(LIVE_CONFIG.get("AUTO_ENABLED", False))
        effective_before = current_enabled

        def _auto_on_direction_light():
            direction_value = LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
            if direction_value is None or str(direction_value).strip() == "":
                direction_value = LIVE_CONFIG.get("TREND_DIRECTION")
            direction = str(direction_value or "UNKNOWN").upper().strip()
            return {
                "BULLISH": "🟢",
                "BEARISH": "🔴",
                "NEUTRAL": "🟡",
            }.get(direction, "⚪")

        def _auto_switches_status():
            enabled = bool(LIVE_CONFIG.get("AUTO_ENABLED", False))
            return (
                f"• AUTO / KIS 자동주문: {'🟢 ON' if enabled else '🔴 OFF'} "
                f"(명령: /auto on 또는 /auto off)\n"
                f"• 공통 KIS 자동 계좌·주문 게이트: {'🟢 ON' if enabled else '🔴 OFF'}"
            )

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
                    "[USA] 자동주문: KIS DAY/PREMARKET/REGULAR/AFTER 지원 세션에서 BUY/SELL 실행",
                    "[USA] 공식 방향: SOXL PATTERN DETECTION ENGINE; 등록 패턴 결과가 방향 결정",
                    "[USA] ETF 종합 점수는 참고값이며 공식 방향에 미반영",
                    "[USA] 신규 진입은 패턴 방향 확인 후 진입위험·세션·잔고·주문·위험 게이트 통과 필요",
                    "[USA] KIS DAY: KST 10:00 시작 (표준시/서머타임); 표준시 10:00~11:00도 주간주문 경로 사용",
                    "[USA] GAP: DST 09:00~10:00 및 주말·휴장일 자동주문 중단",
                    "[USA] 05:50~06:00 및 AFTER 종료 직전에도 지원 세션이면 BUY/SELL 모두 허용",
                    "[USA] 시간 기반 매도전용 구간 및 장마감 강제청산 없음 — 여러 거래일 포지션 보유 가능",
                ])
            if not selected:
                lines.append("⚠️ SETTING의 CURRENT_MODE 및 DUAL_MARKET_MONITOR_ENABLED를 확인하세요.")
            lines.extend([
                "[공통] /auto ON일 때만 자동 KIS 잔고조회·자동주문·자동 체결대조 허용",
                "[공통] /auto OFF이면 자동 KIS 게이트 차단; 시장 데이터 수집·분석·진단은 계속",
                "[공통] 기존 보유분은 AUTO ON 직후 최신 잔고와 대조하며, 방향이 일치하면 유지하고 반대면 3분간 유지 후 방향이 계속 반대일 때만 전환",
                "[공통] 모든 주문은 시장별 SETTING 허용 시간과 잔고·주문·위험관리 검증을 거쳐 실행",
            ])
            return "\n".join(lines)

        if arg in ("on", "true", "1", "auto", "자동"):
            next_enabled = True
            if not save_auto_mode_state(AUTO_MODE_STATE_PATH, True):
                send_telegram_message(
                    f"❌ {target_label} ON 저장 실패 — AUTO 상태와 공통 KIS 게이트를 변경하지 않았습니다."
                )
                return
            _switch_state_saved = True
            auto_on = next_enabled
            if effective_before and auto_on:
                LIVE_CONFIG["AUTO_ENABLED"] = next_enabled
                send_telegram_message(
                    f"⚙️ [{target_label}] ON — 전략 선택만 변경했습니다.\n"
                    + _auto_switches_status()
                    + "\n공통 KIS 게이트는 이미 ON이므로 계좌 재초기화나 180초 유예를 다시 시작하지 않습니다.",
                    apply_direction_light=False,
                )
                log_to_file(f"⚙️ [{target_label}] ON | shared KIS gate remains ON")
                return
            # Resolve the selected account markets before opening the KIS gate.
            # AUTO ON is fail-closed: every selected market must have a recent,
            # complete KIS snapshot before any order (manual or automatic) is allowed.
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
            except Exception as _auto_market_select_error:
                log_to_file(
                    f"⚠️ [/auto on] 계좌 대상 시장 선택 실패: "
                    f"{type(_auto_market_select_error).__name__}: {_auto_market_select_error}"
                )

            if not _auto_reconcile_modes:
                save_auto_mode_state(AUTO_MODE_STATE_PATH, False)
                send_telegram_message(
                    "🛑 [AUTO ON 거부] KIS 계좌를 확인할 시장이 선택되지 않았습니다.\n"
                    "• SETTING의 CURRENT_MODE / DUAL_MARKET_MONITOR_ENABLED를 확인하세요.\n"
                    "• AUTO 및 KIS 자동주문 게이트는 OFF로 유지했습니다."
                )
                return

            LIVE_CONFIG["AUTO_ON_ACCOUNT_SYNC_PENDING"] = True
            with ORDER_TRANSACTION_LOCK:
                with BALANCE_QUERY_LOCK:
                    with KIS_API_LOCK:
                        LIVE_CONFIG["AUTO_ENABLED"] = next_enabled
                        OBSERVATION_MODE = False
                        LIVE_CONFIG["OBSERVATION_MODE"] = False

            _auto_snapshot_failures = []
            _auto_snapshot_summary = []
            for _candidate in _auto_reconcile_modes:
                try:
                    # Always request the account when /auto on is issued.
                    # force=True still respects KIS rate-limit/backoff; if throttled,
                    # only a recent verified snapshot can satisfy the order gate.
                    account_balance(mode=_candidate, force=True)

                    if not account_snapshot_is_verified(_candidate, max_age_sec=90.0):
                        _cache = (BALANCE_CACHE or {}).get(_candidate) or {}
                        _age = (
                            max(0.0, time.time() - float(_cache.get("timestamp", 0.0) or 0.0))
                            if float(_cache.get("timestamp", 0.0) or 0.0) > 0.0
                            else None
                        )
                        _auto_snapshot_failures.append(
                            f"{_candidate}(KIS 미확인"
                            + (f", age={_age:.1f}s" if _age is not None else "")
                            + ")"
                        )
                        continue

                    _cache = (BALANCE_CACHE or {}).get(_candidate) or {}
                    _currency = "₩" if _candidate == "KOR" else "$"
                    _cash = float(_cache.get("cash", 0.0) or 0.0)
                    _total = float(_cache.get("total_eval", 0.0) or 0.0)
                    _holdings = _cache.get("holdings") or {}
                    _holding_parts = []
                    for _ticker, _info in sorted(_holdings.items()):
                        if not isinstance(_info, dict):
                            continue
                        try:
                            _qty = max(0.0, float(_info.get("qty", 0.0) or 0.0))
                            _avg = max(0.0, float(_info.get("avg_price", 0.0) or 0.0))
                        except (TypeError, ValueError, OverflowError):
                            continue
                        if _qty > 0.0:
                            _holding_parts.append(
                                f"{str(_ticker).upper()} {_qty:g}주"
                                + (f" @ {_currency}{_avg:,.2f}" if _avg > 0.0 else " (평단 미확인)")
                            )
                    _holding_text = ", ".join(_holding_parts) if _holding_parts else "보유주식 없음"
                    _snapshot_line = (
                        f"• [{_candidate}] 예수금={_currency}{_cash:,.2f} | "
                        f"총평가={_currency}{_total:,.2f} | 보유={_holding_text}"
                    )
                    _auto_snapshot_summary.append(_snapshot_line)
                    log_to_file(
                        f"✅ [/auto on] 계좌 스냅샷 보관 | {_candidate} "
                        f"| cash={_cash:.2f} | total_eval={_total:.2f} "
                        f"| holdings={_holding_text} | source=KIS"
                    )
                except Exception as _balance_error:
                    _auto_snapshot_failures.append(
                        f"{_candidate}({type(_balance_error).__name__}: {_balance_error})"
                    )

            if _auto_snapshot_failures:
                # Keep the entire shared gate OFF when even one selected account
                # cannot be verified. Never start with an empty/partial account.
                with ORDER_TRANSACTION_LOCK:
                    with BALANCE_QUERY_LOCK:
                        with KIS_API_LOCK:
                            LIVE_CONFIG["AUTO_ENABLED"] = False
                            OBSERVATION_MODE = True
                            LIVE_CONFIG["OBSERVATION_MODE"] = True
                            LIVE_CONFIG["AUTO_SWITCH_ARM_TS"] = 0
                            LIVE_CONFIG["AUTO_ON_ACCOUNT_SYNC_PENDING"] = False
                _saved_off = save_auto_mode_state(AUTO_MODE_STATE_PATH, False)
                log_to_file(
                    "🛑 [/auto on] 계좌 스냅샷 검증 실패 — AUTO/KIS 게이트 OFF 유지 "
                    f"| markets={','.join(_auto_snapshot_failures)}"
                )
                send_telegram_message(
                    "🛑 [AUTO ON 거부] KIS 계좌 스냅샷을 완전하게 확인하지 못했습니다.\n"
                    + "• 확인 실패: " + ", ".join(_auto_snapshot_failures) + "\n"
                    + "• 현금·보유주식 중 일부만 확인된 상태로 매매를 시작하지 않았습니다.\n"
                    + "• AUTO / KIS 자동주문 게이트: 🔴 OFF\n"
                    + (
                        "• OFF 상태 저장 완료"
                        if _saved_off else
                        "• ⚠️ OFF 저장 실패 — 현재 프로세스에서는 OFF이며 저장 파일을 확인해야 합니다."
                    )
                    + "\n잔고 API 제한이 풀린 뒤 /auto on을 다시 실행하세요."
                )
                return

            # Orders (including explicit manual Telegram orders) remain blocked
            # until every selected market has an accepted snapshot.
            LIVE_CONFIG["AUTO_ON_ACCOUNT_SYNC_PENDING"] = False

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
                    "| 모든 보유주식은 계좌 원장에 보관하고 전략 ETF만 전략 포지션으로 대조"
                )

            # If emergency liquidation left strategy shares behind, permit SELL/stop
            # protection but keep automated BUYs blocked until a fresh balance is flat.
            _whipsaw_pending_map = LIVE_CONFIG.get("EMA520_WHIPSAW_LIQUIDATION_PENDING") or {}
            if not isinstance(_whipsaw_pending_map, dict):
                _whipsaw_pending_map = {}
            _whipsaw_pending_mode = (
                CURRENT_MODE if CURRENT_MODE in _whipsaw_pending_map
                else next(iter(_whipsaw_pending_map), "")
            )
            _whipsaw_pending = _whipsaw_pending_map.get(_whipsaw_pending_mode) if _whipsaw_pending_mode else None
            if _whipsaw_pending:
                _whipsaw_pending_mode = str(
                    (_whipsaw_pending or {}).get("mode") or _whipsaw_pending_mode
                ).upper()

            _whipsaw_block_remaining = False
            _whipsaw_remaining_lines = []
            if _whipsaw_pending and _whipsaw_pending_mode in ("KOR", "USA"):
                _pending_holdings, _pending_balance_fresh, _pending_balance_ts = _ema_whipsaw_refresh_holdings(
                    _whipsaw_pending_mode
                )
                if _pending_balance_fresh:
                    _pending_strategy_tickers = _ema_whipsaw_strategy_tickers(_whipsaw_pending_mode)
                    _pending_remaining = {}
                    for _pending_ticker in _pending_strategy_tickers:
                        try:
                            _pending_qty = int(float(((_pending_holdings.get(_pending_ticker) or {}).get("qty", 0)) or 0))
                        except (TypeError, ValueError, OverflowError):
                            _pending_qty = 0
                        if _pending_qty > 0:
                            _pending_remaining[_pending_ticker] = _pending_qty
                    if _pending_remaining:
                        _whipsaw_block_remaining = True
                        _whipsaw_pending_map[_whipsaw_pending_mode] = {
                            "mode": _whipsaw_pending_mode,
                            "tickers": {
                                _tk: {"qty": _qty, "verified": True}
                                for _tk, _qty in _pending_remaining.items()
                            },
                            "updated_at": time.time(),
                        }
                        _whipsaw_remaining_lines = [
                            f"• 잔여 보유: {_tk} {_qty}주"
                            for _tk, _qty in _pending_remaining.items()
                        ]
                    else:
                        _whipsaw_pending_map.pop(_whipsaw_pending_mode, None)
                else:
                    _whipsaw_block_remaining = True
                    _whipsaw_remaining_lines = [
                        "• 잔고 재확인 실패: 잔여 수량 확인 전 신규매수를 차단합니다."
                    ]
                LIVE_CONFIG["EMA520_WHIPSAW_LIQUIDATION_PENDING"] = _whipsaw_pending_map

            _whipsaw_guard_states = LIVE_CONFIG.get("_EMA520_WHIPSAW_GUARD_STATE") or {}
            if not isinstance(_whipsaw_guard_states, dict):
                _whipsaw_guard_states = {}
                LIVE_CONFIG["_EMA520_WHIPSAW_GUARD_STATE"] = _whipsaw_guard_states
            _active_whipsaw_state = _whipsaw_guard_states.get(mode) or {}
            _active_whipsaw_same_date = (
                str(_active_whipsaw_state.get("session_date") or "") == str(_session_date(mode) or "")
            )
            _active_whipsaw_daily_shutdown = bool(
                _active_whipsaw_same_date and _active_whipsaw_state.get("shutdown", False)
            )
            _whipsaw_block_remaining = bool(
                _whipsaw_pending_map or _active_whipsaw_daily_shutdown
            )
            LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK"] = _whipsaw_block_remaining
            if _whipsaw_block_remaining:
                LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK_REASON"] = (
                    "EMA520_WHIPSAW_LIQUIDATION_PENDING"
                    if _whipsaw_pending_map else "EMA520_WHIPSAW_DAILY_LIMIT"
                )
            else:
                LIVE_CONFIG.pop("EMA520_WHIPSAW_BUY_BLOCK_REASON", None)
            _daily_whipsaw_count = int(_active_whipsaw_state.get("daily_whipsaw_count", 0) or 0)
            _daily_whipsaw_limit = int(
                LIVE_CONFIG.get("MAX_DAILY_TRADES", 6) or 6
            )
            log_to_file(
                "🟢 [/auto on] 사용자 수동 AUTO 재가동 — "
                + (
                    f"당일 휩소 한도 도달({_daily_whipsaw_count}/{_daily_whipsaw_limit}), "
                    "신규 자동진입은 /reset 전까지 계속 차단"
                    if _active_whipsaw_daily_shutdown
                    else (
                        "잔여 포지션 확인 전까지 신규 BUY 잠금 유지, 자동 SELL/손절 허용"
                        if _whipsaw_pending_map
                        else f"당일 휩소 누적 유지({_daily_whipsaw_count}/{_daily_whipsaw_limit})"
                    )
                )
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
            _auto_on_lock_notice = (
                "⚠️ 휩소 청산 잔량 또는 잔고 미확인으로 신규 자동매수 잠금 유지\n"
                + ("\n".join(_whipsaw_remaining_lines) + "\n" if _whipsaw_remaining_lines else "")
                + "기존 포지션 자동 SELL/손절은 계속 허용됩니다.\n"
                if _whipsaw_block_remaining else ""
            )
            auto_header = (
                f"🤖{_auto_on_direction_light()} 자동매매: ON"
                if auto_on else f"{_auto_on_direction_light()} 자동매매: OFF"
            )
            send_telegram_message(
                auto_header + "\n"
                + _auto_on_lock_notice
                + _auto_on_market_notice(_auto_selected_modes)
                + "\n\n📚 [KIS 임시 계좌 원장 — 전체 보유주식 기억]"
                + "\n" + "\n".join(_auto_snapshot_summary),
                apply_direction_light=False,
            )

        elif arg in ("off", "false", "0", "관망"):
            next_enabled = False
            _switch_state_saved = save_auto_mode_state(AUTO_MODE_STATE_PATH, False)
            # OFF applies in-memory even if writing the snapshot fails.
            LIVE_CONFIG["AUTO_ENABLED"] = False
            auto_on = False
            clearer = globals().get("_market_regime_usa_clear_strategy_pending")
            if current_enabled and callable(clearer):
                clearer("STR")
            # Wait for any in-flight order, balance query, and KIS request to
            # finish. Once this block completes, no /trading/ API can be sent.
            with ORDER_TRANSACTION_LOCK:
                with BALANCE_QUERY_LOCK:
                    with KIS_API_LOCK:
                        _auto_off_saved = _switch_state_saved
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
            send_telegram_message(
                "⚙️ [AUTO / KIS GATE]\n"
                + _auto_switches_status()
                + "\n사용법: /auto on 또는 /auto off",
                apply_direction_light=False,
            )
    elif cmd in ["/bal", "/balance"]:
        # Read-only KIS account diagnostic; scoped access does not authorize orders.
        try:
            k_tot, k_cash, k_hold, u_tot, u_cash, u_hold = account_balance(
                mode="ALL", force=True
            )
        except Exception as balance_error:
            log_to_file(
                f"❌ [READ-ONLY BALANCE] 계좌 조회 예외: "
                f"{type(balance_error).__name__}: {balance_error}"
            )
            send_telegram_message(
                "❌ [읽기 전용 잔고 조회] KIS 조회 예외가 발생했습니다.\n"
                f"• 사유: {type(balance_error).__name__}: {balance_error}\n"
                "• AUTO는 OFF 상태이며 주문은 요청하지 않았습니다."
            )
            return

        def _readonly_balance_market_lines(market, total, cash, holdings, currency):
            cache = (BALANCE_CACHE or {}).get(market, {}) or {}
            try:
                updated_at = float(cache.get("timestamp", 0.0) or 0.0)
                age = max(0.0, time.time() - updated_at) if updated_at > 0 else None
            except (TypeError, ValueError, OverflowError):
                updated_at, age = 0.0, None
            if age is None:
                freshness = "KIS 스냅샷 확인 안 됨"
            elif age <= 120:
                freshness = f"KIS 조회 확인 ({age:.0f}초 전)"
            else:
                freshness = f"오래된 캐시 ({age:.0f}초 전) — 현재 잔고 확인 불가"
            lines = [
                f"[{market}] {freshness}",
                f"• 총 평가금: {currency}{float(total or 0):,.2f} | 예수금: {currency}{float(cash or 0):,.2f}",
            ]
            if age is None or age > 120:
                lines.append("• 보유종목: 신선한 잔고 스냅샷이 없어 확정 표시하지 않음")
            elif holdings:
                has_restricted_qty = False
                for ticker, item in sorted(holdings.items()):
                    item = item if isinstance(item, dict) else {}
                    qty = max(0, int(float(item.get("qty", 0) or 0)))
                    avg = float(item.get("avg_price", 0) or 0)
                    if market != "USA":
                        lines.append(
                            f"• 보유: {ticker} {qty}주 "
                            f"(평단 {currency}{avg:,.2f})"
                        )
                        continue
                    orderable_value = item.get("orderable_qty")
                    if orderable_value is None:
                        quantity_text = f"잔고 {qty}주 | 주문가능수량 미확인"
                    else:
                        orderable_qty = max(0, int(float(orderable_value or 0)))
                        restricted_qty = max(0, qty - orderable_qty)
                        quantity_text = (
                            f"잔고 {qty}주 | 주문가능 {orderable_qty}주"
                        )
                        if restricted_qty > 0:
                            quantity_text += f" | 주문제한 {restricted_qty}주"
                            has_restricted_qty = True
                        elif orderable_qty > qty:
                            quantity_text += " | 수량 응답 불일치"
                    lines.append(
                        f"• 보유: {ticker} {quantity_text} "
                        f"(평단 {currency}{avg:,.2f})"
                    )
                if has_restricted_qty:
                    lines.append(
                        "※ 주문제한은 KIS 잔고와 주문가능수량의 차이입니다. "
                        "특정 미체결 매도주문 수량이라고 단정하지 않습니다."
                    )
            else:
                lines.append("• 보유종목: 없음 (KIS 조회 확인)")
            return lines

        balance_lines = [
            "🔎 [KIS 잔고 읽기 전용 확인]",
            "• AUTO: OFF — 계좌 조회만 수행, 주문 요청 없음.",
        ]
        balance_lines.extend(
            _readonly_balance_market_lines("KOR", k_tot, k_cash, k_hold, "₩")
        )
        balance_lines.extend(
            _readonly_balance_market_lines("USA", u_tot, u_cash, u_hold, "USD ")
        )
        send_telegram_message("\n".join(balance_lines))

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
        elif bool(LIVE_CONFIG.get("EMA520_WHIPSAW_BUY_BLOCK", False)):
            buy_status_str = (
                "🟠 휩소 보호: 신규 자동매수 및 일반 KIS 접근 차단 (AUTO OFF, 수동주문 가능)"
                if is_observation_mode()
                else "🟠 휩소 보호: 신규매수 차단 / 자동 매도·손절 허용"
            )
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
            usa_stop_value = LIVE_CONFIG.get("HARD_STOP_PERCENT_USA", 3.0)
            if usa_stop_value is None or str(usa_stop_value).strip() == "":
                usa_stop_value = 3.0
            usa_stop_pct = abs(float(usa_stop_value))
            usa_stop_label = f"-{usa_stop_pct:g}%" if usa_stop_pct > 0.0 else "비활성화"
            lines = [
                f"🧭 [MANUAL LEGACY SETTING] {'ON' if manual_enabled else 'OFF'} | 직접 주문 허가와 무관",
                "• /b, /bu, /buy 직접 매수: 별도 ON/OFF 없이 명령 입력 시 처리",
                f"• 기존 포지션 손절/익절 감시: {'감시 중' if tracked else '감시 포지션 없음'}",
                f"• PROFIT_PCT: {float(LIVE_CONFIG.get('PROFIT_PCT', 0.0) or 0.0):g}%",
                f"• 미국 손절 기본값: {usa_stop_label}",
            ]
            for tracked_ticker, tracked_position in tracked.items():
                if isinstance(tracked_position, dict):
                    tracked_stop_pct = abs(float(tracked_position.get("stop_loss_pct", 0) or 0))
                    tracked_stop_label = (
                        f"-{tracked_stop_pct:g}%" if tracked_stop_pct > 0.0 else "비활성화"
                    )
                    lines.append(
                        f"• {tracked_ticker}: {float(tracked_position.get('qty', 0) or 0):g}주 "
                        f"| 손절 {tracked_stop_label} "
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
            # Bare /b follows the currently published final direction.
            # An explicit NEUTRAL is authoritative and must not fall through to a stale trend.
            direction_value = LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
            if direction_value is None or str(direction_value).strip() == "":
                direction_value = LIVE_CONFIG.get("TREND_DIRECTION")
            current_direction = str(direction_value or "NEUTRAL").upper().strip()
            if current_direction == "BULLISH":
                manual_side = "lev"
            elif current_direction == "BEARISH":
                manual_side = "inv"
            else:
                send_telegram_message(
                    "🛑 [MANUAL BUY] 현재 최종 방향이 확정되지 않아 /b 자동 선택을 중단했습니다.\n"
                    f"• 현재 최종 방향: {current_direction or 'NEUTRAL'}\n"
                    "• 방향 확정 후 /b를 다시 입력하거나, 의도한 경우 /b lev 또는 /b inv를 명시하세요."
                )
                return
            selection_reason = f"현재 최종 방향 {current_direction} → {manual_side.upper()}"
        elif len(parts) == 2 and parts[1].lower() in ("lev", "inv"):
            manual_side = parts[1].lower()
        else:
            send_telegram_message("❌ 사용법: /b (현재 방향 자동 선택), /b lev 또는 /b inv")
            return

        profit_pct = float(LIVE_CONFIG.get("PROFIT_PCT", 0.0) or 0.0)
        stop_key = "HARD_STOP_PERCENT_USA" if mode == "USA" else "HARD_STOP_PERCENT"
        stop_default = 3.0 if mode == "USA" else 1.50
        stop_loss_value = LIVE_CONFIG.get(stop_key, stop_default)
        if stop_loss_value is None or str(stop_loss_value).strip() == "":
            stop_loss_value = stop_default
        if mode != "USA" and float(stop_loss_value) == 0.0:
            stop_loss_value = stop_default
        stop_loss_pct = abs(float(stop_loss_value))
        stop_loss_label = f"-{stop_loss_pct:g}%" if stop_loss_pct > 0.0 else "비활성화"
        if not (math.isfinite(profit_pct) and 0.1 <= profit_pct <= 100.0):
            send_telegram_message(
                "🛑 [MANUAL BUY] Google Sheets SETTING에 PROFIT_PCT를 설정하세요.\n"
                "• 허용 범위: 0.1~100 (%)\n"
                "• 값이 없으면 자동 익절 기준이 없어 매수하지 않습니다."
            )
            return
        stop_loss_valid = (
            stop_loss_pct == 0.0 or 0.1 <= stop_loss_pct <= 50.0
        ) if mode == "USA" else 0.1 <= stop_loss_pct <= 50.0
        if not (math.isfinite(stop_loss_pct) and stop_loss_valid):
            stop_range = "0(비활성화) 또는 0.1~50" if mode == "USA" else "0.1~50"
            send_telegram_message(
                f"🛑 [MANUAL BUY] {stop_key} 손절 값이 유효하지 않습니다. ({stop_range} 필요)"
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

        pre_cache_before = BALANCE_CACHE.get(mode, {}) or {}
        pre_ts_before = float(pre_cache_before.get("timestamp", 0) or 0)
        last_sell_times = LIVE_CONFIG.get("_LAST_SELL_FILL_TS") or {}
        try:
            last_sell_ts = float(last_sell_times.get(mode, 0.0) or 0.0)
        except (AttributeError, TypeError, ValueError, OverflowError):
            last_sell_ts = 0.0
        if (
            pre_ts_before <= last_sell_ts
            or pre_ts_before <= 0
            or time.time() - pre_ts_before > 15.0
        ):
            send_telegram_message(
                f"⏳ [{ticker}] 매수 전 최신 KIS 잔고 확인 중\n"
                "• 직전 매도 체결 이후 신규 잔고 응답을 기다립니다.\n"
                "• 잔고 조회 제한에 걸린 이전 캐시로는 매수하지 않습니다."
            )

        try:
            balance_check = _wait_for_fresh_account_balance(
                mode,
                timeout_sec=float(
                    LIVE_CONFIG.get("MANUAL_BUY_BALANCE_WAIT_SEC", 90.0) or 90.0
                ),
                max_age_sec=15.0,
                poll_interval_sec=0.5,
            )
        except Exception as balance_error:
            balance_check = {
                "ok": False,
                "reason": f"{type(balance_error).__name__}: {balance_error}",
            }

        if not balance_check.get("ok"):
            send_telegram_message(
                f"🛑 [{ticker}] 최신 잔고 확인 실패 — 매수 주문을 보내지 않았습니다.\n"
                f"• 사유: {balance_check.get('reason') or 'KIS 신규 잔고 응답 시간 초과'}\n"
                "• 계좌 잔고가 확인된 뒤 다시 시도해 주세요."
            )
            return

        pre_cache = BALANCE_CACHE.get(mode, {}) or {}
        pre_ts = float(pre_cache.get("timestamp", 0) or 0)
        if pre_ts <= 0 or time.time() - pre_ts > 15.0:
            send_telegram_message(
                f"🛑 [{ticker}] 최신 잔고가 다시 오래되어 매수하지 않았습니다."
            )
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
            f"• 손절: {stop_loss_label} ({stop_key})\n"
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
            stop_price = (
                post_avg * (1.0 - stop_loss_pct / 100.0)
                if stop_loss_pct > 0.0 else None
            )
            stop_price_text = (
                f"{stop_price:.2f} ({stop_loss_label})"
                if stop_price is not None else "비활성화"
            )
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
                f"• 손절 목표: {stop_price_text}\n"
                f"• 익절 목표: {target_price:.2f} (+{profit_pct:g}%)\n"
                "• AUTO OFF에서는 KIS 잔고/손절/익절 감시를 중단하고, AUTO ON 이후 다시 시작합니다.",
                apply_direction_light=False,
            )
            log_to_file(
                f"✅ [MANUAL BUY] {ticker} tracked | qty={post_qty:g} "
                f"avg={post_avg:.4f} stop={stop_price_text} target={target_price:.4f} "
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

    elif cmd in ["/range", "/rg"]:
        # /rg 설정은 보존하되, 계좌조회와 매도 감시는 /auto on 상태에서만 수행한다.
        if len(parts) == 1:
            _rg_state = _range_guard_get_state()
            _rg_active = bool(_rg_state.get("active", False))
            _rg_tickers = list(_rg_state.get("tickers") or [])
            _rg_low = _rg_state.get("low")
            _rg_high = _rg_state.get("high")
            _rg_status_lines = [
                f"📏 [USA RANGE GUARD] {'🟢 감시 중' if _rg_active else '🔴 OFF'}",
            ]
            if _rg_active:
                _rg_status_lines.extend([
                    f"• 청산 조건: 현재가 < ${float(_rg_low):g} 또는 현재가 > ${float(_rg_high):g}",
                    "• KIS 계좌/매도 감시는 /auto on 상태에서만 수행",
                    f"• 감시 종목: {', '.join(_rg_tickers) if _rg_tickers else '없음'}",
                    f"• 미확인 매도 주문: {', '.join((_rg_state.get('pending_orders') or {}).keys()) or '없음'}",
                ])
            else:
                _rg_status_lines.append("• 시작: /rg 하한 상한 (예: /rg 25 45)")
            _rg_status_lines.append("• 중지: /rg off")
            send_telegram_message("\n".join(_rg_status_lines))
            return

        if len(parts) == 2 and parts[1].lower() == "off":
            _rg_state = _range_guard_get_state()
            with RANGE_GUARD_STATE_LOCK:
                _rg_state["active"] = False
                _rg_state["tickers"] = list((_rg_state.get("pending_orders") or {}).keys())
                _rg_state["retry_after"] = {}
                _range_guard_save_state(_rg_state)
            RANGE_GUARD_PENDING_TICKERS.clear()
            RANGE_GUARD_PENDING_TICKERS.update(
                str(ticker).upper().strip()
                for ticker in (_rg_state.get("pending_orders") or {})
            )
            send_telegram_message(
                "🔴 [USA RANGE GUARD] 신규 가격 감시를 중지했습니다.\n"
                "• /auto 설정은 변경하지 않았습니다.\n"
                "• AUTO OFF에서는 KIS 미체결 조회/잔고 대조가 중단되며, AUTO ON 이후 재개됩니다."
            )
            return

        if len(parts) != 3:
            send_telegram_message("❌ 사용법: /rg 하한 상한 또는 /rg off (예: /rg 25 45)")
            return

        try:
            _range_min_new = float(parts[1].replace(",", ""))
            _range_max_new = float(parts[2].replace(",", ""))
        except (TypeError, ValueError, OverflowError):
            send_telegram_message("❌ 가격 범위는 숫자로 입력하세요. 예: /rg 25 45")
            return

        if not (
            _range_min_new > 0
            and _range_max_new > _range_min_new
            and _range_min_new != float("inf")
            and _range_max_new != float("inf")
        ):
            send_telegram_message("❌ 잘못된 범위입니다. 0보다 큰 하한과 그보다 큰 상한을 입력하세요.")
            return

        _old_rg_state = _range_guard_get_state()
        if (_old_rg_state.get("pending_orders") or {}):
            _pending_rg_names = ", ".join((_old_rg_state.get("pending_orders") or {}).keys())
            send_telegram_message(
                "🟡 [USA RANGE GUARD] 기존 청산 주문의 체결 확인이 진행 중입니다.\n"
                f"• 확인 대상: {_pending_rg_names}\n"
                "• 주문 상태 확인 전 새 범위로 덮어쓰지 않았습니다."
            )
            return

        try:
            _usa_total, _usa_cash, _usa_holdings = account_balance(mode="USA", force=True)
        except Exception as _rg_balance_error:
            log_to_file(
                f"❌ [USA RANGE GUARD] 계좌 잔고 조회 실패: "
                f"{type(_rg_balance_error).__name__}: {_rg_balance_error}"
            )
            send_telegram_message("❌ [USA RANGE GUARD] 미국 계좌 잔고를 조회하지 못해 감시를 시작하지 않았습니다.")
            return

        _rg_cache = BALANCE_CACHE.get("USA", {}) or {}
        _rg_cache_ts = float(_rg_cache.get("timestamp", 0) or 0)
        _rg_cache_age = max(0.0, time.time() - _rg_cache_ts) if _rg_cache_ts > 0 else float("inf")
        if _rg_cache_age > 45.0:
            send_telegram_message(
                f"❌ [USA RANGE GUARD] 잔고 스냅샷이 오래되어 감시를 시작하지 않았습니다.\n"
                f"• 잔고 갱신 경과: {_rg_cache_age:.1f}초"
            )
            return

        _rg_norm_holdings = {
            str(_ticker).upper().strip(): _info
            for _ticker, _info in (_usa_holdings or {}).items()
            if isinstance(_info, dict)
        }
        _rg_tickers = []
        _rg_exchange_map = {}
        _rg_display_lines = []
        for _ticker, _info in sorted(_rg_norm_holdings.items()):
            try:
                _qty = max(0.0, float(_info.get("qty", 0) or 0))
                _avg = max(0.0, float(_info.get("avg_price", 0) or 0))
                _balance_price = max(0.0, float(_info.get("current_price", 0) or 0))
            except (TypeError, ValueError, OverflowError):
                continue
            if _qty <= 0:
                continue
            _exchange = str(_info.get("exchange") or _usa_exchange_for_ticker(_ticker)).upper()
            _rg_tickers.append(_ticker)
            _rg_exchange_map[_ticker] = _exchange
            try:
                _bid, _ask = fetch_usa_bid_ask(_ticker)
                _display_price = _bid if _bid > 0 else _balance_price
            except Exception:
                _display_price = _balance_price
            _price_display = f"${_display_price:,.2f}" if _display_price > 0 else "실시간 시세 대기"
            _avg_display = f"${_avg:,.2f}" if _avg > 0 else "평단 미확인"
            _rg_display_lines.append(
                f"• {_ticker}: {_qty:g}주 | 평단 {_avg_display} | 현재가 {_price_display}"
            )

        if not _rg_tickers:
            send_telegram_message(
                "⚠️ [USA RANGE GUARD] 현재 미국 계좌에 감시할 보유 종목이 없습니다.\n"
                "• 범위는 저장하지 않았고 자동 감시도 시작하지 않았습니다."
            )
            return

        LIVE_CONFIG["_USA_TICKER_EXCHANGE_MAP"] = dict(_rg_exchange_map)
        _rg_new_state = {
            "version": 1,
            "active": True,
            "mode": "USA",
            "low": _range_min_new,
            "high": _range_max_new,
            "tickers": list(_rg_tickers),
            "exchanges": dict(_rg_exchange_map),
            "pending_orders": {},
            "retry_after": {},
            "activated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        }
        with RANGE_GUARD_STATE_LOCK:
            LIVE_CONFIG["_RANGE_GUARD_STATE"] = _rg_new_state
            _range_guard_save_state(_rg_new_state)
        RANGE_GUARD_PENDING_TICKERS.clear()

        send_telegram_message(
            f"🟢 [USA RANGE GUARD] 감시 시작\n"
            f"• 하한: ${_range_min_new:,.2f} 미만 → 해당 종목 전량 매도\n"
            f"• 상한: ${_range_max_new:,.2f} 초과 → 해당 종목 전량 매도\n"
            "• 계좌조회와 자동매도는 /auto on 상태에서만 작동합니다.\n"
            "• 현재 미국 계좌 보유 종목:"
            + ("\n" + "\n".join(_rg_display_lines) if _rg_display_lines else "")
        )
        log_to_file(
            f"🟢 [USA RANGE GUARD] started | low={_range_min_new:.4f} "
            f"high={_range_max_new:.4f} tickers={','.join(_rg_tickers)} "
            f"| AUTO_OFF={is_observation_mode()} EXIT_ON={bool(LIVE_CONFIG.get('EXIT_CONTROL_ACTIVE', False))}"
        )

    elif cmd in ["/exit", "/ex"]:
        # Bare /exit is status-only. State changes require explicit on/off.
        if len(parts) == 1:
            _exit_is_on = bool(LIVE_CONFIG.get("EXIT_CONTROL_ACTIVE", False))
            _exit_range_exists = (
                bool(LIVE_CONFIG.get("EXIT_RANGE_HISTORY", False))
                and LIVE_CONFIG.get("EXIT_RANGE_MIN") is not None
                and LIVE_CONFIG.get("EXIT_RANGE_MAX") is not None
            )
            _exit_status_label = "🟢 ON" if _exit_is_on else "🔴 OFF"
            _exit_buy_label = "신규 자동매수 차단" if BUY_DISABLED else "신규 자동매수 허용"
            if _exit_range_exists:
                _exit_range_label = (
                    f"${float(LIVE_CONFIG.get('EXIT_RANGE_MIN')):g} ~ "
                    f"${float(LIVE_CONFIG.get('EXIT_RANGE_MAX')):g}"
                )
            else:
                _exit_range_label = "미설정 — 기본 하드/소프트 스탑 사용"
            _exit_status_message = (
                f"📊 [EXIT STATUS] {_exit_status_label}\n"
                f"• 신규 매수: {_exit_buy_label}\n"
                f"• 사용자 청산 범위: {_exit_range_label}\n"
                "• 상태 변경: /exit on 또는 /exit off"
            )
            log_to_file(
                f"ℹ️ [EXIT STATUS] {'ON' if _exit_is_on else 'OFF'} "
                f"| BUY_DISABLED={BUY_DISABLED} | range={_exit_range_label}"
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
    
            if bool(LIVE_CONFIG.get("EXIT_RANGE_HISTORY", False)):
                _exit_range_text = (
                    f"• 사용자 범위: ${float(LIVE_CONFIG.get('EXIT_RANGE_MIN')):g} 이하 "
                    f"또는 ${float(LIVE_CONFIG.get('EXIT_RANGE_MAX')):g} 이상이면 전량 청산"
                )
            else:
                _exit_range_text = "• /rg 설정 이력 없음: 기존 기본 하드/소프트 스탑 조건 사용"

            log_to_file(
                f"🟠 [ENGINE] /exit on | 신규 자동매수 차단 "
                f"| range_history={bool(LIVE_CONFIG.get('EXIT_RANGE_HISTORY', False))}"
            )
            send_telegram_message(
                "🟠 [/exit ON] 신규 자동 매수가 차단되었습니다.\n"
                f"{_exit_range_text}\n"
                "<i>※ 기존 청산·손절 감시는 계속 작동합니다.</i>"
            )
        else:
            LIVE_CONFIG["EXIT_CONTROL_ACTIVE"] = False
            BUY_DISABLED = False
    
            log_to_file(
                "🔵 [ENGINE] /exit off | 범위 청산 감시 OFF "
                "| 신규 자동매수 허용"
            )
            LIVE_CONFIG["EXIT_RANGE_HISTORY"] = False
            LIVE_CONFIG["EXIT_RANGE_MIN"] = None
            LIVE_CONFIG["EXIT_RANGE_MAX"] = None
            send_telegram_message(
                "🔵 [/exit OFF] 사용자 지정 범위 청산 감시를 종료했습니다.\n"
                "• 신규 자동매수: 허용\n"
                "• 현재 /rg 가격 범위: 초기화\n"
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
            usa_strategy_sold_tickers = []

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
                    if mode == "USA" and str(ticker).upper().strip() in ("SOXL", "SOXS"):
                        usa_strategy_sold_tickers.append(str(ticker).upper().strip())
                    arm_reentry_wait(
                        mode,
                        blocked_direction=_ai_norm_direction(
                            LIVE_CONFIG.get(
                                "TREND_DIRECTION",
                                LIVE_CONFIG.get("AI_FINAL_DIRECTION", ""),
                            )
                        ),
                        ticker=ticker,
                        reason="MANUAL_SELL",
                    )
                else:
                    fail_count += 1

            if mode == "USA" and usa_strategy_sold_tickers:
                manual_exit_reconciler = globals().get(
                    "_market_regime_usa_reconcile_manual_sell"
                )
                if callable(manual_exit_reconciler):
                    manual_exit_reconciler(usa_strategy_sold_tickers)
                else:
                    log_to_file(
                        "🛑 [USA MANUAL SELL] CASH_WAIT reconciliation helper missing "
                        "| Decision Engine position was not changed"
                    )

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
                blocked_direction=_ai_norm_direction(
                    LIVE_CONFIG.get(
                        "TREND_DIRECTION",
                        LIVE_CONFIG.get("AI_FINAL_DIRECTION", ""),
                    )
                ),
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
                    blocked_direction=_ai_norm_direction(
                        LIVE_CONFIG.get(
                            "TREND_DIRECTION",
                            LIVE_CONFIG.get("AI_FINAL_DIRECTION", ""),
                        )
                    ),
                    ticker=ticker,
                    reason="MANUAL_SELL",
                )
            send_telegram_message(
                f"{'✅' if res else '❌'} [{ticker}] 지정가 매도 주문 "
                f"{'성공' if res else '실패'}\n"
                f"• {price_text} × {sell_qty}주"
            )
            if (
                res and mode == "USA"
                and ticker in ("SOXL", "SOXS")
            ):
                manual_exit_reconciler = globals().get(
                    "_market_regime_usa_reconcile_manual_sell"
                )
                if callable(manual_exit_reconciler):
                    manual_exit_reconciler([ticker])

    # --------------------------------------------------------------------------
    # 🔄 스위칭: 전량 매도 후 lev/inv 매수 (/sw, /switch, /swich)
    # --------------------------------------------------------------------------
    elif cmd in ["/sw", "/switch", "/swich"]:
        _switch_balance_check = _wait_for_fresh_account_balance(
            mode, timeout_sec=90.0, max_age_sec=15.0, poll_interval_sec=0.5
        )
        if not _switch_balance_check.get("ok"):
            send_telegram_message(
                f"🛑 [{mode}] 최신 잔고를 확인하지 못해 SWITCH를 시작하지 않았습니다.\n"
                "• 매도 체결 이후 신규 KIS 잔고 응답이 필요합니다.\n"
                "• 잔고 확인 전에는 주문을 보내지 않았습니다."
            )
            return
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
