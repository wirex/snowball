"""SnowBall runtime extracted from server.py; shared globals preserve existing behavior."""
from __future__ import annotations

VERSION = "1.01.03"
# 1.01.03: Remove disconnected legacy score and strategy modules; preserve BOS direction and execution safeguards.
# 1.01.02: Accept the KOR BOS-only official direction header in Telegram and TRADING rows.
# 12.29.02: Accept the blue WAIT marker in the official USA TRADING direction row filter.

from server_runtime_binding import bind_server_function

EVENT_KEEPALIVE_LOG_INTERVAL_SEC = 300

def _sheet_quota_is_blocked():
    return time.time() < float(SHEET_QUOTA_BLOCK_UNTIL or 0.0)

def _sheet_quota_mark_blocked(reason="429"):
    global SHEET_QUOTA_BLOCK_UNTIL, SHEET_QUOTA_LAST_LOG_TS
    now = time.time()
    with SHEET_QUOTA_LOCK:
        SHEET_QUOTA_BLOCK_UNTIL = now + SHEET_QUOTA_COOLDOWN_SEC
        if now - SHEET_QUOTA_LAST_LOG_TS >= 10:
            log_to_file(f"⏸️ [SHEETS QUOTA] {reason} → Google Sheets 요청 {int(SHEET_QUOTA_COOLDOWN_SEC)}초 보호대기")
            SHEET_QUOTA_LAST_LOG_TS = now

def _should_print_terminal_log(msg):
    """터미널에는 전환/주문/리스크/오류 중심 로그만 출력한다.

    파일 로그(server_YYYYMMDD.log)는 기존처럼 전체 로그를 보존한다.
    터미널은 장시간 실행 시 반복적인 데이터/하트비트 로그를 줄여
    KOR↔USA, BULLISH↔BEARISH, 진입/청산, 손절 등의 변화가 잘 보이도록 한다.
    """
    text = str(msg or "")
    if not text:
        return False

    return (
        any(k in text for k in TERMINAL_ALWAYS_KEYWORDS)
        or any(k in text for k in TERMINAL_TRANSITION_KEYWORDS)
    )

def log_to_file(msg):
    """Write to the active server.log and rotate it to a dated archive at midnight.

    - server.log is always the current day's live log file.
    - At the first log event on a new date, yesterday's server.log becomes
      server_YYYYMMDD.log and a fresh server.log is created.
    - Keep the current date and the previous two dated archives (three days total).
    - Use: tail -F logs/server.log (capital F follows the new file after rotation).
    - Existing log_to_file() call sites and terminal output remain unchanged.
    """
    global _LOG_ACTIVE_DATE, _LOG_LAST_RETENTION_CLEANUP_DATE
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    today_key = now.strftime("%Y%m%d")
    ts = now.strftime("%Y-%m-%d %H:%M:%S")
    # 11.11.01: Every direction token in server.log gets its own correct light.
    msg = str(format_direction_labels(msg)).rstrip("\r\n")
    formatted_msg = f"[{ts}] {msg}"

    def _discover_active_date(path):
        """Infer the date of the last written record, including after a restart."""
        try:
            file_size = os.path.getsize(path)
            with open(path, "rb") as source:
                source.seek(max(0, file_size - 16384), os.SEEK_SET)
                tail_text = source.read().decode("utf-8", errors="replace")
            for line in reversed(tail_text.splitlines()):
                match = re.match(r"^\[(\d{4}-\d{2}-\d{2}) ", line)
                if match:
                    parsed_date = datetime.strptime(match.group(1), "%Y-%m-%d")
                    return parsed_date.strftime("%Y%m%d")
            return datetime.fromtimestamp(
                os.path.getmtime(path), ZoneInfo("Asia/Seoul")
            ).strftime("%Y%m%d")
        except Exception:
            return ""

    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with _LOG_FILE_LOCK:
            # Migrate away from the old symlink design without touching its target archive.
            if os.path.islink(LOG_ACTIVE_FILE):
                try:
                    os.remove(LOG_ACTIVE_FILE)
                except OSError:
                    pass

            # Remove the prior legacy alias only when it is actually a symlink.
            legacy_link = os.path.join(LOG_DIR, "server_current.log")
            if os.path.islink(legacy_link):
                try:
                    os.remove(legacy_link)
                except OSError:
                    pass

            rotation_retry_date = ""
            if os.path.isfile(LOG_ACTIVE_FILE):
                active_date = str(_LOG_ACTIVE_DATE or "").strip()
                if not active_date:
                    active_date = _discover_active_date(LOG_ACTIVE_FILE)

                if active_date and active_date != today_key:
                    archive_path = os.path.join(LOG_DIR, f"server_{active_date}.log")
                    try:
                        if os.path.exists(archive_path):
                            # Preserve both logs if a dated archive already exists.
                            # Append the active file to that archive before removing it.
                            with open(LOG_ACTIVE_FILE, "rb") as source, open(archive_path, "ab") as target:
                                if os.path.getsize(archive_path) > 0:
                                    target.write(b"\n")
                                while True:
                                    chunk = source.read(1024 * 1024)
                                    if not chunk:
                                        break
                                    target.write(chunk)
                            os.remove(LOG_ACTIVE_FILE)
                        else:
                            os.replace(LOG_ACTIVE_FILE, archive_path)
                    except OSError as rotate_error:
                        # Keep the old date marker so the next log event retries rotation.
                        rotation_retry_date = active_date
                        # Never discard the active log if archival fails.
                        try:
                            print(
                                f"⚠️ [LOG ROTATION] {LOG_ACTIVE_FILE} → {archive_path} 실패: {rotate_error}",
                                file=sys.stderr,
                                flush=True,
                            )
                        except Exception:
                            pass

            # A fresh active file is created automatically on the first append after rotation.
            with open(LOG_ACTIVE_FILE, "a", encoding="utf-8") as target:
                target.write(f"{formatted_msg}\n")
            _LOG_ACTIVE_DATE = rotation_retry_date or today_key

            # Keep three calendar dates: today and the previous two days.
            # The retention scan runs once per local date, not on every log message.
            if _LOG_LAST_RETENTION_CLEANUP_DATE != today_key:
                try:
                    keep_date_keys = {
                        (now.date() - timedelta(days=day_offset)).strftime("%Y%m%d")
                        for day_offset in range(LOG_RETENTION_DAYS)
                    }
                    for filename in os.listdir(LOG_DIR):
                        if not filename.startswith("server_") or not filename.endswith(".log"):
                            continue
                        archive_date_key = filename[len("server_"):-len(".log")]
                        if len(archive_date_key) != 8 or not archive_date_key.isdigit():
                            continue
                        if archive_date_key in keep_date_keys:
                            continue
                        archive_path = os.path.join(LOG_DIR, filename)
                        if os.path.isfile(archive_path) and not os.path.islink(archive_path):
                            try:
                                os.remove(archive_path)
                            except OSError:
                                pass
                    _LOG_LAST_RETENTION_CLEANUP_DATE = today_key
                except Exception:
                    # Retention cleanup must never interrupt the trading/data loop.
                    pass
    except Exception:
        pass

    try:
        if sys.stdout.isatty() and _should_print_terminal_log(msg):
            print(formatted_msg, flush=True)
    except Exception:
        pass

