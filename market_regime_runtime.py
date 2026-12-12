"""KOR/USA market-regime state, confirmation, and routing runtime."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from server_runtime_binding import bind_server_function
from dual_market_routing import is_market_selected
from vertex_direction_coordinator import (
    COORDINATOR_ID as USA_VERTEX_COORDINATOR_ID,
    STRATEGY_ID as USA_VERTEX_DETECTION_STRATEGY_ID,
    analyze_usa_vertex_detection_split as analyze_usa_vertex_detection,
    analyze_kor_vertex_detection_split as analyze_kor_vertex_detection,
    default_coordinator_state as default_usa_vertex_coordinator_state,
)
from trade_signal_contract import (
    dispatch_trade_event,
    format_strategy_snapshot,
    is_strategy_signal,
    make_strategy_signal,
    make_trade_event,
)
from steady_trend_reversal_v1 import (
    ENGINE_ID as USA_STEADY_TREND_REVERSAL_V1_ID,
    analyze_steady_trend_reversal_v1,
)

def _safe_float(value, default=0.0):
    """Convert optional numeric input safely for an isolated runtime namespace."""
    if value is None:
        return default
    try:
        text = str(value).replace(",", "").strip()
        if not text:
            return default
        result = float(text)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError, OverflowError):
        return default


# KOR/USA official direction and trade signals use market-specific Vertex Detection V3 state.
USA_VERTEX_SOXL_MAX_BAR_AGE_SEC = 180.0
KOR_VERTEX_KODEX200_MAX_BAR_AGE_SEC = 180.0

# Set once when this runtime module is imported by a new server process.
# Only fully completed 1-minute candles that start after the next minute boundary
# are eligible for a fresh Vertex analysis cycle.
USA_VERTEX_PROCESS_START_TS = datetime.now(timezone.utc).timestamp()
KOR_VERTEX_PROCESS_START_TS = datetime.now(timezone.utc).timestamp()


def _market_regime_usa_vertex_reset_for_process_start(market_state, process_start_ts=None):
    """Discard restored Vertex/minute-signal state once per server process.

    Broker positions, pending broker orders, last executed trade direction, and
    risk guards are intentionally preserved. Historical SQLite bars are not
    deleted; the Vertex reader filters them out below.
    """
    if not isinstance(market_state, dict):
        return 0.0
    try:
        started_at = float(process_start_ts)
    except (TypeError, ValueError, OverflowError):
        started_at = 0.0
    if not (started_at > 0.0 and started_at < float("inf")):
        return 0.0

    fresh_bar_start = float((int(started_at // 60) + 1) * 60)
    try:
        saved_start = float(market_state.get("usa_vertex_process_start_timestamp") or 0.0)
    except (TypeError, ValueError, OverflowError):
        saved_start = 0.0
    if saved_start > 0.0 and abs(saved_start - started_at) < 0.5:
        try:
            saved_cutoff = float(
                market_state.get("usa_vertex_fresh_bar_start_timestamp") or 0.0
            )
        except (TypeError, ValueError, OverflowError):
            saved_cutoff = 0.0
        return saved_cutoff if saved_cutoff > 0.0 else fresh_bar_start

    # Preserve the alternation controller across restarts, while rebuilding
    # both independent pivot engines from post-startup completed candles.
    coordinator = market_state.get("usa_vertex_coordinator_state")
    if not isinstance(coordinator, dict):
        legacy_snapshot = market_state.get("last_vertex_pivot_snapshot")
        legacy_direction = str(
            (legacy_snapshot.get("direction") or "")
            if isinstance(legacy_snapshot, dict) else ""
        ).upper().strip()
        market_state["usa_vertex_coordinator_state"] = (
            default_usa_vertex_coordinator_state(legacy_direction)
        )

    # Everything below is derived from prior Vertex bars/signals and must be
    # recalculated from candles collected after this process started.
    reset_keys = (
        "last_vertex_pivot_snapshot", "last_vertex_direction",
        "last_vertex_notice_key", "last_vertex_detected_log_key",
        "last_vertex_entry_direction", "last_vertex_entry_alert_key",
        "last_vertex_entry_alert_direction", "last_vertex_entry_sheet_key",
        "last_vertex_entry_sheet_direction",
        "last_vertex_unheld_sell_telegram_direction",
        "last_vertex_unheld_sell_sheet_direction",
        "usa_vertex_bullish_state", "usa_vertex_bearish_state",
        "vertex_pivot_exit_latch", "usa_vertex_reset_after_timestamp",
        "last_confirmed_direction", "last_confirmed_status",
        "last_confirmed_score", "last_confirmed_confidence",
        "last_confirmed_at", "last_confirmed_direction_source",
        "last_confirmed_source_key", "last_confirmed_sample_count",
        "last_confirmed_sample_bucket", "direction_candidate",
        "direction_candidate_count", "direction_candidate_last_5m_bucket",
        "last_direction", "last_notified_direction", "last_notified_status",
        "last_source_key", "last_strategy_source_key", "last_eval_key",
        "candidate_direction", "candidate_count", "pending_initial_direction",
        "pending_flip_direction", "pending_flip_reason",
        "vertex_entry_candidate_direction", "vertex_entry_candidate_count",
        "vertex_entry_candidate_key",
    )
    for key in reset_keys:
        market_state.pop(key, None)
    for key in tuple(market_state):
        if key.startswith("last_vertex_"):
            market_state.pop(key, None)

    market_state["last_direction"] = "WAIT"
    market_state["last_notified_direction"] = ""
    market_state["last_notified_status"] = ""
    market_state["usa_vertex_process_start_timestamp"] = started_at
    market_state["usa_vertex_fresh_bar_start_timestamp"] = fresh_bar_start

    logger = globals().get("log_to_file")
    if callable(logger):
        logger(
            "🧹 [USA VERTEX RESTART RESET] 이전 방향·역피봇·진입 상태 초기화 "
            f"| process_start={started_at:.3f} "
            f"| fresh_1m_bar_from={int(fresh_bar_start)} "
            "| 과거 SQLite 분봉은 보존하되 Vertex 분석에서 전부 제외"
        )
    saver = globals().get("_market_regime_state_save")
    if callable(saver):
        saver()
    return fresh_bar_start


def _market_regime_usa_vertex_filter_process_bars(bars, fresh_bar_start_ts):
    """Keep only completed SOXL bars whose minute began after process startup."""
    try:
        cutoff = float(fresh_bar_start_ts)
    except (TypeError, ValueError, OverflowError):
        cutoff = 0.0
    if not (cutoff > 0.0 and cutoff < float("inf")):
        return []
    rows = bars if isinstance(bars, list) else []
    fresh = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            stamp = float(row.get("timestamp") or 0.0)
        except (TypeError, ValueError, OverflowError):
            continue
        if stamp >= cutoff:
            fresh.append(row)
    return fresh










def _market_regime_mode_selected(mode):
    """Honor explicit sheet/Telegram market selection before dual AUTO routing."""
    config = globals().get("LIVE_CONFIG")
    if not isinstance(config, dict):
        return True
    sheet_mode = (
        config.get("SHEET_CURRENT_MODE")
        or config.get("RAW_CURRENT_MODE")
        or config.get("MarketType")
    )
    return is_market_selected(
        mode,
        sheet_mode=sheet_mode,
        manual_override=config.get("MANUAL_MODE_OVERRIDE"),
        runtime_mode=config.get("CURRENT_MODE") or globals().get("CURRENT_MODE"),
        dual_monitor_enabled=config.get("DUAL_MARKET_MONITOR_ENABLED", True),
    )


def _market_regime_engine_window_active(mode, now_kst=None):
    """KOR and USA both run their market-specific Vertex Detection V3 engine."""
    return str(mode or "").upper().strip() in {"KOR", "USA"}



def _market_regime_engine_window_wait_result(mode, now_kst=None):
    """Return a non-evaluated WAIT result without changing engine or trade state."""
    mode = str(mode or "").upper().strip()
    now_kst = _as_kst_datetime(now_kst)
    return {
        "market": mode,
        "direction": "WAIT",
        "weight": 0.0,
        "score": None,
        "decision": "WAIT",
        "status": "OUTSIDE_ENGINE_WINDOW",
        "reason": f"{mode} Vertex Detection V3 비가동 시간; 현재 {now_kst:%H:%M:%S} KST",
        "evaluated": False,
    }



def _market_regime_state_default():
    return {
        "version": 1,
        "markets": {"KOR": {}, "USA": {}},
        "state_load_error": False,
    }


def _market_regime_state_load():
    global MARKET_REGIME_STATE
    with MARKET_REGIME_STATE_LOCK:
        if isinstance(MARKET_REGIME_STATE, dict):
            return MARKET_REGIME_STATE
        state = _market_regime_state_default()
        try:
            if os.path.exists(MARKET_REGIME_STATE_PATH):
                loaded = read_json_state_file(MARKET_REGIME_STATE_PATH)
                if not isinstance(loaded, dict):
                    raise ValueError("market-regime state root is not an object")
                state.update(loaded)
                if not isinstance(state.get("markets"), dict):
                    raise ValueError("market-regime markets state is not an object")
        except FileNotFoundError:
            pass
        except Exception as exc:
            state["state_load_error"] = True
            log_event_keepalive(
                "MARKET_REGIME_STATE_LOAD_ERROR",
                f"⚠️ [MARKET REGIME] 상태 파일 오류 — 신규 자동주문 차단: {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
        state.setdefault("markets", {"KOR": {}, "USA": {}})
        state["markets"].setdefault("KOR", {})
        state["markets"].setdefault("USA", {})
        state.setdefault("notifications", {"KOR": None, "USA": None})
        MARKET_REGIME_STATE = state
        return state

def _market_regime_state_save():
    state = MARKET_REGIME_STATE
    if not isinstance(state, dict):
        return False
    with MARKET_REGIME_STATE_LOCK:
        try:
            write_json_state_file_atomic(
                MARKET_REGIME_STATE_PATH,
                state,
                ensure_ascii=False,
                indent=None,
                separators=(",", ":"),
                fsync=True,
            )
            return True
        except Exception as exc:
            log_event_keepalive(
                "MARKET_REGIME_STATE_SAVE_ERROR",
                f"⚠️ [MARKET REGIME] 상태 저장 실패 — 재진입 안전 차단: {type(exc).__name__}: {exc}",
                interval_sec=300,
            )
            return False

def _market_regime_record_confirmed_direction(mode, result, now_kst=None):
    """Persist an already-confirmed KOR/USA Vertex V3 direction."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    if mode not in {"KOR", "USA"} or result.get("evaluated") is False or bool(result.get("duplicate_bar")):
        return False
    if str(result.get("direction_source") or "").upper() != "VERTEX_DETECTION_V3":
        return False
    status = str(result.get("status") or "").upper().strip()
    direction = str(result.get("direction") or "").upper().strip()
    vertex_signal = result.get("vertex_detection") if isinstance(result.get("vertex_detection"), dict) else {}
    source_key = str(result.get("data_key") or result.get("bar_key") or vertex_signal.get("source_key") or "").strip()
    if status != "READY" or direction not in {"BULLISH", "BEARISH"} or not source_key:
        return False
    state = _market_regime_state_load()
    if not isinstance(state, dict) or bool(state.get("state_load_error")):
        return False
    markets = state.setdefault("markets", {"KOR": {}, "USA": {}})
    market = markets.setdefault(mode, {})
    if not isinstance(market, dict) or str(market.get("last_confirmed_source_key") or "") == source_key:
        return False
    now_kst = _as_kst_datetime(now_kst)
    market.update({
        "last_confirmed_direction": direction,
        "last_confirmed_status": "READY",
        "last_confirmed_score": None,
        "last_confirmed_confidence": 100.0,
        "last_confirmed_at": now_kst.isoformat(timespec="seconds"),
        "last_confirmed_direction_source": "VERTEX_DETECTION_V3",
        "last_confirmed_source_key": source_key,
    })
    return bool(_market_regime_state_save())

def _market_regime_market_state(mode, session_date):
    """Load per-market V3 state while preserving that market's coordinator and trade latches."""
    mode = str(mode or "").upper().strip()
    if mode not in {"KOR", "USA"}:
        return None
    state = _market_regime_state_load()
    if not isinstance(state, dict) or bool(state.get("state_load_error")):
        return None
    markets = state.setdefault("markets", {"KOR": {}, "USA": {}})
    previous = markets.get(mode) if isinstance(markets.get(mode), dict) else {}
    current_date = str(session_date or "")
    coordinator_key = f"{mode.lower()}_vertex_coordinator_state"
    if str(previous.get("session_date") or "") != current_date:
        preserve = {}
        exact = {
            "last_trade_direction", "last_trade_at", "last_buy_attempt_ts",
            "pending_flip_direction", "pending_flip_reason", "pending_initial_direction",
            "last_vertex_entry_direction", "last_vertex_entry_alert_key",
            "last_vertex_entry_sheet_key", "last_vertex_unheld_sell_telegram_key",
            "last_vertex_unheld_sell_sheet_key", "last_vertex_detected_log_key",
            "last_vertex_notice_key", "last_vertex_direction", "last_result_direction",
            "last_confirmed_direction", "last_confirmed_status", "last_confirmed_at",
            "last_confirmed_direction_source", "last_confirmed_source_key",
            "last_vertex_entry_alert_direction", "last_vertex_entry_sheet_direction",
            "last_vertex_unheld_sell_telegram_direction", "last_vertex_unheld_sell_sheet_direction",
            "vertex_pivot_exit_latch", coordinator_key,
        }
        for key, value in previous.items():
            if key in exact or key.startswith(("last_vertex_", "last_confirmed_")):
                preserve[key] = dict(value) if isinstance(value, dict) else value
        expected_symbol = "069500" if mode == "KOR" else "SOXL"
        snapshot = preserve.get("last_vertex_pivot_snapshot")
        if not (
            isinstance(snapshot, dict)
            and str(snapshot.get("algorithm") or "") == "VERTEX_DETECTION_V3"
            and str(snapshot.get("symbol") or "").upper() == expected_symbol
        ):
            preserve.pop("last_vertex_pivot_snapshot", None)
            preserve.pop("last_confirmed_direction", None)
            preserve.pop("last_confirmed_status", None)
            preserve.pop("last_confirmed_at", None)
            preserve.pop("last_confirmed_direction_source", None)
            preserve.pop("last_confirmed_source_key", None)
        market = {
            "session_date": current_date,
            "last_eval_key": "",
            "last_source_key": "",
            "last_direction": str(preserve.get("last_confirmed_direction") or "WAIT"),
            "last_notified_direction": "",
            "last_notified_status": "",
            "last_buy_attempt_ts": 0.0,
            **preserve,
        }
        markets[mode] = market
        _market_regime_state_save()
        return market
    previous.setdefault("session_date", current_date)
    previous.setdefault("last_direction", str(previous.get("last_confirmed_direction") or "WAIT"))
    previous.setdefault("last_trade_direction", "")
    previous.setdefault("last_buy_attempt_ts", 0.0)
    previous.setdefault("pending_flip_direction", "")
    previous.setdefault("pending_flip_reason", "")
    markets[mode] = previous
    return previous

def _market_regime_local_clock(mode, now_kst):
    if mode == "KOR":
        return now_kst, now_kst.time().replace(tzinfo=None), now_kst.strftime("%Y%m%d")
    now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
    return now_ny, now_ny.timetz().replace(tzinfo=None), now_ny.strftime("%Y%m%d")


def _market_regime_position_direction(position):
    if not isinstance(position, dict):
        return ""
    # The held instrument is authoritative. A stale direction field must never
    # make an actual SOXL holding look like SOXS/BEARISH (or vice versa).
    ticker = str(position.get("ticker") or "").upper().strip()
    if ticker in (KOR_LEV, USA_LEV):
        return "BULLISH"
    if ticker in (KOR_INV, USA_INV):
        return "BEARISH"
    direction = str(position.get("direction") or "").upper().strip()
    if direction in ("BULLISH", "BEARISH"):
        return direction
    return ""


def _market_regime_direction_ticker(mode, direction):
    if direction == "BULLISH":
        return KOR_LEV if mode == "KOR" else USA_LEV
    if direction == "BEARISH":
        return KOR_INV if mode == "KOR" else USA_INV
    return ""



















def _market_regime_usa_vertex_detection_basis_line(signal):
    """Explain the isolated BULLISH/BEARISH engines and coordinator's accepted direction."""
    signal = signal if isinstance(signal, dict) else {}
    direction = str(signal.get("market_direction") or "WAIT").upper().strip()
    vertex = signal.get("vertex") if isinstance(signal.get("vertex"), dict) else {}
    previous_high = vertex.get("previous_pivot_high")
    latest_high = vertex.get("latest_pivot_high")
    previous_low = vertex.get("previous_pivot_low")
    latest_low = vertex.get("latest_pivot_low")
    entry_direction = str(signal.get("entry_direction") or "").upper().strip()
    trigger = str(vertex.get("trigger_type") or "")

    def _price(item):
        if not isinstance(item, dict):
            return "N/A"
        value = _safe_float(item.get("price"), None)
        return f"{value:,.4f}" if value is not None and value > 0 else "N/A"

    if direction == "BULLISH":
        label = (
            "BULLISH — 새 역피봇 고점 상승 확인"
            if trigger == "HIGHER_INVERSE_PIVOT"
            else "BULLISH — 역피봇 고점 상승 구조 유지"
        )
    elif direction == "BEARISH":
        label = (
            "BEARISH — 정피봇 저점 두 개 비교에서 최신 저점 하락"
            if trigger == "LOWER_STANDARD_PIVOT_LOW"
            else "BEARISH — 정피봇 저점 하락 구조 유지"
        )
    else:
        label = "WAIT — 역피봇 고점 상승 또는 정피봇 저점 하락 구조 확인 대기"

    high_change = _safe_float(vertex.get("high_change_pct"), None)
    low_change = _safe_float(vertex.get("low_change_pct"), None)
    high_text = f"{high_change:+.4f}%" if high_change is not None else "N/A"
    low_text = f"{low_change:+.4f}%" if low_change is not None else "N/A"
    if entry_direction == "BULLISH" and bool(vertex.get("direction_changed")):
        action = "방향 전환: 보유 SOXS 매도 후 SOXL 매수(BUY)"
    elif entry_direction == "BEARISH" and bool(vertex.get("direction_changed")):
        action = "방향 전환: 보유 SOXL 매도 후 SOXS 매수(BUY)"
    elif entry_direction == "BULLISH":
        action = "BULLISH 첫 진입 신호: SOXL 매수(BUY)"
    elif entry_direction == "BEARISH":
        action = "BEARISH 첫 진입 신호: SOXS 매수(BUY)"
    elif direction in {"BULLISH", "BEARISH"}:
        action = f"{direction} 유지 — 동일 방향 추가 매수 없음"
    else:
        action = "두 종류 피봇 모두 완료 1분봉으로 확정 대기"

    detail = str(vertex.get("diagnostic") or signal.get("reason") or "").strip()
    return (
        f"• 공식 방향: {label} | 역피봇 고점 {_price(previous_high)} → {_price(latest_high)} "
        f"({high_text}) | 정피봇 저점 {_price(previous_low)} → {_price(latest_low)} "
        f"({low_text}) | {action}"
        + (f" | 진단: {detail}" if detail else "")
    )


