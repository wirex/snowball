"""Versioned KOR/USA engine-state schema, persistence, and recovery runtime."""
from __future__ import annotations

from server_runtime_binding import bind_server_function

def _load_engine_state_document():
    """trading_state.json을 읽어 시장별 상태 구조로 정규화한다."""
    default_state = {
        "version": 2,
        "updated_at": "",
        "sessions": {},
    }

    if not os.path.exists(STATE_PATH):
        return default_state

    try:
        data = read_json_state_file(STATE_PATH)

        if not isinstance(data, dict):
            return default_state

        sessions = data.get("sessions")
        if isinstance(sessions, dict):
            data.setdefault("version", 2)
            data.setdefault("updated_at", "")
            return data

        # 구버전(단일 시장 저장) 상태를 해당 시장 bucket으로 마이그레이션한다.
        legacy_mode = str(data.get("CURRENT_MODE") or "").upper().strip()
        if legacy_mode in ("KOR", "USA"):
            data = {
                "version": 2,
                "updated_at": data.get("updated_at", ""),
                "sessions": {
                    legacy_mode: {
                        "ts": data.get("ts", 0),
                        "session_date": data.get("session_date", ""),
                        "TREND_DIRECTION": data.get("TREND_DIRECTION", "NEUTRAL"),
                        "AI_TREND_DIRECTION": data.get("AI_TREND_DIRECTION", data.get("AI_FINAL_DIRECTION", "NEUTRAL")),
                        "AI_FINAL_DIRECTION": data.get("AI_FINAL_DIRECTION", data.get("AI_TREND_DIRECTION", "NEUTRAL")),
                        "PENDING_SIGNAL": data.get("PENDING_SIGNAL"),
                        "PENDING_COUNT": data.get("PENDING_COUNT", 0),
                        "PENDING_BAR_KEY": data.get("PENDING_BAR_KEY"),
                        "ST_FLIP_TS": data.get("ST_FLIP_TS", 0),
                        "LAST_CONFIRMED_SIGNAL": data.get("LAST_CONFIRMED_SIGNAL"),
                        "CURRENT_MODE": legacy_mode,
                        "ENGINE_SESSION": data.get("ENGINE_SESSION"),
                    }
                },
            }
            return data

        return default_state

    except Exception as e:
        log_to_file(f"⚠️ [STATE] 읽기 실패 → 빈 상태 사용: {e}")
        return default_state

