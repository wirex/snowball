"""Persist daily trading risk state across server restarts.

The trading engine keeps its active daily counters in server.py globals for
backwards compatibility. This module snapshots those globals together with
market-scoped equity baselines and re-entry/whipsaw guards so a process restart
cannot silently reset the day's risk limits.
"""
from __future__ import annotations

import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from server_runtime_binding import bind_server_function


def _daily_risk_float(value, default=0.0):
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else float(default)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _daily_risk_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _daily_risk_dict(value):
    return dict(value) if isinstance(value, dict) else {}


def _daily_risk_fail_closed(message):
    global TRADING_SHUTDOWN_TODAY
    TRADING_SHUTDOWN_TODAY = True
    LIVE_CONFIG["DAILY_RISK_STATE_RESTORE_ERROR"] = True
    log_to_file(
        "🛑 [DAILY RISK STATE] 저장/복원 상태를 신뢰할 수 없음 — 신규 자동진입 차단 "
        f"| {message}"
    )


def _daily_risk_resolve_mode(mode=None):
    market = str(
        mode or LIVE_CONFIG.get("CURRENT_MODE") or CURRENT_MODE or ""
    ).upper().strip()
    if market in ("KOR", "USA"):
        return market
    try:
        _, resolved = resolve_session_mode()
        resolved = str(resolved or "").upper().strip()
        if resolved in ("KOR", "USA"):
            return resolved
    except Exception:
        pass
    return ""


def _daily_risk_read_document():
    path = DAILY_RISK_STATE_PATH
    if not os.path.exists(path):
        return {"version": 1, "sessions": {}}
    document = read_json_state_file(path)
    if not isinstance(document, dict) or document.get("version") != 1:
        raise ValueError("unsupported or malformed daily risk state document")
    sessions = document.get("sessions")
    if not isinstance(sessions, dict):
        raise ValueError("daily risk state has no sessions map")
    return document


def has_current_daily_risk_state(mode=None):
    """Whether a valid snapshot already exists for this market's current session."""
    market = _daily_risk_resolve_mode(mode)
    if market not in ("KOR", "USA"):
        return False
    try:
        with DAILY_RISK_STATE_LOCK:
            if not os.path.exists(DAILY_RISK_STATE_PATH):
                return False
            document = _daily_risk_read_document()
            record = (document.get("sessions") or {}).get(market)
        if not isinstance(record, dict):
            return False
        return str(record.get("session_date") or "").strip() == str(_session_date(market))
    except Exception as exc:
        _daily_risk_fail_closed(f"읽기 실패: {type(exc).__name__}: {exc}")
        return False


