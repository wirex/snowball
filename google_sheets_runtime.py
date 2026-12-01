"""Google Sheets settings sync and worksheet logging runtime."""
from server_runtime_binding import bind_server_function

def get_gspread_client():
    try:
        creds = Credentials.from_service_account_file(
            SERVICE_ACCOUNT,
            scopes=["https://www.googleapis.com/auth/spreadsheets"],
        )
        return gspread.authorize(creds)
    except Exception as e:
        log_to_file(f"❌ [GSPREAD] 서비스 계정 인증 실패: {e}")
        return None


def sheet_get_records(ws):
    """헤더 빈칸/중복이 있어도 get_all_records 예외 없이 읽는다."""
    if _sheet_quota_is_blocked():
        return []
    try:
        values = ws.get_all_values(value_render_option="UNFORMATTED_VALUE")
    except TypeError:
        values = ws.get_all_values()
    except Exception as e:
        if "429" in str(e) or "Quota exceeded" in str(e):
            _sheet_quota_mark_blocked("READ 429")
        else:
            log_to_file(f"⚠️ [SHEET] 시트 읽기 실패: {e}")
        return []
    if not values:
        return []
    seen = {}
    headers = []
    blank_dup = 0
    for i, h in enumerate(values[0]):
        name = str(h or "").strip()
        if not name:
            blank_dup += 1
            name = f"_col{i}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        headers.append(name)
    if blank_dup and not LIVE_CONFIG.get("_SHEET_DUP_HEADER_LOGGED"):
        LIVE_CONFIG["_SHEET_DUP_HEADER_LOGGED"] = True
        log_to_file(
            f"⚠️ [SHEET] SETTING 헤더에 빈 열 {blank_dup}개 중복. "
            "동작은 계속. 시트 맨 오른쪽 빈 컬럼 제목을 지우거나 이름을 넣으면 됨"
        )
    records = []
    for row in values[1:]:
        rec = {headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))}
        records.append(rec)
    return records


def read_setting_sheet_mapping(setting_ws):
    """Read unified vertical SETTING rows or fall back to the legacy horizontal layout."""
    values = setting_ws.get_all_values() or []
    if not values:
        return {}, "EMPTY"

    key_labels = {
        "KEY", "VARIABLE", "VARIABLE_NAME", "PARAMETER",
        "변수", "변수명", "항목", "설정명",
    }
    value_labels = {
        "VALUE", "SETTING", "CURRENT_VALUE", "설정값", "현재값", "값",
    }
    key_col, value_col, data_start = 0, 1, 0
    header_found = False

    for row_idx, raw_row in enumerate(values[:5]):
        labels = [str(item or "").strip().upper() for item in raw_row]
        found_key = next((i for i, item in enumerate(labels) if item in key_labels), None)
        found_value = next((i for i, item in enumerate(labels) if item in value_labels), None)
        if found_key is not None and found_value is not None:
            key_col, value_col = found_key, found_value
            data_start = row_idx + 1
            header_found = True
            break

    vertical_layout = header_found
    if not header_found:
        nonempty_rows = [r for r in values if any(str(x or "").strip() for x in r)]
        first_width = max((len(r) for r in nonempty_rows), default=0)
        first_cells = [str(r[0] or "").strip() for r in nonempty_rows if r]
        key_like_count = sum(
            1 for key in first_cells
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,80}", key)
        )
        vertical_layout = bool(
            len(nonempty_rows) >= 2 and first_width <= 3 and key_like_count >= 2
        )

    if vertical_layout:
        mapping = {}
        for raw_row in values[data_start:]:
            if len(raw_row) <= max(key_col, value_col):
                continue
            key = str(raw_row[key_col] or "").strip().upper()
            value = str(raw_row[value_col] or "").strip()
            if key:
                mapping[key] = value
        return mapping, "VERTICAL"

    records = sheet_get_records(setting_ws)
    if not records:
        return {}, "EMPTY"
    mapping = {
        str(key or "").strip().upper(): value
        for key, value in (records[0] or {}).items()
    }
    return mapping, "HORIZONTAL"