def _telegram_post_with_retry(url, payload, label="HTML", attempts=3, timeout=4):
    """Retry transient Telegram transport/server errors; return the final response or None.

    A connection failure can happen after Telegram accepted the message but before the
    response reached us. Retrying is preferable to silently losing critical alerts, but
    callers should understand that an ambiguous connection reset can rarely duplicate
    an alert. Telegram sendMessage does not expose an idempotency key.
    """
    try:
        total_attempts = max(1, int(attempts))
    except (TypeError, ValueError, OverflowError):
        total_attempts = 3
    retry_delays = (1.0, 2.0)

    for attempt in range(1, total_attempts + 1):
        try:
            response = requests.post(url, json=payload, timeout=timeout)
            status_code = int(getattr(response, "status_code", 0) or 0)
            retryable_status = status_code == 429 or 500 <= status_code <= 599

            if retryable_status and attempt < total_attempts:
                delay = retry_delays[min(attempt - 1, len(retry_delays) - 1)]
                if status_code == 429:
                    try:
                        retry_after = float(
                            (response.json() or {}).get("parameters", {}).get("retry_after", 0) or 0
                        )
                        if retry_after > 0:
                            delay = min(10.0, max(1.0, retry_after))
                    except (TypeError, ValueError, AttributeError):
                        pass
                log_to_file(
                    f"⚠️ [TELEGRAM RETRY] {label} 일시 오류 "
                    f"| status={status_code} | attempt={attempt}/{total_attempts} "
                    f"| {delay:.1f}초 후 재시도"
                )
                time.sleep(delay)
                continue

            return response

        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            error_type = type(exc).__name__
            if attempt < total_attempts:
                delay = retry_delays[min(attempt - 1, len(retry_delays) - 1)]
                log_to_file(
                    f"⚠️ [TELEGRAM RETRY] {label} 연결 오류 "
                    f"| {error_type} | attempt={attempt}/{total_attempts} "
                    f"| 전달 여부 불명확 | {delay:.1f}초 후 재시도"
                )
                time.sleep(delay)
                continue

            log_to_file(
                f"❌ [TELEGRAM] {label} 전송 실패 "
                f"| attempts={attempt}/{total_attempts} | {error_type} "
                f"| 전달 여부 불명확"
            )
            return None

        except requests.exceptions.RequestException as exc:
            # Do not log str(exc): requests may include the full bot-token URL.
            log_to_file(
                f"❌ [TELEGRAM] {label} 요청 실패 "
                f"| {type(exc).__name__} | 재시도 불가"
            )
            return None

        except Exception as exc:
            log_to_file(
                f"❌ [TELEGRAM] {label} 예기치 않은 전송 예외 "
                f"| {type(exc).__name__}"
            )
            return None

    return None

def _filter_inverse_etf_telegram_message(message):
    """Suppress inverse trade alerts but preserve confirmed timing quote lines."""
    raw = str(message or "")
    inverse_pattern = re.compile(
        r"(?<![A-Z0-9])SOXS(?![A-Z0-9])|KODEX\s*인버스|(?<!\d)114800(?!\d)|(?<![가-힣A-Za-z])인버스(?![가-힣A-Za-z])",
        flags=re.IGNORECASE,
    )
    if not inverse_pattern.search(raw):
        return raw, False

    # A confirmed timing alert may quote the inverse ETF as its directional target.
    # Preserve only that reference-price line; inverse trade-alert suppression remains active.
    is_confirmed_timing_alert = (
        "[DIRECTION]" in raw and "[매매 타이밍]" in raw
    )

    action_pattern = re.compile(
        r"매수|매도|청산|체결|주문|타이밍|신호|진입|DCA|WATCH|BUY|SELL|ENTRY|EXIT",
        flags=re.IGNORECASE,
    )
    selector_pattern = re.compile(
        r"선택\s*대상|주문\s*종목|대상\s*종목|매매\s*대상|실행\s*종목|"
        r"selected\s*ticker|target\s*ticker|ticker|symbol",
        flags=re.IGNORECASE,
    )

    lines = raw.splitlines()
    inverse_trade_alert = False
    for index, line in enumerate(lines):
        if not inverse_pattern.search(line):
            continue
        has_bullish_instrument = bool(
            re.search(r"SOXL|KODEX\s*200|069500", line, flags=re.IGNORECASE)
        )
        if (
            (selector_pattern.search(line) or action_pattern.search(line))
            and not has_bullish_instrument
        ):
            inverse_trade_alert = True
            break
        if index == 0 and action_pattern.search(raw) and not has_bullish_instrument:
            inverse_trade_alert = True
            break
    if inverse_trade_alert:
        return None, True

    # Keep the bullish instrument while removing inverse symbols from paired labels.
    cleaned = re.sub(
        r"\bSOXL\s*[/·,]\s*SOXS\b", "SOXL", raw, flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r"\bSOXL\s+(?:및|과|와)\s+SOXS\b", "SOXL", cleaned, flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r"\bKODEX\s*200\s*[/·,]\s*KODEX\s*인버스\b",
        "KODEX 200", cleaned, flags=re.IGNORECASE
    )

    filtered_lines = []
    for line in cleaned.splitlines():
        if inverse_pattern.search(line):
            if is_confirmed_timing_alert and re.match(r"^\s*•\s*현재가\s*:", line):
                filtered_lines.append(line)
                continue
            # Common paired-price formats: keep SOXL/KODEX 200, drop only the inverse quote.
            line = re.sub(
                r"\s*[|/,·]\s*SOXS\b\s*(?:[:=]\s*)?(?:\$\s*)?[\d,.]*",
                "", line, flags=re.IGNORECASE
            )
            line = re.sub(
                r"\s*[|/,·]\s*(?:KODEX\s*)?인버스\b"
                r"(?:\s*\([^)]*\))?\s*(?:[:=]\s*)?[\d,.]*\s*원?",
                "", line, flags=re.IGNORECASE
            )
            if inverse_pattern.search(line):
                continue
        filtered_lines.append(line)

    filtered = re.sub(r"\n{3,}", "\n\n", "\n".join(filtered_lines)).strip()
    return (filtered or None), True

def _is_telegram_official_direction_status(message):
    """Allow only the canonical KOR/USA official direction status line."""
    lines = str(message or "").splitlines()
    first_line = lines[0] if lines else ""
    return bool(
        "[DIRECTION]" in first_line
        and any(
            marker in first_line
            for marker in (
                "[DECISION ENGINE]",
                "[PATTERN DETECTION ENGINE]",
                "[COMMON_PATTERN_ENGINE_V1]",
                "[PATTERN_DETECT_V1]",
                "[STRATEGY_PLUGIN_V1]",
                "[USA_BOS_3M_ONLY_V1]",
                "[KOR_BOS_3M_ONLY_V1]",
            )
        )
    )


def _is_official_direction_sheet_row(message):
    """Recognize official KOR/USA direction rows for TRADING publication."""
    text = str(message or "")
    return bool(
        re.search(
            r"(?m)^\s*(?:(?:🟢|🔴|🟡|🔵|⚪|🧭|🚨)\s+)?"
            r"\[(?:KOR|USA)\]\s+\[DIRECTION\]\s+"
            r"\[(?:DECISION ENGINE|PATTERN DETECTION ENGINE|COMMON_PATTERN_ENGINE_V1|PATTERN_DETECT_V1|STRATEGY_PLUGIN_V1|USA_BOS_3M_ONLY_V1|KOR_BOS_3M_ONLY_V1)\](?:\s|$)",
            text,
            flags=re.IGNORECASE,
        )
        or re.search(
            r"(?m)^\s*🧭\s*\[DIRECTION\]\s",
            text,
            flags=re.IGNORECASE,
        )
    )