def save_daily_risk_state(mode=None, reason="UPDATE", reset_invalid=False):
    """Atomically persist the active market's daily limits and guards."""
    market = _daily_risk_resolve_mode(mode)
    if market not in ("KOR", "USA"):
        return False
    if bool(LIVE_CONFIG.get("DAILY_RISK_STATE_RESTORE_ERROR")) and not reset_invalid:
        return False

    today = str(_session_date(market)).strip()
    if not today:
        _daily_risk_fail_closed(f"{market} session date is empty")
        return False

    now_ts = time.time()
    session_key = f"{market}:{today}"
    equity_fields = {
        "DAILY_EQUITY_BASELINE": "baseline",
        "DAILY_EQUITY_CURRENT": "current",
        "DAILY_EQUITY_LOSS_PCT": "loss_pct",
        "DAILY_EQUITY_SESSION": "session",
        "DAILY_EQUITY_BASELINE_REASON": "baseline_reason",
        "DAILY_EQUITY_BASELINE_TS": "baseline_ts",
        "DAILY_EQUITY_LAST_SAMPLE_TS": "last_sample_ts",
        "_LAST_EQUITY_LOG_PCT": "last_logged_loss_pct",
    }
    equity = {}
    for live_key, field in equity_fields.items():
        values = LIVE_CONFIG.get(live_key)
        if isinstance(values, dict) and market in values:
            value = values.get(market)
            if field in ("baseline", "current", "loss_pct", "last_sample_ts", "last_logged_loss_pct"):
                value = _daily_risk_float(value)
            else:
                value = str(value or "")
            equity[field] = value

    cooldowns = {}
    for ticker, expires_at in _daily_risk_dict(STOP_LOSS_COOLDOWN_DICT).items():
        expiry = _daily_risk_float(expires_at)
        if expiry > now_ts:
            cooldowns[str(ticker)] = expiry

    reentry_state = _daily_risk_dict(
        _daily_risk_dict(REENTRY_WAIT_STATE).get(market)
    )
    whipsaw_map = _daily_risk_dict(LIVE_CONFIG.get("_EMA520_WHIPSAW_GUARD_STATE"))
    whipsaw_state = _daily_risk_dict(whipsaw_map.get(market))
    pending = LIVE_CONFIG.get("EMA520_WHIPSAW_LIQUIDATION_PENDING")
    if isinstance(pending, dict):
        pending = dict(pending)
    elif isinstance(pending, list):
        pending = list(pending)
    elif isinstance(pending, set):
        pending = sorted(str(item) for item in pending)
    else:
        pending = bool(pending)

    record = {
        "session_date": today,
        "session_key": session_key,
        "saved_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
        "reason": str(reason or "UPDATE"),
        "counters": {
            "trade_count": _daily_risk_int(TODAY_TRADE_COUNT),
            "loss_count": _daily_risk_int(TODAY_LOSS_COUNT),
            "total_loss_count": _daily_risk_int(TODAY_TOTAL_LOSS_COUNT),
            "net_return": _daily_risk_float(TODAY_NET_RETURN),
            "cumulative_loss_pct": _daily_risk_float(TODAY_CUMULATIVE_LOSS_PCT),
            "trading_shutdown": bool(TRADING_SHUTDOWN_TODAY),
            "consecutive_loss_count": _daily_risk_int(CONSECUTIVE_LOSS_COUNT),
            "stop_loss_cooldown_until": _daily_risk_float(STOP_LOSS_COOLDOWN_UNTIL),
        },
        "stop_loss_cooldowns": cooldowns,
        "reentry_wait": reentry_state,
        "ema520_whipsaw_guard": whipsaw_state,
        "ema520_liquidation_pending": pending,
        "ema520_buy_block": bool(LIVE_CONFIG.get("EMA520_WHIPSAW_BUY_BLOCK")),
        "ema520_buy_block_reason": str(
            LIVE_CONFIG.get("EMA520_WHIPSAW_BUY_BLOCK_REASON") or ""
        ),
        "equity": equity,
    }

    try:
        with DAILY_RISK_STATE_LOCK:
            if reset_invalid:
                try:
                    document = _daily_risk_read_document()
                except Exception:
                    # Only an explicit /reset may replace an unreadable risk file.
                    document = {"version": 1, "sessions": {}}
            else:
                document = _daily_risk_read_document()
            sessions = dict(document.get("sessions") or {})
            sessions[market] = record
            document["version"] = 1
            document["updated_at"] = datetime.now(ZoneInfo("Asia/Seoul")).isoformat()
            document["sessions"] = sessions
            write_json_state_file_atomic(
                DAILY_RISK_STATE_PATH,
                document,
                ensure_ascii=False,
                indent=2,
                fsync=True,
            )
        LIVE_CONFIG["DAILY_RISK_STATE_RESTORE_ERROR"] = False
        return True
    except Exception as exc:
        _daily_risk_fail_closed(f"쓰기 실패: {type(exc).__name__}: {exc}")
        return False