def _market_regime_usa_vertex_direction_result(result):
    """Expose the shared Vertex Detection V3 result for either market."""
    output = dict(result) if isinstance(result, dict) else {}
    vertex_signal = output.get("vertex_detection") if isinstance(output.get("vertex_detection"), dict) else {}
    direction = str(vertex_signal.get("market_direction") or "WAIT").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
    data_status = str(vertex_signal.get("data_status") or "").upper().strip()
    source_key = str(vertex_signal.get("source_key") or "").strip()
    output["direction_source"] = "VERTEX_DETECTION_V3"
    output["last_confirmed_direction"] = str(
        vertex_signal.get("last_confirmed_direction")
        or (vertex_signal.get("vertex") or {}).get("previous_direction")
        or ""
    ).upper().strip()
    output["data_status"] = data_status
    output["direction"] = direction
    output["status"] = (
        "DATA_WAIT" if data_status == "DATA_WAIT"
        else "READY" if direction in {"BULLISH", "BEARISH"} else "WAIT"
    )
    output["confidence"] = 100.0 if direction in {"BULLISH", "BEARISH"} else 0.0
    output["score"] = None
    output["details"] = {}
    if source_key:
        output["data_key"] = source_key
        output["bar_key"] = source_key
        output["evaluated"] = True
        output["duplicate_bar"] = False
    else:
        output["evaluated"] = False
        output["duplicate_bar"] = False
    output["reason"] = str(
        vertex_signal.get("market_direction_reason")
        or vertex_signal.get("reason")
        or f"{str(vertex_signal.get('symbol') or ('069500' if str((vertex_signal.get('trade_signal') or {}).get('market') or '').upper() == 'KOR' else 'SOXL')).upper()} 완료 1분봉 기반 Vertex Detection V3 방향 확인 대기"
    )
    return output


def _market_regime_status_message(mode, result, now_kst=None, include_quality_diagnostics=True):
    """Render the current market's V3 pivot status."""
    mode = str(mode or "").upper().strip()
    if mode not in {"KOR", "USA"}:
        return ""
    result = result if isinstance(result, dict) else {}
    now_kst = _as_kst_datetime(now_kst)
    signal = result.get("vertex_detection") if isinstance(result.get("vertex_detection"), dict) else {}
    vertex = signal.get("vertex") if isinstance(signal.get("vertex"), dict) else {}
    direction = str(result.get("direction") or "WAIT").upper().strip()
    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    symbol = "069500" if mode == "KOR" else "SOXL"
    long_ticker = "069500" if mode == "KOR" else "SOXL"
    inverse_ticker = "114800" if mode == "KOR" else "SOXS"
    light = "🟢" if direction == "BULLISH" else "🔴" if direction == "BEARISH" else "⚪"
    high = vertex.get("previous_pivot_high") if isinstance(vertex.get("previous_pivot_high"), dict) else {}
    high_new = vertex.get("latest_pivot_high") if isinstance(vertex.get("latest_pivot_high"), dict) else {}
    low = vertex.get("previous_pivot_low") if isinstance(vertex.get("previous_pivot_low"), dict) else {}
    low_new = vertex.get("latest_pivot_low") if isinstance(vertex.get("latest_pivot_low"), dict) else {}
    def _price(item):
        value = _safe_float(item.get("price"), None) if isinstance(item, dict) else None
        return f"{value:,.2f}" if value is not None and value > 0 else "N/A"
    entry = str(signal.get("entry_direction") or "").upper().strip()
    action = (
        f"{long_ticker} 매수 신호" if entry == "BULLISH" else
        f"{inverse_ticker} 매수 신호" if entry == "BEARISH" else
        "새 방향 전환 신호 대기"
    )
    session = str(signal.get("session") or ("REGULAR" if mode == "KOR" else get_usa_session(now_kst)))
    latest_count = signal.get("completed_1m_bar_count", signal.get("soxl_completed_1m_count", "N/A"))
    latest_stamp = signal.get("completed_1m_bar_timestamp", signal.get("soxl_completed_bar_timestamp", "N/A"))
    reference_price = signal.get("reference_price")
    lines = [
        f"{light} [{mode}] [VERTEX DETECTION V3] 공식 방향: {direction}",
        f"• 판정 상태: {status} | 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
        f"• 공식 기준: {symbol} 완료 1분봉 피봇 비교 | 역피봇 고점 상승=BULLISH | 정피봇 저점 하락=BEARISH",
        f"• 역피봇 고점: {_price(high)} → {_price(high_new)}",
        f"• 정피봇 저점: {_price(low)} → {_price(low_new)}",
        f"• 완료 1분봉: {latest_count}개 | 최신 시각: {latest_stamp} | 기준가: {_price({'price': reference_price})}",
        f"• 마지막 확정 방향: {signal.get('last_confirmed_direction') or 'WAIT'} | {action}",
        f"• 세부: {signal.get('market_direction_reason') or signal.get('reason') or result.get('reason') or '피봇 확정 대기'}",
        "• 완료 1분봉 4-left/3-right, 0.30% 반전 확인, 최소 피봇 간격 5분, 방향 교대 조정기를 사용합니다.",
    ]
    return "\n".join(lines)

def _market_regime_read_last_usa_status_message_from_log():
    """Recover the previous full USA status from the active/dated server logs.

    This is a one-time migration path for state files created before
    last_status_messages was persisted. It reads only existing SnowBall logs.
    """
    import os
    import re

    active_path = str(globals().get("LOG_ACTIVE_FILE") or "").strip()
    log_dir = str(globals().get("LOG_DIR") or "").strip()
    paths = []
    if active_path:
        paths.append(active_path)
    if log_dir and os.path.isdir(log_dir):
        try:
            archives = sorted(
                (
                    os.path.join(log_dir, name)
                    for name in os.listdir(log_dir)
                    if re.fullmatch(r"server_\d{8}\.log", name)
                ),
                reverse=True,
            )
            paths.extend(archives[:2])
        except OSError:
            pass

    timestamp_pattern = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]\s*(.*)$")
    title_marker = "[USA] [DIRECTION] [DECISION ENGINE] [VERTEX DETECTION]"
    matches = []
    for path in paths:
        try:
            if not os.path.isfile(path):
                continue
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                handle.seek(0, os.SEEK_END)
                file_size = handle.tell()
                handle.seek(max(0, file_size - 4 * 1024 * 1024), os.SEEK_SET)
                lines = handle.read().splitlines()
        except (OSError, UnicodeError):
            continue

        current_log_time = ""
        for index, raw_line in enumerate(lines):
            match = timestamp_pattern.match(raw_line)
            if match:
                current_log_time = match.group(1)
                clean_line = match.group(2)
            else:
                clean_line = raw_line
            if title_marker not in clean_line or "최종 방향:" not in clean_line:
                continue

            message_lines = [clean_line]
            for following in lines[index + 1:]:
                if timestamp_pattern.match(following):
                    break
                message_lines.append(following)
            message = "\n".join(message_lines).strip()
            evaluation_match = re.search(
                r"평가 시각:\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) KST",
                message,
            )
            evaluated_at = (
                evaluation_match.group(1).replace(" ", "T") + "+09:00"
                if evaluation_match else current_log_time.replace(" ", "T") + "+09:00"
                if current_log_time else ""
            )
            direction_match = re.search(
                r"최종 방향:\s*(BULLISH|BEARISH|WAIT)",
                clean_line,
            )
            status_match = re.search(r"구조 판정:\s*([A-Z_]+)", message)
            matches.append({
                "message": message,
                "created_at": evaluated_at,
                "direction": direction_match.group(1) if direction_match else "WAIT",
                "status": status_match.group(1) if status_match else "UNKNOWN",
                "source_key": "",
                "direction_source": "VERTEX_DETECTION_V3",
                "recovered_from_log": True,
            })

    if not matches:
        return None
    matches.sort(key=lambda item: str(item.get("created_at") or ""))
    return matches[-1]


def _market_regime_startup_direction_notice(mode, result=None, now_kst=None):
    """Restore or report the selected market's last V3 direction once after restart."""
    mode = str(mode or "").upper().strip()
    pending = LIVE_CONFIG.get("_STARTUP_DIRECTION_NOTICE_PENDING")
    if mode not in {"KOR", "USA"} or not isinstance(pending, set) or mode not in pending:
        return False
    if not _market_regime_mode_selected(mode):
        return False
    now_kst = _as_kst_datetime(now_kst)
    result = result if isinstance(result, dict) else {}
    status = str(result.get("status") or "INITIALIZING").upper().strip()
    direction = str(result.get("direction") or "WAIT").upper().strip()
    symbol = "069500" if mode == "KOR" else "SOXL"
    state = _market_regime_state_load()
    messages = state.get("last_status_messages") if isinstance(state, dict) else {}
    saved = messages.get(mode) if isinstance(messages, dict) and isinstance(messages.get(mode), dict) else {}
    saved_message = str(saved.get("message") or "").strip()
    saved_source = str(saved.get("direction_source") or "").upper().strip()
    if saved_message and saved_source == "VERTEX_DETECTION_V3" and symbol in saved_message:
        message = "\n".join([
            f"🧾 [{mode}] [VERTEX DETECTION V3] [STARTUP DIRECTION] 마지막 공식 방향 복원",
            f"• 원본 평가 시각: {saved.get('created_at') or '기록 없음'} KST",
            "• 아래 내용은 마지막 저장 상태 복원이며 신규 주문 지시가 아닙니다.",
            saved_message,
        ])
    elif direction in {"BULLISH", "BEARISH"} and str(result.get("direction_source") or "") == "VERTEX_DETECTION_V3":
        message = "\n".join([
            f"🧭 [{mode}] [VERTEX DETECTION V3] [STARTUP DIRECTION] 현재 공식 방향 확인: {direction}",
            f"• 판정 상태: {status} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            f"• 기준: {symbol} 완료 1분봉 피봇 구조만 사용합니다.",
            "• BULLISH: 새로 확정된 역피봇 고점이 이전 역피봇 고점보다 높을 때",
            "• BEARISH: 새로 확정된 정피봇 저점이 이전 정피봇 저점보다 낮을 때",
            f"• 매수 방향: BULLISH={('069500' if mode == 'KOR' else 'SOXL')} / BEARISH={('114800' if mode == 'KOR' else 'SOXS')}",
            "• 이 알림은 방향 상태 안내이며 신규 주문 지시가 아닙니다.",
        ])
    else:
        message = "\n".join([
            f"⚪ [{mode}] [VERTEX DETECTION V3] [STARTUP DIRECTION] 재시작 후 방향 확인 대기",
            f"• 현재 방향: WAIT | 판정 상태: {status}",
            f"• {symbol} 완료 1분봉 피봇 확정 전까지 신규 방향 신호는 발생하지 않습니다.",
            f"• 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            "• 상태 안내 전용이며 신규 매수·매도 주문 지시가 아닙니다.",
        ])
    try:
        sent = bool(send_telegram_message(message, apply_direction_light=False))
    except Exception as exc:
        log_event_keepalive(
            f"STARTUP_{mode}_VERTEX_STATUS_RESTORE_ERROR",
            f"⚠️ [{mode}] Vertex V3 재시작 방향 알림 실패 | {type(exc).__name__}: {str(exc)[:120]}",
            interval_sec=60,
        )
        return False
    if not sent:
        return False
    pending.discard(mode)
    LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] = pending
    log_to_file(f"✅ [{mode}] Vertex Detection V3 재시작 상태 알림 전송 | direction={direction}")
    return True

def _market_regime_publish_status(mode, result, now_kst=None):
    """Persist and file-log per-market Vertex V3 status."""
    mode = str(mode or "").upper().strip()
    if mode not in {"KOR", "USA"}:
        return False
    result = result if isinstance(result, dict) else {}
    now_kst = _as_kst_datetime(now_kst)
    _market_regime_record_confirmed_direction(mode, result, now_kst=now_kst)
    _market_regime_startup_direction_notice(mode, result, now_kst=now_kst)
    if result.get("evaluated") is False or bool(result.get("duplicate_bar")):
        return False
    signal = result.get("vertex_detection") if isinstance(result.get("vertex_detection"), dict) else {}
    session = str(signal.get("session") or ("REGULAR" if mode == "KOR" else get_usa_session(now_kst)))
    source_key = str(signal.get("source_key") or "").strip()
    status_key = source_key or f"WAIT:{session}:{str(signal.get('reason') or 'DATA_WAIT')[:80]}"
    state = _market_regime_state_load()
    if not isinstance(state, dict) or bool(state.get("state_load_error")):
        return False
    notifications = state.setdefault("notifications", {})
    previous = notifications.get(mode) if isinstance(notifications.get(mode), dict) else {}
    key_name = f"{mode.lower()}_vertex_status_key"
    if str(previous.get(key_name) or "") == status_key:
        return False
    previous[key_name] = status_key
    notifications[mode] = previous
    message = _market_regime_status_message(mode, result, now_kst=now_kst)
    saved_messages = state.setdefault("last_status_messages", {})
    if not isinstance(saved_messages, dict):
        saved_messages = {}
        state["last_status_messages"] = saved_messages
    saved_messages[mode] = {
        "message": str(message or ""),
        "created_at": now_kst.isoformat(timespec="seconds"),
        "direction": str(result.get("direction") or "WAIT").upper(),
        "status": str(result.get("status") or "DATA_WAIT").upper(),
        "source_key": source_key,
        "direction_source": "VERTEX_DETECTION_V3",
    }
    _market_regime_state_save()
    log_to_file(message)
    return True

def _market_regime_try_buy(mode, direction, reason, now_kst, market_state, signal_key, risk_flip=False):
    """Submit a BUY only for a confirmed KOR/USA Vertex V3 direction and through common risk gates."""
    mode = str(mode or "").upper().strip()
    direction = str(direction or "").upper().strip()
    if mode not in {"KOR", "USA"} or direction not in {"BULLISH", "BEARISH"}:
        return False
    if not _market_regime_engine_window_active(mode, now_kst):
        return False
    if (
        BUY_DISABLED
        or TRADING_SHUTDOWN_TODAY
        or STOP_LOSS_IN_PROGRESS
        or bool(LIVE_CONFIG.get("DAILY_RISK_STATE_RESTORE_ERROR"))
    ):
        return False
    if not is_regular_auto_trade_session(mode, "BUY", now_kst):
        return False
    last_attempt = _safe_float(market_state.get("last_buy_attempt_ts"), 0.0)
    if time.time() - last_attempt < 50.0:
        return False
    ticker = _market_regime_direction_ticker(mode, direction)
    if not ticker:
        return False
    market_state["last_buy_attempt_ts"] = time.time()
    _market_regime_state_save()
    submitted = _daily_single_trade_submit_buy(
        mode, ticker, signal_key, direction, reason, now_kst, regime_entry=True,
    )
    fast_state = _decision_engine_trade_state_load()
    if bool(fast_state.get("state_load_error")):
        return False
    position = (fast_state.get("positions") or {}).get(mode)
    pending = (fast_state.get("pending_orders") or {}).get(mode)
    accepted_or_pending = bool(submitted or isinstance(position, dict) or isinstance(pending, dict))
    if accepted_or_pending:
        market_state["last_trade_direction"] = direction
        market_state["pending_initial_direction"] = ""
        market_state["pending_flip_direction"] = ""
        market_state["last_trade_at"] = _as_kst_datetime(now_kst).isoformat(timespec="seconds")
        _market_regime_state_save()
    return accepted_or_pending




def _market_regime_usa_transition_action(held_direction, direction):
    """Map a READY USA direction to the action for the currently held ETF."""
    held = str(held_direction or "").upper().strip()
    current = str(direction or "").upper().strip()
    if current not in ("BULLISH", "BEARISH"):
        return "WAIT"
    if held not in ("BULLISH", "BEARISH"):
        return "OPEN"
    return "HOLD" if held == current else "FLIP"


def _market_regime_exit_request_matches(position, reason):
    """Return True only when this exact exit reason is already persisted."""
    if not isinstance(position, dict) or not bool(position.get("exit_requested")):
        return False
    return str(position.get("exit_reason") or "").strip() == str(reason or "").strip()