def send_telegram_message(
    msg,
    manual_command=False,
    apply_direction_light=True,
    execution_fill=False,
):
    """3) 텔레그램: 실제 체결/청산/명령 응답 + 유효한 AI 판단만 전송."""
    # 10.27.05: KOR opening guard removed; valid KOR trade signals may be sent from 09:00.
    # Other non-trading/background message policy remains unchanged.
    _opening_warmup_mode = str(
        LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
    ).upper().strip()
    _msg_lower = str(msg or "").lower()

    # Preserve explicit Quant fallback diagnostics in the operational sheet.
    _sheet_operational_exception = "[usa quant fallback]" in _msg_lower
    if _sheet_operational_exception:
        try:
            log_to_sheet_col(COL_SUMM, str(msg), dedup_sec=10)
        except Exception as _sheet_log_error:
            log_to_file(
                f"⚠️ [TRADING_SHEET] Quant fallback 로그 저장 실패: "
                f"{type(_sheet_log_error).__name__}: {_sheet_log_error}"
            )

    _manual_command_output = bool(manual_command) or bool(
        getattr(_TELEGRAM_THREAD_CONTEXT, "manual_command", False)
    )
    # The broker execution layer sets execution_fill=True only after KIS fill
    # confirmation. Text parsing remains as backward compatibility for older callers.
    _verified_trade_fill = bool(execution_fill) or bool(
        re.search(r"(?:매수|매도)\s+(?:전량체결|부분체결)", str(msg))
        and ("체결시각" in str(msg) or "이번 체결" in str(msg) or "• 체결:" in str(msg))
    )
    _telegram_session_boundary = bool(
        "[SESSION]" in str(msg)
        and any(_session_word in str(msg) for _session_word in ("→", " 시작", " 종료", " 진행 중"))
    )
    _telegram_startup_notice = (
        "[BOOT]" in str(msg)
        or ("[SYSTEM]" in str(msg) and "SnowBall Engine 시작" in str(msg))
    )
    _telegram_first_line = str(msg or "").splitlines()[0] if str(msg or "").splitlines() else ""
    _telegram_pattern_engine_message = "[PATTERN DETECTION ENGINE]" in _telegram_first_line
    _telegram_decision_status = _is_telegram_official_direction_status(msg)
    _telegram_abcd_direction = (
        "[MARKET REGIME ABCD]" in str(msg)
        and "[DIRECTION]" in str(msg)
        and any(
            f"최종 매매신호: {_abcd_signal}" in str(msg)
            for _abcd_signal in ("BULLISH", "BEARISH", "WAIT")
        )
    )
    _telegram_market_timing = (
        (
            "[매매 타이밍]" in str(msg)
            and "[DIRECTION]" in str(msg)
            and "[DECISION ENGINE]" in str(msg)
        )
        or _telegram_abcd_direction
    )
    _telegram_startup_direction = (
        (
            "[STARTUP DIRECTION]" in str(msg)
            and _telegram_decision_status
        )
        or (
            "[SYSTEM RESTART]" in str(msg)
            and "[STARTUP DIRECTION]" in str(msg)
        )
    )
    _telegram_kor_crash_warning = (
        "[KOR] [CRASH EARLY WARNING]" in str(msg)
    )
    _telegram_30m_pattern_filter = "[30분 패턴 필터]" in _telegram_first_line or _telegram_pattern_engine_message
    # Standard confirmed strategy events are the one platform-owned trade message
    # format shared by every algorithm and are distinct from generic market chatter.
    _telegram_strategy_trade_signal = _is_telegram_strategy_trade_signal(msg)
    _telegram_usa_startup_restore = bool(
        "[USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 이전 Vertex Detection 최종 상태 복원" in str(msg)
        and "과거 상태 복원 전용이며 신규 매수·매도 주문 지시가 아닙니다." in str(msg)
        and "VERTEX DETECTION" in str(msg)
    )
    # Market-state chatter remains silent except for confirmed timing, execution,
    # startup, risk, or a standard strategy event delivered by the platform adapter.
    if not (
        _manual_command_output
        or _verified_trade_fill
        or _telegram_market_timing
        or _telegram_decision_status
        or _telegram_startup_direction
        or _telegram_kor_crash_warning
        or _telegram_30m_pattern_filter
        or _telegram_strategy_trade_signal
    ):
        return False

    # 11.30.02: Automatic Telegram alerts exclude SOXS and KODEX Inverse.
    # Manual command responses remain untouched; trade execution and data logic are unchanged.
    if (
        not _manual_command_output
        and not _verified_trade_fill
        and not _telegram_strategy_trade_signal
        and not _telegram_usa_startup_restore
        and not _telegram_decision_status
    ):
        _filtered_telegram_msg, _inverse_telegram_message = (
            _filter_inverse_etf_telegram_message(msg)
        )
        if _inverse_telegram_message and _filtered_telegram_msg is None:
            log_to_file(
                f"⏭️ [TELEGRAM INVERSE ETF EXCLUDED] 자동 역방향 ETF 알림 억제 "
                f"| prefix={str(msg).splitlines()[0][:120]}"
            )
            return True
        if _filtered_telegram_msg is not None:
            msg = _filtered_telegram_msg
            _msg_lower = str(msg or "").lower()

    # USA NY 20:00~21:00 is an exchange maintenance interval. KIS DAY is
    # nevertheless available from 10:00 KST on weekdays in standard time;
    # only actual KIS GAP periods (e.g. DST 09:00~10:00, weekends/holidays)
    # remain quiet below. It is never a synthetic-candle interval.
    # KIS 분봉/EMA/BOS/CHoCH 상태 계산은 data_thread에서 계속 진행하며,
    # 여기서는 일반 방향·관찰·세션 메시지만 차단한다. 실제 체결/주문 및 위험 알림,
    # 사용자가 직접 입력한 명령 응답은 예외로 보존한다.
    try:
        _telegram_gap_market = str(
            infer_telegram_market(str(msg), current_mode=_opening_warmup_mode) or ""
        ).upper().strip()
        if _telegram_gap_market not in ("USA", "KOR"):
            _telegram_gap_market = _opening_warmup_mode
        _telegram_usa_gap = (
            _telegram_gap_market == "USA"
            and get_usa_session() == "GAP"
        )
        if _telegram_usa_gap:
            LIVE_CONFIG["_USA_GAP_TELEGRAM_QUIET_ACTIVE"] = True
    except Exception as _telegram_gap_check_error:
        _telegram_usa_gap = False
        log_to_file(
            f"⚠️ [TELEGRAM GAP QUIET] 세션 확인 실패: "
            f"{type(_telegram_gap_check_error).__name__}: {_telegram_gap_check_error}"
        )

    _telegram_gap_execution = any(
        marker in str(msg)
        for marker in (
            "[체결]", "[주문 완료]", "[매수 완료]", "[매도 완료]",
            "[청산 완료]", "[손절 체결]", "[실제 체결]",
            "전량체결", "부분체결", "체결시각:",
        )
    )
    _telegram_gap_critical_markers = (
        "손절", "STOP LOSS", "STOP-LOSS", "STOP_LOSS", "[HARD STOP]", "[SOFT STOP]",
        "청산 실패", "청산 확인 실패", "청산 주문 실패", "청산 재시도",
        "강제 청산", "긴급 청산", "주문 실패", "주문 거부", "주문 오류",
        "주문 취소 실패", "체결 실패", "체결 확인 실패", "매도 체결 확인 실패",
        "매도 실패", "매수 실패", "주문 접수됨", "미체결", "체결 확인 중",
        "MARKET_CLOSE_FAIL", "ORDER_PENDING", "ORDER_FAIL", "ORDER_REJECT",
        "LIQUIDATION_FAIL", "[EXIT FAIL]",
        "[KIS API ERROR]", "계좌 조회 실패", "잔고 조회 실패", "예수금 조회 실패",
        "[RISK ALERT]", "[AUTO PROTECTION]",
    )
    _telegram_gap_critical = any(
        marker.lower() in _msg_lower for marker in _telegram_gap_critical_markers
    )

    _telegram_gap_recovery_boundary = bool(
        LIVE_CONFIG.get("_USA_GAP_TELEGRAM_QUIET_ACTIVE", False)
        and _telegram_gap_market == "USA"
        and "[SESSION]" in str(msg)
        and "USA DAY 주간거래" in str(msg)
        and "START" in str(msg)
        and not _telegram_session_boundary
    )
    if _telegram_gap_recovery_boundary and not _manual_command_output:
        log_to_file(
            "⏭️ [TELEGRAM GAP RECOVERY] USA DAY 경계 알림 억제 "
            "| 최신 방향 요약 1회로 통합"
        )
        # notify_market_session_boundaries treats this as handled, preventing a later replay.
        return True

    if _telegram_usa_gap and _telegram_startup_direction:
        log_event_keepalive(
            "USA_GAP_STARTUP_DIRECTION_EXEMPT",
            "✅ [TELEGRAM GAP EXEMPT] USA 재시작 방향 알림은 GAP 중에도 전송 허용",
            interval_sec=60,
        )

    if (
        _telegram_usa_gap
        and not _manual_command_output
        and not _telegram_gap_execution
        and not _telegram_gap_critical
        and not _telegram_session_boundary
        and not _telegram_startup_notice
        and not _telegram_startup_direction
        and not _telegram_decision_status
        and not _telegram_market_timing
        and not _telegram_kor_crash_warning
        and not _telegram_30m_pattern_filter
    ):
        log_to_file(
            f"⏭️ [TELEGRAM GAP QUIET] KIS DAY 미지원 GAP/주말·휴장 구간 일반 알림 억제 "
            f"| prefix={str(msg).splitlines()[0][:120]}"
        )
        # Treat intentional suppression as handled: do not retry or replay it at 10:00.
        return True

    # 10.21.02: Telegram은 매매·실제 실행 결과·수동 요청/명령 응답만 유지한다.
    _telegram_trade_or_execution = any(
        marker in str(msg)
        for marker in (
            "[매매]", "[매매 타이밍]", "[DIRECTION]", "[체결]", "[주문 완료]", "[매수 완료]",
            "[매도 완료]", "[청산 완료]", "[손절 체결]", "[실제 체결]",
            "[CRASH EARLY WARNING]",
        )
    )
    _telegram_background_only_markers = (
        "[SESSION]", "[BOOT]", "[SYSTEM]", "[MODE]", "[TRADING STATUS]",
        "[KOR DATA]", "[MARKET CLOSE]", "[SERVER START]", "[STARTUP STATUS]",
    )
    _background_only = any(
        marker.lower() in _msg_lower for marker in _telegram_background_only_markers
    )
    # 10.28.04: Send explicit session start/transition/end alerts even in trade-only mode.
    # In particular, the USA DAY -> PREMARKET transition marks the point when new
    # extended-hours price discovery begins; suppressing it leaves users seeing only DAY state.
    _telegram_session_boundary = bool(
        "[SESSION]" in str(msg)
        and any(_session_word in str(msg) for _session_word in ("→", " 시작", " 종료", " 진행 중"))
    )
    if (
        _background_only
        and not _telegram_trade_or_execution
        and not _manual_command_output
        and not _telegram_session_boundary
        and not _telegram_startup_notice
        and not _telegram_startup_direction
        and not _telegram_decision_status
    ):
        log_to_file(
            f"⏭️ [TELEGRAM TRADE-ONLY] 비매매 백그라운드 메시지 억제 "
            f"| prefix={str(msg).splitlines()[0][:100]}"
        )
        return False

    if (
        is_market_opening_warmup_active(_opening_warmup_mode)
        and not _telegram_market_timing
        and not _telegram_decision_status
        and not _telegram_startup_direction
        and not _telegram_kor_crash_warning
        and not _telegram_30m_pattern_filter
        and "[매매]" not in str(msg)
        and "[SESSION]" not in str(msg)
        and "시작 방향]" not in str(msg)
        and "시작 상태 복원]" not in str(msg)
        and "[USA MACRO MONITOR]" not in str(msg)
        and "[GLOBAL AI MARKET SHIFT]" not in str(msg)
        and "[GLOBAL LOCAL MARKET SHIFT]" not in str(msg)
        and "[GLOBAL NEWS ALERT]" not in str(msg)
    ):
        _opening_warmup_label = (
            "USA NY 09:30~09:39 / KST 22:30~22:39 (서머타임) · 23:30~23:39 (표준시)" if _opening_warmup_mode == "USA"
            else "KOR KST 09:00~09:09"
        )
        log_event_keepalive(
            f"{_opening_warmup_mode}_OPEN_WARMUP_TELEGRAM_SUPPRESSED",
            f"⏭️ [{_opening_warmup_mode} OPEN WARMUP] {_opening_warmup_label} — 비매매 Telegram 전송 생략",
            interval_sec=60,
        )
        return False

    token = CONFIG.get("TELEGRAM_TOKEN")
    chat_id = CONFIG.get("CHAT_ID")
    if not token or not chat_id:
        log_to_file("⚠️ [TELEGRAM] BOT TOKEN 또는 CHAT ID 미설정 — 발송 생략")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    # 9.28.18: Telegram 전송 시에만 구분자 "|"를 줄바꿈으로 표시한다.
    # 파일/콘솔 로그의 "|"는 그대로 유지하고, Telegram 가독성만 개선한다.
    # 11.11.01: Correct each BULLISH/BEARISH/NEUTRAL label before adding the
    # current market's authoritative EMA direction light to the message header.
    telegram_msg = format_direction_labels(str(msg).replace("|", "\n"))

    telegram_msg = re.sub(r"(?m)^[ \t]*https?://\S+[ \t]*$", "", telegram_msg)
    telegram_msg = re.sub(r"[ \t]{2,}", " ", telegram_msg)
    telegram_msg = re.sub(r"(?m)^[ \t]*[-•·:]?[ \t]*$", "", telegram_msg)
    telegram_msg = re.sub(r"\n{3,}", "\n\n", telegram_msg).strip()

    # 10.28.05: Make the current direction immediately visible in standard trade-alert titles.
    # Prefer the current Quant direction on restart recovery; otherwise use the final
    # direction shown on the trade alert's "방향" line (e.g. BEARISH → BULLISH).
    try:
        _telegram_title_lines = telegram_msg.splitlines()
        if (
            _telegram_title_lines
            and _telegram_title_lines[0].lstrip().startswith("📌 [매매]")
        ):
            _title_direction = ""
            _current_quant_match = re.search(
                r"현재\s*Quant\s+(BULLISH|BEARISH|NEUTRAL)\b",
                telegram_msg,
                flags=re.IGNORECASE,
            )
            if _current_quant_match:
                _title_direction = _current_quant_match.group(1).upper()
            else:
                _direction_line = next(
                    (
                        _line for _line in _telegram_title_lines
                        if re.search(r"방향\s*:", _line)
                    ),
                    "",
                )
                _direction_tokens = re.findall(
                    r"\b(BULLISH|BEARISH|NEUTRAL)\b",
                    _direction_line,
                    flags=re.IGNORECASE,
                )
                if _direction_tokens:
                    _title_direction = _direction_tokens[-1].upper()

            if _title_direction:
                _title = _telegram_title_lines[0].strip()
                # Avoid duplicating the tag if the alert already carries it.
                _title = re.sub(
                    r"\s*[—–-]\s*(?:🟢|🔴|🟡|⚪|⚫|❔)?\s*\[(?:BULLISH|BEARISH|NEUTRAL)\]\s*$",
                    "",
                    _title,
                    flags=re.IGNORECASE,
                )
                _title = re.sub(
                    r"\s*(?:🟢|🔴|🟡|⚪|⚫|❔)?\s*\[(?:BULLISH|BEARISH|NEUTRAL)\]\s*$",
                    "",
                    _title,
                    flags=re.IGNORECASE,
                )
                _title_direction_icon = {
                    "BULLISH": "🟢",
                    "BEARISH": "🔴",
                    "NEUTRAL": "🟡",
                }.get(_title_direction, "❔")
                _market_title_match = re.match(
                    r"^(📌\s*\[매매\]\s*(?:USA|KOR))\b(.*)$",
                    _title,
                    flags=re.IGNORECASE,
                )
                if _market_title_match:
                    _title_prefix = _market_title_match.group(1).strip()
                    # Second traffic light: direction reached by this trade transition.
                    _title_prefix = re.sub(
                        r"^📌",
                        _title_direction_icon,
                        _title_prefix,
                        count=1,
                    )
                    _title_suffix = _market_title_match.group(2).strip()
                    _telegram_title_lines[0] = (
                        f"{_title_prefix} — {_title_direction_icon} [{_title_direction}]"
                    )
                    # Keep any session suffix visible after the standardized title.
                    if _title_suffix:
                        _telegram_title_lines.insert(1, _title_suffix)
                else:
                    _telegram_title_lines[0] = (
                        f"{_title.rstrip()} — {_title_direction_icon} [{_title_direction}]"
                    )
                telegram_msg = "\n".join(_telegram_title_lines)
    except Exception as _telegram_title_error:
        log_to_file(
            f"⚠️ [TELEGRAM TITLE] 방향 제목 보정 실패: "
            f"{type(_telegram_title_error).__name__}: {_telegram_title_error}"
        )

    # Direction lights are for market-direction messages. Independent observers
    # such as the SOXL accumulation watcher may explicitly opt out.
    _telegram_direction = "UNKNOWN"
    if apply_direction_light:
        try:
            _telegram_current_mode = str(
                LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
            ).upper().strip()
            _telegram_market = infer_telegram_market(
                telegram_msg,
                current_mode=_telegram_current_mode,
            )
            _telegram_direction = resolve_telegram_final_direction(
                market=_telegram_market,
                current_mode=_telegram_current_mode,
                final_direction=(
                    LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
                    or LIVE_CONFIG.get("TREND_DIRECTION")
                ),
                usa_last_direction=LIVE_CONFIG.get("_USA_LAST_DIRECTIONAL_SIGNAL"),
            )
            telegram_msg = prepend_telegram_direction_light(
                telegram_msg,
                _telegram_direction,
            )
        except Exception as _telegram_direction_light_error:
            log_to_file(
                f"⚠️ [TELEGRAM DIRECTION LIGHT] 적용 실패: "
                f"{type(_telegram_direction_light_error).__name__}: "
                f"{_telegram_direction_light_error}"
            )

    # 11.27.09: Standardize the market-first title on every outgoing Telegram message.
    # Fill history body is restored verbatim. The Telegram-only title formatter
    # runs afterwards so verified execution alerts follow the same heading contract.
    if _verified_trade_fill:
        telegram_msg = str(msg)
        if apply_direction_light:
            telegram_msg = prepend_telegram_direction_light(
                telegram_msg,
                _telegram_direction,
            )
    telegram_msg = normalize_telegram_market_title(telegram_msg)
    telegram_msg = move_telegram_title_lights_to_front(telegram_msg)

    # 11.12.18: Escape literal <, > and & in message text before HTML parsing.
    # Intentional Telegram <b>/<i>/<code> tags remain intact; EMA5 < EMA10 comparisons
    # and other plain-text symbols no longer get interpreted as malformed HTML tags.
    telegram_msg = escape_telegram_html(telegram_msg)
    payload = {"chat_id": chat_id, "text": telegram_msg, "parse_mode": "HTML"}

    try:
        response = _telegram_post_with_retry(
            url, payload, label="HTML", attempts=3, timeout=4
        )
        if response is None:
            return False
        if response.ok:
            return True

        # Telegram 400은 대개 HTML parse 오류이므로 원문 오류를 먼저 기록한다.
        if response.status_code == 400:
            detail = str(getattr(response, "text", "") or "")[:500]
            log_to_file(f"⚠️ [TELEGRAM] HTML 발송 실패 400 | {detail}")

            # parse_mode 제거 후 재전송: 메시지 자체는 그대로 전달
            fallback_payload = {"chat_id": chat_id, "text": telegram_msg}
            fallback = _telegram_post_with_retry(
                url, fallback_payload, label="일반 텍스트", attempts=3, timeout=4
            )
            if fallback is not None and fallback.ok:
                log_to_file("✅ [TELEGRAM] HTML 실패 → 일반 텍스트 재전송 성공")
                return True

            if fallback is None:
                log_to_file("❌ [TELEGRAM] 일반 텍스트 재전송 실패 | 네트워크 오류")
            else:
                log_to_file(
                    f"❌ [TELEGRAM] 일반 텍스트 재전송도 실패 "
                    f"status={fallback.status_code} | {str(getattr(fallback, 'text', '') or '')[:500]}"
                )
            return False

        log_to_file(
            f"❌ [TELEGRAM] HTTP 발송 실패 "
            f"| status={response.status_code} "
            f"| {str(getattr(response, 'text', '') or '')[:500]}"
        )
        return False

    except Exception as e:
        # requests 예외 문자열에는 Telegram bot-token URL이 포함될 수 있으므로 제거한다.
        safe_error = str(e)
        safe_error = re.sub(
            r"https?://api\.telegram\.org/bot[^/\s]+/sendMessage",
            "https://api.telegram.org/bot<REDACTED>/sendMessage",
            safe_error,
        )
        if token:
            safe_error = safe_error.replace(str(token), "<REDACTED>")
        log_to_file(
            f"❌ [TELEGRAM] 알 수 없는 발송 예외 "
            f"| {type(e).__name__}: {safe_error[:300]}"
        )
        return False