def save_engine_state(preserve_last_direction=True):
    """KOR/USA 확정 신호를 저장한다.

    같은 거래일에 현재 런타임 값이 일시적으로 NEUTRAL로 흔들려도
    이미 확정된 BULLISH/BEARISH 방향을 저장 파일에서 잃지 않는다.
    단, 새 거래일 세션 초기화에서는 preserve_last_direction=False로
    의도적인 NEUTRAL 상태를 저장한다.
    """
    # data_thread / main loop / 기타 스레드가 동시에 상태를 저장할 수 있다.
    # 하나의 고정된 .tmp 파일을 공유하면 한 스레드가 os.replace()한 직후
    # 다른 스레드의 os.replace()가 FileNotFoundError가 될 수 있으므로
    # 저장 구간 전체를 직렬화한다.
    with STATE_SAVE_LOCK:
        try:
            mode = str(
                LIVE_CONFIG.get("CURRENT_MODE", "KOR") or "KOR"
            ).upper().strip()

            if mode not in ("KOR", "USA"):
                return

            state = _load_engine_state_document()
            sessions = state.get("sessions")
            if not isinstance(sessions, dict):
                sessions = {}
    
            now = time.time()
            session_date = _session_date(mode)
            _target_memory = LIVE_CONFIG.get("_LAST_DIRECTIONAL_TARGET_BY_MODE") or {}
            _saved_directional_target = (
                str(_target_memory.get(mode) or "").upper().strip()
                if isinstance(_target_memory, dict) else ""
            )
            _angle_memory = LIVE_CONFIG.get("_SESSION_EMA_LAST_VALID_ANGLE") or {}
            _saved_last_valid_angle = (
                dict(_angle_memory.get(mode) or {})
                if isinstance(_angle_memory, dict) and isinstance(_angle_memory.get(mode), dict)
                else {}
            )

            _confirmation_memory = LIVE_CONFIG.get("_SESSION_EMA_DIRECTION_CONFIRMATION_STATE") or {}
            _saved_ema_confirmation = (
                dict(_confirmation_memory.get(mode) or {})
                if isinstance(_confirmation_memory, dict)
                and isinstance(_confirmation_memory.get(mode), dict)
                else {}
            )

            current_trend = _ai_norm_direction(
                LIVE_CONFIG.get("TREND_DIRECTION", "NEUTRAL")
            )
            current_final = _ai_norm_direction(
                LIVE_CONFIG.get("FINAL_SIGNAL_DIRECTION", "NEUTRAL")
            )
            current_last_confirmed = _ai_norm_direction(
                LIVE_CONFIG.get("LAST_CONFIRMED_SIGNAL", "NEUTRAL")
            )

            previous = sessions.get(mode) if isinstance(sessions.get(mode), dict) else {}
            previous_date = str(previous.get("session_date") or "").strip()
            _reset_date_map = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
            if not isinstance(_reset_date_map, dict):
                _reset_date_map = {}
            engine_reset_date = str(
                _reset_date_map.get(mode)
                or previous.get("ENGINE_RESET_DATE")
                or previous_date
                or session_date
            ).strip() or session_date
            previous_reset_date = str(
                previous.get("ENGINE_RESET_DATE") or previous_date or ""
            ).strip()
            previous_reset_age = _engine_reset_age_days(
                mode, previous_reset_date, session_date
            )
            previous_state_within_reset_window = bool(
                previous_reset_age is not None
                and previous_reset_age < ENGINE_SESSION_RESET_INTERVAL_DAYS
            )

            previous_direction = "NEUTRAL"
            for _key in (
                "LAST_DIRECTIONAL_SIGNAL",
                "FINAL_SIGNAL_DIRECTION",
                "TREND_DIRECTION",
                "LAST_CONFIRMED_SIGNAL",
            ):
                _candidate = _ai_norm_direction(previous.get(_key, "NEUTRAL"))
                if _candidate in ("BULLISH", "BEARISH"):
                    previous_direction = _candidate
                    break

            effective_direction = "NEUTRAL"
            for _candidate in (
                current_final,
                current_trend,
                current_last_confirmed,
            ):
                if _candidate in ("BULLISH", "BEARISH"):
                    effective_direction = _candidate
                    break

            if (
                effective_direction == "NEUTRAL"
                and preserve_last_direction
                and previous_state_within_reset_window
                and previous_direction in ("BULLISH", "BEARISH")
            ):
                effective_direction = previous_direction
                log_to_file(
                    f"🛡️ [STATE SAVE] {mode} 일시적 NEUTRAL 저장 방지 → "
                    f"기존 {previous_direction} 유지"
                )

            sessions[mode] = {
                "ts": now,
                "session_date": session_date,
                "ENGINE_RESET_DATE": engine_reset_date,
                "TREND_DIRECTION": effective_direction,
                "FINAL_SIGNAL_DIRECTION": effective_direction,
                "LAST_DIRECTIONAL_SIGNAL": effective_direction,
                "LAST_DIRECTIONAL_TARGET": _saved_directional_target,
                "SESSION_EMA_LAST_VALID_ANGLE": _saved_last_valid_angle,
                "SESSION_EMA_DIRECTION_CONFIRMATION_STATE": _saved_ema_confirmation,
                "LAST_TIMING_ALERT_DIRECTION": dict(
                    LIVE_CONFIG.get("_LAST_TIMING_ALERT_DIRECTION", {}) or {}
                ),
                "LAST_TIMING_ALERT_RECORD": dict(
                    ((LIVE_CONFIG.get("_LAST_TIMING_ALERT_RECORD") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_LAST_TIMING_ALERT_RECORD"), dict) else {}
                ),
                # 11.05.22: Persist the last Direction notice per market/session to prevent restart duplicates.
                "LAST_DIRECTION_STATUS_NOTICE": (
                    dict((LIVE_CONFIG.get("_LAST_DIRECTION_STATUS_NOTICE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_LAST_DIRECTION_STATUS_NOTICE"), dict) else {}
                ),
                "TIMING_ALERT_LAST_TS": float(
                    LIVE_CONFIG.get("_TIMING_ALERT_LAST_TS", 0) or 0
                ),
                "AI_TREND_DIRECTION": _ai_norm_direction(
                    LIVE_CONFIG.get("AI_TREND_DIRECTION", "NEUTRAL")
                ),
                "AI_FINAL_DIRECTION": _ai_norm_direction(
                    LIVE_CONFIG.get("AI_FINAL_DIRECTION", "NEUTRAL")
                ),
                "PENDING_SIGNAL": LIVE_CONFIG.get("PENDING_SIGNAL"),
                "PENDING_COUNT": int(
                    LIVE_CONFIG.get("PENDING_COUNT", 0) or 0
                ),
                "PENDING_BAR_KEY": LIVE_CONFIG.get("PENDING_BAR_KEY"),
                "ST_FLIP_TS": float(
                    LIVE_CONFIG.get("ST_FLIP_TS", 0) or 0
                ),
                "LAST_CONFIRMED_SIGNAL": (
                    LIVE_CONFIG.get("LAST_CONFIRMED_SIGNAL")
                    if mode == "KOR" else {}
                ),
                # 10.16.09: 재시작 후에도 마지막 허용 전환 종가를 유지한다.
                "CLOSE_CHANGE_ANCHOR": dict(
                    ((LIVE_CONFIG.get("_CLOSE_CHANGE_ANCHOR_STATE") or {}).get(mode) or {})
                ),
                "FINAL_DIRECTION_EVENT_STATE": dict(
                    ((LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_FINAL_DIRECTION_EVENT_STATE"), dict) else {}
                ),
                "CURRENT_MODE": mode,
                "ENGINE_SESSION": LIVE_CONFIG.get(
                    "_ENGINE_SESSION",
                    f"{mode}:{session_date}",
                ),
                "SESSION_OPEN_RESET_KEY": str(
                    LIVE_CONFIG.get("SESSION_OPEN_RESET_KEY", "") or ""
                ),
                "SESSION_CLOSE_RESET_KEY": str(
                    LIVE_CONFIG.get("SESSION_CLOSE_RESET_KEY", "") or ""
                ),
                # 10.20.08: 국장 세션 시작 알림은 재시작 후에도 거래일당 1회만 전송한다.
                "KOR_SESSION_NOTICE_KEY": (
                    str(LIVE_CONFIG.get("_KOR_SESSION_NOTICE_KEY", "") or "")
                    if mode == "KOR" else ""
                ),
                # 10.14.16: 개장 워밍업 해제 이벤트는 프로세스 재시작 후에도 1회만 방출한다.
                "OPEN_WARMUP_SESSION_KEY": str(
                    LIVE_CONFIG.get(
                        "_KOR_OPEN_WARMUP_SESSION_KEY" if mode == "KOR"
                        else "_USA_OPEN_WARMUP_SESSION_KEY", ""
                    ) or ""
                ),
                "OPEN_WARMUP_RELEASED_KEY": str(
                    LIVE_CONFIG.get(
                        "_KOR_OPEN_WARMUP_RELEASED_KEY" if mode == "KOR"
                        else "_USA_OPEN_WARMUP_RELEASED_KEY", ""
                    ) or ""
                ),
                "_ST_CANDIDATE": LIVE_CONFIG.get(f"_{mode}_ST_CANDIDATE"),
                "_ST_CANDIDATE_BAR": LIVE_CONFIG.get(f"_{mode}_ST_CANDIDATE_BAR"),
                "_ST_CANDIDATE_COUNT": int(
                    LIVE_CONFIG.get(f"_{mode}_ST_CANDIDATE_COUNT", 0) or 0
                ),
                "_USA_ST_CANDIDATE": LIVE_CONFIG.get("_USA_ST_CANDIDATE"),
                "_USA_ST_CANDIDATE_BAR": LIVE_CONFIG.get("_USA_ST_CANDIDATE_BAR"),
                "_USA_ST_CANDIDATE_COUNT": int(
                    LIVE_CONFIG.get("_USA_ST_CANDIDATE_COUNT", 0) or 0
                ),
                "CHOP_BREAKER_STATE": dict(
                    ((LIVE_CONFIG.get("_CHOP_BREAKER_STATE") or {}).get(mode) or {})
                    if isinstance(LIVE_CONFIG.get("_CHOP_BREAKER_STATE"), dict) else {}
                ),
                # Persist only the small alert latch, not the rolling quote samples.
                "USA_EARLY_WARNING_ALERT_STATE": (
                    {
                        str(ticker): {
                            "last_direction": str(record.get("last_direction") or "").upper().strip(),
                            "last_session_date": str(record.get("last_session_date") or "").strip(),
                            "last_confirmed_direction": str(record.get("last_confirmed_direction") or "").upper().strip(),
                        }
                        for ticker, record in USA_EARLY_WARNING_STATE.items()
                        if isinstance(record, dict)
                        and str(record.get("last_session_date") or "").strip() == session_date
                    }
                    if mode == "USA" else {}
                ),
            }
    
            state["version"] = 2
            state["updated_at"] = datetime.now(
                ZoneInfo("Asia/Seoul")
            ).isoformat()
            state["sessions"] = sessions
            write_json_state_file_atomic(
                STATE_PATH,
                state,
                ensure_ascii=False,
                indent=2,
                fsync=False,
            )
        except Exception as e:
            log_to_file(f"⚠️ [STATE] 저장 실패: {e}")


def apply_saved_engine_state(current_mode: str) -> str:
    """같은 거래일의 해당 시장 상태만 복원하고, 다른 시장 상태는 절대 건드리지 않는다."""
    mode = str(current_mode or "").upper().strip()

    if mode not in ("KOR", "USA"):
        return "invalid_mode"

    LIVE_CONFIG["_STATE_RESTORED_SESSION_DATE"] = ""
    LIVE_CONFIG["_STATE_RESTORED_TS"] = 0.0

    if not os.path.exists(STATE_PATH):
        log_to_file(
            f"ℹ️ [STATE] 저장 파일 없음 → {mode} NEUTRAL에서 시작"
        )
        LIVE_CONFIG["_STATE_RESTORED"] = False
        LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
        return "none"

    try:
        state = _load_engine_state_document()
        sessions = state.get("sessions") or {}
        saved = sessions.get(mode)

        if not isinstance(saved, dict):
            log_to_file(
                f"ℹ️ [STATE] {mode} 저장 상태 없음 → 기존 방향 유지/초기값 사용"
            )
            LIVE_CONFIG["_STATE_RESTORED"] = False
            LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
            return "none"

        saved_date = str(saved.get("session_date") or "").strip()
        today = _session_date(mode)
        saved_reset_date = str(
            saved.get("ENGINE_RESET_DATE") or saved_date or today
        ).strip() or today
        reset_age_days = _engine_reset_age_days(
            mode, saved_reset_date, today
        )
        _reset_dates = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
        if not isinstance(_reset_dates, dict):
            _reset_dates = {}
        else:
            _reset_dates = dict(_reset_dates)
        _reset_dates[mode] = saved_reset_date
        LIVE_CONFIG["_ENGINE_RESET_DATE"] = _reset_dates

        saved_trend = _ai_norm_direction(
            saved.get("TREND_DIRECTION", "NEUTRAL")
        )
        saved_final = _ai_norm_direction(
            saved.get("FINAL_SIGNAL_DIRECTION", "NEUTRAL")
        )
        saved_last_directional = _ai_norm_direction(
            saved.get("LAST_DIRECTIONAL_SIGNAL", "NEUTRAL")
        )
        last_confirmed = _ai_norm_direction(
            saved.get("LAST_CONFIRMED_SIGNAL", "NEUTRAL")
        )
        # Preserve the saved Local AI status fields independently of the Quant direction.
        # Older state files may contain only AI_TREND_DIRECTION.
        saved_ai_direction = _ai_norm_direction(
            saved.get("AI_FINAL_DIRECTION", saved.get("AI_TREND_DIRECTION", "NEUTRAL"))
        )

        # 10.08.10: 같은 거래일에 저장된 실제 방향을 우선 복원한다.
        # 일시적인 NEUTRAL이 저장되어 있어도 마지막 BULLISH/BEARISH를 되살린다.
        saved_trend = "NEUTRAL"
        recovered_from = "NONE"
        for _candidate, _source in (
            (saved_final, "FINAL_SIGNAL_DIRECTION"),
            (saved_last_directional, "LAST_DIRECTIONAL_SIGNAL"),
            (last_confirmed, "LAST_CONFIRMED_SIGNAL"),
            (saved.get("TREND_DIRECTION", "NEUTRAL"), "TREND_DIRECTION"),
        ):
            _candidate = _ai_norm_direction(_candidate)
            if _candidate in ("BULLISH", "BEARISH"):
                saved_trend = _candidate
                recovered_from = _source
                break

        if reset_age_days is None or reset_age_days >= ENGINE_SESSION_RESET_INTERVAL_DAYS:
            log_to_file(
                f"ℹ️ [STATE] {mode} 엔진 상태 만료 "
                f"| 마지막 초기화={saved_reset_date} | 현재={today} "
                f"| 경과={reset_age_days}일 | saved={saved_trend}"
            )
            LIVE_CONFIG["_STATE_RESTORED"] = False
            LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
            _clear_directional_display_memory(mode)
            return "stale"
        # Restore display memory independently from the current live direction.
        _target_map = LIVE_CONFIG.get("_LAST_DIRECTIONAL_TARGET_BY_MODE")
        if not isinstance(_target_map, dict):
            _target_map = {}
            LIVE_CONFIG["_LAST_DIRECTIONAL_TARGET_BY_MODE"] = _target_map
        _saved_target = str(saved.get("LAST_DIRECTIONAL_TARGET") or "").upper().strip()
        _valid_targets = {
            str(_directional_target_ticker(mode, "BULLISH")).upper().strip(),
            str(_directional_target_ticker(mode, "BEARISH")).upper().strip(),
        }
        if _saved_target not in _valid_targets:
            _saved_target = _directional_target_ticker(mode, saved_trend)
        if _saved_target in _valid_targets:
            _target_map[mode] = _saved_target
        else:
            _target_map.pop(mode, None)

        _angle_map = LIVE_CONFIG.get("_SESSION_EMA_LAST_VALID_ANGLE")
        if not isinstance(_angle_map, dict):
            _angle_map = {}
            LIVE_CONFIG["_SESSION_EMA_LAST_VALID_ANGLE"] = _angle_map
        # 11.21.01: Restore the two-completed-bar EMA direction confirmation latch.
        _confirmation_map = LIVE_CONFIG.get("_SESSION_EMA_DIRECTION_CONFIRMATION_STATE")
        if not isinstance(_confirmation_map, dict):
            _confirmation_map = {}
        _saved_confirmation = saved.get("SESSION_EMA_DIRECTION_CONFIRMATION_STATE")
        if isinstance(_saved_confirmation, dict):
            _restored_confirmation = dict(_saved_confirmation)
            _restored_direction = _ai_norm_direction(
                _restored_confirmation.get("direction") or saved_trend
            )
            _restored_last_confirmed = _ai_norm_direction(
                _restored_confirmation.get("last_confirmed_direction")
                or _restored_direction
            )
            _restored_pending = _ai_norm_direction(
                _restored_confirmation.get("pending_direction")
            )
            try:
                _restored_pending_count = max(
                    0, int(_restored_confirmation.get("pending_count", 0) or 0)
                )
            except (TypeError, ValueError, OverflowError):
                _restored_pending_count = 0
            if _restored_pending not in ("BULLISH", "BEARISH") or _restored_pending_count > 1:
                _restored_pending = "NEUTRAL"
                _restored_pending_count = 0
            _confirmation_date = str(
                _restored_confirmation.get("session_date") or saved_date or ""
            ).strip()
            if _confirmation_date != today:
                _restored_pending = "NEUTRAL"
                _restored_pending_count = 0
                _restored_confirmation["last_bar_key"] = ""
            _restored_confirmation.update({
                "direction": _restored_direction,
                "last_confirmed_direction": _restored_last_confirmed,
                "pending_direction": (
                    _restored_pending if _restored_pending_count > 0 else ""
                ),
                "pending_count": _restored_pending_count,
                "session_date": today,
            })
            _confirmation_map[mode] = _restored_confirmation
        else:
            # Migrate existing state files without the two-bar latch.
            _confirmation_map[mode] = {
                "direction": saved_trend,
                "last_confirmed_direction": (
                    saved_trend if saved_trend in ("BULLISH", "BEARISH") else "NEUTRAL"
                ),
                "pending_direction": "",
                "pending_count": 0,
                "last_bar_key": "",
                "session_date": today,
            }
        LIVE_CONFIG["_SESSION_EMA_DIRECTION_CONFIRMATION_STATE"] = _confirmation_map

        _saved_angle = saved.get("SESSION_EMA_LAST_VALID_ANGLE")
        _angle_restored = False
        if isinstance(_saved_angle, dict):
            try:
                _angle_value = float(_saved_angle.get("angle_degrees"))
                _angle_session = str(_saved_angle.get("session") or "").upper().strip()
                _angle_date = str(_saved_angle.get("session_date") or saved_date or "").strip()
                _angle_age = _engine_reset_age_days(mode, _angle_date, today)
                if (
                    np.isfinite(_angle_value)
                    and _angle_session in ("DAY", "PREMARKET", "REGULAR", "AFTER")
                    and _angle_age is not None
                    and _angle_age < ENGINE_SESSION_RESET_INTERVAL_DAYS
                ):
                    _angle_map[mode] = {
                        "angle_degrees": _angle_value,
                        "session": _angle_session,
                        "session_date": _angle_date,
                        "bar_key": str(_saved_angle.get("bar_key") or ""),
                    }
                    _angle_restored = True
            except (TypeError, ValueError, OverflowError):
                _angle_restored = False
        if not _angle_restored:
            _angle_map.pop(mode, None)

        if saved_date and saved_date != today:
            log_to_file(
                f"🔄 [STATE] {mode} 이전 거래일 상태 이어받기 "
                f"{saved_date}→{today} | 마지막 엔진 초기화={saved_reset_date} "
                f"| 경과={reset_age_days}일 | saved={saved_trend}"
            )

        # Restore the same-day early-warning latch so a restart cannot repeat
        # an already delivered USA reversal observation.
        if mode == "USA":
            _saved_early_warning = saved.get("USA_EARLY_WARNING_ALERT_STATE") or {}
            if isinstance(_saved_early_warning, dict):
                for _ticker, _record in _saved_early_warning.items():
                    if not isinstance(_record, dict):
                        continue
                    _warning_direction = str(
                        _record.get("last_direction") or ""
                    ).upper().strip()
                    _warning_date = str(
                        _record.get("last_session_date") or ""
                    ).strip()
                    _warning_trend = str(
                        _record.get("last_confirmed_direction") or ""
                    ).upper().strip()
                    if (
                        _warning_direction in ("BULLISH", "BEARISH")
                        and _warning_date == today
                        and _warning_trend in ("BULLISH", "BEARISH", "NEUTRAL")
                    ):
                        _warning_history = USA_EARLY_WARNING_STATE.setdefault(
                            str(_ticker).upper().strip(), {"samples": []}
                        )
                        _warning_history["last_direction"] = _warning_direction
                        _warning_history["last_session_date"] = _warning_date
                        _warning_history["last_confirmed_direction"] = _warning_trend

        # 10.24.01: Restore same-trading-day chop lock and recent transition timestamps after restart.
        _saved_chop_state = saved.get("CHOP_BREAKER_STATE")
        _chop_state_map = LIVE_CONFIG.get("_CHOP_BREAKER_STATE") or {}
        if not isinstance(_chop_state_map, dict):
            _chop_state_map = {}
        if (
            isinstance(_saved_chop_state, dict)
            and str(_saved_chop_state.get("session_date") or "") == today
        ):
            _restored_chop = dict(_saved_chop_state)
            _window_sec = max(
                5 * 60.0,
                float(LIVE_CONFIG.get("CHOP_BREAKER_WINDOW_MINUTES", 45) or 45) * 60.0,
            )
            _chop_transitions = _restored_chop.get("transitions") or []
            if isinstance(_chop_transitions, list):
                _restored_chop["transitions"] = [
                    item for item in _chop_transitions
                    if isinstance(item, dict)
                    and 0 <= time.time() - float(item.get("ts", 0) or 0) <= _window_sec
                ][-20:]
            else:
                _restored_chop["transitions"] = []
            _chop_state_map[mode] = _restored_chop
            if bool(_restored_chop.get("paused", False)):
                log_to_file(
                    f"🛑 [CHOP CIRCUIT BREAKER RESTORE] {mode} "
                    f"당일 신규진입 중단 복원 | {_restored_chop.get('pause_reason') or '방향전환 반복'}"
                )
        else:
            _chop_state_map.pop(mode, None)
        LIVE_CONFIG["_CHOP_BREAKER_STATE"] = _chop_state_map

        # 10.18.9: restore USA's fixed reference price and one-flip latch across process restarts.
        if mode == "USA":
            _saved_fixed_state = saved.get("USA_FIXED_TREND_STATE")
            _fixed_state_ok = False
            if isinstance(_saved_fixed_state, dict):
                try:
                    _fixed_reference = float(_saved_fixed_state.get("reference_price"))
                except (TypeError, ValueError):
                    _fixed_reference = 0.0
                _fixed_direction = str(_saved_fixed_state.get("direction") or "").upper().strip()
                _fixed_initial_direction = str(_saved_fixed_state.get("initial_direction") or "").upper().strip()
                _fixed_state_ok = (
                    str(_saved_fixed_state.get("session_date") or "") == today
                    and _fixed_direction in ("NEUTRAL", "BULLISH", "BEARISH")
                    and _fixed_initial_direction in ("NEUTRAL", "BULLISH", "BEARISH")
                    and _fixed_reference > 0
                )
            LIVE_CONFIG["_USA_FIXED_TREND_STATE"] = (
                dict(_saved_fixed_state) if _fixed_state_ok else {}
            )

        # 10.16.09: 같은 거래일의 방향 전환 기준가를 복원한다. 구버전 상태에는 없으므로 안전하게 미설정한다.
        _close_anchor_states = LIVE_CONFIG.get("_CLOSE_CHANGE_ANCHOR_STATE") or {}
        _saved_close_anchor = saved.get("CLOSE_CHANGE_ANCHOR")
        _restored_close_anchor = {
            "price": None, "bar_key": "", "direction": "NEUTRAL", "session_date": today,
        }
        if isinstance(_saved_close_anchor, dict):
            try:
                _saved_anchor_price = float(_saved_close_anchor.get("price"))
            except (TypeError, ValueError):
                _saved_anchor_price = None
            _saved_anchor_direction = str(
                _saved_close_anchor.get("direction") or "NEUTRAL"
            ).upper().strip()
            _saved_anchor_date = str(
                _saved_close_anchor.get("session_date") or saved_date
            ).strip()
            _saved_anchor_age_days = _engine_reset_age_days(
                mode, _saved_anchor_date, today
            )
            if (
                _saved_anchor_price is not None
                and _saved_anchor_price > 0
                and _saved_anchor_direction in ("BULLISH", "BEARISH")
                and _saved_anchor_age_days is not None
                and _saved_anchor_age_days < ENGINE_SESSION_RESET_INTERVAL_DAYS
                and reset_age_days is not None
                and reset_age_days < ENGINE_SESSION_RESET_INTERVAL_DAYS
            ):
                _restored_close_anchor = {
                    "price": _saved_anchor_price,
                    "bar_key": str(_saved_close_anchor.get("bar_key") or ""),
                    "direction": _saved_anchor_direction,
                    "session_date": today,
                }
        _close_anchor_states[mode] = _restored_close_anchor
        LIVE_CONFIG["_CLOSE_CHANGE_ANCHOR_STATE"] = _close_anchor_states

        # 10.14.16: 같은 거래일의 개장 워밍업 상태도 복구해 반복 방출을 막는다.
        _open_warmup_session_key = str(
            saved.get("OPEN_WARMUP_SESSION_KEY") or ""
        ).strip()
        _open_warmup_released_key = str(
            saved.get("OPEN_WARMUP_RELEASED_KEY") or ""
        ).strip()
        if mode == "KOR":
            LIVE_CONFIG["_KOR_OPEN_WARMUP_SESSION_KEY"] = _open_warmup_session_key
            LIVE_CONFIG["_KOR_OPEN_WARMUP_RELEASED_KEY"] = _open_warmup_released_key
        else:
            LIVE_CONFIG["_USA_OPEN_WARMUP_SESSION_KEY"] = _open_warmup_session_key
            LIVE_CONFIG["_USA_OPEN_WARMUP_RELEASED_KEY"] = _open_warmup_released_key

        age = max(
            0,
            int(
                time.time()
                - float(saved.get("ts", 0) or 0)
            ),
        )

        # 11.27.18: Remove obsolete KOR restore guard cleanup; saved-state recovery
        # must not reference a deleted runtime guard mapping.
        LIVE_CONFIG["TREND_DIRECTION"] = saved_trend
        LIVE_CONFIG["FINAL_SIGNAL_DIRECTION"] = saved_trend
        LIVE_CONFIG["LAST_CONFIRMED_SIGNAL"] = (
            saved_trend
            if saved_trend in ("BULLISH", "BEARISH")
            else None
        )
        LIVE_CONFIG["_LAST_TIMING_ALERT_DIRECTION"] = dict(
            saved.get("LAST_TIMING_ALERT_DIRECTION", {}) or {}
        )
        # 11.05.22: Restore the per-session Direction notice dedupe record.
        _saved_direction_notice = saved.get("LAST_DIRECTION_STATUS_NOTICE")
        if isinstance(_saved_direction_notice, dict):
            _direction_notice_state = LIVE_CONFIG.setdefault("_LAST_DIRECTION_STATUS_NOTICE", {})
            _direction_notice_state[mode] = dict(_saved_direction_notice)

        # 10.20.10: 성공한 마지막 매매 알림/발생시각을 같은 세션에서 복원한다.
        # 이전 버전 상태에는 원문이 없으므로 성공 전송 로그를 먼저 찾고,
        # 그마저 없을 때만 기존 저장 timestamp를 보조값으로 사용한다.
        _timing_records = LIVE_CONFIG.setdefault("_LAST_TIMING_ALERT_RECORD", {})
        _saved_timing_direction = _last_timing_direction_for_mode(
            saved.get("LAST_TIMING_ALERT_DIRECTION", {}) or {}, mode
        )
        _saved_timing_ts = 0.0
        try:
            _saved_timing_ts = float(saved.get("TIMING_ALERT_LAST_TS", 0) or 0)
        except (TypeError, ValueError):
            _saved_timing_ts = 0.0
        _saved_timing_record = saved.get("LAST_TIMING_ALERT_RECORD")
        _timing_record_ok = False
        if (
            saved_trend in ("BULLISH", "BEARISH")
            and _saved_timing_direction == saved_trend
            and isinstance(_saved_timing_record, dict)
            and str(_saved_timing_record.get("direction") or "").upper().strip() == saved_trend
            and str(_saved_timing_record.get("session_date") or "").strip() == today
        ):
            try:
                _saved_record_ts = float(_saved_timing_record.get("signal_ts") or 0)
                _saved_record_dt = datetime.fromtimestamp(
                    _saved_record_ts, ZoneInfo("Asia/Seoul")
                )
                _timing_record_ok = (
                    _saved_record_ts > 0
                    and _saved_record_ts <= time.time() + 5
                    and time.time() - _saved_record_ts <= 24 * 3600
                    and _session_date_for_timestamp(mode, _saved_record_dt) == today
                )
            except Exception:
                _timing_record_ok = False
        if _timing_record_ok:
            _timing_records[mode] = dict(_saved_timing_record)
        else:
            _timing_records.pop(mode, None)
            if (
                saved_trend in ("BULLISH", "BEARISH")
                and _saved_timing_direction == saved_trend
            ):
                _legacy_record = _recover_legacy_timing_alert_from_logs(
                    mode, today, _saved_timing_direction
                )
                if not _legacy_record and _saved_timing_ts > 0:
                    try:
                        _legacy_dt = datetime.fromtimestamp(
                            _saved_timing_ts, ZoneInfo("Asia/Seoul")
                        )
                        if (
                            _session_date_for_timestamp(mode, _legacy_dt) == today
                            and time.time() - _saved_timing_ts <= 24 * 3600
                            and _saved_timing_ts <= time.time() + 5
                        ):
                            _legacy_session = (
                                "REGULAR" if mode == "KOR"
                                else get_usa_session(_legacy_dt)
                            )
                            _legacy_time = _legacy_dt.strftime("%Y-%m-%d %H:%M:%S")
                            _legacy_label = (
                                "BULLISH (상승)" if _saved_timing_direction == "BULLISH"
                                else "BEARISH (하락)"
                            )
                            _legacy_record = {
                                "direction": _saved_timing_direction,
                                "execution_direction": _saved_timing_direction,
                                "signal_ts": _saved_timing_ts,
                                "signal_time_kst": _legacy_time,
                                "session_date": today,
                                "session": _legacy_session,
                                "message": (
                                    f"📌 [매매] {mode} | {_legacy_session} (이전 상태 복원)\n"
                                    f"• 방향: 이전 알림 → {_legacy_label}\n"
                                    "• 구버전 상태 파일에서 복원한 신호입니다."
                                ),
                                "recovered_from": "LEGACY_STATE",
                            }
                    except Exception:
                        _legacy_record = None
                if isinstance(_legacy_record, dict):
                    _timing_records[mode] = dict(_legacy_record)
                    log_to_file(
                        f"🔄 [STARTUP SIGNAL RESTORE] {mode} 이전 매매 알림 복구 "
                        f"| direction={_legacy_record.get('direction')} "
                        f"| time={_legacy_record.get('signal_time_kst')}"
                    )

        # 10.08.08: 횟수 제한 상태는 복원하지 않는다.
        # 10분 재전환 쿨다운에 필요한 마지막 Telegram 시각만 복원한다.
        LIVE_CONFIG["_TIMING_ALERT_LAST_TS"] = float(
            saved.get("TIMING_ALERT_LAST_TS", 0) or 0
        )

        LIVE_CONFIG["AI_TREND_DIRECTION"] = saved_ai_direction
        LIVE_CONFIG["AI_FINAL_DIRECTION"] = saved_ai_direction

        LIVE_CONFIG["PENDING_SIGNAL"] = saved.get("PENDING_SIGNAL")
        LIVE_CONFIG["PENDING_COUNT"] = int(
            saved.get("PENDING_COUNT", 0) or 0
        )
        LIVE_CONFIG["PENDING_BAR_KEY"] = saved.get(
            "PENDING_BAR_KEY"
        )
        LIVE_CONFIG["ST_FLIP_TS"] = float(
            saved.get("ST_FLIP_TS", 0) or 0
        )
        # LAST_CONFIRMED_SIGNAL은 위에서 방향성 값으로 정규화해 복원했다.
        LIVE_CONFIG["SESSION_OPEN_RESET_KEY"] = str(
            saved.get("SESSION_OPEN_RESET_KEY", "") or ""
        )
        LIVE_CONFIG["SESSION_CLOSE_RESET_KEY"] = str(
            saved.get("SESSION_CLOSE_RESET_KEY", "") or ""
        )
        if mode == "KOR":
            LIVE_CONFIG["_KOR_SESSION_NOTICE_KEY"] = str(
                saved.get("KOR_SESSION_NOTICE_KEY", "") or ""
            )
        LIVE_CONFIG["_ENGINE_SESSION"] = f"{mode}:{today}"

        # KOR/USA 레거시 추세엔진 후보를 같은 세션에서 복원한다.
        # 구버전 파일은 USA 전용 키만 갖고 있다.
        candidate = saved.get("_ST_CANDIDATE")
        candidate_bar = saved.get("_ST_CANDIDATE_BAR")
        candidate_count = saved.get("_ST_CANDIDATE_COUNT")
        if mode == "USA":
            if candidate is None:
                candidate = saved.get("_USA_ST_CANDIDATE")
            if candidate_bar is None:
                candidate_bar = saved.get("_USA_ST_CANDIDATE_BAR")
            if candidate_count is None:
                candidate_count = saved.get("_USA_ST_CANDIDATE_COUNT", 0)
        LIVE_CONFIG[f"_{mode}_ST_CANDIDATE"] = candidate
        LIVE_CONFIG[f"_{mode}_ST_CANDIDATE_BAR"] = candidate_bar
        LIVE_CONFIG[f"_{mode}_ST_CANDIDATE_COUNT"] = int(candidate_count or 0)

        LIVE_CONFIG["_STATE_RESTORED"] = (
            saved_trend in ("BULLISH", "BEARISH")
        )
        LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = saved_trend
        LIVE_CONFIG["_STATE_RESTORED_SESSION_DATE"] = (
            saved_date if saved_trend in ("BULLISH", "BEARISH") else ""
        )
        try:
            LIVE_CONFIG["_STATE_RESTORED_TS"] = (
                float(saved.get("ts", 0) or 0)
                if saved_trend in ("BULLISH", "BEARISH") else 0.0
            )
        except (TypeError, ValueError, OverflowError):
            LIVE_CONFIG["_STATE_RESTORED_TS"] = 0.0

        LIVE_CONFIG["_STATE_RESTORED"] = saved_trend in ("BULLISH", "BEARISH")

        restore_msg = (
            f"✅ [STATE] {age}초 전 상태 복원 | "
            f"{mode} {saved_trend} | {today} | from={recovered_from}"
        )
        log_to_all(COL_SUMM, restore_msg)

        # 10.13.11: 복원 방향은 직전 저장값일 뿐 현재 방향이 아니다.
        # 서버 재시작 직후 저장된 BULLISH/BEARISH를 Telegram 현재 상태처럼 보내지 않고,
        # 최신 Quant 계산으로 방향이 확인된 경우에만 별도 상태/전환 알림을 보낸다.
        log_to_file(
            f"ℹ️ [STATE] 저장 방향 Telegram 알림 생략 | "
            f"{mode} {saved_trend} | 최신 Quant 확인 후 현재 방향 알림"
        )

        return "restored"

    except Exception as e:
        log_to_file(
            f"⚠️ [STATE] {mode} 상태 복원 실패: {e}"
        )
        LIVE_CONFIG["_STATE_RESTORED"] = False
        LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
        return "error"


def install_engine_state_runtime(namespace):
    """Install engine-state functions into the shared server namespace."""
    names = (
        "_load_engine_state_document",
        "save_engine_state",
        "apply_saved_engine_state",
    )
    return {
        name: bind_server_function(globals()[name], namespace)
        for name in names
    }