def _market_regime_auto_on_mismatch_exit(mode, direction, result, now_kst, state):
    """Reconcile opposite startup holdings after the 180-second USA AUTO ON grace.

    Matching holdings are adopted and kept. Opposite holdings are preserved during
    the grace period and sold only if a fresh official direction still conflicts.
    Broker reconciliation, manual-position protection, session gates, and all
    order-manager duplicate guards remain authoritative.
    """
    mode = str(mode or "").upper().strip()
    pending_key = "_AUTO_ON_POSITION_RECONCILE_PENDING"
    pending_modes = LIVE_CONFIG.get(pending_key)
    if not isinstance(pending_modes, dict) or not pending_modes.get(mode):
        return False
    direction = str(direction or "").upper().strip()
    status = str((result or {}).get("status") or "DATA_WAIT").upper().strip()
    confidence = _safe_float((result or {}).get("confidence"), 0.0)
    scoreable = status in {"READY", "PARTIAL"} and (
        status != "PARTIAL" or confidence >= 60.0
    )
    if not scoreable:
        log_event_keepalive(
            f"AUTO_ON_POSITION_RECONCILE_WAIT_{mode}",
            f"⏳ [/auto on] [{mode}] 방향 데이터가 아직 유효하지 않아 "
            "잔여 보유분 방향 대조 대기 — 신규 자동진입도 기존 검증 유지",
            interval_sec=60,
        )
        return True
    if direction not in ("BULLISH", "BEARISH"):
        # NEUTRAL is not evidence that an existing directional holding is wrong.
        return False

    reconcile_market_state = None
    if mode == "USA":
        reconcile_clock = _as_kst_datetime(now_kst)
        reconcile_date = _market_regime_local_clock(
            "USA", reconcile_clock
        )[2]
        reconcile_market_state = _market_regime_market_state(
            "USA", reconcile_date
        )
        if not isinstance(reconcile_market_state, dict):
            return True

    position = (state.get("positions") or {}).get(mode)
    if mode == "USA" and not isinstance(position, dict):
        # On restart, account holdings may not yet exist in the Decision Engine ledger.
        # Verify the real KIS balance before deciding whether to adopt and liquidate.
        holdings = _decision_engine_market_holdings("USA")
        if holdings is None:
            log_event_keepalive(
                "AUTO_ON_POSITION_RECONCILE_BALANCE_WAIT_USA",
                "⏳ [/auto on] [USA] KIS 잔고 확인 실패 — "
                "기존 SOXL/SOXS 보유분 방향 대조 및 신규진입 대기",
                interval_sec=60,
            )
            return True

        target_ticker = USA_LEV if direction == "BULLISH" else USA_INV
        opposite_ticker = USA_INV if direction == "BULLISH" else USA_LEV
        target_qty = _decision_engine_holding_qty("USA", holdings, target_ticker)
        opposite_qty = _decision_engine_holding_qty("USA", holdings, opposite_ticker)
        if target_qty > 0 and opposite_qty > 0:
            log_event_keepalive(
                "AUTO_ON_POSITION_RECONCILE_BOTH_SIDES_USA",
                f"🛡️ [/auto on] [USA] SOXL/SOXS 동시 보유 확인 "
                f"| SOXL={_decision_engine_holding_qty('USA', holdings, USA_LEV):,}주 "
                f"| SOXS={_decision_engine_holding_qty('USA', holdings, USA_INV):,}주 "
                "| 수동 확인 전 자동 청산·신규진입 보류",
                interval_sec=60,
            )
            return True
        if target_qty > 0:
            if not _daily_single_trade_adopt_matching_account_holding(
                "USA", state, direction, now_kst
            ):
                # Do not add to or take over a protected/unverified matching holding.
                log_event_keepalive(
                    "AUTO_ON_POSITION_RECONCILE_MATCHING_ADOPTION_WAIT_USA",
                    f"⏳ [/auto on] [USA] 방향 일치 보유분 인수 확인 대기 "
                    f"| ticker={target_ticker} | 신규 자동주문 보류",
                    interval_sec=60,
                )
                return True
            position = (state.get("positions") or {}).get("USA")
        elif opposite_qty > 0:
            if not _daily_single_trade_adopt_opposite_account_holding(
                "USA", state, direction, now_kst
            ):
                # This includes /b-managed or explicitly protected shares and
                # positions whose account metadata is not safe enough to adopt.
                return True
            position = (state.get("positions") or {}).get("USA")

    if isinstance(position, dict):
        held_direction = _market_regime_position_direction(position)
        ticker = str(position.get("ticker") or "").upper().strip()
        if held_direction == direction:
            # A previously queued startup switch is obsolete if the official
            # direction returns to the ETF already held and its SELL is unsent.
            if (
                bool(position.get("exit_requested"))
                and str(position.get("exit_reason") or "")
                    == "AUTO_ON_OPPOSITE_HOLDING_EXIT"
            ):
                position["exit_requested"] = False
                position["exit_reason"] = ""
                position.pop("exit_source", None)
                state.setdefault("positions", {})[mode] = position
                _decision_engine_trade_state_save()
                log_event_keepalive(
                    f"AUTO_ON_OPPOSITE_HOLDING_EXIT_CANCEL_{mode}_{ticker}",
                    f"🛡️ [/auto on] [{mode}] 공식 방향이 보유 ETF와 다시 일치 "
                    f"| {ticker} 매도 요청 취소",
                    interval_sec=60,
                )
            if (
                mode == "USA"
                and str(reconcile_market_state.get("pending_flip_reason") or "")
                    == "AUTO_ON_ACCOUNT_DIRECTION_RECONCILE"
            ):
                reconcile_market_state["pending_flip_direction"] = ""
                reconcile_market_state["pending_flip_reason"] = ""
                _market_regime_state_save()
        if held_direction in ("BULLISH", "BEARISH") and held_direction != direction:
            grace_started_at = _safe_float(pending_modes.get(mode), 0.0)
            grace_elapsed = max(0.0, time.time() - grace_started_at) if grace_started_at > 0 else 180.0
            grace_remaining = max(0.0, 180.0 - grace_elapsed) if mode == "USA" and grace_started_at > 0 else 0.0
            if grace_remaining > 0.0:
                log_event_keepalive(
                    f"AUTO_ON_OPPOSITE_HOLDING_GRACE_{mode}_{ticker}",
                    f"⏳ [/auto on] [{mode}] 방향 불일치 보유분 3분 유예 "
                    f"| 공식 방향={direction} | 보유={ticker}({held_direction}) "
                    f"| {int(grace_remaining + 0.999)}초 후 재확인 — 현재 보유 유지",
                    interval_sec=30,
                )
                return True
            if mode == "USA":
                reconcile_market_state["pending_flip_direction"] = direction
                reconcile_market_state["pending_flip_reason"] = (
                    "AUTO_ON_ACCOUNT_DIRECTION_RECONCILE"
                )
                _market_regime_state_save()

            reason = "AUTO_ON_OPPOSITE_HOLDING_EXIT"
            if not _market_regime_exit_request_matches(position, reason):
                log_event_keepalive(
                    f"AUTO_ON_OPPOSITE_HOLDING_EXIT_{mode}_{ticker}",
                    f"🔴 [/auto on] [{mode}] 보유 방향 불일치 확인 "
                    f"| 현재 방향={direction} | 보유={ticker}({held_direction}) "
                    "| 기존 보유분 즉시 청산 요청",
                    interval_sec=300,
                )
            _decision_engine_process_exit(mode, ticker, reason, now_kst)

            # Keep retrying/reconciling until KIS confirms that the holding is flat.
            current_position = (state.get("positions") or {}).get(mode)
            current_pending = (state.get("pending_orders") or {}).get(mode)
            if not isinstance(current_position, dict) and not isinstance(current_pending, dict):
                pending_modes.pop(mode, None)
                if pending_modes:
                    LIVE_CONFIG[pending_key] = pending_modes
                else:
                    LIVE_CONFIG.pop(pending_key, None)
            return True

    # The account is flat or already aligned with the latest qualified direction.
    # Preserve the USA AUTO ON target until its BUY is accepted after verified flat.
    if mode == "USA" and isinstance(reconcile_market_state, dict):
        if (
            str(reconcile_market_state.get("pending_flip_reason") or "")
            == "AUTO_ON_ACCOUNT_DIRECTION_RECONCILE"
            and str(reconcile_market_state.get("pending_flip_direction") or "").upper()
            != direction
        ):
            reconcile_market_state["pending_flip_direction"] = ""
            reconcile_market_state["pending_flip_reason"] = ""
            _market_regime_state_save()
    pending_modes.pop(mode, None)
    if pending_modes:
        LIVE_CONFIG[pending_key] = pending_modes
    else:
        LIVE_CONFIG.pop(pending_key, None)
    log_event_keepalive(
        f"AUTO_ON_POSITION_RECONCILE_DONE_{mode}",
        f"✅ [/auto on] [{mode}] 기존 보유분 방향 대조 완료 — 반대 방향 잔여 포지션 없음",
        interval_sec=300,
    )
    return False