def _sheet_direction_decision_value(
    direction, is_official_direction_row=False, market=None
):
    """Map an official direction to the intended ETF entry, not a fill result."""
    if not is_official_direction_row:
        return ""
    normalized = str(direction or "").upper().strip()
    market_code = str(market or "").upper().strip()
    if market_code == "USA":
        return {
            "BULLISH": "BUY SOXL",
            "BEARISH": "BUY SOXS",
            "WAIT": "WAIT",
            "NEUTRAL": "WAIT",
        }.get(normalized, "")
    if normalized == "BULLISH":
        return "BUY"
    if normalized == "BEARISH":
        return "SELL"
    if normalized in {"WAIT", "NEUTRAL"}:
        return "WAIT"
    return ""


def log_to_all(column, log_msgs, trend_direction=None):
    """중요 로그를 파일과 Google Sheets에 기록한다.

    trend_direction이 주어지면 메시지 문자열 재해석이나 전역 상태값보다
    해당 이벤트를 만든 확정 방향을 B열 TREND_DIRECTION에 우선 기록한다.
    """
    combined_msg = (
        "\n".join(str(m) for m in log_msgs if m)
        if isinstance(log_msgs, (list, tuple))
        else str(log_msgs)
    )
    if not combined_msg:
        return
    log_to_file(combined_msg)
    log_to_sheet_col(
        column,
        combined_msg,
        trend_direction=trend_direction,
    )

