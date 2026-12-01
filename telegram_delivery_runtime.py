"""Telegram message transport, filtering and logging fan-out runtime."""
from server_runtime_binding import bind_server_function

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
    """Hide inverse-ETF alerts from Telegram while retaining bullish ETF messages."""
    raw = str(message or "")
    inverse_pattern = re.compile(
        r"(?<![A-Z0-9])SOXS(?![A-Z0-9])|KODEX\s*인버스|(?<!\d)114800(?!\d)|(?<![가-힣A-Za-z])인버스(?![가-힣A-Za-z])",
        flags=re.IGNORECASE,
    )
    if not inverse_pattern.search(raw):
        return raw, False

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
    _telegram_decision_status = (
        "[DECISION ENGINE]" in str(msg)
        and "[DIRECTION]" in str(msg)
    )
    # Transaction fills remain the normal automatic alert policy. Explicit
    # startup/session and 24h direction-state changes are operational exceptions.
    if not (
        _manual_command_output
        or _verified_trade_fill
        or _telegram_session_boundary
        or _telegram_startup_notice
        or _telegram_decision_status
    ):
        return False

    # 11.30.02: Automatic Telegram alerts exclude SOXS and KODEX Inverse.
    # Manual command responses remain untouched; trade execution and data logic are unchanged.
    if not _manual_command_output and not _verified_trade_fill:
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

    # 11.12.03: USA KST 07:00~10:00 GAP은 계산 공백이 아니라 사용자 알림 공백이다.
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

    if (
        _telegram_usa_gap
        and not _manual_command_output
        and not _telegram_gap_execution
        and not _telegram_gap_critical
        and not _telegram_session_boundary
        and not _telegram_startup_notice
        and not _telegram_decision_status
    ):
        log_to_file(
            f"⏭️ [TELEGRAM GAP QUIET] USA KST 07:00~10:00 일반 알림 억제 "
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
        and not _telegram_decision_status
    ):
        log_to_file(
            f"⏭️ [TELEGRAM TRADE-ONLY] 비매매 백그라운드 메시지 억제 "
            f"| prefix={str(msg).splitlines()[0][:100]}"
        )
        return False

    if (
        is_market_opening_warmup_active(_opening_warmup_mode)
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
    telegram_msg = normalize_telegram_market_title(telegram_msg)
    # Purpose/category overlays removed; automatic trade output mirrors worksheet fill history.

    # Fill history must remain byte-for-byte identical to the worksheet's SUMMARY text.
    if _verified_trade_fill:
        telegram_msg = str(msg)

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



def install_telegram_delivery_runtime(namespace):
    names = (
        "_telegram_post_with_retry",
        "_filter_inverse_etf_telegram_message",
        "send_telegram_message",
        "log_to_all",
    )
    return {name: bind_server_function(globals()[name], namespace) for name in names}