def _market_regime_apply_direction(mode, result, now_kst=None):
    """Apply a directly confirmed Vertex V3 direction to the shared safe USA order ledger."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    direction = str(result.get("direction") or "").upper().strip()
    if mode != "USA" or direction not in {"BULLISH", "BEARISH"} or not bool(result.get("structure_confirmed")):
        return False
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_mode_selected("USA") or not _market_regime_engine_window_active("USA", now_kst):
        return False
    session_date = now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    market_state = _market_regime_market_state("USA", session_date)
    if not isinstance(market_state, dict):
        return False
    trade_state = _decision_engine_trade_state_load()
    if not isinstance(trade_state, dict) or bool(trade_state.get("state_load_error")):
        return False
    if _decision_engine_reconcile_pending("USA", trade_state) == "WAIT":
        return False
    if not isinstance((trade_state.get("positions") or {}).get("USA"), dict):
        _daily_single_trade_adopt_opposite_account_holding("USA", trade_state, direction, now_kst)
        trade_state = _decision_engine_trade_state_load()
        if not isinstance((trade_state.get("positions") or {}).get("USA"), dict):
            _daily_single_trade_adopt_matching_account_holding("USA", trade_state, direction, now_kst)
            trade_state = _decision_engine_trade_state_load()
    if not isinstance(trade_state, dict) or bool(trade_state.get("state_load_error")):
        return False
    pending = (trade_state.get("pending_orders") or {}).get("USA")
    if isinstance(pending, dict):
        return False
    position = (trade_state.get("positions") or {}).get("USA")
    if isinstance(position, dict):
        held_direction = _market_regime_position_direction(position)
        if held_direction == direction:
            market_state["last_trade_direction"] = direction
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            _market_regime_state_save()
            return True
        ticker = str(position.get("ticker") or "").upper().strip()
        market_state["pending_flip_direction"] = direction
        market_state["pending_flip_reason"] = str(result.get("reason") or f"Vertex V3 방향 전환: {direction}")
        _market_regime_state_save()
        if ticker:
            _decision_engine_process_exit("USA", ticker, f"VERTEX_DETECTION_V3_REVERSAL_TO_{direction}", now_kst)
        return False
    if str(market_state.get("last_trade_direction") or "").upper() == direction:
        return False
    signal_key = str(result.get("data_key") or result.get("bar_key") or "").strip()
    if not signal_key:
        return False
    reason = str(result.get("reason") or "Vertex Detection V3 confirmed pivot direction")
    return _market_regime_try_buy("USA", direction, reason, now_kst, market_state, signal_key)



























def _market_regime_usa_vertex_seven_bar_state_log(bars):
    """Write the latest seven completed SOXL 1m candles as a throttled file log."""
    rows = [item for item in (bars or []) if isinstance(item, dict)]
    if not rows:
        return ""

    start_index = max(0, len(rows) - 7)
    recent = rows[start_index:]
    previous_close = (
        _safe_float(rows[start_index - 1].get("close"), 0.0)
        if start_index > 0 else 0.0
    )
    candle_bullish = candle_bearish = candle_neutral = 0
    light_up = light_down = light_flat = light_unavailable = 0
    details = []
    kst = timezone(timedelta(hours=9))

    for item in recent:
        stamp = _safe_float(item.get("timestamp"), 0.0)
        if stamp > 1_000_000_000_000:
            stamp /= 1000.0
        try:
            bar_time = (
                datetime.fromtimestamp(stamp, tz=kst).strftime("%Y-%m-%d %H:%M")
                if stamp > 0 else "시각 N/A"
            )
        except (OverflowError, OSError, ValueError):
            bar_time = "시각 N/A"

        open_price = _safe_float(item.get("open"), 0.0)
        high_price = _safe_float(item.get("high"), 0.0)
        low_price = _safe_float(item.get("low"), 0.0)
        close_price = _safe_float(item.get("close"), 0.0)

        if close_price > open_price:
            candle_state = "양봉"
            candle_bullish += 1
        elif close_price < open_price:
            candle_state = "음봉"
            candle_bearish += 1
        else:
            candle_state = "보합"
            candle_neutral += 1

        if previous_close > 0 and close_price > 0:
            change_pct = (close_price / previous_close - 1.0) * 100.0
            if change_pct > 0:
                traffic_light = "🟢"
                close_state = f"{traffic_light} 종가↑ {change_pct:+.3f}%"
                light_up += 1
            elif change_pct < 0:
                traffic_light = "🔴"
                close_state = f"{traffic_light} 종가↓ {change_pct:+.3f}%"
                light_down += 1
            else:
                traffic_light = "⚪"
                close_state = f"{traffic_light} 종가= 0.000%"
                light_flat += 1
        else:
            traffic_light = "⚫"
            close_state = f"{traffic_light} 종가 기준 N/A"
            light_unavailable += 1
        previous_close = close_price

        details.append(
            f"• {bar_time} {close_state} | 캔들={candle_state} | "
            f"O={open_price:.4f} H={high_price:.4f} "
            f"L={low_price:.4f} C={close_price:.4f}"
        )

    message = (
        f"📊 [USA] [SOXL 완료 1분봉 최근 7개] {len(recent)}/7 "
        f"| 신호등 🟢 상승={light_up} 🔴 하락={light_down} "
        f"⚪ 보합={light_flat} ⚫ 기준없음={light_unavailable} "
        f"| 캔들 양봉={candle_bullish} 음봉={candle_bearish} 보합={candle_neutral}\n"
        + "\n".join(details)
    )
    keepalive = globals().get("log_event_keepalive")
    if callable(keepalive):
        keepalive(
            "USA_VERTEX_SOXL_7_BAR_STATE",
            message,
            interval_sec=60,
        )
    else:
        logger = globals().get("log_to_file")
        if callable(logger):
            logger(message)
    return message


def _market_regime_usa_vertex_detection_snapshot(snapshot, now_kst=None):
    """Run isolated BULLISH/BEARISH engines and the coordinator on completed SOXL 1m candles."""
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    try:
        from usa_market_data import usa_market_cycle_key
        cycle_key = usa_market_cycle_key(now_ts) or None
    except Exception:
        cycle_key = None
    session = get_usa_session(now_kst)
    _local_now, _local_clock, session_date = _market_regime_local_clock("USA", now_kst)
    market_state = _market_regime_market_state("USA", session_date)
    state_unavailable = not isinstance(market_state, dict)
    if state_unavailable:
        market_state = {}
    process_start_ts = globals().get("USA_VERTEX_PROCESS_START_TS")
    fresh_bar_start_ts = (
        0.0 if state_unavailable
        else _market_regime_usa_vertex_reset_for_process_start(
            market_state, process_start_ts
        )
    )
    saved_snapshot = market_state.get("last_vertex_pivot_snapshot")
    saved_snapshot = (
        saved_snapshot
        if (
            isinstance(saved_snapshot, dict)
            and str(saved_snapshot.get("algorithm") or "") == "VERTEX_DETECTION_V3"
            and str(saved_snapshot.get("symbol") or "").upper() == "SOXL"
            and str(saved_snapshot.get("timeframe") or "") == "1M_4L_3R"
        )
        else {}
    )
    coordinator_state = market_state.get("usa_vertex_coordinator_state")
    if not isinstance(coordinator_state, dict):
        coordinator_state = default_usa_vertex_coordinator_state(
            str(saved_snapshot.get("direction") or "")
        )
        market_state["usa_vertex_coordinator_state"] = coordinator_state
    previous_direction = str(
        coordinator_state.get("last_emitted_direction") or ""
    ).upper().strip()
    if previous_direction not in {"BULLISH", "BEARISH"}:
        previous_direction = ""

    saved_cycle_key = str(saved_snapshot.get("cycle_key") or "").strip()
    same_cycle_history = bool(
        saved_cycle_key and saved_cycle_key == str(cycle_key or "")
    )
    bullish_engine_state = market_state.get("usa_vertex_bullish_state")
    if (
        not isinstance(bullish_engine_state, dict)
        or str(bullish_engine_state.get("cycle_key") or "") != str(cycle_key or "")
    ):
        bullish_engine_state = {}
    bearish_engine_state = market_state.get("usa_vertex_bearish_state")
    if (
        not isinstance(bearish_engine_state, dict)
        or str(bearish_engine_state.get("cycle_key") or "") != str(cycle_key or "")
    ):
        bearish_engine_state = {}

    # These values are display/migration fallbacks only. The independent engines
    # own their own pivot histories and never read the opposite engine's state.
    previous_pivot = (
        bullish_engine_state.get("last_inverse_pivot_high")
        if isinstance(bullish_engine_state, dict) else None
    )
    previous_pivot_low = (
        bearish_engine_state.get("last_standard_pivot_low")
        if isinstance(bearish_engine_state, dict) else None
    )
    last_entry_direction = str(
        market_state.get("last_vertex_entry_direction") or ""
    ).upper().strip()
    if last_entry_direction not in {"BULLISH", "BEARISH"}:
        last_entry_direction = ""


    def _wait(reason, source_key="", diagnostics=None):
        reason = str(reason or "역피봇 데이터 대기")
        diagnostics = diagnostics if isinstance(diagnostics, dict) else {}
        wait_diag = {"session": session, "cycle_key": str(cycle_key or ""), **diagnostics}
        keepalive = globals().get("log_event_keepalive")
        if callable(keepalive):
            keepalive(
                "USA_VERTEX_SOXL_DATA_WAIT",
                "⏳ [USA] [SOXL VERTEX DATA WAIT] " + reason + " | "
                + " ".join(f"{key}={value}" for key, value in wait_diag.items()),
                interval_sec=60,
            )
        vertex = {
            "algorithm": "VERTEX_DETECTION_V3",
            "timeframe": "1M_4L_3R",
            "ready": False,
            "direction": "WAIT",
            "previous_direction": previous_direction or "WAIT",
            "last_confirmed_direction": previous_direction or "WAIT",
            "data_status": "DATA_WAIT",
            "previous_pivot_high": dict(previous_pivot) if previous_pivot else None,
            "latest_pivot_high": dict(previous_pivot) if previous_pivot else None,
            "previous_pivot_low": dict(previous_pivot_low) if previous_pivot_low else None,
            "latest_pivot_low": dict(previous_pivot_low) if previous_pivot_low else None,
            "new_vertex": False,
            "direction_changed": False,
            "bootstrap": False,
            "entry_direction": "",
            "reason": reason,
            "diagnostic": (
                f"VERTEX_DETECTION_V3 | DATA_WAIT | "
                f"마지막 확정 방향={previous_direction or 'WAIT'} | {reason}"
            ),
        }
        trade_signal = make_strategy_signal(
            market="USA",
            strategy_id=USA_VERTEX_DETECTION_STRATEGY_ID,
            source_key=source_key,
            status="WAIT",
            reason=reason,
            evidence={
                "summary": reason,
                "observations": [{"symbol": "SOXL", "structure": "VERTEX_V3_DATA_WAIT"}],
                "confirmation": vertex["diagnostic"],
            },
        )
        return {
            "ready": False,
            "market_direction": "WAIT",
            "last_confirmed_direction": previous_direction or "WAIT",
            "data_status": "DATA_WAIT",
            "market_direction_reason": reason,
            "entry_direction": "",
            "exit_bullish_position": False,
            "exit_bearish_position": False,
            "setup_key": "",
            "source_key": source_key,
            "vertex": vertex,
            "soxl": {"reason": reason, "diagnostic": vertex["diagnostic"]},
            "reason": reason,
            "session": session,
            "cycle_key": str(cycle_key or ""),
            "soxl_completed_1m_count": diagnostics.get("one_minute_count"),
            "soxl_completed_1m_timestamp": diagnostics.get("latest_1m_timestamp"),
            "soxl_completed_1m_age_sec": diagnostics.get("latest_1m_age_sec"),
            "data_status": "DATA_WAIT",
            "trade_signal": trade_signal,
        }

    if state_unavailable:
        return _wait("Vertex Detection 상태 파일 확인 불가 — 방향 및 신규 신호 판정 보류")
    if session not in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        return _wait(f"미국장 Vertex 감시 가능 세션 아님({session})")
    bar_reader = globals().get("_symbol_market_db_get_bars")
    if not callable(bar_reader):
        return _wait("SOXL SQLite 1분봉 조회기 미설치")
    if not cycle_key:
        return _wait("미국 거래 사이클 키 확인 불가 — 이전 거래일 데이터 재사용 차단")
    try:
        bars_1m = bar_reader(
            "SOXL", 1, max_bars=1600, now_ts=now_ts, cycle_key=cycle_key
        )
    except Exception as exc:
        return _wait(f"SOXL 완료 1분봉 조회 오류({type(exc).__name__})")
    bars_1m = bars_1m if isinstance(bars_1m, list) else []
    fetched_bar_count = len(bars_1m)
    bars_1m = _market_regime_usa_vertex_filter_process_bars(
        bars_1m, fresh_bar_start_ts
    )
    discarded_prestart_count = max(0, fetched_bar_count - len(bars_1m))
    if discarded_prestart_count:
        keepalive = globals().get("log_event_keepalive")
        if callable(keepalive):
            keepalive(
                "USA_VERTEX_PRESTART_BARS_DISCARDED",
                "🧹 [USA VERTEX] 재시작 이전 SOXL 1분봉 제외 "
                f"| discarded={discarded_prestart_count} "
                f"| fresh={len(bars_1m)} "
                f"| fresh_from={int(fresh_bar_start_ts)}",
                interval_sec=60,
            )
    reset_after = _safe_float(
        market_state.get("usa_vertex_reset_after_timestamp"), 0.0
    )
    if reset_after > 0.0:
        bars_1m = [
            item for item in bars_1m
            if isinstance(item, dict)
            and _safe_float(item.get("timestamp"), 0.0) > reset_after
        ]

    _market_regime_usa_vertex_seven_bar_state_log(bars_1m)
    count = len(bars_1m)
    latest_1m = bars_1m[-1] if count and isinstance(bars_1m[-1], dict) else {}
    minimum_bars = 7
    if count < minimum_bars:
        return _wait(
            f"SOXL 완료 1분봉 부족({count}/{minimum_bars}) — "
            "재시작 이후 새 분봉만 사용 — 역피봇 고점·정피봇 저점 확정은 좌4·우3 필요",
            diagnostics={"one_minute_count": count, "latest_1m_timestamp": latest_1m.get("timestamp")},
        )
    stamp_1m = _safe_float(latest_1m.get("timestamp"), 0.0)
    age = max(0.0, now_ts - (stamp_1m + 60.0)) if stamp_1m > 0 else 999999.0
    if stamp_1m <= 0.0 or age > USA_VERTEX_SOXL_MAX_BAR_AGE_SEC:
        return _wait(
            f"SOXL 완료 1분봉 지연({age:.0f}s)",
            diagnostics={
                "one_minute_count": count,
                "latest_1m_timestamp": stamp_1m,
                "latest_1m_age_sec": round(age, 1),
            },
        )

    quote = snapshot.get("SOXL") if isinstance(snapshot, dict) else {}
    quote = quote if isinstance(quote, dict) else {}
    price = _safe_float(quote.get("last"), 0.0)
    if price <= 0.0:
        price = _safe_float(latest_1m.get("close"), 0.0)
    if price <= 0.0:
        return _wait("SOXL 현재가 조회 불가")

    source_key = f"SOXL:1m:{int(stamp_1m)}"
    live_config = globals().get("LIVE_CONFIG")
    if not isinstance(live_config, dict):
        live_config = {}

    def _vertex_setting_enabled(key):
        value = live_config.get(key, True)
        if isinstance(value, str):
            return value.strip().upper() in {"TRUE", "1", "Y", "YES", "ON"}
        return bool(value)

    bullish_enabled = _vertex_setting_enabled("USA_VERTEX_BULLISH_ENABLED")
    bearish_enabled = _vertex_setting_enabled("USA_VERTEX_BEARISH_ENABLED")
    direction_signal = analyze_usa_vertex_detection(
        bars_1m,
        soxl_price=price,
        source_key=source_key,
        min_pivot_reversal_pct=_safe_float(
            live_config.get("VERTEX_REVERSAL_PERCENT"), 0.3
        ),
        bullish_state=bullish_engine_state,
        bearish_state=bearish_engine_state,
        coordinator_state=coordinator_state,
        bullish_enabled=bullish_enabled,
        bearish_enabled=bearish_enabled,
    )

    # STR V1 runs as an independent shadow observer on the same completed SOXL
    # 1m candles. Its state and signals are never passed to the trade adapter.
    previous_str_state = market_state.get("usa_steady_trend_reversal_v1_state")
    current_process_timestamp = _safe_float(process_start_ts, 0.0)
    saved_str_process_timestamp = (
        _safe_float(previous_str_state.get("process_start_timestamp"), 0.0)
        if isinstance(previous_str_state, dict) else 0.0
    )
    process_restarted = bool(
        current_process_timestamp > 0.0
        and (
            saved_str_process_timestamp <= 0.0
            or abs(saved_str_process_timestamp - current_process_timestamp) >= 0.5
        )
    )
    if (
        not isinstance(previous_str_state, dict)
        or str(previous_str_state.get("cycle_key") or "") != str(cycle_key or "")
        or process_restarted
    ):
        previous_str_state = {}
    previous_str_watermark = _safe_float(
        previous_str_state.get("last_processed_timestamp"), 0.0
    )
    str_observation = analyze_steady_trend_reversal_v1(
        bars_1m,
        state=previous_str_state,
        source_key=source_key,
        bootstrap=not bool(previous_str_state.get("initialized")),
    )
    next_str_state = str_observation.get("state")
    str_state_changed = False
    if isinstance(next_str_state, dict):
        next_str_state = dict(next_str_state)
        next_str_state["cycle_key"] = str(cycle_key)
        next_str_state["process_start_timestamp"] = _safe_float(
            process_start_ts, 0.0
        )
        str_state_changed = (
            str(previous_str_state.get("cycle_key") or "") != str(cycle_key or "")
            or _safe_float(next_str_state.get("last_processed_timestamp"), 0.0)
                > previous_str_watermark
        )
        market_state["usa_steady_trend_reversal_v1_state"] = next_str_state
    str_events = [
        item for item in (str_observation.get("events") or [])
        if isinstance(item, dict)
    ]
    if not str_events and isinstance(str_observation.get("event"), dict):
        str_events = [str_observation["event"]]
    if str_events:
        file_logger = globals().get("log_to_file")
        last_logged_key = str(
            market_state.get("last_usa_steady_trend_reversal_v1_log_key") or ""
        )
        for str_event in str_events:
            str_key = str(str_event.get("signal_key") or "")
            if not str_key or str_key == last_logged_key:
                continue
            if callable(file_logger):
                file_logger(
                    "🧭 [USA] [STEADY TREND REVERSAL V1] [SHADOW ONLY] "
                    f"{str_event.get('direction')} | "
                    f"type={str_event.get('event_type')} | "
                    f"action={str_event.get('entry_ticker')} BUY / "
                    f"{str_event.get('exit_ticker')} SELL | "
                    f"reference={str_event.get('reference_candle')} | "
                    f"rebound={str_event.get('rebound_candle')} | "
                    f"{str_event.get('reason')}"
                )
            market_state["last_usa_steady_trend_reversal_v1_log_key"] = str_key
            last_logged_key = str_key
            str_state_changed = True
    direction_signal["steady_trend_reversal_v1"] = {
        key: value for key, value in str_observation.items() if key != "state"
    }
    direction_signal["steady_trend_reversal_v1"]["shadow_only"] = True

    # Each engine's state is persisted independently. The coordinator state is
    # persisted separately and is the only owner of the alternation sequence.
    bullish_result = direction_signal.get("bullish_engine") or {}
    bearish_result = direction_signal.get("bearish_engine") or {}
    coordinator_result = direction_signal.get("coordinator") or {}
    next_bullish_state = bullish_result.get("state")
    next_bearish_state = bearish_result.get("state")
    next_coordinator_state = coordinator_result.get("state")
    if isinstance(next_bullish_state, dict):
        next_bullish_state = dict(next_bullish_state)
        next_bullish_state["cycle_key"] = str(cycle_key)
        market_state["usa_vertex_bullish_state"] = next_bullish_state
    if isinstance(next_bearish_state, dict):
        next_bearish_state = dict(next_bearish_state)
        next_bearish_state["cycle_key"] = str(cycle_key)
        market_state["usa_vertex_bearish_state"] = next_bearish_state
    if isinstance(next_coordinator_state, dict):
        market_state["usa_vertex_coordinator_state"] = dict(next_coordinator_state)
    vertex = (
        direction_signal.get("vertex")
        if isinstance(direction_signal.get("vertex"), dict) else {}
    )
    direction = str(direction_signal.get("market_direction") or "WAIT").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
    vertex.update({
        "algorithm": "VERTEX_DETECTION_V3",
        "direction_architecture": "INDEPENDENT_BULLISH_ENGINE__INDEPENDENT_BEARISH_ENGINE__COORDINATOR",
        "timeframe": "1M_4L_3R",
        "direction": direction,
        "last_confirmed_direction": direction if direction in {"BULLISH", "BEARISH"} else previous_direction or "WAIT",
        "completed_1m_bar_count": count,
        "completed_1m_bar_timestamp": stamp_1m,
        "completed_1m_bar_age_sec": round(age, 1),
    })
    reason = str(
        direction_signal.get("market_direction_reason")
        or direction_signal.get("reason")
        or "1분봉 역피봇 대기"
    )
    direction_signal.update({
        "ready": direction in {"BULLISH", "BEARISH"},
        "market_direction": direction,
        "last_confirmed_direction": vertex["last_confirmed_direction"],
        "market_direction_reason": reason,
        "entry_direction": str(direction_signal.get("entry_direction") or ""),
        "source_key": source_key,
        "session": session,
        "cycle_key": str(cycle_key),
        "soxl_age_sec": age,
        "soxl_source_timestamp": stamp_1m,
        "soxl_completed_bar_timestamp": stamp_1m,
        "soxl_completed_bar_close": _safe_float(latest_1m.get("close"), 0.0),
        "soxl_completed_1m_count": count,
        "vertex": vertex,
        "soxl": {
            "ready": direction in {"BULLISH", "BEARISH"},
            "structure_pattern": vertex.get("structure_pattern") or "UNCONFIRMED",
            "reason": reason,
            "diagnostic": vertex.get("diagnostic") or "",
        },
        "reason": reason,
        "trade_signal": direction_signal.get("trade_signal"),
    })

    accumulated_highs = [
        dict(item) for item in list(vertex.get("pivot_highs") or [])
        if isinstance(item, dict)
    ][-2000:]
    accumulated_lows = [
        dict(item) for item in list(vertex.get("pivot_lows") or [])
        if isinstance(item, dict)
    ][-2000:]
    latest_vertex_high = vertex.get("latest_pivot_high")
    if not isinstance(latest_vertex_high, dict):
        latest_vertex_high = previous_pivot
    latest_vertex_low = vertex.get("latest_pivot_low")
    if not isinstance(latest_vertex_low, dict):
        latest_vertex_low = previous_pivot_low
    history_snapshot = dict(saved_snapshot) if same_cycle_history else {}
    history_snapshot.update({
        "algorithm": "VERTEX_DETECTION_V3",
        "symbol": "SOXL",
        "version": 5,
        "direction_architecture": "INDEPENDENT_BULLISH_ENGINE__INDEPENDENT_BEARISH_ENGINE__COORDINATOR",
        "timeframe": "1M_4L_3R",
        "cycle_key": str(cycle_key),
        "direction": direction if direction in {"BULLISH", "BEARISH"} else previous_direction or "",
        "high": dict(latest_vertex_high) if isinstance(latest_vertex_high, dict) else None,
        "pivot_highs": accumulated_highs,
        "low": dict(latest_vertex_low) if isinstance(latest_vertex_low, dict) else None,
        "pivot_lows": accumulated_lows,
        "last_entry_direction": last_entry_direction,
        "structure_key": str(vertex.get("pivot_key") or ""),
        "source_key": source_key,
        "history_updated_at": _as_kst_datetime(now_kst).isoformat(timespec="seconds"),
    })
    history_changed = (
        not same_cycle_history
        or history_snapshot.get("pivot_highs") != accumulated_highs
        or history_snapshot.get("pivot_lows") != accumulated_lows
        or history_snapshot.get("low") != (dict(latest_vertex_low) if isinstance(latest_vertex_low, dict) else None)
        or str(history_snapshot.get("direction") or "") != str(direction if direction in {"BULLISH", "BEARISH"} else previous_direction or "")
        or str(history_snapshot.get("source_key") or "") != source_key
        or history_snapshot.get("direction_architecture")
            != "INDEPENDENT_BULLISH_ENGINE__INDEPENDENT_BEARISH_ENGINE__COORDINATOR"
        or str_state_changed
    )
    market_state["last_vertex_pivot_snapshot"] = history_snapshot
    if history_changed:
        saver = globals().get("_market_regime_state_save")
        if callable(saver):
            saver()

    if bool(vertex.get("new_vertex")):
        detected_key = str(vertex.get("pivot_key") or "").strip()
        last_logged_key = str(market_state.get("last_vertex_detected_log_key") or "")
        if detected_key and detected_key != last_logged_key:
            is_standard_low = "STANDARD_PIVOT_LOW" in str(vertex.get("trigger_type") or "")
            previous = vertex.get("previous_pivot_low") if is_standard_low else vertex.get("previous_pivot_high")
            latest = vertex.get("latest_pivot_low") if is_standard_low else vertex.get("latest_pivot_high")
            previous_price = _safe_float((previous or {}).get("price"), None)
            latest_price = _safe_float((latest or {}).get("price"), None)
            comparison = (
                "저점 하락" if is_standard_low and previous_price is not None and latest_price is not None and latest_price < previous_price
                else "저점 상승/동일" if is_standard_low
                else "고점 상승" if previous_price is not None and latest_price is not None and latest_price > previous_price
                else "고점 하락 관찰" if previous_price is not None and latest_price is not None and latest_price < previous_price
                else "동일/비교불가"
            )
            file_logger = globals().get("log_to_file")
            if callable(file_logger):
                file_logger(
                    "🔎 [USA] [VERTEX DETECTION V3] [NEW 1M PIVOT] "
                    f"| symbol=SOXL | pivot={'STANDARD_LOW' if is_standard_low else 'INVERSE_HIGH'} "
                    f"| direction={direction} | comparison={comparison} "
                    f"| previous={previous_price if previous_price is not None else 'N/A'} "
                    f"| latest={latest_price if latest_price is not None else 'N/A'} "
                    f"| close={_safe_float(latest_1m.get('close'), 0.0):.4f} "
                    f"| key={detected_key} | {vertex.get('diagnostic') or ''}"
                )
            market_state["last_vertex_detected_log_key"] = detected_key
            saver = globals().get("_market_regime_state_save")
            if callable(saver):
                saver()

    live_config = globals().get("LIVE_CONFIG")
    startup_notice_sent = bool(
        live_config.get("_USA_VERTEX_STARTUP_NOTICE_SENT")
        if isinstance(live_config, dict) else False
    )
    notifier = globals().get("_market_regime_notify_usa_vertex_detection")
    notice_sent = False
    if callable(notifier):
        try:
            if bool(vertex.get("new_vertex")) or bool(vertex.get("bootstrap")):
                notice_sent = bool(notifier(direction_signal, market_state))
            elif not startup_notice_sent:
                saved = market_state.get("last_vertex_pivot_snapshot")
                saved_high = saved.get("high") if isinstance(saved, dict) else None
                saved_low = saved.get("low") if isinstance(saved, dict) else None
                saved_direction = str(
                    (saved.get("direction") or "") if isinstance(saved, dict) else ""
                ).upper().strip()
                if (
                    isinstance(saved, dict)
                    and str(saved.get("algorithm") or "") == "VERTEX_DETECTION_V3"
                    and str(saved.get("symbol") or "").upper() == "SOXL"
                    and saved_direction in {"BULLISH", "BEARISH"}
                    and (isinstance(saved_high, dict) or isinstance(saved_low, dict))
                    and bool(direction_signal.get("ready"))
                ):
                    restored_signal = dict(direction_signal)
                    restored_vertex = dict(vertex)
                    restored_high = dict(saved_high) if isinstance(saved_high, dict) else None
                    restored_low = dict(saved_low) if isinstance(saved_low, dict) else None
                    restored_vertex.update({
                        "new_vertex": False,
                        "bootstrap": False,
                        "direction_changed": False,
                        "entry_direction": "",
                        "previous_pivot_high": restored_high,
                        "latest_pivot_high": restored_high,
                        "previous_pivot_low": restored_low,
                        "latest_pivot_low": restored_low,
                        "pivot_key": str(saved.get("structure_key") or ""),
                    })
                    restored_signal["market_direction"] = saved_direction
                    restored_vertex["direction"] = saved_direction
                    restored_signal["vertex"] = restored_vertex
                    notice_sent = bool(
                        notifier(restored_signal, market_state, startup_restore=True)
                    )
            if notice_sent and isinstance(live_config, dict):
                live_config["_USA_VERTEX_STARTUP_NOTICE_SENT"] = True
        except Exception as exc:
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    "⚠️ [VERTEX DETECTION V3] Telegram observer 처리 실패 "
                    f"| {type(exc).__name__}: {str(exc)[:140]}"
                )
    return direction_signal

def _market_regime_usa_soxl_reference_quote():
    """Read the live SOXL quote used for non-structure USA price displays.

    SOXL is the sole source of 역피봇 고점 상승 and 역피봇 고점 하락 structure decisions.
    This helper only reads the existing KIS quote path and never affects signals.
    """
    fetcher = globals().get("fetch_current_price")
    fetched_price = 0.0
    if callable(fetcher):
        try:
            fetched_price = float(fetcher("SOXL", mode="USA") or 0.0)
        except Exception as exc:
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    "⚠️ [SOXL REFERENCE QUOTE] KIS 조회 실패 "
                    "| {}: {}".format(type(exc).__name__, str(exc)[:120])
                )

    quote_cache = globals().get("USA_LIVE_QUOTE")
    snapshot = quote_cache.get("SOXL") if isinstance(quote_cache, dict) else None
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    try:
        cached_price = float(snapshot.get("price") or 0.0)
    except (TypeError, ValueError, OverflowError):
        cached_price = 0.0
    try:
        quote_ts = float(snapshot.get("ts") or 0.0)
    except (TypeError, ValueError, OverflowError):
        quote_ts = 0.0
    clock = globals().get("time")
    now_ts = float(clock.time()) if callable(getattr(clock, "time", None)) else 0.0
    quote_age = (
        max(0.0, now_ts - quote_ts)
        if quote_ts > 0 and now_ts > 0 else None
    )

    if fetched_price > 0.0:
        price = fetched_price
        # fetch_current_price returns a live quote or its sub-second quote cache.
        quote_age = 0.0
    elif cached_price > 0.0 and quote_age is not None and quote_age <= 120.0:
        price = cached_price
    else:
        price = 0.0

    try:
        previous_close = float(snapshot.get("prior_close") or 0.0)
    except (TypeError, ValueError, OverflowError):
        previous_close = 0.0
    try:
        day_change_pct = float(snapshot.get("day_change_pct"))
        if not (day_change_pct == day_change_pct and abs(day_change_pct) < float("inf")):
            day_change_pct = None
    except (TypeError, ValueError, OverflowError):
        day_change_pct = None
    if day_change_pct is None and price > 0.0 and previous_close > 0.0:
        day_change_pct = ((price / previous_close) - 1.0) * 100.0

    return {
        "symbol": "SOXL",
        "price": price if price > 0.0 else None,
        "currency": "$",
        "previous_close": previous_close if previous_close > 0.0 else None,
        "day_change_pct": day_change_pct,
        "quote_age_sec": quote_age,
    }


def _market_regime_usa_soxl_quote_text(quote):
    """Format the SOXL reference quote without relabelling SOXX."""
    quote = quote if isinstance(quote, dict) else {}
    try:
        price = float(quote.get("price"))
    except (TypeError, ValueError, OverflowError):
        price = 0.0
    if not (price > 0.0 and price < float("inf")):
        return "가격 N/A | 전일 대비 N/A"
    text = "$" + format(price, ",.2f")
    try:
        change = float(quote.get("day_change_pct"))
        if change == change and abs(change) < float("inf"):
            text += " | 전일 대비 {:+.2f}%".format(change)
        else:
            text += " | 전일 대비 N/A"
    except (TypeError, ValueError, OverflowError):
        text += " | 전일 대비 N/A"
    try:
        age = float(quote.get("quote_age_sec"))
        if age >= 5.0 and age < float("inf"):
            text += " | 시세 {:.0f}초 전".format(age)
    except (TypeError, ValueError, OverflowError):
        pass
    return text


def _market_regime_notify_usa_vertex_detection(signal, market_state, startup_restore=False):
    """Write file-only observer notices for confirmed inverse highs or standard lows."""
    signal = signal if isinstance(signal, dict) else {}
    market_state = market_state if isinstance(market_state, dict) else {}
    vertex = signal.get("vertex") if isinstance(signal.get("vertex"), dict) else {}
    is_bootstrap = bool(vertex.get("bootstrap"))
    startup_restore = bool(startup_restore)
    if not (bool(vertex.get("new_vertex")) or is_bootstrap or startup_restore):
        return False
    direction = str(signal.get("market_direction") or "WAIT").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        return False
    trade_signal = signal.get("trade_signal")
    if (
        not isinstance(trade_signal, dict)
        or str(trade_signal.get("strategy_id") or "").upper()
            != "VERTEX_DETECTION_V3"
    ):
        return False

    trigger = str(vertex.get("trigger_type") or "")
    use_low = (
        "STANDARD_PIVOT_LOW" in trigger
        or (direction == "BEARISH" and isinstance(vertex.get("latest_pivot_low"), dict))
    )
    if use_low:
        previous = vertex.get("previous_pivot_low")
        latest = vertex.get("latest_pivot_low")
        pivot_name = "정피봇 저점"
    else:
        previous = vertex.get("previous_pivot_high")
        latest = vertex.get("latest_pivot_high")
        pivot_name = "역피봇 고점"
    if startup_restore and isinstance(latest, dict) and not isinstance(previous, dict):
        previous = latest
    if not isinstance(previous, dict) or not isinstance(latest, dict):
        return False
    previous_price = _safe_float(previous.get("price"), None)
    latest_price = _safe_float(latest.get("price"), None)
    if (
        previous_price is None or latest_price is None
        or previous_price <= 0 or latest_price <= 0
    ):
        return False

    vertex_key = str(vertex.get("pivot_key") or "")
    if not vertex_key:
        vertex_key = (
            f"VERTEX:{_safe_float(latest.get('timestamp'), 0.0):.0f}:"
            f"{latest_price:.8f}"
        )
    if (
        not startup_restore
        and str(market_state.get("last_vertex_notice_key") or "") == vertex_key
    ):
        return False

    direction_changed = bool(vertex.get("direction_changed"))
    entry_direction = str(vertex.get("entry_direction") or "").upper()
    trade_entry = (
        trade_signal.get("entry")
        if isinstance(trade_signal.get("entry"), dict) else {}
    )
    actionable_reversal = (
        not startup_restore
        and not is_bootstrap
        and direction_changed
        and entry_direction in {"BULLISH", "BEARISH"}
        and str(trade_entry.get("direction") or "").upper().strip() == entry_direction
    )
    if actionable_reversal:
        return False

    if startup_restore:
        action = f"재시작 복원: 기존 {direction} 방향과 마지막 확정 {pivot_name} 복원"
    elif is_bootstrap:
        action = f"{direction} 최초 기준 방향 설정 — 초기 기준점 등록, 신규 매수 신호 아님"
    elif direction_changed and direction == "BULLISH":
        action = "역피봇 고점 상승 확인: SOXL 매수(BUY), 보유 SOXS 매도(SELL)"
    elif direction_changed and direction == "BEARISH":
        action = "정피봇 저점 하락 확인: SOXS 매수(BUY), 보유 SOXL 매도(SELL)"
    elif entry_direction == "BULLISH":
        action = "복원된 BULLISH 방향의 첫 진입 신호: SOXL 매수(BUY)"
    elif entry_direction == "BEARISH":
        action = "복원된 BEARISH 방향의 첫 진입 신호: SOXS 매수(BUY)"
    else:
        action = f"{direction} 유지 — 같은 방향 추가 매수 없음"

    comparison = (
        "저점 하락" if use_low and latest_price < previous_price
        else "저점 상승/동일" if use_low
        else "고점 상승" if latest_price > previous_price
        else "고점 하락 관찰" if latest_price < previous_price
        else "동일"
    )
    change_pct = (latest_price / previous_price - 1.0) * 100.0
    quote_text = "가격 N/A | 전일 대비 N/A"
    try:
        quote = _market_regime_usa_soxl_reference_quote()
        quote_text = _market_regime_usa_soxl_quote_text(quote)
    except Exception:
        pass
    light = "🟢" if direction == "BULLISH" else "🔴"
    next_allowed_direction = str(
        vertex.get("next_allowed_direction")
        or ("BEARISH" if direction == "BULLISH" else "BULLISH")
    ).upper().strip()
    message = "\n".join([
        f"{light} [USA] [VERTEX DETECTION V3] {direction}",
        (
            "• 알림 유형: 재시작 후 마지막 확정 방향 복원"
            if startup_restore else
            "• 알림 유형: 최초 피봇 기준 방향 설정"
            if is_bootstrap else
            f"• 알림 유형: 새 {pivot_name} 확정"
        ),
        "• 알고리즘: VERTEX_DETECTION_V3",
        "• 기준: 완료 1분봉 7개 | 좌측 4개(후보 봉 포함) + 우측 3개 완료 후 피봇 확정",
        f"• 이전 {pivot_name}: {previous_price:,.4f}",
        f"• 새 {pivot_name}: {latest_price:,.4f}",
        f"• 비교 결과: {comparison} ({change_pct:+.4f}%)",
        f"• 현재 방향: {direction} {'전환' if direction_changed else '유지'}",
        f"• 매매 방향: {action}",
        f"• 중간 제어장치: {USA_VERTEX_COORDINATOR_ID} | 다음 허용 신호: {next_allowed_direction} 엔진만 활성",
        f"• SOXL 참고 시세: {quote_text}",
        "• 공식 기준: 역피봇 고점 상승 ≥0.30%=BULLISH | 정피봇 저점 하락 ≥0.30%=BEARISH",
        "• 관찰 알림이며 실제 주문은 AUTO·세션·잔고·미체결·리스크 검증을 통과해야 합니다.",
    ])
    logger = globals().get("log_to_file")
    if callable(logger):
        logger("📁 [VERTEX DETECTION — FILE LOG ONLY]\n" + message)
    if not startup_restore:
        market_state["last_vertex_notice_key"] = vertex_key
        market_state["last_vertex_direction"] = direction
        saver = globals().get("_market_regime_state_save")
        if callable(saver):
            saver()
    return True


def _market_regime_usa_vertex_is_direction_reversal(vertex):
    """Only an event accepted by the independent side engines + coordinator may reverse a holding."""
    if not isinstance(vertex, dict):
        return False
    return bool(vertex.get("new_vertex")) and bool(vertex.get("direction_changed"))


def _market_regime_apply_usa_vertex_detection(signal, now_kst=None):
    """Route confirmed Vertex pivots and rapid-move overrides through the order adapter."""
    now_kst = _as_kst_datetime(now_kst)
    signal = signal if isinstance(signal, dict) else {}
    if not _market_regime_mode_selected("USA"):
        return False
    if not _market_regime_engine_window_active("USA", now_kst):
        return False

    _local_now, _local_clock, session_date = _market_regime_local_clock("USA", now_kst)
    market_state = _market_regime_market_state("USA", session_date)
    if not isinstance(market_state, dict):
        return False

    trade_signal = signal.get("trade_signal")
    if not is_strategy_signal(trade_signal) or trade_signal.get("market") != "USA":
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["vertex_entry_candidate_direction"] = ""
        market_state["vertex_entry_candidate_count"] = 0
        market_state["vertex_entry_candidate_key"] = ""
        _market_regime_state_save()
        if callable(globals().get("log_to_file")):
            log_to_file("⚠️ [USA TRADE ADAPTER] invalid strategy signal contract — fail closed")
        return False

    # A strategy-ID change resets only candidate/dedup state. Platform holdings,
    # pending orders, and risk state remain owned by the execution layer.
    strategy_marker = str(trade_signal.get("strategy_id") or "").upper().strip()
    if str(market_state.get("usa_trade_signal_strategy") or "") != strategy_marker:
        market_state["usa_trade_signal_strategy"] = strategy_marker
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["last_source_key"] = ""
        market_state["last_strategy_source_key"] = ""
        market_state["last_vertex_entry_alert_key"] = ""
        previous_trade_direction = str(
            market_state.get("last_trade_direction") or ""
        ).upper().strip()
        market_state["last_vertex_entry_direction"] = (
            previous_trade_direction
            if previous_trade_direction in {"BULLISH", "BEARISH"} else ""
        )
        market_state["vertex_entry_candidate_direction"] = ""
        market_state["vertex_entry_candidate_count"] = 0
        market_state["vertex_entry_candidate_key"] = ""
        _market_regime_state_save()

    source_key = str(trade_signal.get("source_key") or "").strip()
    if not source_key:
        # Missing/stale SOXX data breaks consecutive confirmation.
        if str(trade_signal.get("status") or "").upper() != "READY":
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            market_state["vertex_entry_candidate_direction"] = ""
            market_state["vertex_entry_candidate_count"] = 0
            market_state["vertex_entry_candidate_key"] = ""
            _market_regime_state_save()
        return False
    if str(market_state.get("last_strategy_source_key") or "") == source_key:
        return False
    market_state["last_strategy_source_key"] = source_key

    vertex = signal.get("vertex") if isinstance(signal.get("vertex"), dict) else {}

    file_logger = globals().get("log_to_file")

    # Audit confirmed strategy actions before any KIS balance,
    # reconciliation, AUTO, or order-window checks. Worksheet history records
    # the decision moment, not whether a broker order was eventually submitted.
    signal_entry = trade_signal.get("entry") if isinstance(trade_signal.get("entry"), dict) else {}
    signal_entry_direction = str(signal_entry.get("direction") or "").upper().strip()
    signal_entry_ticker = str(signal_entry.get("ticker") or "").upper().strip()
    if signal_entry_direction in {"BULLISH", "BEARISH"}:
        expected_signal_ticker = _market_regime_direction_ticker("USA", signal_entry_direction)
        if signal_entry_ticker == expected_signal_ticker:
            signal_setup_key = str(signal_entry.get("signal_key") or source_key)
            entry_telegram_direction = str(
                market_state.get("last_vertex_entry_alert_direction") or ""
            ).upper().strip()
            entry_sheet_direction = str(
                market_state.get("last_vertex_entry_sheet_direction") or ""
            ).upper().strip()
            entry_telegram_needed = bool(
                signal_setup_key
                and str(market_state.get("last_vertex_entry_alert_key") or "") != signal_setup_key
                and entry_telegram_direction != signal_entry_direction
            )
            entry_sheet_needed = bool(
                signal_setup_key
                and str(market_state.get("last_vertex_entry_sheet_key") or "") != signal_setup_key
                and entry_sheet_direction != signal_entry_direction
            )
            # Record the old-side liquidation before the new-side entry on reversals.
            previous_signal_direction = str(vertex.get("previous_direction") or "").upper().strip()
            if (
                bool(vertex.get("direction_changed"))
                and previous_signal_direction in {"BULLISH", "BEARISH"}
                and previous_signal_direction != signal_entry_direction
            ):
                switch_signal_key = (
                    f"{signal_setup_key}:SELL:"
                    f"{previous_signal_direction}:{signal_entry_direction}"
                )
                sell_telegram_direction = str(
                    market_state.get("last_vertex_unheld_sell_telegram_direction") or ""
                ).upper().strip()
                sell_sheet_direction = str(
                    market_state.get("last_vertex_unheld_sell_sheet_direction") or ""
                ).upper().strip()
                sell_telegram_needed = bool(
                    str(market_state.get("last_vertex_unheld_sell_telegram_key") or "") != switch_signal_key
                    and sell_telegram_direction != signal_entry_direction
                )
                sell_sheet_needed = bool(
                    str(market_state.get("last_vertex_unheld_sell_sheet_key") or "") != switch_signal_key
                    and sell_sheet_direction != signal_entry_direction
                )
                if sell_telegram_needed or sell_sheet_needed:
                    try:
                        switch_event = make_trade_event(
                            trade_signal,
                            action="SELL",
                            ticker=_market_regime_direction_ticker("USA", previous_signal_direction),
                            direction=signal_entry_direction,
                            held_direction=previous_signal_direction,
                            next_direction=signal_entry_direction,
                            reason_code="VERTEX_DIRECTION_SWITCH_SELL",
                            reason=(
                                f"공식 방향 전환 {previous_signal_direction} → {signal_entry_direction}; "
                                "실제 보유·주문 여부와 별개로 매도 판단 시점 기록"
                            ),
                            signal_key=switch_signal_key,
                            confirmation="방향 전환의 기존 방향 ETF 매도 신호 — 주문 실행 여부와 별개로 기록",
                            reference_quote=_market_regime_usa_soxl_reference_quote(),
                        )
                        switch_delivery = dispatch_trade_event(
                            switch_event,
                            telegram_sender=(globals().get("send_telegram_message") if sell_telegram_needed else None),
                            sheet_writer=(globals().get("log_to_sheet_col") if sell_sheet_needed else None),
                            sheet_column=(globals().get("COL_DECI") if sell_sheet_needed else None),
                        )
                        if switch_delivery.get("telegram_sent"):
                            market_state["last_vertex_unheld_sell_telegram_key"] = switch_signal_key
                            market_state["last_vertex_unheld_sell_telegram_direction"] = signal_entry_direction
                        if switch_delivery.get("sheet_written"):
                            market_state["last_vertex_unheld_sell_sheet_key"] = switch_signal_key
                            market_state["last_vertex_unheld_sell_sheet_direction"] = signal_entry_direction
                        if switch_delivery.get("telegram_sent") or switch_delivery.get("sheet_written"):
                            _market_regime_state_save()
                        for delivery_error in switch_delivery.get("errors") or []:
                            if callable(file_logger):
                                file_logger(f"⚠️ [TRADE SIGNAL SHEET AUDIT] {delivery_error}")
                    except Exception as exc:
                        if callable(file_logger):
                            file_logger(
                                f"⚠️ [TRADE SIGNAL SHEET AUDIT] SELL 기록 예외 "
                                f"| {type(exc).__name__}: {str(exc)[:160]}"
                            )

            if entry_telegram_needed or entry_sheet_needed:
                try:
                    signal_event = make_trade_event(
                        trade_signal,
                        action="BUY",
                        ticker=signal_entry_ticker,
                        direction=signal_entry_direction,
                        reason_code=str(signal_entry.get("reason_code") or "VERTEX_DETECTION_ENTRY"),
                        reason=str(signal_entry.get("reason") or trade_signal.get("reason") or ""),
                        signal_key=signal_setup_key,
                        confirmation="확정된 순방향 진입 신호 — AUTO·주문 가능 여부와 무관하게 판단 시점 기록",
                        reference_quote=_market_regime_usa_soxl_reference_quote(),
                    )
                    signal_delivery = dispatch_trade_event(
                        signal_event,
                        telegram_sender=(globals().get("send_telegram_message") if entry_telegram_needed else None),
                        sheet_writer=(globals().get("log_to_sheet_col") if entry_sheet_needed else None),
                        sheet_column=(globals().get("COL_DECI") if entry_sheet_needed else None),
                    )
                    if signal_delivery.get("telegram_sent"):
                        market_state["last_vertex_entry_alert_key"] = signal_setup_key
                        market_state["last_vertex_entry_alert_direction"] = signal_entry_direction
                    if signal_delivery.get("sheet_written"):
                        market_state["last_vertex_entry_sheet_key"] = signal_setup_key
                        market_state["last_vertex_entry_sheet_direction"] = signal_entry_direction
                    if signal_delivery.get("telegram_sent") or signal_delivery.get("sheet_written"):
                        _market_regime_state_save()
                    for delivery_error in signal_delivery.get("errors") or []:
                        if callable(file_logger):
                            file_logger(f"⚠️ [TRADE SIGNAL SHEET AUDIT] {delivery_error}")
                except Exception as exc:
                    if callable(file_logger):
                        file_logger(
                            f"⚠️ [TRADE SIGNAL SHEET AUDIT] BUY 기록 예외 "
                            f"| {type(exc).__name__}: {str(exc)[:160]}"
                        )

    is_new_vertex = bool(vertex.get("new_vertex"))
    is_bootstrap_vertex = bool(vertex.get("bootstrap"))
    file_logger = globals().get("log_to_file")
    if callable(file_logger) and (is_new_vertex or is_bootstrap_vertex):
        file_logger(format_strategy_snapshot(trade_signal))

    # Observer alert is independent of the trade event and order authorization.
    structure_notifier = globals().get("_market_regime_notify_usa_vertex_detection")
    notice_delivered = not callable(structure_notifier)
    if callable(structure_notifier):
        notice_result = structure_notifier(signal, market_state)
        current_vertex_key = str(vertex.get("pivot_key") or "")
        notice_delivered = bool(
            notice_result
            or (
                current_vertex_key
                and str(market_state.get("last_vertex_notice_key") or "")
                    == current_vertex_key
            )
        )

    # On each process start, publish the saved direction once as soon as a
    # fresh SOXL completed-bar evaluation is available. This is informational:
    # it does not create a new pivot or authorize an order.
    config = globals().get("LIVE_CONFIG")
    startup_notice_sent = bool(
        config.get("_USA_VERTEX_STARTUP_NOTICE_SENT")
        if isinstance(config, dict) else False
    )
    if (is_bootstrap_vertex or is_new_vertex) and notice_delivered:
        if isinstance(config, dict):
            config["_USA_VERTEX_STARTUP_NOTICE_SENT"] = True
    elif (
        callable(structure_notifier)
        and not startup_notice_sent
        and not is_new_vertex
        and not is_bootstrap_vertex
    ):
        saved_snapshot = market_state.get("last_vertex_pivot_snapshot")
        if (
            isinstance(saved_snapshot, dict)
            and str(saved_snapshot.get("algorithm") or "") == "VERTEX_DETECTION_V3"
            and str(saved_snapshot.get("symbol") or "").upper() == "SOXL"
            and str(saved_snapshot.get("direction") or "").upper()
                in {"BULLISH", "BEARISH"}
            and (
                isinstance(saved_snapshot.get("high"), dict)
                or isinstance(saved_snapshot.get("low"), dict)
            )
        ):
            restored_signal = dict(signal)
            restored_vertex = dict(vertex)
            restored_high = (
                dict(saved_snapshot["high"])
                if isinstance(saved_snapshot.get("high"), dict) else None
            )
            restored_low = (
                dict(saved_snapshot["low"])
                if isinstance(saved_snapshot.get("low"), dict) else None
            )
            restored_vertex.update({
                "new_vertex": False,
                "bootstrap": False,
                "direction_changed": False,
                "entry_direction": "",
                "previous_pivot_high": restored_high,
                "latest_pivot_high": restored_high,
                "previous_pivot_low": restored_low,
                "latest_pivot_low": restored_low,
                "pivot_key": str(
                    saved_snapshot.get("structure_key")
                    or trade_signal.get("source_key") or ""
                ),
            })
            restored_signal["market_direction"] = str(
                saved_snapshot.get("direction")
            ).upper()
            restored_signal["vertex"] = restored_vertex
            restored_signal["trade_signal"] = trade_signal
            if structure_notifier(
                restored_signal, market_state, startup_restore=True
            ):
                if isinstance(config, dict):
                    config["_USA_VERTEX_STARTUP_NOTICE_SENT"] = True

    def persist_vertex_baseline():
        latest_vertex_high = vertex.get("latest_pivot_high")
        latest_vertex_low = vertex.get("latest_pivot_low")
        if not isinstance(latest_vertex_high, dict) and not isinstance(latest_vertex_low, dict):
            return
        market_state["last_vertex_pivot_snapshot"] = {
            "algorithm": "VERTEX_DETECTION_V3",
            "symbol": "SOXL",
            "version": 4,
            "timeframe": "1M_4L_3R",
            "direction": str(signal.get("market_direction") or "WAIT").upper(),
            "pattern": "VERTEX",
            "high": dict(latest_vertex_high) if isinstance(latest_vertex_high, dict) else None,
            "low": dict(latest_vertex_low) if isinstance(latest_vertex_low, dict) else None,
            "cycle_key": str(signal.get("cycle_key") or ""),
            "pivot_highs": [
                dict(item) for item in list(vertex.get("pivot_highs") or [])
                if isinstance(item, dict)
            ][-2000:],
            "pivot_lows": [
                dict(item) for item in list(vertex.get("pivot_lows") or [])
                if isinstance(item, dict)
            ][-2000:],
            "structure_key": str(vertex.get("pivot_key") or ""),
            "source_key": str(trade_signal.get("source_key") or ""),
            "confirmed_at": _as_kst_datetime(now_kst).isoformat(timespec="seconds"),
        }
        market_state["last_vertex_direction"] = str(
            signal.get("market_direction") or ""
        ).upper()
        market_state["last_vertex_notice_key"] = str(
            vertex.get("pivot_key") or ""
        )
        _market_regime_state_save()

    # A bootstrap or same-direction new vertex advances only the comparison
    # baseline. It must never create a second BUY in an unchanged direction.
    if is_bootstrap_vertex:
        persist_vertex_baseline()
    elif (
        is_new_vertex
        and not bool(vertex.get("direction_changed"))
        and not str(vertex.get("entry_direction") or "").upper()
        and notice_delivered
    ):
        persist_vertex_baseline()

    if str(trade_signal.get("status") or "").upper() != "READY":
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["vertex_entry_candidate_direction"] = ""
        market_state["vertex_entry_candidate_count"] = 0
        market_state["vertex_entry_candidate_key"] = ""
        _market_regime_state_save()
        return False

    fast_state = _decision_engine_trade_state_load()
    if not isinstance(fast_state, dict) or bool(fast_state.get("state_load_error")):
        _market_regime_state_save()
        return False
    if _decision_engine_reconcile_pending("USA", fast_state) == "WAIT":
        _market_regime_state_save()
        return False
    if isinstance((fast_state.get("pending_orders") or {}).get("USA"), dict):
        _market_regime_state_save()
        return False

    position = (fast_state.get("positions") or {}).get("USA")
    entry = trade_signal.get("entry") if isinstance(trade_signal.get("entry"), dict) else {}
    entry_direction = str(entry.get("direction") or "").upper().strip()
    entry_ticker = str(entry.get("ticker") or "").upper().strip()
    if entry_direction not in {"BULLISH", "BEARISH"}:
        entry_direction = ""
        entry_ticker = ""
    else:
        expected_ticker = _market_regime_direction_ticker("USA", entry_direction)
        if not entry_ticker or entry_ticker != expected_ticker:
            if callable(file_logger):
                file_logger(
                    f"⚠️ [USA TRADE ADAPTER] strategy ticker mismatch "
                    f"| direction={entry_direction} | expected={expected_ticker} | received={entry_ticker}"
                )
            entry_direction = ""
            entry_ticker = ""

    if not isinstance(position, dict) and entry_direction:
        adopter = globals().get("_daily_single_trade_adopt_opposite_account_holding")
        if callable(adopter):
            try:
                adopter("USA", fast_state, entry_direction, now_kst)
            except Exception as exc:
                if callable(file_logger):
                    file_logger(
                        f"⚠️ [USA SWING STRUCTURE] 기존 반대 잔고 인수 실패 "
                        f"| {type(exc).__name__}: {str(exc)[:120]}"
                    )
        fast_state = _decision_engine_trade_state_load()
        position = (fast_state.get("positions") or {}).get("USA")
        if not isinstance(position, dict):
            adopter = globals().get("_daily_single_trade_adopt_matching_account_holding")
            if callable(adopter):
                try:
                    adopter("USA", fast_state, entry_direction, now_kst)
                except Exception as exc:
                    if callable(file_logger):
                        file_logger(
                            f"⚠️ [USA SWING STRUCTURE] 기존 동일방향 잔고 인수 실패 "
                            f"| {type(exc).__name__}: {str(exc)[:120]}"
                        )
            fast_state = _decision_engine_trade_state_load()
            position = (fast_state.get("positions") or {}).get("USA")

    held_direction = _market_regime_position_direction(position)

    # AUTO ON startup reconciliation is a three-minute stability window only
    # for an account holding opposite to the current official direction. A
    # matching SOXL/SOXS holding is adopted and kept without a duplicate BUY.
    auto_reconcile_pending = LIVE_CONFIG.get("_AUTO_ON_POSITION_RECONCILE_PENDING")
    auto_target_direction = str(
        signal.get("market_direction") or vertex.get("direction") or entry_direction
    ).upper().strip()
    if (
        isinstance(auto_reconcile_pending, dict)
        and auto_reconcile_pending.get("USA")
        and auto_target_direction in {"BULLISH", "BEARISH"}
    ):
        if _market_regime_auto_on_mismatch_exit(
            "USA",
            auto_target_direction,
            {"status": "READY", "confidence": 100.0},
            now_kst,
            fast_state,
        ):
            _market_regime_state_save()
            return True

    # A confirmed direction reversal is a SELL action followed by a BUY action,
    # even in observation mode (AUTO OFF) when no strategy position exists.
    # Record the intended old-side SELL in TRADING only; AUTO/order gates remain
    # exclusively in the broker execution path.
    previous_direction = str(vertex.get("previous_direction") or "").upper().strip()
    if (
        not isinstance(position, dict)
        and bool(vertex.get("direction_changed"))
        and previous_direction in {"BULLISH", "BEARISH"}
        and entry_direction in {"BULLISH", "BEARISH"}
        and previous_direction != entry_direction
    ):
        switch_sell_key = (
            f"{entry.get('signal_key') or source_key}:SELL:"
            f"{previous_direction}:{entry_direction}"
        )
        if (
            str(market_state.get("last_vertex_unheld_sell_sheet_key") or "") != switch_sell_key
            or str(market_state.get("last_vertex_unheld_sell_telegram_key") or "") != switch_sell_key
        ):
            sell_ticker = _market_regime_direction_ticker("USA", previous_direction)
            sell_event = make_trade_event(
                trade_signal,
                action="SELL",
                ticker=sell_ticker,
                direction=entry_direction,
                held_direction=previous_direction,
                next_direction=entry_direction,
                reason_code="VERTEX_DIRECTION_SWITCH_SELL",
                reason=(
                    f"공식 방향 전환 {previous_direction} → {entry_direction}; "
                    "AUTO OFF 또는 보유수량 없음과 무관한 매도 동작 기록"
                ),
                signal_key=switch_sell_key,
                confirmation="방향 전환의 기존 방향 ETF 매도 동작 — 실제 주문 여부와 별개로 기록",
                reference_quote=_market_regime_usa_soxl_reference_quote(),
            )
            sell_delivery = dispatch_trade_event(
                sell_event,
                telegram_sender=(globals().get("send_telegram_message") if str(market_state.get("last_vertex_unheld_sell_telegram_key") or "") != switch_sell_key else None),
                sheet_writer=(globals().get("log_to_sheet_col") if str(market_state.get("last_vertex_unheld_sell_sheet_key") or "") != switch_sell_key else None),
                sheet_column=(globals().get("COL_DECI") if str(market_state.get("last_vertex_unheld_sell_sheet_key") or "") != switch_sell_key else None),
            )
            if sell_delivery.get("telegram_sent"):
                market_state["last_vertex_unheld_sell_telegram_key"] = switch_sell_key
            if sell_delivery.get("sheet_written"):
                market_state["last_vertex_unheld_sell_sheet_key"] = switch_sell_key
            if sell_delivery.get("telegram_sent") or sell_delivery.get("sheet_written"):
                _market_regime_state_save()
            for delivery_error in sell_delivery.get("errors") or []:
                if callable(file_logger):
                    file_logger(f"⚠️ [TRADE ACTION SHEET] {delivery_error}")

    if isinstance(position, dict):
        exit_by_direction = trade_signal.get("exit_by_direction") or {}
        exit_spec = exit_by_direction.get(held_direction)
        exit_spec = dict(exit_spec) if isinstance(exit_spec, dict) else {}
        market_state.pop("vertex_pivot_exit_latch", None)
        # A restored direction or a same-direction first-entry candidate is
        # not a reversal. Liquidate an existing opposite-side position only
        # after a newly confirmed directional pivot changes the official direction.
        direction_reversal = _market_regime_usa_vertex_is_direction_reversal(vertex)
        should_exit = bool(
            direction_reversal
            and (
                exit_spec.get("triggered")
                or (
                    entry_direction
                    and held_direction in {"BULLISH", "BEARISH"}
                    and entry_direction != held_direction
                )
            )
        )
        if not should_exit:
            # Cancel only an obsolete Vertex reversal request when the real held
            # ticker already matches the official direction. Never clear risk,
            # stop-loss, or unrelated strategy exits.
            official_direction = str(signal.get("market_direction") or "").upper().strip()
            held_ticker = str(position.get("ticker") or "").upper().strip()
            expected_held_ticker = _market_regime_direction_ticker("USA", official_direction)
            stale_exit_reason = str(position.get("exit_reason") or "")
            if (
                official_direction in {"BULLISH", "BEARISH"}
                and held_ticker
                and held_ticker == expected_held_ticker
                and bool(position.get("exit_requested"))
                and stale_exit_reason.startswith("USA_VERTEX_DETECTION:")
            ):
                position["exit_requested"] = False
                position["exit_reason"] = ""
                position.pop("exit_source", None)
                fast_state.setdefault("positions", {})["USA"] = position
                _decision_engine_trade_state_save()
                market_state["vertex_exit_requested_reason"] = ""
                market_state["pending_flip_direction"] = ""
                market_state["pending_flip_reason"] = ""
                if callable(file_logger):
                    file_logger(
                        "🛡️ [USA VERTEX EXIT CANCELLED] 실제 보유 종목과 공식 방향 일치 "
                        f"| ticker={held_ticker} | direction={official_direction} "
                        f"| stale_reason={stale_exit_reason}"
                    )
            # If the account already holds the newly confirmed target side,
            # adopt that fact as completed execution and advance the baseline.
            if (
                entry_direction in {"BULLISH", "BEARISH"}
                and held_direction == entry_direction
                and is_new_vertex
                and notice_delivered
            ):
                market_state["last_vertex_entry_direction"] = entry_direction
                persist_vertex_baseline()
            market_state["vertex_entry_candidate_direction"] = ""
            market_state["vertex_entry_candidate_count"] = 0
            market_state["vertex_entry_candidate_key"] = ""
            _market_regime_state_save()
            return False

        exit_code = str(exit_spec.get("reason_code") or "STRUCTURE_EXIT")
        exit_detail = str(exit_spec.get("reason") or "전략이 보유 방향의 청산 조건을 확인")
        event_direction = str(
            exit_spec.get("signal_direction") or entry_direction or held_direction
        ).upper().strip()
        if entry_direction and entry_direction != held_direction:
            exit_code = "OPPOSITE_ENTRY_SIGNAL"
            exit_detail = str(entry.get("reason") or f"반대 방향 {entry_direction} 진입 신호 확인")
            event_direction = entry_direction
        exit_event_key = str(
            exit_spec.get("signal_key")
            or entry.get("signal_key")
            or source_key
        )
        reason = f"USA_VERTEX_DETECTION:{exit_code}:{exit_event_key}"
        previous_reason = str(market_state.get("vertex_exit_requested_reason") or "")
        exit_sheet_key = (
            f"{exit_event_key}:SELL:{held_direction}:{event_direction}:{exit_code}"
        )
        exit_sheet_written = (
            str(market_state.get("last_vertex_exit_sheet_key") or "") == exit_sheet_key
            or (
                event_direction != held_direction
                and (
                    str(market_state.get("last_vertex_unheld_sell_sheet_key") or "")
                        == f"{exit_event_key}:SELL:{held_direction}:{event_direction}"
                    or str(market_state.get("last_vertex_unheld_sell_sheet_direction") or "").upper()
                        == event_direction
                )
            )
        )
        reversal_sell_telegram_key = (f"{exit_event_key}:SELL:{held_direction}:{event_direction}" if event_direction != held_direction else "")
        exit_telegram_sent = bool(
            reversal_sell_telegram_key
            and (
                str(market_state.get("last_vertex_unheld_sell_telegram_key") or "") == reversal_sell_telegram_key
                or str(market_state.get("last_vertex_unheld_sell_telegram_direction") or "").upper()
                    == event_direction
            )
        )
        if previous_reason != reason:
            market_state["vertex_exit_requested_reason"] = reason
            if entry_direction and entry_direction != held_direction:
                market_state["pending_flip_direction"] = entry_direction
                market_state["pending_flip_reason"] = reason
            else:
                market_state["pending_flip_direction"] = ""
                market_state["pending_flip_reason"] = ""
            _market_regime_state_save()
        # Preserve the order path regardless of sheet status. If the SELL alert
        # was already sent but its sheet row was not queued, retry sheet-only.
        if previous_reason != reason or not exit_sheet_written or (event_direction != held_direction and not exit_telegram_sent):
            ticker = str(position.get("ticker") or "").upper().strip()
            event = make_trade_event(
                trade_signal,
                action="SELL",
                ticker=ticker or "USA_POSITION",
                direction=event_direction,
                held_direction=held_direction,
                next_direction=entry_direction if entry_direction != held_direction else "",
                reason_code=exit_code,
                reason=exit_detail,
                signal_key=exit_event_key,
                confirmation=(
                    "새 정피봇 저점 0.30% 이상 하락 확정 — SOXL 매도 후 SOXS 순방향 전환"
                    if event_direction == "BEARISH"
                    else "새 역피봇 고점 0.30% 이상 상승 확정 — SOXS 매도 후 SOXL 순방향 전환"
                ),
                reference_quote=_market_regime_usa_soxl_reference_quote(),
            )
            delivery = dispatch_trade_event(
                event,
                telegram_sender=(globals().get("send_telegram_message") if not exit_telegram_sent else None),
                sheet_writer=(
                    globals().get("log_to_sheet_col")
                    if not exit_sheet_written else None
                ),
                sheet_column=(
                    globals().get("COL_DECI")
                    if not exit_sheet_written else None
                ),
            )
            if delivery.get("telegram_sent") and reversal_sell_telegram_key:
                market_state["last_vertex_unheld_sell_telegram_key"] = reversal_sell_telegram_key
                market_state["last_vertex_unheld_sell_telegram_direction"] = event_direction
            if delivery.get("sheet_written"):
                market_state["last_vertex_exit_sheet_key"] = exit_sheet_key
                if reversal_sell_telegram_key:
                    market_state["last_vertex_unheld_sell_sheet_direction"] = event_direction
                    market_state["last_vertex_unheld_sell_sheet_key"] = reversal_sell_telegram_key
            if delivery.get("telegram_sent") or delivery.get("sheet_written"):
                _market_regime_state_save()
            for delivery_error in delivery.get("errors") or []:
                if callable(file_logger):
                    file_logger(f"⚠️ [TRADE SIGNAL DELIVERY] {delivery_error}")
        _decision_engine_process_exit(
            "USA", str(position.get("ticker") or "").upper().strip(),
            reason, now_kst,
        )
        # Do not advance the pivot baseline on the SELL leg of a reversal.
        # The same pivot remains the active signal until SELL -> verified flat
        # -> target-side BUY is accepted or a matching position is adopted.
        _market_regime_state_save()
        return True

    if not entry_direction:
        auto_flip_direction = str(
            market_state.get("pending_flip_direction") or ""
        ).upper().strip()
        auto_flip_reason = str(
            market_state.get("pending_flip_reason") or ""
        ).strip()
        official_direction = str(signal.get("market_direction") or "").upper().strip()
        if (
            auto_flip_reason == "AUTO_ON_ACCOUNT_DIRECTION_RECONCILE"
            and auto_flip_direction in {"BULLISH", "BEARISH"}
            and official_direction in {"BULLISH", "BEARISH"}
            and auto_flip_direction != official_direction
        ):
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            _market_regime_state_save()
        if (
            auto_flip_reason == "AUTO_ON_ACCOUNT_DIRECTION_RECONCILE"
            and auto_flip_direction in {"BULLISH", "BEARISH"}
            and official_direction not in {"BULLISH", "BEARISH"}
        ):
            # Keep the explicit startup switch while fresh official direction
            # bars are temporarily unavailable; never buy from DATA_WAIT.
            market_state["vertex_entry_candidate_direction"] = ""
            market_state["vertex_entry_candidate_count"] = 0
            market_state["vertex_entry_candidate_key"] = ""
            _market_regime_state_save()
            return False
        if (
            auto_flip_reason == "AUTO_ON_ACCOUNT_DIRECTION_RECONCILE"
            and auto_flip_direction in {"BULLISH", "BEARISH"}
            and auto_flip_direction == official_direction
        ):
            # The startup grace expired, the old ETF is verified flat, and no
            # fresh entry pivot is required to finish this explicit account switch.
            auto_flip_result = {
                "market": "USA",
                "direction": auto_flip_direction,
                "status": "READY",
                "score": 20.0 if auto_flip_direction == "BULLISH" else -20.0,
                "confidence": 100.0,
                "data_key": source_key,
                "bar_key": source_key,
                "evaluated": True,
                "duplicate_bar": False,
                "reason": (
                    "AUTO ON 계좌 방향 대조 완료 — 반대 ETF 매도 후 "
                    "KIS 잔고 0주 확인, 목표 ETF 진입"
                ),
                "structure_confirmed": True,
            }
            _market_regime_apply_direction(
                "USA", auto_flip_result, now_kst=now_kst
            )
            refreshed_market_state = _market_regime_market_state(
                "USA", session_date
            ) or {}
            refreshed_trade_state = _decision_engine_trade_state_load()
            refreshed_position = (
                (refreshed_trade_state.get("positions") or {}).get("USA")
                if isinstance(refreshed_trade_state, dict) else None
            )
            refreshed_pending = (
                (refreshed_trade_state.get("pending_orders") or {}).get("USA")
                if isinstance(refreshed_trade_state, dict) else None
            )
            target_accepted = bool(
                str(refreshed_market_state.get("last_trade_direction") or "").upper()
                    == auto_flip_direction
                or _market_regime_position_direction(refreshed_position)
                    == auto_flip_direction
                or isinstance(refreshed_pending, dict)
            )
            if target_accepted:
                refreshed_market_state["last_vertex_entry_direction"] = auto_flip_direction
                refreshed_market_state["pending_flip_direction"] = ""
                refreshed_market_state["pending_flip_reason"] = ""
                persist_vertex_baseline()
            _market_regime_state_save()
            return bool(target_accepted)

        market_state["vertex_entry_candidate_direction"] = ""
        market_state["vertex_entry_candidate_count"] = 0
        market_state["vertex_entry_candidate_key"] = ""
        _market_regime_state_save()
        return False

    trade_result = {
        "market": "USA",
        "direction": entry_direction,
        "status": "READY",
        "score": 20.0 if entry_direction == "BULLISH" else -20.0,
        "confidence": 100.0,
        "data_key": source_key,
        "bar_key": source_key,
        "evaluated": True,
        "duplicate_bar": False,
        "reason": str(entry.get("reason") or trade_signal.get("reason") or "Vertex Detection 방향 전환 신호"),
        "structure_confirmed": True,
    }
    before_direction = str(market_state.get("candidate_direction") or "")
    before_count = _safe_float(market_state.get("candidate_count"), 0.0)
    _market_regime_apply_direction("USA", trade_result, now_kst=now_kst)

    refreshed_state = _market_regime_market_state("USA", session_date) or {}
    confirmed = bool(
        trade_result.get("structure_confirmed")
        or (before_direction == entry_direction and before_count >= 1.0)
        or str(refreshed_state.get("last_trade_direction") or "").upper() == entry_direction
        or str(refreshed_state.get("pending_initial_direction") or "").upper() == entry_direction
        or str(refreshed_state.get("pending_flip_direction") or "").upper() == entry_direction
    )
    setup_key = str(entry.get("signal_key") or source_key)
    last_cycle_entry_direction = str(
        refreshed_state.get("last_vertex_entry_direction") or ""
    ).upper().strip()
    if confirmed and last_cycle_entry_direction == entry_direction:
        if callable(file_logger):
            file_logger(
                f"⏭️ [USA VERTEX CYCLE GUARD] 동일 방향 사이클의 최초 매수/진입은 이미 처리됨 "
                f"| direction={entry_direction} | setup={setup_key} "
                "| 추가 진입 신호 차단"
            )
        if is_new_vertex and notice_delivered:
            persist_vertex_baseline()
        return True
    if confirmed and last_cycle_entry_direction != entry_direction:
        # Emit one BUY event for this newly confirmed pivot pair. Mark the
        # directional cycle as traded only after the order is accepted/pending;
        # AUTO OFF and temporary order gates can therefore retry on later ticks.
        signal_already_sent = (
            str(refreshed_state.get("last_vertex_entry_alert_key") or "") == setup_key
        )
        if str(refreshed_state.get("last_trade_direction") or "").upper() == entry_direction:
            refreshed_state["last_vertex_entry_direction"] = entry_direction
        sheet_already_written = (
            str(refreshed_state.get("last_vertex_entry_sheet_key") or "") == setup_key
        )
        # Telegram and worksheet delivery are independent. If the Telegram
        # event was already sent but the sheet queue failed, retry sheet-only.
        if not signal_already_sent or not sheet_already_written:
            ticker = entry_ticker or _market_regime_direction_ticker("USA", entry_direction)
            pattern = (
                "새 역피봇 고점 상승"
                if entry_direction == "BULLISH"
                else "새 정피봇 저점 하락"
                if vertex.get("trigger_type") == "LOWER_STANDARD_PIVOT_LOW"
                else "초기 방향 기준점 설정"
            )
            event = make_trade_event(
                trade_signal,
                action="BUY",
                ticker=ticker,
                direction=entry_direction,
                reason_code=str(entry.get("reason_code") or "VERTEX_DETECTION_ENTRY"),
                reason=str(entry.get("reason") or trade_signal.get("reason") or ""),
                signal_key=setup_key,
                confirmation=f"새 {pattern} 확정 — 순방향 매매 신호",
                reference_quote=_market_regime_usa_soxl_reference_quote(),
            )
            delivery = dispatch_trade_event(
                event,
                telegram_sender=(
                    globals().get("send_telegram_message")
                    if not signal_already_sent else None
                ),
                sheet_writer=(
                    globals().get("log_to_sheet_col")
                    if not sheet_already_written else None
                ),
                sheet_column=(
                    globals().get("COL_DECI")
                    if not sheet_already_written else None
                ),
            )
            if delivery.get("telegram_sent"):
                refreshed_state["last_vertex_entry_alert_key"] = setup_key
            if delivery.get("sheet_written"):
                refreshed_state["last_vertex_entry_sheet_key"] = setup_key
            if delivery.get("telegram_sent") or delivery.get("sheet_written"):
                _market_regime_state_save()
            for delivery_error in delivery.get("errors") or []:
                if callable(file_logger):
                    file_logger(f"⚠️ [TRADE SIGNAL DELIVERY] {delivery_error}")
    if (
        is_new_vertex
        and entry_direction in {"BULLISH", "BEARISH"}
        and notice_delivered
    ):
        latest_market_state = _market_regime_market_state("USA", session_date) or {}
        latest_trade_state = _decision_engine_trade_state_load()
        latest_position = (
            (latest_trade_state.get("positions") or {}).get("USA")
            if isinstance(latest_trade_state, dict) else None
        )
        latest_pending_order = (
            (latest_trade_state.get("pending_orders") or {}).get("USA")
            if isinstance(latest_trade_state, dict) else None
        )
        target_side_accepted = bool(
            str(latest_market_state.get("last_trade_direction") or "").upper()
                == entry_direction
            or _market_regime_position_direction(latest_position) == entry_direction
            or isinstance(latest_pending_order, dict)
        )
        if target_side_accepted:
            latest_market_state["last_vertex_entry_direction"] = entry_direction
            market_state["last_vertex_entry_direction"] = entry_direction
            persist_vertex_baseline()
    return bool(confirmed)




def _market_regime_kor_vertex_reset_for_process_start(market_state, process_start_ts=None):
    """Rebuild KOR side-engine state only from completed bars fetched after restart."""
    if not isinstance(market_state, dict):
        return 0.0
    started_at = _safe_float(process_start_ts, 0.0)
    if started_at <= 0.0:
        return 0.0
    fresh_bar_start = float((int(started_at // 60) + 1) * 60)
    saved_start = _safe_float(market_state.get("kor_vertex_process_start_timestamp"), 0.0)
    if saved_start > 0.0 and abs(saved_start - started_at) < 0.5:
        return _safe_float(market_state.get("kor_vertex_fresh_bar_start_timestamp"), fresh_bar_start)

    coordinator = market_state.get("kor_vertex_coordinator_state")
    if not isinstance(coordinator, dict):
        legacy = market_state.get("last_vertex_pivot_snapshot")
        legacy_direction = str((legacy.get("direction") or "") if isinstance(legacy, dict) else "").upper().strip()
        market_state["kor_vertex_coordinator_state"] = default_usa_vertex_coordinator_state(legacy_direction)
    reset_keys = (
        "last_vertex_pivot_snapshot", "last_vertex_direction", "last_vertex_notice_key",
        "last_vertex_detected_log_key", "last_vertex_entry_direction",
        "last_vertex_entry_alert_key", "last_vertex_entry_alert_direction",
        "last_vertex_entry_sheet_key", "last_vertex_entry_sheet_direction",
        "last_vertex_unheld_sell_telegram_key", "last_vertex_unheld_sell_sheet_key",
        "last_vertex_unheld_sell_telegram_direction", "last_vertex_unheld_sell_sheet_direction",
        "kor_vertex_bullish_state", "kor_vertex_bearish_state",
        "last_confirmed_direction", "last_confirmed_status", "last_confirmed_score",
        "last_confirmed_confidence", "last_confirmed_at",
        "last_confirmed_direction_source", "last_confirmed_source_key",
        "last_direction", "last_notified_direction", "last_notified_status",
        "last_source_key", "last_strategy_source_key", "last_eval_key",
        "candidate_direction", "candidate_count",
    )
    for key in reset_keys:
        market_state.pop(key, None)
    for key in tuple(market_state):
        if key.startswith("last_vertex_"):
            market_state.pop(key, None)
    market_state["last_direction"] = "WAIT"
    market_state["last_notified_direction"] = ""
    market_state["last_notified_status"] = ""
    market_state["kor_vertex_process_start_timestamp"] = started_at
    market_state["kor_vertex_fresh_bar_start_timestamp"] = fresh_bar_start
    logger = globals().get("log_to_file")
    if callable(logger):
        logger(
            "🧹 [KOR VERTEX RESTART RESET] 이전 피봇/엔진 상태 초기화 "
            f"| fresh_1m_bar_from={int(fresh_bar_start)} "
            "| 방향 교대 코디네이터·실제 계좌/주문/위험 상태는 보존"
        )
    saver = globals().get("_market_regime_state_save")
    if callable(saver):
        saver()
    return fresh_bar_start


def _market_regime_kor_vertex_detection_snapshot(snapshot, now_kst=None):
    """Evaluate KODEX 200 completed 1m bars with the same V3 split engines as USA."""
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    cycle_key = now_kst.strftime("%Y%m%d")
    market_state = _market_regime_market_state("KOR", cycle_key)
    state_unavailable = not isinstance(market_state, dict)
    if state_unavailable:
        market_state = {}
    fresh_bar_start_ts = (
        0.0 if state_unavailable else
        _market_regime_kor_vertex_reset_for_process_start(
            market_state, globals().get("KOR_VERTEX_PROCESS_START_TS")
        )
    )
    coordinator_state = market_state.get("kor_vertex_coordinator_state")
    if not isinstance(coordinator_state, dict):
        snapshot_saved = market_state.get("last_vertex_pivot_snapshot")
        saved_direction = str((snapshot_saved.get("direction") or "") if isinstance(snapshot_saved, dict) else "").upper().strip()
        coordinator_state = default_usa_vertex_coordinator_state(saved_direction)
        market_state["kor_vertex_coordinator_state"] = coordinator_state
    previous_direction = str(coordinator_state.get("last_emitted_direction") or "").upper().strip()
    if previous_direction not in {"BULLISH", "BEARISH"}:
        previous_direction = ""
    saved_snapshot = market_state.get("last_vertex_pivot_snapshot")
    saved_snapshot = saved_snapshot if (
        isinstance(saved_snapshot, dict)
        and str(saved_snapshot.get("algorithm") or "") == "VERTEX_DETECTION_V3"
        and str(saved_snapshot.get("symbol") or "").upper() == "069500"
        and str(saved_snapshot.get("timeframe") or "") == "1M_4L_3R"
        and str(saved_snapshot.get("cycle_key") or "") == cycle_key
    ) else {}
    bullish_state = market_state.get("kor_vertex_bullish_state")
    if not isinstance(bullish_state, dict) or str(bullish_state.get("cycle_key") or "") != cycle_key:
        bullish_state = {}
    bearish_state = market_state.get("kor_vertex_bearish_state")
    if not isinstance(bearish_state, dict) or str(bearish_state.get("cycle_key") or "") != cycle_key:
        bearish_state = {}
    previous_high = bullish_state.get("last_inverse_pivot_high") if isinstance(bullish_state, dict) else None
    previous_low = bearish_state.get("last_standard_pivot_low") if isinstance(bearish_state, dict) else None

    def _wait(reason, source_key="", diagnostics=None):
        diagnostics = diagnostics if isinstance(diagnostics, dict) else {}
        keepalive = globals().get("log_event_keepalive")
        if callable(keepalive):
            keepalive(
                "KOR_VERTEX_069500_DATA_WAIT",
                "⏳ [KOR] [KODEX 200 VERTEX DATA WAIT] " + str(reason) + " | "
                + " ".join(f"{key}={value}" for key, value in diagnostics.items()),
                interval_sec=60,
            )
        vertex = {
            "algorithm": "VERTEX_DETECTION_V3", "symbol": "069500",
            "timeframe": "1M_4L_3R", "ready": False, "direction": "WAIT",
            "previous_direction": previous_direction or "WAIT",
            "last_confirmed_direction": previous_direction or "WAIT",
            "data_status": "DATA_WAIT", "new_vertex": False,
            "direction_changed": False, "bootstrap": False, "entry_direction": "",
            "previous_pivot_high": dict(previous_high) if isinstance(previous_high, dict) else None,
            "latest_pivot_high": dict(previous_high) if isinstance(previous_high, dict) else None,
            "previous_pivot_low": dict(previous_low) if isinstance(previous_low, dict) else None,
            "latest_pivot_low": dict(previous_low) if isinstance(previous_low, dict) else None,
            "reason": str(reason),
            "diagnostic": f"VERTEX_DETECTION_V3 | KOR DATA_WAIT | last={previous_direction or 'WAIT'} | {reason}",
        }
        trade_signal = make_strategy_signal(
            market="KOR", strategy_id=USA_VERTEX_DETECTION_STRATEGY_ID,
            source_key=source_key, status="WAIT", reason=str(reason),
            evidence={"summary": str(reason), "observations": [{"symbol": "069500", "structure": "VERTEX_V3_DATA_WAIT"}], "confirmation": vertex["diagnostic"]},
        )
        return {
            "ready": False, "market_direction": "WAIT",
            "last_confirmed_direction": previous_direction or "WAIT",
            "data_status": "DATA_WAIT", "market_direction_reason": str(reason),
            "entry_direction": "", "source_key": source_key,
            "symbol": "069500", "session": "REGULAR", "cycle_key": cycle_key,
            "completed_1m_bar_count": diagnostics.get("one_minute_count", 0),
            "completed_1m_bar_timestamp": diagnostics.get("latest_1m_timestamp"),
            "reference_price": None, "vertex": vertex, "reason": str(reason),
            "trade_signal": trade_signal,
        }

    if state_unavailable:
        return _wait("Vertex 상태 파일 확인 불가 — 방향 및 신규 신호 판정 보류")
    is_trading_day_fn = globals().get("is_trading_day")
    if callable(is_trading_day_fn):
        try:
            open_day, holiday_reason = is_trading_day("KOR", now_kst)
        except Exception:
            open_day, holiday_reason = False, "거래일 확인 실패"
    else:
        open_day, holiday_reason = now_kst.weekday() < 5, "주말"
    is_regular = bool(open_day and (now_kst.hour, now_kst.minute) >= (9, 0) and (now_kst.hour, now_kst.minute) < (15, 30))
    if not is_regular:
        return _wait(f"국내 정규장 감시시간 아님 ({holiday_reason})")
    bar_reader = globals().get("_symbol_market_db_get_bars")
    if not callable(bar_reader):
        return _wait("KODEX 200 SQLite 1분봉 조회기 미설치")
    try:
        bars = bar_reader(
            "069500", 1, max_bars=1200, now_ts=now_ts, cycle_key=cycle_key,
            source_exchange="KRX", source_session="REGULAR",
        )
    except Exception as exc:
        return _wait(f"KODEX 200 완료 1분봉 조회 오류 ({type(exc).__name__}: {str(exc)[:90]})")
    bars = bars if isinstance(bars, list) else []
    fetched_count = len(bars)
    bars = [item for item in bars if isinstance(item, dict) and _safe_float(item.get("timestamp"), 0.0) >= fresh_bar_start_ts]
    discarded = max(0, fetched_count - len(bars))
    if discarded:
        keepalive = globals().get("log_event_keepalive")
        if callable(keepalive):
            keepalive("KOR_VERTEX_PRESTART_BARS_DISCARDED", f"🧹 [KOR VERTEX] 재시작 전 069500 분봉 제외 | discarded={discarded} fresh={len(bars)}", interval_sec=60)
    count = len(bars)
    latest = bars[-1] if count else {}
    if count < 7:
        return _wait(
            f"KODEX 200 완료 1분봉 부족 ({count}/7) — 재시작 이후 새 봉 7개 필요",
            diagnostics={"one_minute_count": count, "latest_1m_timestamp": latest.get("timestamp")},
        )
    stamp = _safe_float(latest.get("timestamp"), 0.0)
    age = max(0.0, now_ts - (stamp + 60.0)) if stamp > 0 else 999999.0
    if stamp <= 0 or age > KOR_VERTEX_KODEX200_MAX_BAR_AGE_SEC:
        return _wait(
            f"KODEX 200 완료 1분봉 지연 ({age:.0f}s)",
            diagnostics={"one_minute_count": count, "latest_1m_timestamp": stamp, "latest_1m_age_sec": round(age, 1)},
        )
    price = _safe_float(latest.get("close"), 0.0)
    if price <= 0:
        return _wait("KODEX 200 완료 1분봉 종가 확인 불가")
    source_key = f"069500:KRX:1m:{int(stamp)}"
    live_config = globals().get("LIVE_CONFIG")
    live_config = live_config if isinstance(live_config, dict) else {}
    def _enabled(key):
        value = live_config.get(key, True)
        return value.strip().upper() in {"TRUE", "1", "Y", "YES", "ON"} if isinstance(value, str) else bool(value)
    signal = analyze_kor_vertex_detection(
        bars, kodex200_price=price, source_key=source_key,
        bullish_state=bullish_state, bearish_state=bearish_state,
        coordinator_state=coordinator_state,
        bullish_enabled=_enabled("KOR_VERTEX_BULLISH_ENABLED"),
        bearish_enabled=_enabled("KOR_VERTEX_BEARISH_ENABLED"),
        min_pivot_reversal_pct=_safe_float(live_config.get("VERTEX_REVERSAL_PERCENT"), 0.30),
    )
    bullish_result = signal.get("bullish_engine") or {}
    bearish_result = signal.get("bearish_engine") or {}
    coordinator_result = signal.get("coordinator") or {}
    next_bullish = bullish_result.get("state")
    next_bearish = bearish_result.get("state")
    next_coordinator = coordinator_result.get("state")
    if isinstance(next_bullish, dict):
        next_bullish = dict(next_bullish); next_bullish["cycle_key"] = cycle_key
        market_state["kor_vertex_bullish_state"] = next_bullish
    if isinstance(next_bearish, dict):
        next_bearish = dict(next_bearish); next_bearish["cycle_key"] = cycle_key
        market_state["kor_vertex_bearish_state"] = next_bearish
    if isinstance(next_coordinator, dict):
        market_state["kor_vertex_coordinator_state"] = dict(next_coordinator)
    vertex = signal.get("vertex") if isinstance(signal.get("vertex"), dict) else {}
    direction = str(signal.get("market_direction") or "WAIT").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
    vertex.update({
        "algorithm": "VERTEX_DETECTION_V3",
        "symbol": "069500",
        "direction_architecture": "INDEPENDENT_BULLISH_ENGINE__INDEPENDENT_BEARISH_ENGINE__COORDINATOR",
        "timeframe": "1M_4L_3R", "direction": direction,
        "last_confirmed_direction": direction if direction in {"BULLISH", "BEARISH"} else previous_direction or "WAIT",
        "completed_1m_bar_count": count, "completed_1m_bar_timestamp": stamp,
        "completed_1m_bar_age_sec": round(age, 1),
    })
    reason = str(signal.get("market_direction_reason") or signal.get("reason") or "KODEX 200 1분봉 피봇 확정 대기")
    signal.update({
        "ready": direction in {"BULLISH", "BEARISH"},
        "market_direction": direction,
        "last_confirmed_direction": vertex["last_confirmed_direction"],
        "market_direction_reason": reason, "entry_direction": str(signal.get("entry_direction") or ""),
        "source_key": source_key, "symbol": "069500", "session": "REGULAR",
        "cycle_key": cycle_key, "completed_1m_bar_count": count,
        "completed_1m_bar_timestamp": stamp, "completed_1m_bar_age_sec": round(age, 1),
        "reference_price": price, "vertex": vertex, "reason": reason,
        "trade_signal": signal.get("trade_signal"),
    })
    highs = [dict(item) for item in list(vertex.get("pivot_highs") or []) if isinstance(item, dict)][-2000:]
    lows = [dict(item) for item in list(vertex.get("pivot_lows") or []) if isinstance(item, dict)][-2000:]
    high = vertex.get("latest_pivot_high") or (highs[-1] if highs else None)
    low = vertex.get("latest_pivot_low") or (lows[-1] if lows else None)
    history = dict(saved_snapshot) if saved_snapshot else {}
    history.update({
        "algorithm": "VERTEX_DETECTION_V3", "symbol": "069500", "version": 1,
        "direction_architecture": "INDEPENDENT_BULLISH_ENGINE__INDEPENDENT_BEARISH_ENGINE__COORDINATOR",
        "timeframe": "1M_4L_3R", "cycle_key": cycle_key,
        "direction": direction if direction in {"BULLISH", "BEARISH"} else previous_direction or "",
        "high": dict(high) if isinstance(high, dict) else None, "pivot_highs": highs,
        "low": dict(low) if isinstance(low, dict) else None, "pivot_lows": lows,
        "structure_key": str(vertex.get("pivot_key") or ""), "source_key": source_key,
        "history_updated_at": now_kst.isoformat(timespec="seconds"),
    })
    market_state["last_vertex_pivot_snapshot"] = history
    market_state["last_vertex_direction"] = direction
    saver = globals().get("_market_regime_state_save")
    if callable(saver):
        saver()
    if bool(vertex.get("new_vertex")):
        pivot_key = str(vertex.get("pivot_key") or "")
        if pivot_key and pivot_key != str(market_state.get("last_vertex_detected_log_key") or ""):
            is_low = str(vertex.get("trigger_type") or "").upper() == "LOWER_STANDARD_PIVOT_LOW"
            old = vertex.get("previous_pivot_low") if is_low else vertex.get("previous_pivot_high")
            new = vertex.get("latest_pivot_low") if is_low else vertex.get("latest_pivot_high")
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    "🔎 [KOR] [VERTEX DETECTION V3] [NEW 1M PIVOT] "
                    f"| symbol=069500 | pivot={'STANDARD_LOW' if is_low else 'INVERSE_HIGH'} "
                    f"| direction={direction} | previous={_safe_float((old or {}).get('price'), 0.0):,.2f} "
                    f"| latest={_safe_float((new or {}).get('price'), 0.0):,.2f} "
                    f"| close={price:,.2f} | key={pivot_key} | {vertex.get('diagnostic') or ''}"
                )
            market_state["last_vertex_detected_log_key"] = pivot_key
            if callable(saver):
                saver()
    return signal


def _market_regime_apply_kor_vertex_detection(signal, now_kst=None):
    """Audit confirmed KOR V3 events and route positions through the shared safe order adapter."""
    now_kst = _as_kst_datetime(now_kst)
    signal = signal if isinstance(signal, dict) else {}
    if not _market_regime_mode_selected("KOR") or not _market_regime_engine_window_active("KOR", now_kst):
        return False
    market_state = _market_regime_market_state("KOR", now_kst.strftime("%Y%m%d"))
    if not isinstance(market_state, dict):
        return False
    trade_signal = signal.get("trade_signal")
    if not is_strategy_signal(trade_signal) or trade_signal.get("market") != "KOR" or trade_signal.get("strategy_id") != "VERTEX_DETECTION_V3":
        return False
    source_key = str(trade_signal.get("source_key") or signal.get("source_key") or "").strip()
    vertex = signal.get("vertex") if isinstance(signal.get("vertex"), dict) else {}
    entry = trade_signal.get("entry") if isinstance(trade_signal.get("entry"), dict) else {}
    entry_direction = str(entry.get("direction") or "").upper().strip()
    expected_ticker = _market_regime_direction_ticker("KOR", entry_direction) if entry_direction in {"BULLISH", "BEARISH"} else ""
    entry_ticker = str(entry.get("ticker") or "").upper().strip()
    if entry_direction and entry_ticker != expected_ticker:
        log_to_file(f"⚠️ [KOR VERTEX ADAPTER] ticker mismatch direction={entry_direction} expected={expected_ticker} received={entry_ticker}")
        entry_direction = ""
    is_new = bool(vertex.get("new_vertex")) and entry_direction in {"BULLISH", "BEARISH"} and bool(source_key)
    signal_key = str(entry.get("signal_key") or source_key).strip()
    reference_quote = {"symbol": "069500", "price": _safe_float(signal.get("reference_price"), 0.0), "currency": "KRW"}
    if is_new:
        # Record the old-side SELL first on a reversal, then the new-side BUY.
        previous_direction = str(vertex.get("previous_direction") or "").upper().strip()
        if bool(vertex.get("direction_changed")) and previous_direction in {"BULLISH", "BEARISH"} and previous_direction != entry_direction:
            sell_key = f"{signal_key}:SELL:{previous_direction}:{entry_direction}"
            if str(market_state.get("last_vertex_unheld_sell_key") or "") != sell_key:
                sell_event = make_trade_event(
                    trade_signal, action="SELL",
                    ticker=_market_regime_direction_ticker("KOR", previous_direction),
                    direction=entry_direction, held_direction=previous_direction,
                    next_direction=entry_direction, reason_code="VERTEX_DIRECTION_SWITCH_SELL",
                    reason=f"국장 V3 공식 방향 전환 {previous_direction} → {entry_direction}",
                    signal_key=sell_key, confirmation="방향 전환의 기존 ETF 매도 판단",
                    reference_quote=reference_quote,
                )
                delivery = dispatch_trade_event(
                    sell_event, telegram_sender=globals().get("send_telegram_message"),
                    sheet_writer=globals().get("log_to_sheet_col"), sheet_column=globals().get("COL_DECI"),
                )
                market_state["last_vertex_unheld_sell_key"] = sell_key
                for error in delivery.get("errors") or []:
                    log_to_file(f"⚠️ [KOR VERTEX TRADE AUDIT] SELL delivery: {error}")
        if str(market_state.get("last_vertex_entry_event_key") or "") != signal_key:
            buy_event = make_trade_event(
                trade_signal, action="BUY", ticker=entry_ticker, direction=entry_direction,
                reason_code=str(entry.get("reason_code") or "VERTEX_DETECTION_ENTRY"),
                reason=str(entry.get("reason") or trade_signal.get("reason") or ""),
                signal_key=signal_key, confirmation="국장 V3 확정 방향 진입 판단 — AUTO/주문 조건과 별도 기록",
                reference_quote=reference_quote,
            )
            delivery = dispatch_trade_event(
                buy_event, telegram_sender=globals().get("send_telegram_message"),
                sheet_writer=globals().get("log_to_sheet_col"), sheet_column=globals().get("COL_DECI"),
            )
            market_state["last_vertex_entry_event_key"] = signal_key
            for error in delivery.get("errors") or []:
                log_to_file(f"⚠️ [KOR VERTEX TRADE AUDIT] BUY delivery: {error}")
        if callable(globals().get("log_to_file")):
            log_to_file(format_strategy_snapshot(trade_signal))
        market_state["pending_flip_direction"] = entry_direction if bool(vertex.get("direction_changed")) else str(market_state.get("pending_flip_direction") or "")
        market_state["pending_flip_reason"] = str(entry.get("reason") or signal.get("reason") or "") if market_state.get("pending_flip_direction") else ""
        market_state["pending_flip_signal_key"] = signal_key if market_state.get("pending_flip_direction") else ""
        market_state["pending_initial_direction"] = entry_direction if not bool(vertex.get("direction_changed")) else ""
        _market_regime_state_save()

    if str(trade_signal.get("status") or "").upper() != "READY":
        return False
    # AUTO OFF continues to calculate and audit V3 signals, but never reconciles
    # broker orders, reads KIS positions, or requests an automatic exit/entry.
    if is_observation_mode():
        return False
    trade_state = _decision_engine_trade_state_load()
    if not isinstance(trade_state, dict) or bool(trade_state.get("state_load_error")):
        return False
    if _decision_engine_reconcile_pending("KOR", trade_state) == "WAIT":
        return False
    if isinstance((trade_state.get("pending_orders") or {}).get("KOR"), dict):
        return False
    position = (trade_state.get("positions") or {}).get("KOR")
    official_direction = str(signal.get("market_direction") or "").upper().strip()
    if isinstance(position, dict):
        held_direction = _market_regime_position_direction(position)
        if held_direction == official_direction:
            market_state["last_trade_direction"] = held_direction
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["pending_flip_signal_key"] = ""
            _market_regime_state_save()
            return True
        if official_direction in {"BULLISH", "BEARISH"} and held_direction in {"BULLISH", "BEARISH"}:
            market_state["pending_flip_direction"] = official_direction
            market_state["pending_flip_reason"] = str(signal.get("reason") or "KOR Vertex V3 reversal")
            market_state["pending_flip_signal_key"] = source_key
            _market_regime_state_save()
            ticker = str(position.get("ticker") or "").upper().strip()
            if ticker:
                _decision_engine_process_exit("KOR", ticker, f"KOR_VERTEX_DETECTION_V3_REVERSAL_TO_{official_direction}", now_kst)
            return False
        return False

    target_direction = str(market_state.get("pending_flip_direction") or market_state.get("pending_initial_direction") or "").upper().strip()
    target_key = str(market_state.get("pending_flip_signal_key") or source_key or "").strip()
    if target_direction not in {"BULLISH", "BEARISH"} or not target_key:
        if is_new:
            target_direction = entry_direction
            target_key = signal_key
        else:
            return False
    if str(market_state.get("last_trade_direction") or "").upper().strip() == target_direction:
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        market_state["pending_flip_signal_key"] = ""
        market_state["pending_initial_direction"] = ""
        _market_regime_state_save()
        return False
    reason = str(market_state.get("pending_flip_reason") or entry.get("reason") or signal.get("reason") or "KOR Vertex Detection V3 confirmed pivot")
    submitted = _market_regime_try_buy("KOR", target_direction, reason, now_kst, market_state, target_key)
    if submitted:
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        market_state["pending_flip_signal_key"] = ""
        market_state["pending_initial_direction"] = ""
        _market_regime_state_save()
    return bool(submitted)


def _market_regime_kor_tick(now_kst=None, force_fetch=False, allow_fetch=True):
    """Run KOR KODEX 200 1m Vertex Detection V3 during the KRX cash session."""
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_mode_selected("KOR"):
        return None
    is_trading_day_fn = globals().get("is_trading_day")
    if callable(is_trading_day_fn):
        try:
            open_day, reason = is_trading_day_fn("KOR", now_kst)
        except Exception:
            open_day, reason = False, "거래일 확인 실패"
    else:
        open_day, reason = now_kst.weekday() < 5, "주말"
    is_regular = bool(open_day and (now_kst.hour, now_kst.minute) >= (9, 0) and (now_kst.hour, now_kst.minute) < (15, 30))
    if not is_regular:
        result = {"market": "KOR", "direction": "WAIT", "status": "OUTSIDE_SESSION", "reason": f"국장 정규장 감시시간 아님 ({reason})", "evaluated": False}
        return result
    started = time.perf_counter()
    fetcher = globals().get("_market_regime_fetch_kor_snapshot")
    if not callable(fetcher):
        snapshot = {}
    else:
        snapshot = fetcher(force=force_fetch, allow_fetch=allow_fetch, now_ts=now_kst.timestamp())
    snapshot = dict(snapshot) if isinstance(snapshot, dict) else {}
    vertex_signal = _market_regime_kor_vertex_detection_snapshot(snapshot, now_kst=now_kst)
    result = _market_regime_usa_vertex_direction_result({"vertex_detection": vertex_signal})
    result["market"] = "KOR"
    _market_regime_publish_status("KOR", result, now_kst=now_kst)
    _market_regime_apply_kor_vertex_detection(vertex_signal, now_kst=now_kst)
    log_to_file(
        f"⏱️ [KOR VERTEX V3] {now_kst:%Y-%m-%d %H:%M:%S} KST "
        f"| total={time.perf_counter() - started:.2f}s | status={result.get('status')} "
        f"| direction={result.get('direction')} "
        f"| 069500_1m={vertex_signal.get('completed_1m_bar_count', 'N/A')}"
    )
    return result


def kor_market_regime_thread():
    """Monitor KOR V3 every completed minute; order windows remain separately gated."""
    log_to_file(
        "🇰🇷 [KOR VERTEX DETECTION V3] 시작 "
        "| 069500 KRX 완료 1분봉만 사용 | 역피봇 고점 상승=BULLISH / 정피봇 저점 하락=BEARISH "
        "| 4L/3R, 반전 0.30%, 피봇 간격 5분, 방향 교대 코디네이터 "
        "| BULLISH=069500 매수 / BEARISH=114800 매수 "
        "| AUTO·국장 주문시간·계좌·미체결·위험관리 게이트 유지"
    )
    last_minute_key = ""
    last_window_active = None
    while True:
        try:
            now_kst = _as_kst_datetime()
            is_trading_day_fn = globals().get("is_trading_day")
            if callable(is_trading_day_fn):
                try:
                    open_day, _ = is_trading_day_fn("KOR", now_kst)
                except Exception:
                    open_day = False
            else:
                open_day = now_kst.weekday() < 5
            active = bool(open_day and (now_kst.hour, now_kst.minute) >= (9, 0) and (now_kst.hour, now_kst.minute) < (15, 30) and _market_regime_mode_selected("KOR"))
            if active != last_window_active:
                log_to_file(f"🇰🇷 [KOR VERTEX DETECTION V3] {'ACTIVE' if active else 'SUSPENDED'} | 현재={now_kst:%Y-%m-%d %H:%M:%S} KST")
                last_window_active = active
            if active:
                minute_key = now_kst.strftime("%Y%m%d%H%M")
                if minute_key != last_minute_key:
                    _market_regime_kor_tick(now_kst=now_kst, force_fetch=False, allow_fetch=True)
                    last_minute_key = minute_key
            time.sleep(1.0)
        except Exception as exc:
            log_event_keepalive(
                "KOR_MARKET_REGIME_THREAD_ERROR",
                f"⚠️ [KOR VERTEX DETECTION V3] 평가 오류 — 다음 주기에 재시도: {type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            time.sleep(5.0)

def _market_regime_usa_tick(now_kst=None, force_fetch=False, allow_fetch=True):
    """Run the single active USA algorithm: SOXL 1m Vertex Detection V3."""
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_mode_selected("USA"):
        return None
    if not _market_regime_engine_window_active("USA", now_kst):
        return _market_regime_engine_window_wait_result("USA", now_kst)
    started = time.perf_counter()
    snapshot = _market_regime_fetch_usa_snapshot(
        force=force_fetch, allow_fetch=allow_fetch,
        range_period="1d", now_ts=now_kst.timestamp(),
    )
    snapshot = dict(snapshot) if isinstance(snapshot, dict) else {}
    vertex_signal = _market_regime_usa_vertex_detection_snapshot(snapshot, now_kst=now_kst)
    result = _market_regime_usa_vertex_direction_result({"vertex_detection": vertex_signal})
    _market_regime_publish_status("USA", result, now_kst=now_kst)
    session = str(vertex_signal.get("session") or get_usa_session(now_kst)) if isinstance(vertex_signal, dict) else get_usa_session(now_kst)
    if session in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        _market_regime_apply_usa_vertex_detection(vertex_signal, now_kst=now_kst)
    elapsed = time.perf_counter() - started
    log_to_file(
        f"⏱️ [USA VERTEX V3] {now_kst:%Y-%m-%d %H:%M:%S} KST "
        f"| total={elapsed:.2f}s | status={result.get('status') or '-'} "
        f"| direction={result.get('direction') or '-'} "
        f"| SOXL_1m={vertex_signal.get('soxl_completed_1m_count', 'N/A') if isinstance(vertex_signal, dict) else 'N/A'} "
        f"| session={session}"
    )
    return result

def usa_market_regime_thread():
    """Run only Vertex Detection V3 analysis continuously, 24 hours a day."""
    log_to_file(
        "🇺🇸 [USA VERTEX DETECTION V3] 실행 예약 시작 "
        "| 분석시간=24시간 (00:00~24:00 KST) "
        "| SOXL 완료 1분봉만 사용; 데이터 공백에는 마지막 확정 방향을 보존하고 DATA_WAIT 표시 "
        "| DAY/PREMARKET/REGULAR/AFTER SOXL 완료 1분봉 수집 "
        "| 방향 알고리즘=VERTEX_DETECTION_V3 "
        "| 공식 방향=SOXL 역피봇 고점 상승(BULLISH) / 정피봇 저점 하락(BEARISH) + V3 교대 코디네이터 "
        "| /auto on and session/risk gates authorize confirmed pivot entries only "
        "| 6개 ETF 점수 및 별도 방향 알고리즘 제거 "
        "| 자동주문은 기존 AUTO/세션/계좌/위험관리 허용 조건에서만 실행"
    )
    last_minute_key = ""
    last_window_active = None
    last_vertex_signal = None
    while True:
        try:
            now_kst = _as_kst_datetime()
            window_active = _market_regime_engine_window_active("USA", now_kst)
            if window_active != last_window_active:
                status = "ACTIVE" if window_active else "SUSPENDED"
                log_to_file(
                    f"🇺🇸 [USA VERTEX DETECTION V3] {status} "
                    f"| 분석시간=24시간 | 현재={now_kst:%H:%M:%S}"
                )
                last_window_active = window_active

            now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
            minute_key = now_ny.strftime("%Y%m%d%H%M")
            if minute_key != last_minute_key:
                tick_result = _market_regime_usa_tick(
                    now_kst=now_kst,
                    force_fetch=False,
                    allow_fetch=True,
                )
                if isinstance(tick_result, dict):
                    candidate_signal = tick_result.get("vertex_detection")
                    if isinstance(candidate_signal, dict):
                        last_vertex_signal = candidate_signal
                last_minute_key = minute_key

            time.sleep(1.0)
        except Exception as exc:
            log_event_keepalive(
                "USA_MARKET_REGIME_THREAD_ERROR",
                f"⚠️ [USA VERTEX DETECTION V3] 평가 오류 — 다음 주기에 재시도: "
                f"{type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            time.sleep(5.0)


def install_market_regime_runtime(namespace):
    """Install the Vertex V3 direction pipeline and its common order adapter."""
    namespace.setdefault("_safe_float", _safe_float)
    namespace.setdefault("is_market_selected", is_market_selected)
    names = (
        "_market_regime_record_confirmed_direction",
        "_market_regime_startup_direction_notice",
        "_market_regime_mode_selected",
        "_market_regime_engine_window_active",
        "_market_regime_engine_window_wait_result",
        "_market_regime_usa_vertex_reset_for_process_start",
        "_market_regime_usa_vertex_filter_process_bars",
        "_market_regime_state_default",
        "_market_regime_state_load",
        "_market_regime_state_save",
        "_market_regime_market_state",
        "_market_regime_local_clock",
        "_market_regime_position_direction",
        "_market_regime_exit_request_matches",
        "_market_regime_auto_on_mismatch_exit",
        "_market_regime_direction_ticker",
        "_market_regime_usa_vertex_direction_result",
        "_market_regime_status_message",
        "_market_regime_read_last_usa_status_message_from_log",
        "_market_regime_usa_vertex_seven_bar_state_log",
        "_market_regime_usa_vertex_detection_snapshot",
        "_market_regime_usa_vertex_detection_basis_line",
        "_market_regime_usa_soxl_reference_quote",
        "_market_regime_usa_soxl_quote_text",
        "_market_regime_notify_usa_vertex_detection",
        "_market_regime_apply_usa_vertex_detection",
        "_market_regime_usa_vertex_is_direction_reversal",
        "_market_regime_publish_status",
        "_market_regime_try_buy",
        "_market_regime_apply_direction",
        "_market_regime_usa_tick",
        "usa_market_regime_thread",
        "_market_regime_kor_vertex_reset_for_process_start",
        "_market_regime_kor_vertex_detection_snapshot",
        "_market_regime_apply_kor_vertex_detection",
        "_market_regime_kor_tick",
        "kor_market_regime_thread",
    )
    return {
        "_safe_float": namespace["_safe_float"],
        "USA_VERTEX_SOXL_MAX_BAR_AGE_SEC": USA_VERTEX_SOXL_MAX_BAR_AGE_SEC,
        "USA_VERTEX_PROCESS_START_TS": USA_VERTEX_PROCESS_START_TS,
        "KOR_VERTEX_KODEX200_MAX_BAR_AGE_SEC": KOR_VERTEX_KODEX200_MAX_BAR_AGE_SEC,
        "KOR_VERTEX_PROCESS_START_TS": KOR_VERTEX_PROCESS_START_TS,
        "USA_VERTEX_DETECTION_STRATEGY_ID": USA_VERTEX_DETECTION_STRATEGY_ID,
        "USA_VERTEX_COORDINATOR_ID": USA_VERTEX_COORDINATOR_ID,
        "default_usa_vertex_coordinator_state": default_usa_vertex_coordinator_state,
        "analyze_usa_vertex_detection": analyze_usa_vertex_detection,
        "analyze_kor_vertex_detection": analyze_kor_vertex_detection,
        "analyze_steady_trend_reversal_v1": analyze_steady_trend_reversal_v1,
        "USA_STEADY_TREND_REVERSAL_V1_ID": USA_STEADY_TREND_REVERSAL_V1_ID,
        "dispatch_trade_event": dispatch_trade_event,
        "format_strategy_snapshot": format_strategy_snapshot,
        "is_strategy_signal": is_strategy_signal,
        "make_strategy_signal": make_strategy_signal,
        "make_trade_event": make_trade_event,
        **{name: bind_server_function(globals()[name], namespace) for name in names},
    }