def restore_daily_risk_state(mode=None):
    """Restore only a same-session snapshot; stale prior-day risk is never reused."""
    global TODAY_TRADE_COUNT, TODAY_LOSS_COUNT, TODAY_TOTAL_LOSS_COUNT
    global TODAY_NET_RETURN, TODAY_CUMULATIVE_LOSS_PCT, TRADING_SHUTDOWN_TODAY
    global CONSECUTIVE_LOSS_COUNT, STOP_LOSS_COOLDOWN_UNTIL
    global STOP_LOSS_COOLDOWN_DICT, STOP_LOSS_IN_PROGRESS, REENTRY_WAIT_STATE

    market = _daily_risk_resolve_mode(mode)
    if market not in ("KOR", "USA"):
        return False

    try:
        with DAILY_RISK_STATE_LOCK:
            if not os.path.exists(DAILY_RISK_STATE_PATH):
                return False
            document = _daily_risk_read_document()
            record = (document.get("sessions") or {}).get(market)
    except Exception as exc:
        _daily_risk_fail_closed(f"복원 파일 읽기 실패: {type(exc).__name__}: {exc}")
        return False

    if not isinstance(record, dict):
        return False
    today = str(_session_date(market)).strip()
    if str(record.get("session_date") or "").strip() != today:
        log_to_file(
            f"ℹ️ [DAILY RISK STATE] {market} 이전 세션 데이터 무시 "
            f"| 저장={record.get('session_date') or '-'} | 현재={today}"
        )
        return False

    counters = record.get("counters")
    if not isinstance(counters, dict):
        _daily_risk_fail_closed(f"{market} {today} counters map missing")
        return False

    TODAY_TRADE_COUNT = max(0, _daily_risk_int(counters.get("trade_count")))
    TODAY_LOSS_COUNT = max(0, _daily_risk_int(counters.get("loss_count")))
    TODAY_TOTAL_LOSS_COUNT = max(0, _daily_risk_int(counters.get("total_loss_count")))
    TODAY_NET_RETURN = _daily_risk_float(counters.get("net_return"))
    TODAY_CUMULATIVE_LOSS_PCT = max(
        0.0, _daily_risk_float(counters.get("cumulative_loss_pct"))
    )
    TRADING_SHUTDOWN_TODAY = bool(counters.get("trading_shutdown"))
    CONSECUTIVE_LOSS_COUNT = max(
        0, _daily_risk_int(counters.get("consecutive_loss_count"))
    )
    STOP_LOSS_COOLDOWN_UNTIL = max(
        0.0, _daily_risk_float(counters.get("stop_loss_cooldown_until"))
    )
    STOP_LOSS_IN_PROGRESS = False

    now_ts = time.time()
    cooldowns = record.get("stop_loss_cooldowns")
    restored_cooldowns = {}
    if isinstance(cooldowns, dict):
        for ticker, expires_at in cooldowns.items():
            expiry = _daily_risk_float(expires_at)
            if expiry > now_ts:
                restored_cooldowns[str(ticker)] = expiry
    STOP_LOSS_COOLDOWN_DICT = restored_cooldowns

    reentry_map = _daily_risk_dict(REENTRY_WAIT_STATE)
    reentry_map[market] = _daily_risk_dict(record.get("reentry_wait"))
    REENTRY_WAIT_STATE = reentry_map

    whipsaw_map = _daily_risk_dict(LIVE_CONFIG.get("_EMA520_WHIPSAW_GUARD_STATE"))
    whipsaw_map[market] = _daily_risk_dict(record.get("ema520_whipsaw_guard"))
    LIVE_CONFIG["_EMA520_WHIPSAW_GUARD_STATE"] = whipsaw_map

    pending = record.get("ema520_liquidation_pending", False)
    if isinstance(pending, (dict, list)):
        pending = pending.copy()
    LIVE_CONFIG["EMA520_WHIPSAW_LIQUIDATION_PENDING"] = pending
    LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK"] = bool(record.get("ema520_buy_block"))
    if record.get("ema520_buy_block_reason"):
        LIVE_CONFIG["EMA520_WHIPSAW_BUY_BLOCK_REASON"] = str(
            record.get("ema520_buy_block_reason")
        )
    else:
        LIVE_CONFIG.pop("EMA520_WHIPSAW_BUY_BLOCK_REASON", None)

    equity = record.get("equity")
    if not isinstance(equity, dict):
        _daily_risk_fail_closed(f"{market} {today} equity map missing")
        return False
    session_key = f"{market}:{today}"
    stored_equity_session = str(equity.get("session") or "")
    if stored_equity_session and stored_equity_session != session_key:
        _daily_risk_fail_closed(
            f"{market} equity session mismatch: {stored_equity_session} != {session_key}"
        )
        return False

    equity_fields = {
        "DAILY_EQUITY_BASELINE": ("baseline", 0.0),
        "DAILY_EQUITY_CURRENT": ("current", 0.0),
        "DAILY_EQUITY_LOSS_PCT": ("loss_pct", 0.0),
        "DAILY_EQUITY_SESSION": ("session", ""),
        "DAILY_EQUITY_BASELINE_REASON": ("baseline_reason", ""),
        "DAILY_EQUITY_BASELINE_TS": ("baseline_ts", ""),
        "DAILY_EQUITY_LAST_SAMPLE_TS": ("last_sample_ts", 0.0),
        "_LAST_EQUITY_LOG_PCT": ("last_logged_loss_pct", 0.0),
    }
    for live_key, (field, default) in equity_fields.items():
        values = _daily_risk_dict(LIVE_CONFIG.get(live_key))
        if field in equity:
            value = equity.get(field)
            if isinstance(default, float):
                value = _daily_risk_float(value, default)
            else:
                value = str(value or "")
            values[market] = value
        else:
            values.pop(market, None)
        LIVE_CONFIG[live_key] = values

    LIVE_CONFIG["DAILY_RISK_STATE_RESTORED_SESSION"] = session_key
    LIVE_CONFIG["DAILY_RISK_STATE_RESTORE_ERROR"] = False
    log_to_file(
        f"🛡️ [DAILY RISK RESTORE] {market} {today} 복원 완료 "
        f"| 거래={TODAY_TRADE_COUNT} | 손실={TODAY_LOSS_COUNT} "
        f"| 연속손실={CONSECUTIVE_LOSS_COUNT} "
        f"| 당일셧다운={'ON' if TRADING_SHUTDOWN_TODAY else 'OFF'} "
        f"| Equity기준={_daily_risk_float(equity.get('baseline')):,.2f}"
    )
    return True


def install_daily_risk_state_runtime(namespace):
    """Install daily-risk snapshot helpers into server.py's shared namespace."""
    names = (
        "_daily_risk_float",
        "_daily_risk_int",
        "_daily_risk_dict",
        "_daily_risk_fail_closed",
        "_daily_risk_resolve_mode",
        "_daily_risk_read_document",
        "has_current_daily_risk_state",
        "save_daily_risk_state",
        "restore_daily_risk_state",
    )
    return {
        name: bind_server_function(globals()[name], namespace)
        for name in names
    }