def sync_sheet_settings():
    """구글 시트 SETTING 탭에서 실시간 파라미터 동기화"""
    global LIVE_CONFIG

    default_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(3.0)

    try:
        if _sheet_quota_is_blocked():
            return

        client = get_gspread_client()
        if not client:
            return

        sheet_id = CONFIG.get("SPREADSHEET_ID")
        doc = client.open_by_key(sheet_id)
        setting_ws = doc.worksheet("SETTING")
        row, setting_layout = read_setting_sheet_mapping(setting_ws)
        if not row:
            log_event_keepalive(
                "SETTING_EMPTY_OR_UNRECOGNIZED",
                "⚠️ [SETTING] 시트에서 설정값을 읽지 못함 — 기존 런타임 설정 유지",
                interval_sec=600,
            )
            return
        log_event_keepalive(
            f"SETTING_LAYOUT_{setting_layout}",
            f"✅ [SETTING] {setting_layout} 형식으로 설정값 읽기 완료",
            interval_sec=1800,
        )

        def parse_num(v, default=0.0):
            if v is None or str(v).strip() == "":
                return default
            try:
                clean_v = str(v).replace("%", "").replace("₩", "").replace("$", "").replace(",", "").strip()
                return float(clean_v)
            except ValueError:
                return default

        def parse_bool(v, default=False):
            if v is None:
                return default
            return str(v).strip().upper() in ["TRUE", "1", "Y", "YES", "ON"]

        updated_keys = []

        # Optional intraday backup feed for critical US macro series.
        if "STOCKDATA_API_KEY" in row:
            stockdata_key = str(row.get("STOCKDATA_API_KEY") or "").strip()
            if LIVE_CONFIG.get("STOCKDATA_API_KEY") != stockdata_key:
                LIVE_CONFIG["STOCKDATA_API_KEY"] = stockdata_key
                updated_keys.append(
                    "STOCKDATA_API_KEY=" + ("SET" if stockdata_key else "CLEARED")
                )

        # 11.30.17: Stochastic settings removed with the retired indicator strategy.

        # 11.26.14: Dual-market monitoring is enabled by default; SETTING can explicitly disable it.
        if "DUAL_MARKET_MONITOR_ENABLED" in row and str(row.get("DUAL_MARKET_MONITOR_ENABLED") or "").strip():
            dual_value = parse_bool(row.get("DUAL_MARKET_MONITOR_ENABLED"), default=True)
            if bool(LIVE_CONFIG.get("DUAL_MARKET_MONITOR_ENABLED", True)) != dual_value:
                LIVE_CONFIG["DUAL_MARKET_MONITOR_ENABLED"] = dual_value
                updated_keys.append(f"DUAL_MARKET_MONITOR_ENABLED={dual_value}")

        # 11.26.07: Manual /b take-profit target, captured at entry.
        if "PROFIT_PCT" in row and str(row.get("PROFIT_PCT") or "").strip():
            _profit_pct_value = parse_num(row.get("PROFIT_PCT"), float("nan"))
            if math.isfinite(_profit_pct_value) and 0.1 <= _profit_pct_value <= 100.0:
                if float(LIVE_CONFIG.get("PROFIT_PCT", 0.0) or 0.0) != float(_profit_pct_value):
                    LIVE_CONFIG["PROFIT_PCT"] = float(_profit_pct_value)
                    updated_keys.append(f"PROFIT_PCT={_profit_pct_value:g}%")
            else:
                log_event_keepalive(
                    "MANUAL_PROFIT_PCT_INVALID",
                    f"⚠️ [SETTING] PROFIT_PCT 값 오류({row.get('PROFIT_PCT')!r}) — 0.1~100 범위의 양수가 필요",
                    interval_sec=300,
                )

        # HARD_STOP_PERCENT (국장)
        if "HARD_STOP_PERCENT" in row:
            val = abs(parse_num(row["HARD_STOP_PERCENT"], 1.50))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT"] = val
                updated_keys.append(f"HardStopKOR={val}%")

        # HARD_STOP_PERCENT_USA (미장)
        if "HARD_STOP_PERCENT_USA" in row:
            val = abs(parse_num(row["HARD_STOP_PERCENT_USA"], 3.00))
            if LIVE_CONFIG.get("HARD_STOP_PERCENT_USA") != val:
                LIVE_CONFIG["HARD_STOP_PERCENT_USA"] = val
                updated_keys.append(f"HardStopUSA={val}%")

        # MAX_DAILY_TRADES
        if "MAX_DAILY_TRADES" in row:
            val = int(parse_num(row["MAX_DAILY_TRADES"], 6))
            if LIVE_CONFIG.get("MAX_DAILY_TRADES") != val:
                LIVE_CONFIG["MAX_DAILY_TRADES"] = val
                updated_keys.append(f"MaxTrades={val}")

        # RESERVE_CASH
        if "RESERVE_CASH" in row:
            val = parse_num(row["RESERVE_CASH"], 200000.0)
            if LIVE_CONFIG.get("RESERVE_CASH") != val:
                LIVE_CONFIG["RESERVE_CASH"] = val
                updated_keys.append(f"ReserveKRW=₩{val:,.0f}")

        # RESERVE_CASH_USD
        if "RESERVE_CASH_USD" in row:
            val = parse_num(row["RESERVE_CASH_USD"], 10.0)
            if LIVE_CONFIG.get("RESERVE_CASH_USD") != val:
                LIVE_CONFIG["RESERVE_CASH_USD"] = val
                updated_keys.append(f"ReserveUSD=${val}")

        # INTEGRATED_MARGIN
        if "INTEGRATED_MARGIN" in row:
            val = parse_bool(row["INTEGRATED_MARGIN"], default=True)
            if LIVE_CONFIG.get("INTEGRATED_MARGIN") != val:
                LIVE_CONFIG["INTEGRATED_MARGIN"] = val
                updated_keys.append(f"IntegratedMargin={val}")

        # EXCHANGE_RATE
        if "EXCHANGE_RATE" in row:
            val = parse_num(row["EXCHANGE_RATE"], 1450.0)
            if LIVE_CONFIG.get("EXCHANGE_RATE") != val:
                LIVE_CONFIG["EXCHANGE_RATE"] = val
                updated_keys.append(f"ExchangeRate={val}")

        # MAX_CONSECUTIVE_LOSS
        if "MAX_CONSECUTIVE_LOSS" in row:
            val = int(parse_num(row["MAX_CONSECUTIVE_LOSS"], 3))
            if LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS") != val:
                LIVE_CONFIG["MAX_CONSECUTIVE_LOSS"] = val
                updated_keys.append(f"MaxConsLoss={val}")

        # STOP_LOSS_COOLDOWN_SEC
        if "STOP_LOSS_COOLDOWN_SEC" in row:
            val = float(parse_num(row["STOP_LOSS_COOLDOWN_SEC"], 180))
            if LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC") != val:
                LIVE_CONFIG["STOP_LOSS_COOLDOWN_SEC"] = val
                updated_keys.append(f"SL_Cooldown={val}s")

        # MAX_DAILY_LOSS_PERCENT
        if "MAX_DAILY_LOSS_PERCENT" in row:
            val = abs(parse_num(row["MAX_DAILY_LOSS_PERCENT"], 1.5))
            if LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT") != val:
                LIVE_CONFIG["MAX_DAILY_LOSS_PERCENT"] = val
                updated_keys.append(f"MaxDailyLoss={val}%")

        # CURRENT_MODE: manual Telegram /mode always wins. With dual monitoring,
        # a sheet KOR/USA label must not collapse AUTO to one market's engine.
        if "CURRENT_MODE" in row:
            sheet_mode = str(row.get("CURRENT_MODE") or "").strip().upper()
            manual_override = str(LIVE_CONFIG.get("MANUAL_MODE_OVERRIDE") or "").strip().upper()
            if manual_override in ("KOR", "USA", "NONE"):
                LIVE_CONFIG["SHEET_CURRENT_MODE"] = sheet_mode
            else:
                dual_enabled = bool(LIVE_CONFIG.get("DUAL_MARKET_MONITOR_ENABLED", True))
                runtime_mode = normalize_sheet_current_mode(
                    sheet_mode, dual_monitor_enabled=dual_enabled
                )
                LIVE_CONFIG["SHEET_CURRENT_MODE"] = sheet_mode
                LIVE_CONFIG["RAW_CURRENT_MODE"] = runtime_mode
                LIVE_CONFIG["MarketType"] = runtime_mode
                if runtime_mode != sheet_mode:
                    updated_keys.append(
                        f"CURRENT_MODE={sheet_mode or 'AUTO'} → {runtime_mode} (듀얼 감시 유지)"
                    )

                active_mode = LIVE_CONFIG.get("CURRENT_MODE")
                if active_mode == "USA":
                    LIVE_CONFIG["CURRENT_LEV"] = "SOXL"
                    LIVE_CONFIG["CURRENT_INV"] = "SOXS"
                elif active_mode == "KOR":
                    LIVE_CONFIG["CURRENT_LEV"] = "069500"
                    LIVE_CONFIG["CURRENT_INV"] = "114800"

        # MARKET_TYPE
        if "MARKET_TYPE" in row:
            val = str(row["MARKET_TYPE"]).strip().upper()
            if val not in ["AUTO", "TREND", "SIDEWAYS"]:
                val = "AUTO"
            if LIVE_CONFIG.get("MARKET_TYPE") != val:
                LIVE_CONFIG["MARKET_TYPE"] = val
                updated_keys.append(f"MarketType={val}")

        # SIGNAL_CONFIRM_COUNT
        if "SIGNAL_CONFIRM_COUNT" in row:
            val = max(1, int(parse_num(row["SIGNAL_CONFIRM_COUNT"], 2)))
            if LIVE_CONFIG.get("SIGNAL_CONFIRM_COUNT") != val:
                LIVE_CONFIG["SIGNAL_CONFIRM_COUNT"] = val
                updated_keys.append(f"SignalConfirm={val}")

                updated_keys.append(f"STMultHigh={val}")
                updated_keys.append(f"STMultLow={val}")

        if updated_keys:
            log_to_file(f"🔄 [SETTING] 시트 설정 변경 반영됨: {', '.join(updated_keys)}")

    except Exception as e:
        if "429" in str(e) or "Quota exceeded" in str(e):
            _sheet_quota_mark_blocked("SETTING 429")
        else:
            log_to_file(f"⚠️ [SETTING] 시트 설정 동기화 실패: {e}")
    finally:
        socket.setdefaulttimeout(default_timeout)