def update_trading_status(state=None, ticker=None, side=None, attempt=None, filled_qty=None, force=False, mode=None):
    """상태 변경은 즉시 기록하고, 동일 상태의 반복 로그는 30초 간격으로 제한."""
    global LAST_TRADING_STATUS_LOG_TS, LAST_TRADING_STATUS_LOG_SIGNATURE
    try:
        mode = str(mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "NONE").upper()
        ticker_text = str(ticker or "").upper().strip()
        # During dual-market execution, the main global direction belongs to USA.
        # For the four traded ETFs, derive the displayed target direction from the
        # actual market-specific instrument so a KOR order cannot display USA's state.
        if ticker_text in (KOR_LEV, USA_LEV):
            direction = "BULLISH"
        elif ticker_text in (KOR_INV, USA_INV):
            direction = "BEARISH"
        else:
            direction = str(
                LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION")
                or LIVE_CONFIG.get("TREND_DIRECTION")
                or "NEUTRAL"
            ).upper()
        if direction not in ("BULLISH","BEARISH","NEUTRAL"):
            direction = "NEUTRAL"

        # Keep the confirmed structural direction visible even while entry is
        # WAIT. The trade permission and ETF target are separate fields.
        direction_wait = False
        direction_status = ""
        if ticker is None:
            decisions = LIVE_CONFIG.get("_DIRECTION_DECISION_BY_MODE") or {}
            decision = decisions.get(mode) if isinstance(decisions, dict) else None
            if isinstance(decision, dict):
                decision_status = str(decision.get("status") or "WAIT").upper().strip()
                structure_direction = str(
                    decision.get("structure_direction") or "NEUTRAL"
                ).upper().strip()
                if structure_direction in ("BULLISH", "BEARISH"):
                    direction = structure_direction
                direction_wait = decision_status != "ALLOW"
                direction_status = decision_status
        if ticker is not None:
            TRADING_STATUS["ticker"] = ticker_text
        if side is not None:
            TRADING_STATUS["side"] = str(side).upper()
        if state is not None:
            TRADING_STATUS["state"] = str(state).upper()
        if attempt is not None:
            TRADING_STATUS["attempt"] = int(attempt)
        if filled_qty is not None:
            TRADING_STATUS["filled_qty"] = float(filled_qty or 0)

        now = time.time()
        TRADING_STATUS["last_update"] = now
        auto = "OFF(KIS 자동주문 차단)" if is_observation_mode() else "ON"
        session = _get_trading_session_label(mode)
        directional_target = _remember_last_directional_target(mode, direction)
        target_map = LIVE_CONFIG.get("_LAST_DIRECTIONAL_TARGET_BY_MODE") or {}
        remembered_target = (
            str(target_map.get(mode) or "").upper().strip()
            if isinstance(target_map, dict) else ""
        )
        target = "WAIT" if direction_wait else (directional_target or remembered_target or "-")
        stage = TRADING_STATUS.get("state") or "WAIT"
        attempt_text = f" | 보충 {int(TRADING_STATUS.get('attempt') or 0)}/6회" if stage=="BUYING" else ""
        filled = float(TRADING_STATUS.get("filled_qty") or 0)
        status_signature = (
            mode, session, direction, target, stage, attempt_text, filled, auto
        )
        same_status = status_signature == LAST_TRADING_STATUS_LOG_SIGNATURE
        if (
            not force
            and same_status
            and now - float(LAST_TRADING_STATUS_LOG_TS or 0) < TRADING_STATUS_LOG_INTERVAL_SEC
        ):
            return

        if direction_status:
            log_to_file(
                f"📌 [TRADING STATUS] {mode} | {session} | 주구조={direction} | "
                f"매매판정={direction_status} | 목표={target} | 단계={stage}{attempt_text} | "
                f"체결누적={filled:g}주 | 자동매매={auto}"
            )
        else:
            log_to_file(
                f"📌 [TRADING STATUS] {mode} | {session} | {direction} | "
                f"목표={target} | 단계={stage}{attempt_text} | "
                f"체결누적={filled:g}주 | 자동매매={auto}"
            )
        LAST_TRADING_STATUS_LOG_TS = now
        LAST_TRADING_STATUS_LOG_SIGNATURE = status_signature
    except Exception as e:
        log_to_file(f"⚠️ [TRADING STATUS] 기록 실패: {e}")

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

