"""Minimal KOR/USA session metadata persistence; direction lives in Vertex V3 state."""
from __future__ import annotations

from server_runtime_binding import bind_server_function


def _load_engine_state_document():
    """Load only the session metadata document; legacy strategy directions are ignored."""
    default_state = {"version": 3, "updated_at": "", "sessions": {}}
    if not os.path.exists(STATE_PATH):
        return default_state
    try:
        data = read_json_state_file(STATE_PATH)
        if not isinstance(data, dict):
            return default_state
        sessions = data.get("sessions")
        if not isinstance(sessions, dict):
            # An old single-market state cannot be a source of current direction.
            return default_state
        safe_sessions = {}
        for mode in ("KOR", "USA"):
            item = sessions.get(mode)
            if not isinstance(item, dict):
                continue
            safe_sessions[mode] = {
                key: item[key]
                for key in (
                    "ts", "session_date", "ENGINE_RESET_DATE", "CURRENT_MODE",
                    "ENGINE_SESSION", "SESSION_OPEN_RESET_KEY", "SESSION_CLOSE_RESET_KEY",
                    "KOR_SESSION_NOTICE_KEY", "OPEN_WARMUP_SESSION_KEY",
                    "OPEN_WARMUP_RELEASED_KEY",
                )
                if key in item
            }
        return {
            "version": 3,
            "updated_at": str(data.get("updated_at") or ""),
            "sessions": safe_sessions,
        }
    except Exception as exc:
        log_to_file(f"⚠️ [SESSION STATE] 읽기 실패 — 기본 세션 메타데이터 사용: {type(exc).__name__}: {exc}")
        return default_state


def save_engine_state(preserve_last_direction=True):
    """Persist session/reset markers only; no indicator or direction state is stored."""
    del preserve_last_direction  # retained as a backwards-compatible call signature
    with STATE_SAVE_LOCK:
        try:
            mode = str(LIVE_CONFIG.get("CURRENT_MODE", "KOR") or "KOR").upper().strip()
            if mode not in ("KOR", "USA"):
                return False
            document = _load_engine_state_document()
            sessions = document.setdefault("sessions", {})
            reset_map = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
            reset_date = str(reset_map.get(mode) or _session_date(mode) or "")
            session_date = str(_session_date(mode) or "")
            item = {
                "ts": time.time(),
                "session_date": session_date,
                "ENGINE_RESET_DATE": reset_date,
                "CURRENT_MODE": mode,
                "ENGINE_SESSION": str(LIVE_CONFIG.get("_ENGINE_SESSION") or f"{mode}:{session_date}"),
                "SESSION_OPEN_RESET_KEY": str(LIVE_CONFIG.get("SESSION_OPEN_RESET_KEY") or ""),
                "SESSION_CLOSE_RESET_KEY": str(LIVE_CONFIG.get("SESSION_CLOSE_RESET_KEY") or ""),
                "KOR_SESSION_NOTICE_KEY": (
                    str(LIVE_CONFIG.get("_KOR_SESSION_NOTICE_KEY") or "") if mode == "KOR" else ""
                ),
                "OPEN_WARMUP_SESSION_KEY": str(LIVE_CONFIG.get(
                    "_KOR_OPEN_WARMUP_SESSION_KEY" if mode == "KOR" else "_USA_OPEN_WARMUP_SESSION_KEY", ""
                ) or ""),
                "OPEN_WARMUP_RELEASED_KEY": str(LIVE_CONFIG.get(
                    "_KOR_OPEN_WARMUP_RELEASED_KEY" if mode == "KOR" else "_USA_OPEN_WARMUP_RELEASED_KEY", ""
                ) or ""),
            }
            sessions[mode] = item
            document["version"] = 3
            document["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat()
            document["sessions"] = sessions
            write_json_state_file_atomic(STATE_PATH, document, ensure_ascii=False, indent=2, fsync=False)
            return True
        except Exception as exc:
            log_to_file(f"⚠️ [SESSION STATE] 저장 실패: {type(exc).__name__}: {exc}")
            return False


def apply_saved_engine_state(current_mode: str) -> str:
    """Restore session markers only. Legacy strategy direction is never restored."""
    mode = str(current_mode or "").upper().strip()
    if mode not in ("KOR", "USA"):
        return "invalid_mode"
    document = _load_engine_state_document()
    saved = (document.get("sessions") or {}).get(mode)
    LIVE_CONFIG["_STATE_RESTORED"] = False
    LIVE_CONFIG["_STATE_RESTORED_DIRECTION"] = "NEUTRAL"
    LIVE_CONFIG["_STATE_RESTORED_SESSION_DATE"] = ""
    LIVE_CONFIG["_STATE_RESTORED_TS"] = 0.0
    if not isinstance(saved, dict):
        return "none"
    today = str(_session_date(mode) or "")
    saved_date = str(saved.get("session_date") or "")
    if saved_date != today:
        return "stale"
    reset_map = LIVE_CONFIG.get("_ENGINE_RESET_DATE") or {}
    if not isinstance(reset_map, dict):
        reset_map = {}
    reset_map = dict(reset_map)
    reset_map[mode] = str(saved.get("ENGINE_RESET_DATE") or saved_date or today)
    LIVE_CONFIG["_ENGINE_RESET_DATE"] = reset_map
    LIVE_CONFIG["_ENGINE_SESSION"] = str(saved.get("ENGINE_SESSION") or f"{mode}:{today}")
    LIVE_CONFIG["SESSION_OPEN_RESET_KEY"] = str(saved.get("SESSION_OPEN_RESET_KEY") or "")
    LIVE_CONFIG["SESSION_CLOSE_RESET_KEY"] = str(saved.get("SESSION_CLOSE_RESET_KEY") or "")
    if mode == "KOR":
        LIVE_CONFIG["_KOR_SESSION_NOTICE_KEY"] = str(saved.get("KOR_SESSION_NOTICE_KEY") or "")
    LIVE_CONFIG[f"_{mode}_OPEN_WARMUP_SESSION_KEY"] = str(saved.get("OPEN_WARMUP_SESSION_KEY") or "")
    LIVE_CONFIG[f"_{mode}_OPEN_WARMUP_RELEASED_KEY"] = str(saved.get("OPEN_WARMUP_RELEASED_KEY") or "")
    return "restored"


def install_engine_state_runtime(namespace):
    """Install the session metadata persistence functions."""
    names = ("_load_engine_state_document", "save_engine_state", "apply_saved_engine_state")
    return {name: bind_server_function(globals()[name], namespace) for name in names}