def _is_trade_signal_sheet_row(message):
    """Recognize every [매매] decision heading regardless of market-first title formatting.

    The first non-empty line is the event title. A body-only mention of [매매]
    must not turn an unrelated message into a TRADING history row.
    """
    text = str(message or "")
    title_line = next((line for line in text.splitlines() if line.strip()), "")
    title_line = re.sub(r"</?(?:b|strong)>|\*\*", "", title_line, flags=re.IGNORECASE).strip()
    return bool(re.search(r"\[매매\]", title_line, flags=re.IGNORECASE))


def log_to_sheet_col(col, trade_log_text, dedup_sec=None, trend_direction=None):
    """
    구글 시트 TRADING 탭 비동기 로그 기록.

    [중요]
    동일한 SUMMARY(P열) 내용이 짧은 시간 안에 여러 번 호출되어도
    실제 시트에는 최초 1건만 기록합니다.

    - 중복 기준: 같은 대상 컬럼 + 완전히 동일한 메시지
    - 기본 중복 억제 시간: 60초
    - 파일 로그/텔레그램/주문 로직에는 영향을 주지 않음
    - Google Sheet 쓰기는 직렬화하여 동시 insert 충돌도 방지
    """
    now_ts = time.time()
    now_str = _as_kst_datetime().strftime("%Y-%m-%d %H:%M:%S")

    try:
        if isinstance(col, str) and col.strip().isalpha():
            c_idx = sum(
                (ord(char.upper()) - ord("A") + 1) * (26 ** i)
                for i, char in enumerate(reversed(col.strip()))
            )
        else:
            c_idx = int(col)
        c_idx = max(1, c_idx)
    except Exception:
        c_idx = 1

    log_msg = str(trade_log_text or "")
    if not log_msg.strip():
        return False
    is_confirmed_fill_row = bool(
        re.search(r"(?:매수|매도)\s+(?:전량체결|부분체결)", log_msg)
        and ("체결시각" in log_msg or "이번 체결" in log_msg or "• 체결:" in log_msg)
    )
    # Do not reject non-fill rows here. The allowlist below also admits
    # explicit SYSTEM/BOOT/SESSION state events and Decision Engine directions.
    # 10.14.12: TRADING 탭은 매매 판단/체결 + 요청된 운영 상태 태그를 기록한다.
    # [매매]는 WAIT/BLOCKED 및 관망모드도 판단 이력으로 기록하고, 일반 관망/리스크 진단은 제외한다.
    # 11.14.18: Keep 5m CHoCH structure notices in Sheets as WATCH rows only.
    # This observer must never be interpreted as an actual SELL/BUY order event.
    is_choch_observation_row = bool(
        re.search(
            r"(?m)^\s*📌\s*\[CHoCH 구조 관찰\]\s+(?:KOR|USA)\b",
            log_msg,
            flags=re.IGNORECASE,
        )
    )
    is_trade_signal_row = _is_trade_signal_sheet_row(log_msg)
    is_confirmed_fill_row = (
        bool(re.search(r"(?:매수|매도)\s+(?:전량체결|부분체결)", log_msg))
        and ("체결시각" in log_msg or "이번 체결" in log_msg or "• 체결:" in log_msg)
    )
    # 11.13.02: Keep order lifecycle outcomes beside the request and fill rows.
    is_order_status_row = bool(
        re.search(
            r"(?m)^\s*(?:❌|⚠️|🛑|🟡|🔁|🔄|ℹ️)?\s*"
            r"\[(?:ORDER_FAIL|ORDER_PENDING|ORDER_EXCEPT|ORDER_CANCELLED|"
            r"STOP_LOSS_FAIL|SWITCH SELL FAIL|SWITCH BLOCK|SLIPPAGE GUARD|"
            r"MANUAL SELL REPLACE)\]",
            log_msg,
            flags=re.IGNORECASE,
        )
        or re.search(
            r"(?m)^\s*(?:❌|⚠️|🛑)\s*\[BUY(?:\s+\d+차)?\]",
            log_msg,
            flags=re.IGNORECASE,
        )
    )
    # 11.12.19: DECISION rows that were already sent here were silently filtered out.
    # Keep distinct audit events for direction decisions, buy attempts, broker order
    # requests, manual Telegram trading commands, and verified fills.
    is_buy_signal_row = bool(
        re.search(r"(?m)^\s*🎯\s*\[BUY SIGNAL\]\s+(?:KOR|USA)\s+(?:BULLISH|BEARISH)\b", log_msg)
    )
    is_buy_attempt_row = bool(
        re.search(r"(?m)^\s*📈\s*\[BUY\s+\d+\s*/\s*\d+차\]", log_msg)
    )
    is_order_request_row = bool(
        re.search(r"(?m)^\s*📤\s*\[ORDER REQUEST\]\s+(?:KOR|USA)\s+(?:MANUAL|AUTO)\s+(?:BUY|SELL)\s+\S+\s+[\d,.]+주\b", log_msg)
    )
    is_telegram_trade_command_row = bool(
        re.search(r"(?m)^\s*🕹️\s*\[TRADE COMMAND\]\s+(?:KOR|USA)\s+/", log_msg)
    )
    is_operational_state_row = bool(
        re.search(r"\[(?:MODE|BOOT|SYSTEM|SESSION)\]", log_msg, flags=re.IGNORECASE)
    )
    # 10.21.28: Explicitly allow only these two AI operational exceptions in addition
    # to the existing trade/fill/session state rows; general AI analysis stays excluded.
    is_ai_api_error_row = bool(re.search(r"\[AI API 오류\]", log_msg, flags=re.IGNORECASE))
    is_quant_fallback_row = bool(re.search(r"\[USA QUANT FALLBACK\]", log_msg, flags=re.IGNORECASE))
    # 11.05.22: Confirmed direction state updates are first-class TRADING rows,
    # independent from whether a BUY/SELL timing alert or order was generated.
    is_direction_row = bool(
        re.search(r"(?m)^\s*🧭\s*\[DIRECTION\]\s", log_msg, flags=re.IGNORECASE)
    )
    # 11.13.04: A confirmed startup direction is a first-class direction audit row.
    is_start_direction_row = bool(
        re.search(
            r"(?m)^\s*(?:🟢|🔴|🟡|⚪)?\s*🚀\s*\[(?:(?:KOR 국장|USA 미장) )?시작 방향\]\s*$",
            log_msg,
        )
    )
    # 11.06.16: The consolidated binary USA direction is also a first-class TRADING row.
    is_final_direction_row = bool(
        re.search(
            r"(?m)^\s*🧭\s*\[USA FINAL DIRECTION\]\s*(?:🟢|🔴)\s*(?:BULLISH|BEARISH)\s*$",
            log_msg,
            flags=re.IGNORECASE,
        )
    )
    # 11.16.03: Restore the full 11.14.19 TRADING history policy.
    # Operational events, confirmed direction decisions, order lifecycle events,
    # structure observations and verified fills are all audit history, not trade fills.
    if not (
        is_trade_signal_row
        or is_choch_observation_row
        or is_confirmed_fill_row
        or is_order_status_row
        or is_buy_signal_row
        or is_buy_attempt_row
        or is_order_request_row
        or is_telegram_trade_command_row
        or is_operational_state_row
        or is_ai_api_error_row
        or is_quant_fallback_row
        or is_direction_row
        or is_start_direction_row
        or is_final_direction_row
    ):
        return False

    # 10.10.04: TRADING 탭 행은 이벤트 발생 시점의 방향/시장 타입을 스냅샷으로 기록한다.
    # 기존 구현은 비동기 worker 안에서 LIVE_CONFIG를 읽어, worker 실행 전에 방향이 바뀌면
    # 요약 메시지와 B열 TREND_DIRECTION이 서로 다른 값으로 저장될 수 있었다.
    sheet_trend_direction = str(
        LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL") or "NEUTRAL"
    ).upper().strip()
    if sheet_trend_direction not in ("BULLISH", "BEARISH", "NEUTRAL"):
        sheet_trend_direction = "NEUTRAL"

    # 관망모드/매매타이밍은 메시지 자체에 이벤트 방향이 명시되어 있으므로 이를 우선한다.
    _obs_direction_match = re.search(
        r"\[관망 모드\]\s*(BULLISH|BEARISH)\s*진입 후보",
        log_msg,
        flags=re.IGNORECASE,
    )
    _direction_row_match = re.search(
        r"(?m)^\s*•\s*최종 방향\s*:\s*(?:🔴|🟢|🟡|⚪)?\s*(BULLISH|BEARISH|NEUTRAL)\b",
        log_msg,
        flags=re.IGNORECASE,
    )
    # Colored direction transitions (e.g. 🔴 BEARISH → 🟢 BULLISH) must
    # use the destination direction, not the stale LIVE_CONFIG snapshot.
    _trade_direction_transition_match = re.search(
        r"•\s*방향\s*:\s*(?:🔴|🟢|🟡|⚪)?\s*"
        r"(?:BULLISH|BEARISH|NEUTRAL)\s*(?:→|->)\s*"
        r"(?:🔴|🟢|🟡|⚪)?\s*(BULLISH|BEARISH|NEUTRAL)\b",
        log_msg,
        flags=re.IGNORECASE,
    )
    _final_direction_match = re.search(
        r"(?m)^\s*🧭\s*\[USA FINAL DIRECTION\]\s*(?:🟢|🔴)\s*(BULLISH|BEARISH)\s*$",
        log_msg,
        flags=re.IGNORECASE,
    )
    if _trade_direction_transition_match:
        sheet_trend_direction = _trade_direction_transition_match.group(1).upper()
    elif is_final_direction_row and _final_direction_match:
        sheet_trend_direction = _final_direction_match.group(1).upper()
    elif is_direction_row and _direction_row_match:
        sheet_trend_direction = _direction_row_match.group(1).upper()
    elif _obs_direction_match:
        sheet_trend_direction = _obs_direction_match.group(1).upper()
    elif "[BUY SIGNAL]" in log_msg:
        # BUY SIGNAL은 메시지에 적힌 Quant 방향을 사용한다.
        _buy_signal_match = re.search(
            r"\[BUY SIGNAL\]\s*(?:KOR|USA)\s+(BULLISH|BEARISH)",
            log_msg,
            flags=re.IGNORECASE,
        )
        if _buy_signal_match:
            sheet_trend_direction = _buy_signal_match.group(1).upper()
    elif "[매매]" in log_msg or "[매매 타이밍]" in log_msg or "[PREMARKET SIGNAL]" in log_msg:
        # NEUTRAL에서 처음 방향이 확정되는 경우도 포함해 전환 메시지의 목적 방향을 기록한다.
        _transition_match = re.search(
            r"(BULLISH|BEARISH|NEUTRAL)\s*(?:→|->)\s*(BULLISH|BEARISH|NEUTRAL)",
            log_msg,
            flags=re.IGNORECASE,
        )
        if _transition_match:
            sheet_trend_direction = _transition_match.group(2).upper()
    else:
        _status_direction_match = re.search(
            r"(?:현재 방향|현재 Quant|최종 방향)\s*:?\s*(BULLISH|BEARISH|NEUTRAL)",
            log_msg,
            flags=re.IGNORECASE,
        )
        if _status_direction_match:
            sheet_trend_direction = _status_direction_match.group(1).upper()

    # 11.10.26: The trade event passes its confirmed direction directly.
    # This is authoritative for B열 and avoids any stale LIVE_CONFIG snapshot,
    # including when alert formatting or emoji changes in the SUMMARY text.
    _explicit_event_direction = str(trend_direction or "").upper().strip()
    if _explicit_event_direction in ("BULLISH", "BEARISH", "NEUTRAL"):
        if sheet_trend_direction != _explicit_event_direction:
            log_to_file(
                f"🧭 [TRADING_SHEET_DIRECTION] event override "
                f"{sheet_trend_direction} → {_explicit_event_direction}"
            )
        sheet_trend_direction = _explicit_event_direction

    # 11.19.14: Store the final direction algorithm under an explicit Google Sheets column name.
    # Keep the sheet label aligned with the single completed 5-minute EMA20 direction authority.
    def _sheet_direction_algorithm_for_message(message):
        text = str(message or "")
        upper = text.upper()

        # 운영 이벤트는 알고리즘명이 아니라 실제 이벤트 종류로 구분한다.
        operational_match = re.search(
            r"\[(BOOT|SYSTEM|SESSION|MODE)\]",
            text,
            flags=re.IGNORECASE,
        )
        if operational_match:
            operational_tag = operational_match.group(1).upper()
            return {
                "BOOT": "SYSTEM",
                "SYSTEM": "SYSTEM",
                "SESSION": "SESSION",
                "MODE": "MODE_CONTROL",
            }.get(operational_tag, "SYSTEM")

        # New CHoCH notices are classified as observation-only WATCH rows.
        if is_choch_observation_row:
            return "BOS_CHOCH_WATCH_5M"

        if is_ai_api_error_row:
            return "AI_API"
        if is_quant_fallback_row:
            return "QUANT_FALLBACK"
        if is_telegram_trade_command_row:
            return "TELEGRAM_COMMAND"
        if is_order_request_row or is_buy_attempt_row or is_confirmed_fill_row or is_order_status_row:
            return "ORDER_EXECUTION"
        if is_buy_signal_row:
            return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")

        # 매매 알림에 명시된 전용 진입 전략은 우선 보존한다.
        # BOS 표기는 현재 최종 방향 권한 엔진인 30 x 5분봉 구조로 분류한다.
        entry_match = re.search(
            r"진입\s*신호\s*엔진\s*:\s*([^\n|]+)",
            text,
            flags=re.IGNORECASE,
        )
        if entry_match:
            entry_label = entry_match.group(1).strip().upper()
            entry_label = re.sub(r"\s*\([^)]*\)\s*$", "", entry_label).strip()
            if "GAINZ" not in entry_label:
                if "SOX" in entry_label and "PULLBACK" in entry_label:
                    return "SOX_TREND_PULLBACK"
                if "EMA520_EARLY_BULLISH" in entry_label:
                    return "EMA520_EARLY_BULLISH"
                # Legacy structure labels are aliases only; the actual final
                # direction authority is the completed 5-minute EMA20 angle.
                if entry_label in ("SWING30_STRUCTURE_30", "SWING30_BOS_5M", "SWING20_STRUCTURE_20", "EMA520_CROSS_1M") or "BOS" in entry_label:
                    if (
                        is_trade_signal_row or is_direction_row
                        or is_start_direction_row or is_final_direction_row
                        or is_buy_signal_row
                    ):
                        return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")
                    return "BOS_CHOCH_WATCH_5M"
                if entry_label in ("EMA20_1M", "EMA20_3M", "EMA20_5M", "EMA30_3M", "SESSION_EMA") and (
                    is_trade_signal_row or is_direction_row
                    or is_start_direction_row or is_final_direction_row
                    or is_buy_signal_row
                ):
                    return entry_label
                if re.fullmatch(r"[A-Z0-9_+-]+", entry_label):
                    return entry_label

        # 확정 방향/시작 방향/매매 신호는 활성 세션의 EMA 주기/분봉 엔진으로 기록한다.
        if (
            is_direction_row
            or is_start_direction_row
            or is_final_direction_row
            or is_buy_signal_row
            or is_trade_signal_row
            or re.search(r"(?:최종\s*방향\s*엔진|확정\s*엔진)\s*:\s*[^\n]*BOS", text, re.IGNORECASE)
            or re.search(r"\bBOS\s*(?:FINAL|5M|5분)", upper)
        ):
            return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")

        if "SOX TREND PULLBACK" in upper or "SOX 추세" in text:
            return "SOX_TREND_PULLBACK"
        if "EMA520" in upper or "EMA5/EMA20" in upper or "EMA5/EMA10" in upper:
            return str(LIVE_CONFIG.get("RESOLVED_ENGINE") or "SESSION_EMA")
        if "MAJOR SWING" in upper or "MAJOR_SWING" in upper:
            return "MAJOR_SWING_3M"
        if is_confirmed_fill_row:
            return "ORDER_EXECUTION"

        # 분류 근거가 없는 행도 전역 기본 엔진값을 복사하지 않는다.
        return "SYSTEM_EVENT"

    sheet_direction_algorithm = _sheet_direction_algorithm_for_message(log_msg)

    # 11.20.20: Resolve target ticker before starting the asynchronous sheet worker.
    sheet_price_market_mode = str(
        LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "NONE"
    ).upper().strip()
    try:
        _inferred_sheet_market = str(
            infer_telegram_market(log_msg, current_mode=sheet_price_market_mode) or ""
        ).upper().strip()
        if _inferred_sheet_market in ("KOR", "USA"):
            sheet_price_market_mode = _inferred_sheet_market
    except Exception:
        pass

    sheet_price_ticker = ""
    _is_direction_price_row = bool(
        is_direction_row or is_start_direction_row or is_final_direction_row
        or is_trade_signal_row or is_buy_signal_row
    )
    if (
        _is_direction_price_row
        and sheet_trend_direction in ("BULLISH", "BEARISH")
        and sheet_price_market_mode in ("KOR", "USA")
    ):
        if sheet_price_market_mode == "USA":
            sheet_price_ticker = USA_LEV if sheet_trend_direction == "BULLISH" else USA_INV
        else:
            sheet_price_ticker = KOR_LEV if sheet_trend_direction == "BULLISH" else KOR_INV

    try:
        ttl = float(
            SHEET_LOG_DEDUP_TTL_SEC if dedup_sec is None else dedup_sec
        )
    except (TypeError, ValueError):
        ttl = 60.0
    ttl = max(0.0, ttl)

    # --------------------------------------------------------------
    # 중복 제거는 스레드를 만들기 전에 예약해야 합니다.
    # 그래야 거의 동시에 2~3회 호출되어도 모두 insert되지 않습니다.
    # --------------------------------------------------------------
    dedup_key = (c_idx, log_msg)
    if ttl > 0:
        with SHEET_LOG_DEDUP_LOCK:
            # 오래된 키 정리
            stale_keys = [
                key for key, ts in SHEET_LOG_DEDUP.items()
                if (now_ts - ts) >= ttl
            ]
            for key in stale_keys:
                SHEET_LOG_DEDUP.pop(key, None)

            last_ts = SHEET_LOG_DEDUP.get(dedup_key)
            if last_ts is not None and (now_ts - last_ts) < ttl:
                log_to_file(
                    f"ℹ️ [TRADING_SHEET] 동일 로그 중복 스킵 "
                    f"({c_idx}열, {now_ts - last_ts:.1f}s)"
                )
                return False

            # 실제 worker가 실행되기 전에 먼저 점유
            SHEET_LOG_DEDUP[dedup_key] = now_ts

    def _worker(
        time_stamp, target_col_idx, log_msg, reserved_key, dedup_ttl,
        event_trend_direction, event_direction_algorithm,
        event_market_mode, event_price_ticker,
    ):
        inserted = False
        try:
            if _sheet_quota_is_blocked():
                return

            client = get_gspread_client()
            if not client:
                return

            sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")

            # Quote lookup runs in this background worker, not the Quant thread.
            event_price = 0.0
            if event_price_ticker and event_market_mode in ("KOR", "USA"):
                try:
                    event_price = float(
                        fetch_current_price(event_price_ticker, mode=event_market_mode) or 0.0
                    )
                except Exception as quote_error:
                    log_to_file(
                        f"⚠️ [TRADING_SHEET_PRICE] {event_price_ticker} 현재가 조회 실패: "
                        f"{type(quote_error).__name__}: {quote_error}"
                    )
                    event_price = 0.0

            # 여러 비동기 로그가 동시에 들어와도 insert 순서를 보호
            with SHEET_LOG_INSERT_LOCK:
                # 10.13.07: 행 2의 기존 메시지를 복사하지 않는다.
                # 서로 다른 이벤트의 DECISION/SUMMARY를 한 행에 합치면,
                # BULLISH와 BEARISH가 동시에 발생한 것처럼 보일 수 있다.
                # 헤더의 폭만 참고하고, 각 이벤트는 독립된 새 행으로 기록한다.
                header_values = sheet.row_values(1) or []
                # D/E are reserved for the target symbol and event-time price.
                # Fill only empty header cells; preserve any custom existing labels.
                for _quote_col, _quote_header in ((4, "SYMBOL"), (5, "PRICE")):
                    _existing_header = (
                        str(header_values[_quote_col - 1] or "").strip()
                        if len(header_values) >= _quote_col else ""
                    )
                    if not _existing_header:
                        try:
                            sheet.update_cell(1, _quote_col, _quote_header)
                            while len(header_values) < _quote_col:
                                header_values.append("")
                            header_values[_quote_col - 1] = _quote_header
                        except Exception as quote_header_error:
                            log_to_file(
                                f"⚠️ [TRADING_SHEET] {_quote_header} 헤더 생성 실패: "
                                f"{quote_header_error}"
                            )
                # TRADING C열은 시장 종류가 아니라 방향 결정 알고리즘/이벤트 분류다.
                # 기존 시트의 MARKET_TYPE 제목만 최초 기록 시 자동으로 새 이름으로 바꾼다.
                if (
                    len(header_values) >= 3
                    and str(header_values[2] or "").strip().upper() == "MARKET_TYPE"
                ):
                    try:
                        sheet.update_cell(1, 3, "DIRECTION_ALGORITHM")
                        header_values[2] = "DIRECTION_ALGORITHM"
                        log_to_file(
                            "✅ [TRADING_SHEET] C열 제목 변경: "
                            "MARKET_TYPE → DIRECTION_ALGORITHM"
                        )
                    except Exception as header_rename_error:
                        log_to_file(
                            "⚠️ [TRADING_SHEET] C열 제목 변경 실패: "
                            f"{header_rename_error}"
                        )
                max_len = max(target_col_idx, len(header_values), 14)
                new_row_data = [""] * max_len

                new_row_data[0] = str(time_stamp)
                # B열 = 이벤트 발생 시점의 Quant 추세 방향 (비동기 실행 중 값 변경 방지)
                new_row_data[1] = event_trend_direction
                # C열 = 이벤트 발생 시점의 방향 알고리즘/이벤트 분류
                new_row_data[2] = event_direction_algorithm
                # D/E = target symbol and event-time price for directional rows.
                new_row_data[3] = event_price_ticker or ""
                new_row_data[4] = event_price if event_price > 0 else ""
                # 9.22.14: 기존 B(AI_FINAL_DIRECTION) / E(AI DECISION) 컬럼 제거

                # SETTING의 CURRENT_MODE는 Auto일 수 있으므로
                # 실제 현재 거래시장(CURRENT_MODE)을 기준으로 표시한다.
                actual_market_mode = str(
                    CURRENT_MODE or LIVE_CONFIG.get("CURRENT_MODE") or "NONE"
                ).upper().strip()
                if actual_market_mode == "USA":
                    actual_hard_stop = LIVE_CONFIG.get("HARD_STOP_PERCENT_USA", 3.00)
                else:
                    actual_hard_stop = LIVE_CONFIG.get("HARD_STOP_PERCENT", 1.50)

                # 9.22.14: B/E 컬럼 제거에 따라 설정/로그 컬럼을 2칸 왼쪽으로 이동
                new_row_data[5] = actual_hard_stop
                new_row_data[8] = LIVE_CONFIG.get("MAX_DAILY_TRADES", 6)
                new_row_data[9] = LIVE_CONFIG.get("MAX_CONSECUTIVE_LOSS", 3)
                new_row_data[10] = LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 180)
                new_row_data[11] = LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5)
                new_row_data[12] = ""
                new_row_data[target_col_idx - 1] = str(log_msg)

                sheet.insert_row(
                    new_row_data,
                    2,
                    value_input_option="USER_ENTERED",
                )
                inserted = True


        except Exception as err:
            if "429" in str(err) or "Quota exceeded" in str(err):
                _sheet_quota_mark_blocked("WRITE 429")
            else:
                log_to_file(f"❌ [TRADING_SHEET] TRADING 탭 저장 에러: {err}")
        finally:
            # Google Sheet 기록 자체가 실패했다면 dedup 예약을 해제하여
            # 다음 호출에서 정상적으로 재시도할 수 있게 합니다.
            if (not inserted) and dedup_ttl > 0:
                with SHEET_LOG_DEDUP_LOCK:
                    if SHEET_LOG_DEDUP.get(reserved_key) == now_ts:
                        SHEET_LOG_DEDUP.pop(reserved_key, None)

    threading.Thread(
        target=_worker,
        args=(
            now_str, c_idx, log_msg, dedup_key, ttl,
            sheet_trend_direction, sheet_direction_algorithm,
            sheet_price_market_mode, sheet_price_ticker,
        ),
        daemon=True,
    ).start()
    return True



def install_google_sheets_runtime(namespace):
    names = (
        "get_gspread_client",
        "sheet_get_records",
        "read_setting_sheet_mapping",
        "sync_sheet_settings",
        "_is_trade_signal_sheet_row",
        "log_to_sheet_col",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