def _is_telegram_usa_vertex_notice(message):
    """Allow only strict observer-only Vertex Detection V3 notices."""
    text = str(message or "")
    title_is_vertex_notice = bool(
        re.search(
            r"(?m)^\s*(?:🟢|🔴)\s+\[USA\]\s+"
            r"\[VERTEX DETECTION\]\s+(?:BULLISH|BEARISH)\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    has_strategy_id = bool(
        re.search(
            r"(?m)^\s*•\s*알고리즘\s*:\s*VERTEX_DETECTION_V3\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    return title_is_vertex_notice and has_strategy_id

def _is_telegram_strategy_trade_signal(message):
    """Accept only confirmed platform trade events, including USA SOXL-labeled signals."""
    text = str(message or "")
    title_is_standard = bool(
        re.search(
            r"(?m)^\s*(?:🟢|🔴|🟠|🟡)?\s*\[(?:KOR|USA)\]\s+"
            r"\[매매\]\s+(?:BUY|SELL)\b",
            text,
            flags=re.IGNORECASE,
        )
    )
    title_is_usa_vertex = bool(
        re.search(
            r"(?m)^\s*(?:🟢|🔴|🟠|🟡)?\s*\[USA\]\s+"
            r"\[(?:VERTEX DETECTION|STR V1\.1) SIGNAL\]\s+(?:BULLISH|BEARISH)\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    title_is_usa_soxl = bool(
        re.search(
            r"(?m)^\s*(?:🟢|🔴|🟠|🟡)?\s*\[USA\]\s+"
            r"\[SOXL SIGNAL\]\s+(?:BULLISH|BEARISH)\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    has_strategy_id = bool(
        re.search(
            r"(?m)^\s*•\s*알고리즘\s*:\s*[A-Z0-9_.-]{3,80}\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    return (title_is_standard or title_is_usa_vertex or title_is_usa_soxl) and has_strategy_id

def _is_trade_signal_sheet_row(message):
    """Accept only confirmed KOR legacy or USA SOXL-labeled strategy trade-event titles."""
    text = str(message or "")
    title_line = next((line for line in text.splitlines() if line.strip()), "")
    title_line = re.sub(r"</?(?:b|strong)>|\*\*", "", title_line, flags=re.IGNORECASE).strip()
    is_standard_trade_event = bool(
        re.search(
            r"\[(?:KOR|USA)\]\s+\[매매\]\s+(?:BUY|SELL)\s+[A-Z0-9][A-Z0-9._-]*\s*$",
            title_line,
            flags=re.IGNORECASE,
        )
    )
    is_usa_vertex_trade_event = bool(
        re.search(
            r"\[USA\]\s+\[(?:VERTEX DETECTION|STR V1\.1) SIGNAL\]\s+(?:BULLISH|BEARISH)\s*$",
            title_line,
            flags=re.IGNORECASE,
        )
    )
    is_usa_soxl_trade_event = bool(
        re.search(
            r"\[USA\]\s+\[SOXL SIGNAL\]\s+(?:BULLISH|BEARISH)\s*$",
            title_line,
            flags=re.IGNORECASE,
        )
    )
    has_strategy_id = bool(
        re.search(
            r"(?m)^\s*•\s*알고리즘\s*:\s*[A-Z0-9_.-]{3,80}\s*$",
            text,
            flags=re.IGNORECASE,
        )
    )
    # Preserve the established KOR/legacy BUY-SELL rule. USA strategy titles
    # must also carry a strategy ID so generic direction chatter cannot pass.
    return is_standard_trade_event or ((is_usa_vertex_trade_event or is_usa_soxl_trade_event) and has_strategy_id)

def _is_telegram_trade_command_sheet_row(message):
    """Accept explicit Telegram trading commands for the TRADING audit history."""
    text = str(message or "")
    title_line = next((line for line in text.splitlines() if line.strip()), "")
    title_line = re.sub(r"</?(?:b|strong)>|\*\*", "", title_line, flags=re.IGNORECASE).strip()
    return bool(
        re.fullmatch(
            r"🕹️ \[(?:KOR|USA)\] \[TRADE COMMAND\] /(?:(?:auto)\s+(?:on|off)|(?:buy|b|bu|sell|se|switch|sw)\s+\S+(?:\s+\S+)*)",
            title_line,
            flags=re.IGNORECASE,
        )
    )

def _is_system_version_sheet_row(message):
    """Accept only the existing startup banner carrying the running source version."""
    text = str(message or "")
    title_line = next((line for line in text.splitlines() if line.strip()), "").strip()
    return bool(
        re.fullmatch(
            r"🚀 \[SYSTEM\](?: \[MARKET=(?:KOR|USA|KOR\+USA|NONE)\])? Starting SnowBall Engine Control System \(\d{1,2}\.\d{2}\.\d{2}\)\.\.\.",
            title_line,
            flags=re.IGNORECASE,
        )
    )

def log_to_sheet_col(col, trade_log_text, dedup_sec=None, trend_direction=None, on_complete=None):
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
    _sheet_title_line = next(
        (line for line in log_msg.splitlines() if line.strip()), ""
    )
    is_market_timing_row = bool(
        re.search(
            r"\[DIRECTION\].*(?:\[매매 타이밍\]|\[FAST TIMING\])",
            _sheet_title_line,
            flags=re.IGNORECASE,
        )
    )
    is_confirmed_fill_row = bool(
        re.search(r"(?:매수|매도)\s+(?:전량체결|부분체결)", log_msg)
        and ("체결시각" in log_msg or "이번 체결" in log_msg or "• 체결:" in log_msg)
    )
    # TRADING keeps confirmed strategy BUY/SELL decisions and the one process-start version row.
    # AUTO ON/OFF does not change decision auditing; restart/status-only notices stay out.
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
    is_system_version_row = _is_system_version_sheet_row(log_msg)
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
    is_telegram_trade_command_row = _is_telegram_trade_command_sheet_row(log_msg)
    # 10.21.28: Explicitly allow only these two AI operational exceptions in addition
    # to the existing trade/fill/session state rows; general AI analysis stays excluded.
    is_ai_api_error_row = bool(re.search(r"\[AI API 오류\]", log_msg, flags=re.IGNORECASE))
    is_quant_fallback_row = bool(re.search(r"\[USA QUANT FALLBACK\]", log_msg, flags=re.IGNORECASE))
    # 11.05.22: Confirmed direction state updates are first-class TRADING rows,
    # independent from whether a BUY/SELL timing alert or order was generated.
    is_direction_row = bool(
        _is_official_direction_sheet_row(log_msg)
        and not re.search(r"\[STARTUP DIRECTION\]", log_msg, flags=re.IGNORECASE)
    )
    # 11.13.04: A confirmed startup direction is a first-class direction audit row.
    is_start_direction_row = bool(
        re.search(r"\[STARTUP DIRECTION\]", log_msg, flags=re.IGNORECASE)
        or re.search(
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
    # 12.10.02: Keep restart direction snapshots out of TRADING; only confirmed
    # strategy trade decisions and the exact process-start version banner pass the row gate.
    if not (
        is_trade_signal_row
        or is_system_version_row
        or is_telegram_trade_command_row
        or is_direction_row
        or is_start_direction_row
        or is_final_direction_row
    ):
        return False

    # Resolve the event market before choosing B열. For trade lifecycle rows,
    # the traded ticker, not CURRENT_MODE, outranks the active global mode;
    # never borrow the other market's shared LIVE_CONFIG direction.
    _sheet_explicit_market_match = re.search(
        r"\[\s*MARKET\s*=\s*(KOR\+USA|KOR|USA|NONE)\s*\]",
        log_msg,
        flags=re.IGNORECASE,
    )
    _sheet_event_market_match = re.search(
        r"\[\s*(KOR|USA)\b[^\]]*\]",
        log_msg,
        flags=re.IGNORECASE,
    )
    _sheet_event_ticker_market = ""
    if (
        is_confirmed_fill_row or is_order_request_row
        or is_order_status_row or is_buy_attempt_row
    ):
        _sheet_event_text_upper = log_msg.upper()
        for _market_tickers, _ticker_market in (
            ((USA_LEV, USA_INV), "USA"),
            ((KOR_LEV, KOR_INV), "KOR"),
        ):
            if any(
                re.search(
                    rf"(?<![A-Z0-9]){re.escape(str(_ticker).upper())}(?![A-Z0-9])",
                    _sheet_event_text_upper,
                )
                for _ticker in _market_tickers
            ):
                _sheet_event_ticker_market = _ticker_market
                break
    _sheet_event_market_code = (
        _sheet_explicit_market_match.group(1).upper().replace(" ", "")
        if _sheet_explicit_market_match
        else _sheet_event_market_match.group(1).upper()
        if _sheet_event_market_match
        else _sheet_event_ticker_market
        or str(LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or "").upper().strip()
    )
    if _sheet_event_market_code not in ("USA", "KOR", "KOR+USA", "NONE"):
        _sheet_event_market_code = ""


    # 10.10.04: TRADING 탭 행은 이벤트 발생 시점의 방향/시장 타입을 스냅샷으로 기록한다.
    # 기존 구현은 비동기 worker 안에서 LIVE_CONFIG를 읽어, worker 실행 전에 방향이 바뀌면
    # 요약 메시지와 B열 TREND_DIRECTION이 서로 다른 값으로 저장될 수 있었다.
    sheet_trend_direction = str(
        LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL") or "NEUTRAL"
    ).upper().strip()
    if sheet_trend_direction not in ("BULLISH", "BEARISH", "NEUTRAL", "WAIT"):
        sheet_trend_direction = "WAIT" if is_direction_row else "NEUTRAL"

    # 관망모드/매매타이밍은 메시지 자체에 이벤트 방향이 명시되어 있으므로 이를 우선한다.
    _obs_direction_match = re.search(
        r"\[관망 모드\]\s*(BULLISH|BEARISH)\s*진입 후보",
        log_msg,
        flags=re.IGNORECASE,
    )
    _direction_row_match = re.search(
        r"(?:현재 상태|공식 방향|최종 방향|현재 방향)\s*[:：]?\s*"
        r"(?:🟢|🔴|🟡|⚪)?\s*(BULLISH|BEARISH|NEUTRAL|WAIT)\b",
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
    if _explicit_event_direction in ("BULLISH", "BEARISH", "NEUTRAL", "WAIT"):
        if sheet_trend_direction != _explicit_event_direction:
            log_to_file(
                f"🧭 [TRADING_SHEET_DIRECTION] event override "
                f"{sheet_trend_direction} → {_explicit_event_direction}"
            )
        sheet_trend_direction = _explicit_event_direction

    elif (
        _sheet_event_market_code in ("KOR", "USA")
        and (
            is_confirmed_fill_row or is_order_request_row
            or is_order_status_row or is_buy_attempt_row
        )
    ):
        # Order/fill history must use the latest cached Decision Engine result
        # for the traded market, not LIVE_CONFIG's currently selected market.
        _market_direction_result = DECISION_ENGINE.last_result(_sheet_event_market_code)
        _market_direction = str(
            (_market_direction_result or {}).get("direction") or ""
        ).upper().strip()
        if _market_direction in ("BULLISH", "BEARISH", "NEUTRAL", "WAIT"):
            if sheet_trend_direction != _market_direction:
                log_to_file(
                    f"🧭 [TRADING_SHEET_DIRECTION] {_sheet_event_market_code} "
                    f"market snapshot {sheet_trend_direction} → {_market_direction}"
                )
            sheet_trend_direction = _market_direction
        else:
            # No confirmed market-specific sample: do not write the other
            # market's potentially stale global direction into this trade row.
            sheet_trend_direction = "NEUTRAL"
            log_to_file(
                f"⚠️ [TRADING_SHEET_DIRECTION] {_sheet_event_market_code} "
                "market result unavailable; recorded NEUTRAL"
            )

    # 12.02.22: Store the shared KOR/USA Decision Engine under DIRECTION_ALGORITHM.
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

        # Verified broker requests, fills, and lifecycle rows always retain
        # their execution classification, even if their message contains a trade label.
        if is_order_request_row or is_buy_attempt_row or is_confirmed_fill_row or is_order_status_row:
            return "ORDER_EXECUTION"
        if is_buy_signal_row:
            return "STRATEGY_PLUGIN_V1"

        # Confirmed strategy trade signals carry the active strategy identifier.
        if is_trade_signal_row:
            strategy_match = re.search(
                r"(?m)^\s*•\s*알고리즘\s*:\s*([A-Z0-9_.-]{3,80})\s*$",
                text,
                flags=re.IGNORECASE,
            )
            if strategy_match:
                return strategy_match.group(1).upper()
            return "DECISION_ENGINE"

        # Preserve the actual strategy identity in official direction rows.
        # Startup snapshots expose the restored strategy in the source line;
        # live direction messages expose it in the title brackets.
        if (
            is_direction_row or is_market_timing_row
            or is_start_direction_row or is_final_direction_row
        ):
            source_match = re.search(
                r"(?mi)^\s*•\s*공식 엔진 출처:\s*([A-Z0-9_.-]{3,80})",
                text,
            )
            if source_match:
                return source_match.group(1).upper()
            title_match = re.search(
                r"(?m)^\s*(?:🟢|🔴|🟡|⚪)?\s*"
                r"\[(?:KOR|USA)\]\s+\[DIRECTION\]\s+"
                r"\[([A-Z0-9_.-]{3,80})\]",
                text,
                flags=re.IGNORECASE,
            )
            if title_match:
                return title_match.group(1).upper()
            return "STRATEGY_PLUGIN_V1"

        # 비방향 관찰 알림에 명시된 전용 관찰 라벨만 별도로 보존한다.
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
                        return "DECISION_ENGINE"
                    return "BOS_CHOCH_WATCH_5M"
                if entry_label in ("EMA20_1M", "EMA20_3M", "EMA20_5M", "EMA30_3M", "SESSION_EMA") and (
                    is_trade_signal_row or is_direction_row
                    or is_start_direction_row or is_final_direction_row
                    or is_buy_signal_row
                ):
                    return entry_label
                if re.fullmatch(r"[A-Z0-9_+-]+", entry_label):
                    return entry_label

        # Legacy fallback: all confirmed market-direction events belong to DECISION_ENGINE.
        if (
            is_direction_row
            or is_start_direction_row
            or is_final_direction_row
            or is_buy_signal_row
            or is_trade_signal_row
            or re.search(r"(?:최종\s*방향\s*엔진|확정\s*엔진)\s*:\s*[^\n]*BOS", text, re.IGNORECASE)
            or re.search(r"\bBOS\s*(?:FINAL|5M|5분)", upper)
        ):
            return "DECISION_ENGINE"

        if "SOX TREND PULLBACK" in upper or "SOX 추세" in text:
            return "SOX_TREND_PULLBACK"
        if "EMA520" in upper or "EMA5/EMA20" in upper or "EMA5/EMA10" in upper:
            return "DECISION_ENGINE"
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
    if is_market_timing_row and _sheet_event_market_code in ("KOR", "USA"):
        sheet_price_market_mode = _sheet_event_market_code

    is_usa_vertex_trade_row = bool(
        is_trade_signal_row
        and _sheet_event_market_code == "USA"
        and "[VERTEX DETECTION SIGNAL]" in log_msg.upper()
    )
    if is_usa_vertex_trade_row:
        # Direction is decided by SOXX Vertex Detection, but the displayed worksheet quote is SOXL
        # for both BULLISH and BEARISH structure events.
        sheet_price_market_mode = "USA"
        sheet_price_ticker = USA_LEV
    elif (
        (_is_direction_price_row or is_market_timing_row)
        and sheet_price_market_mode in ("KOR", "USA")
    ):
        if is_market_timing_row:
            sheet_price_ticker = (
                USA_LEV if sheet_price_market_mode == "USA" else KOR_LEV
            )
        elif sheet_trend_direction in ("BULLISH", "BEARISH"):
            if sheet_price_market_mode == "USA":
                # SOXL is the USA official EMA reference instrument.
                sheet_price_ticker = USA_LEV
            else:
                sheet_price_ticker = (
                    KOR_LEV if sheet_trend_direction == "BULLISH" else KOR_INV
                )
        elif sheet_price_market_mode == "USA":
            # Keep the SOXL reference quote visible even for WAIT and
            # restart-direction rows; this is display-only, not an order.
            sheet_price_ticker = USA_LEV

    # Preserve a price embedded in the event message as the event-time PRICE.
    sheet_event_price_snapshot = None
    if is_market_timing_row and sheet_price_ticker:
        timing_quote_match = re.search(
            r"(?m)^\s*•\s*현재가:\s*[^()\n]*\((?P<ticker>[^)]+)\)\s*(?P<currency>₩|\$)\s*(?P<price>[\d,]+(?:\.[\d]+)?)",
            log_msg,
        )
        if timing_quote_match:
            quoted_ticker = str(timing_quote_match.group("ticker") or "").upper().strip()
            if quoted_ticker == str(sheet_price_ticker).upper().strip():
                try:
                    quoted_price = float(
                        timing_quote_match.group("price").replace(",", "")
                    )
                    if quoted_price > 0:
                        sheet_event_price_snapshot = quoted_price
                except (TypeError, ValueError, OverflowError):
                    sheet_event_price_snapshot = None
    elif is_usa_vertex_trade_row:
        soxl_quote_match = re.search(
            r"(?m)^\s*•\s*SOXL 현재가:\s*\$(?P<price>[\d,]+(?:\.[\d]+)?)",
            log_msg,
        )
        if soxl_quote_match:
            try:
                quoted_price = float(soxl_quote_match.group("price").replace(",", ""))
                if quoted_price > 0:
                    sheet_event_price_snapshot = quoted_price
            except (TypeError, ValueError, OverflowError):
                sheet_event_price_snapshot = None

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
        event_market_mode, event_price_ticker, event_price_snapshot,
        completion_callback,
    ):
        inserted = False
        try:
            if _sheet_quota_is_blocked():
                return

            client = get_gspread_client()
            if not client:
                return

            sheet = client.open_by_key(CONFIG.get("SPREADSHEET_ID")).worksheet("TRADING")

            # Prefer the quote embedded in the timing alert; it is the event-time reference.
            try:
                event_price = float(event_price_snapshot or 0.0)
            except (TypeError, ValueError, OverflowError):
                event_price = 0.0
            if not (event_price > 0.0 and event_price < float("inf")):
                event_price = 0.0
            if event_price <= 0.0 and event_price_ticker and event_market_mode in ("KOR", "USA"):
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
                # F열은 손절률이 아니라 해당 이벤트가 발생한 시장을 표시한다.
                _market_header = (
                    str(header_values[5] or "").strip().upper()
                    if len(header_values) >= 6 else ""
                )
                if _market_header in (
                    "", "HARD_STOP_PERCENT", "HARD STOP PERCENT",
                    "STOP_LOSS_PERCENT", "STOP LOSS PERCENT",
                ):
                    try:
                        sheet.update_cell(1, 6, "MARKET")
                        while len(header_values) < 6:
                            header_values.append("")
                        header_values[5] = "MARKET"
                    except Exception as market_header_error:
                        log_to_file(
                            "⚠️ [TRADING_SHEET] F열 MARKET 제목 변경 실패: "
                            f"{market_header_error}"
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

                # Use the event-time market resolved before the async worker starts.
                event_market_code = _sheet_event_market_code
                new_row_data[5] = event_market_code

                # 9.22.14: B/E 컬럼 제거에 따라 설정/로그 컬럼을 2칸 왼쪽으로 이동
                new_row_data[8] = LIVE_CONFIG.get("MAX_DAILY_TRADES", 6)
                new_row_data[9] = ""
                new_row_data[10] = LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC", 180)
                new_row_data[11] = LIVE_CONFIG.get("MAX_DAILY_LOSS_PERCENT", 1.5)
                is_official_direction_row = bool(
                    is_direction_row or is_market_timing_row
                    or is_start_direction_row or is_final_direction_row
                )
                # Restored startup direction is display-only: keep column B as the
                # historical direction but column M as WAIT until a fresh evaluation.
                sheet_decision_direction = "WAIT" if is_start_direction_row else event_trend_direction
                new_row_data[12] = _sheet_direction_decision_value(
                    sheet_decision_direction,
                    is_official_direction_row,
                    event_market_code,
                )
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
            if callable(completion_callback):
                try:
                    completion_callback(bool(inserted))
                except Exception as callback_error:
                    log_to_file(
                        "⚠️ [TRADING_SHEET] 기록 완료 콜백 실패: "
                        f"{type(callback_error).__name__}: {callback_error}"
                    )

    threading.Thread(
        target=_worker,
        args=(
            now_str, c_idx, log_msg, dedup_key, ttl,
            sheet_trend_direction, sheet_direction_algorithm,
            sheet_price_market_mode, sheet_price_ticker, sheet_event_price_snapshot,
            on_complete,
        ),
        daemon=True,
    ).start()
    return True

def log_mode_keepalive(mode, raw_mode=None):
    """같은 모드 유지 로그는 일정 간격으로만 남긴다."""
    key = f"{mode}:{raw_mode}"
    now_ts = time.time()
    last_ts = _LAST_MODE_KEEPALIVE_LOG.get(key, 0.0)
    if now_ts - last_ts < MODE_KEEPALIVE_LOG_INTERVAL_SEC:
        return
    _LAST_MODE_KEEPALIVE_LOG[key] = now_ts
    # AUTO는 시트의 원시 설정값일 뿐, 실제 적용 시장을 표시할 때는
    # 절대로 AUTO를 노출하지 않는다.
    display_mode = str(mode or "NONE").upper()
    if display_mode == "AUTO":
        resolved = str(
            LIVE_CONFIG.get("CURRENT_MODE")
            or CURRENT_MODE
            or "NONE"
        ).upper()
        if resolved not in ("KOR", "USA", "NONE"):
            try:
                _raw_mode, _resolved_mode = resolve_session_mode()
                resolved = str(_resolved_mode or "NONE").upper()
            except Exception:
                resolved = "NONE"
        display_mode = resolved if resolved in ("KOR", "USA", "NONE") else "NONE"
    # 9.24.10: 유지 로그에도 실제 USA 세션(DAY/PREMARKET/REGULAR/AFTER)을 표시.
    if display_mode == "USA":
        current_usa_session = get_usa_session(_as_kst_datetime())
        msg = f"ℹ️ [MODE] 유지: USA | SESSION={current_usa_session} (MarketType=USA)"
    else:
        msg = f"ℹ️ [MODE] 유지: {display_mode} (MarketType={display_mode})"
    log_to_file(msg)

def log_event_keepalive(key, msg, interval_sec=EVENT_KEEPALIVE_LOG_INTERVAL_SEC):
    """반복 상태 이벤트는 일정 간격으로만 남긴다."""
    now_ts = time.time()
    last_ts = _LAST_EVENT_KEEPALIVE_LOG.get(key, 0.0)
    if last_ts > 0 and now_ts - last_ts < interval_sec:
        return
    _LAST_EVENT_KEEPALIVE_LOG[key] = now_ts
    log_to_file(msg)


def install_telegram_notification_runtime(namespace):
    """Install telegram_notification_runtime functions into the shared server namespace."""
    names = (
        "_sheet_quota_is_blocked",
        "_sheet_quota_mark_blocked",
        "_should_print_terminal_log",
        "log_to_file",
        "_telegram_post_with_retry",
        "_filter_inverse_etf_telegram_message",
        "send_telegram_message",
        "log_to_all",
        "update_trading_status",
        "get_gspread_client",
        "sheet_get_records",
        "_is_telegram_usa_vertex_notice",
        "_is_telegram_official_direction_status",
        "_is_official_direction_sheet_row",
        "_is_telegram_strategy_trade_signal",
        "_is_trade_signal_sheet_row",
        "_is_telegram_trade_command_sheet_row",
        "_is_system_version_sheet_row",
        "_sheet_direction_decision_value",
        "log_to_sheet_col",
        "log_mode_keepalive",
        "log_event_keepalive",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}