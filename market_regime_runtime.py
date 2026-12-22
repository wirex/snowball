"""KOR/USA market-regime state, confirmation, and routing runtime."""
from __future__ import annotations

VERSION = "12.22.14"
# 12.22.14: Include 3m micro-structure direction/trigger/breakout in official USA direction diagnostics.
# 12.22.13: Publish WAIT (not prior-side BUY) while an opposite pre-BOS 3m structure candidate awaits completed 1m follow-through.
# 12.22.12: Keep rapid-structure follow-through candidates inside the official strategy state; discard pending candidates across process restarts.
# 12.22.09: Keep the last confirmed strategy direction during unconfirmed pullbacks; require opposite BOS plus aligned completed 5m trend for reversal.
# 12.22.07: Calculate ETF diagnostic freshness from the actual quote candle timestamp, not KIS response receive time.
# 12.22.06: Restore file-only USA ETF reference diagnostics without changing official direction or orders.

from datetime import datetime, timedelta, timezone
from threading import RLock
from zoneinfo import ZoneInfo

from usa_market_time import usa_session_from_kst

COMMON_PATTERN_PROCESS_START_TS = datetime.now(timezone.utc).timestamp()
COMMON_PATTERN_MAX_BAR_AGE_SEC = 180.0

from server_runtime_binding import bind_server_function
from strategy_plugin import (
    ENGINE_ID as COMMON_PATTERN_ENGINE_ID,
    VERSION as COMMON_PATTERN_ENGINE_VERSION,
    evaluate_strategy_plugin as evaluate_common_pattern,
    strategy_is_registered,
)
from soxl_diagnostic_runtime import (
    VERSION as SOXL_DIAGNOSTIC_VERSION,
    observe_soxl_diagnostic,
)
from forecast_engine import MARKET_DIRECTION_INVERSE_ETF_KEYS
from dual_market_routing import is_market_selected
from kor_flash_crash_guard import evaluate_kor_flash_crash
from usa_rapid_move import evaluate_usa_rapid_move
from vertex_direction_coordinator import (
    COORDINATOR_ID as USA_VERTEX_COORDINATOR_ID,
    STRATEGY_ID as USA_VERTEX_DETECTION_STRATEGY_ID,
    analyze_usa_vertex_detection_split as analyze_usa_vertex_detection,
    default_coordinator_state as default_usa_vertex_coordinator_state,
)
from steady_trend_reversal_v1 import (
    ENGINE_ID as USA_STEADY_TREND_REVERSAL_V1_ID,
    analyze_steady_trend_reversal_v1,
)
from entry_loss_prevention import evaluate_usa_entry_risk
from usa_position_state import (
    CASH_WAIT, HOLD_SOXL, HOLD_SOXS,
    can_enter_after_exit as usa_can_enter_after_exit,
    default_usa_position_state,
    prepare_exit as usa_prepare_exit,
    reconcile_position as usa_reconcile_position,
    record_entry_pending as usa_record_entry_pending,
    record_entry_rejected as usa_record_entry_rejected,
    source_timestamp as usa_source_timestamp,
)
from trade_signal_contract import (
    dispatch_trade_event,
    format_strategy_snapshot,
    is_strategy_signal,
    make_strategy_signal,
    make_trade_event,
)
from market_regime_calibration_runtime import (
    install_market_regime_calibration_runtime,
)
from market_regime_abcd import (
    VERSION as MARKET_REGIME_ABCD_VERSION,
    REGIME_DETECTOR_ID as MARKET_REGIME_ABCD_ID,
    RAPID_LOOKBACK_BARS as MARKET_REGIME_ABCD_LOOKBACK_BARS,
    evaluate_market_regime_abcd,
    format_market_regime_abcd,
)

MARKET_REGIME_ABCD_STATE = {"KOR": {}, "USA": {}}
MARKET_REGIME_ABCD_LOG_KEYS = {"KOR": "", "USA": ""}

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


def _market_regime_usa_etf_quote_age(row, now_ts):
    """Return quote age from the actual completed-bar timestamp, never receive time."""
    row = row if isinstance(row, dict) else {}
    stamp = _safe_float(row.get("timestamp"), None)
    now_value = _safe_float(now_ts, None)
    if stamp is None or now_value is None:
        return None
    return max(0.0, now_value - stamp)


USA_ETF_INPUT_KEYS = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
USA_ETF_DISPLAY_ORDER = ("SOXX", "VIXY", "QQQ", "USO", "IEF", "UUP")
# Six-factor scoring is reference context only for USA and embedded context for KOR.
KOR_US_CONTEXT_KEYS = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
KOR_US_CONTEXT_DISPLAY_ORDER = ("VIXY", "SOXX", "QQQ", "USO", "IEF", "UUP")

# KOR and USA official directions use COMMON_PATTERN_ENGINE_V1 on completed 1m bars.
# KOR profile input: KODEX 200 (069500); USA profile input: SOXL plus derived/completed 5m context.
# The six-ETF score is reference-only; existing order, account, session and risk guards remain authoritative.
USA_TIMING_CORE_KEYS = ("SOXX",)
USA_TIMING_PRIMARY_KEYS = ("SOXX",)
USA_TIMING_SUPPORT_MAX_STALE_BUCKETS = 0
USA_TIMING_MIN_SCORE = 10.0
USA_TIMING_CONFIRM_BARS = 2
USA_VERTEX_SOXL_MAX_BAR_AGE_SEC = 180.0  # Legacy USA VERTEX snapshot compatibility only.
USA_STR_SOXL_MAX_BAR_AGE_SEC = 180.0
USA_RAPID_MOVE_V1_ID = "USA_RAPID_MOVE_V1"
USA_RAPID_REVERSAL_CONFIRM_MIN_PCT = 0.10  # Next completed 1m bar must continue by at least 0.10%.

# Set once when this runtime module is imported by a new server process.
# Legacy USA VERTEX compatibility only; active USA STR state has its own process watermark.
USA_VERTEX_PROCESS_START_TS = datetime.now(timezone.utc).timestamp()  # KOR compatibility/legacy diagnostics only.
USA_STR_PROCESS_START_TS = datetime.now(timezone.utc).timestamp()
USA_STR_PROBABILITY_CACHE = {}  # One cached fit per latest completed SOXL 1m timestamp.
USA_RAPID_PROCESS_START_TS = datetime.now(timezone.utc).timestamp()  # Dormant legacy helper only.
KOR_VERTEX_PROCESS_START_TS = datetime.now(timezone.utc).timestamp()
KOR_VERTEX_MAX_BAR_AGE_SEC = 180.0
KOR_STR_PROCESS_START_TS = datetime.now(timezone.utc).timestamp()
KOR_STR_PROBABILITY_CACHE = {}


def _market_regime_kor_vertex_reset_for_process_start(market_state, process_start_ts=None):
    """Reset KOR V3 pivot working sets, preserving alternation and broker state."""
    if not isinstance(market_state, dict):
        return 0.0
    started_at = _safe_float(process_start_ts, 0.0)
    if not (started_at > 0.0 and started_at < float("inf")):
        return 0.0
    # Keep the last confirmed V3 direction separately for startup display.
    # Live direction and pivot working sets are still reset below.
    previous_coordinator = market_state.get("kor_vertex_coordinator_state")
    coordinator_direction = (
        str(previous_coordinator.get("last_emitted_direction") or "").upper().strip()
        if isinstance(previous_coordinator, dict) else ""
    )
    saved_source = str(market_state.get("last_confirmed_direction_source") or "").upper().strip()
    display_candidates = [
        market_state.get("last_confirmed_direction") if saved_source == "VERTEX_DETECTION_V3" else "",
        market_state.get("restart_display_direction")
        if str(market_state.get("restart_display_direction_source") or "").upper().strip() == "VERTEX_DETECTION_V3" else "",
        (market_state.get("last_direction") or market_state.get("last_result_direction") or market_state.get("last_notified_direction"))
        if bool(market_state.get("kor_vertex_v3_migration_complete")) else "",
        coordinator_direction,
    ]
    display_direction = next(
        (str(value or "").upper().strip() for value in display_candidates
         if str(value or "").upper().strip() in {"BULLISH", "BEARISH"}),
        "",
    )
    if display_direction:
        market_state["restart_display_direction"] = display_direction
        market_state["restart_display_direction_source"] = "VERTEX_DETECTION_V3"
        market_state["restart_display_status"] = str(market_state.get("last_confirmed_status") or market_state.get("restart_display_status") or "RESTORED").upper().strip()
        market_state["restart_display_score"] = _safe_float(market_state.get("last_confirmed_score"), _safe_float(market_state.get("restart_display_score"), None))
        market_state["restart_display_confidence"] = _safe_float(market_state.get("last_confirmed_confidence"), _safe_float(market_state.get("restart_display_confidence"), None))
        market_state["restart_display_at"] = str(market_state.get("last_confirmed_at") or market_state.get("restart_display_at") or market_state.get("session_date") or "")
        market_state["restart_display_source_key"] = str(market_state.get("last_confirmed_source_key") or market_state.get("restart_display_source_key") or "")

    fresh_bar_start = float((int(started_at // 60) + 1) * 60)
    saved_start = _safe_float(
        market_state.get("kor_vertex_process_start_timestamp"), 0.0
    )
    if saved_start > 0.0 and abs(saved_start - started_at) < 0.5:
        saved_cutoff = _safe_float(
            market_state.get("kor_vertex_fresh_bar_start_timestamp"), 0.0
        )
        return saved_cutoff if saved_cutoff > 0.0 else fresh_bar_start

    coordinator = market_state.get("kor_vertex_coordinator_state")
    if not isinstance(coordinator, dict):
        coordinator = default_usa_vertex_coordinator_state()
        market_state["kor_vertex_coordinator_state"] = coordinator

    # Both pivot histories rebuild only from completed bars collected after restart.
    market_state.pop("kor_vertex_bullish_state", None)
    market_state.pop("kor_vertex_bearish_state", None)
    market_state.pop("kor_vertex_last_source_key", None)
    market_state["kor_vertex_process_start_timestamp"] = started_at
    market_state["kor_vertex_fresh_bar_start_timestamp"] = fresh_bar_start

    if not bool(market_state.get("kor_vertex_v3_migration_complete")):
        # Retire legacy score/flash direction state only. Keep actual broker
        # positions, pending orders, last executed direction and risk counters.
        for key, value in {
            "candidate_direction": "",
            "candidate_count": 0,
            "pending_initial_direction": "",
            "pending_flip_direction": "",
            "pending_flip_reason": "",
            "kor_flash_crash_active": False,
            "kor_flash_crash_direction": "",
            "kor_flash_crash_started_at": 0.0,
            "kor_flash_crash_last_source_key": "",
            "kor_flash_crash_reason": "",
            "kor_flash_crash_cooldown_until": 0.0,
        }.items():
            market_state[key] = value
        if str(market_state.get("last_confirmed_direction_source") or "").upper() != "VERTEX_DETECTION_V3":
            for key in (
                "last_confirmed_direction", "last_confirmed_status",
                "last_confirmed_score", "last_confirmed_confidence",
                "last_confirmed_at", "last_confirmed_direction_source",
                "last_confirmed_source_key", "last_confirmed_sample_count",
                "last_confirmed_sample_bucket",
            ):
                market_state.pop(key, None)
            market_state["last_direction"] = "WAIT"
        market_state["kor_vertex_v3_migration_complete"] = True

    market_state["last_direction"] = str(
        coordinator.get("last_emitted_direction") or "WAIT"
    ).upper().strip()
    logger = globals().get("log_to_file")
    if callable(logger):
        logger(
            "🧹 [KOR VERTEX RESTART RESET] KODEX 200 피봇 작업 상태 초기화 "
            f"| process_start={started_at:.3f} "
            f"| fresh_1m_bar_from={int(fresh_bar_start)} "
            "| 실제 계좌 보유·미체결·위험 상태는 보존"
        )
    saver = globals().get("_market_regime_state_save")
    if callable(saver):
        saver()
    return fresh_bar_start


def _market_regime_kor_vertex_filter_process_bars(bars, fresh_bar_start_ts, now_ts=None):
    """Return only fresh, completed KODEX 200 1-minute bars."""
    cutoff = _safe_float(fresh_bar_start_ts, 0.0)
    now_value = _safe_float(now_ts, 0.0)
    if not (cutoff > 0.0 and now_value > 0.0):
        return []
    fresh = []
    for row in list(bars or []):
        if not isinstance(row, dict):
            continue
        stamp = _safe_float(row.get("timestamp"), 0.0)
        close = _safe_float(row.get("close"), 0.0)
        if stamp < cutoff or close <= 0.0 or stamp + 60.0 > now_value:
            continue
        fresh.append(dict(row))
    fresh.sort(key=lambda item: item["timestamp"])
    deduplicated = {float(item["timestamp"]): item for item in fresh}
    return [deduplicated[key] for key in sorted(deduplicated)][-240:]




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
        if key.startswith("last_vertex_") or key.startswith("usa_rapid_move_pending_"):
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



def _market_regime_usa_timing_5m_alignment(snapshot, now_ts=None):
    """Build the eligible completed 5m sample bucket from the six-ETF diagnostic context."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    details = {}
    buckets = {}
    invalid = []
    current_ts = _safe_float(now_ts, 0.0) if now_ts is not None else None
    for ticker in USA_TIMING_CORE_KEYS:
        item = snapshot.get(ticker)
        if not isinstance(item, dict):
            details[ticker] = "MISSING"
            invalid.append(f"{ticker}:MISSING")
            continue
        frequency = str(item.get("trend_source_frequency") or "").strip().lower()
        stamp = _safe_float(item.get("trend_source_timestamp"), 0.0)
        if frequency != "5m":
            details[ticker] = f"FREQ={frequency or 'MISSING'}"
            invalid.append(f"{ticker}:FREQ_{frequency or 'MISSING'}")
            continue
        if stamp <= 0.0:
            details[ticker] = "NO_TIMESTAMP"
            invalid.append(f"{ticker}:NO_TIMESTAMP")
            continue
        bucket = int(stamp // 300.0)
        buckets[ticker] = bucket
        completed_at = float((bucket + 1) * 300)
        age_sec = (
            current_ts - completed_at
            if current_ts is not None and current_ts > 0.0 else None
        )
        if age_sec is not None and (age_sec < -30.0 or age_sec > 600.0):
            details[ticker] = f"B{bucket}:AGE={age_sec:.0f}s"
            invalid.append(f"{ticker}:STALE_{age_sec:.0f}s")
        else:
            details[ticker] = (
                f"B{bucket}" if age_sec is None else f"B{bucket}:AGE={age_sec:.0f}s"
            )
    if invalid:
        return {
            "bucket": None, "reason": "INVALID_" + ",".join(invalid),
            "details": details, "buckets": buckets,
        }
    primary_bucket = buckets.get("SOXX")
    if primary_bucket is None:
        return {
            "bucket": None, "reason": "SOXX_5M_BUCKET_MISSING",
            "details": details, "buckets": buckets,
        }
    return {
        "bucket": int(primary_bucket), "reason": "SOXX_5M_READY",
        "details": details, "buckets": buckets,
    }



def _market_regime_usa_timing_5m_bucket(snapshot, now_ts=None):
    """Return the eligible completed 5m bucket, or None when timing bars are not ready."""
    return _market_regime_usa_timing_5m_alignment(
        snapshot, now_ts=now_ts
    ).get("bucket")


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
    """Run market analysis only during the exchange's valid trading sessions.

    KOR analysis: KOR trading days, 08:00~15:30 KST.
    USA analysis: valid NY/KIS DAY, PREMARKET, REGULAR and AFTER sessions.
    NY 20:00 AFTER close becomes 10:00 KST in standard time / 09:00 KST
    during daylight time. GAP, CLOSED, weekends and exchange holidays idle.
    """
    mode = str(mode or "").upper().strip()
    if mode not in {"KOR", "USA"}:
        return False
    try:
        now_kst = _as_kst_datetime(now_kst)
        calendar_check = globals().get("is_trading_day")
        if mode == "KOR":
            local_clock = now_kst.time().replace(tzinfo=None)
            if not (dtime(8, 0) <= local_clock < dtime(15, 30)):
                return False
            if callable(calendar_check):
                opened = calendar_check(mode="KOR", now_kst=now_kst)
                return bool(opened[0] if isinstance(opened, tuple) else opened)
            holidays = {str(value) for value in (globals().get("KOR_HOLIDAYS") or [])}
            return now_kst.weekday() < 5 and now_kst.strftime("%Y-%m-%d") not in holidays

        session_getter = globals().get("get_usa_session")
        session = str(
            session_getter(now_kst) if callable(session_getter) else usa_session_from_kst(now_kst)
        ).upper().strip()
        if session not in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
            return False
        if callable(calendar_check):
            opened = calendar_check(mode="USA", now_kst=now_kst)
            return bool(opened[0] if isinstance(opened, tuple) else opened)

        trade_date_getter = globals().get("_usa_trade_date_for_session")
        trade_date = (
            str(trade_date_getter(now_kst, session))
            if callable(trade_date_getter)
            else now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
        )
        market_date = datetime.strptime(trade_date[:10], "%Y-%m-%d").date()
        holidays = {str(value) for value in (globals().get("USA_HOLIDAYS") or [])}
        return market_date.weekday() < 5 and trade_date[:10] not in holidays
    except Exception:
        return False


def _market_regime_engine_window_wait_result(mode, now_kst=None):
    """Return a non-evaluated WAIT result without changing any engine state."""
    mode = str(mode or "").upper().strip()
    now_kst = _as_kst_datetime(now_kst)
    window = (
        "KOR 거래일 08:00~15:30 KST"
        if mode == "KOR"
        else "USA 거래일 DAY/PREMARKET/REGULAR/AFTER 세션 (GAP·주말·휴장일 중단)"
    )
    return {
        "market": mode,
        "direction": "WAIT",
        "weight": 0.0,
        "score": None,
        "decision": "WAIT",
        "status": "OUTSIDE_ENGINE_WINDOW",
        "reason": f"{mode} Decision Engine 비가동 시간 ({window}); 현재 {now_kst:%Y-%m-%d %H:%M:%S} KST",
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
    """Persist the single canonical common-pattern direction for KOR and USA."""
    mode = str(mode or "").upper().strip()
    if mode not in {"KOR", "USA"}:
        return False
    result = result if isinstance(result, dict) else {}
    if result.get("evaluated") is False or bool(result.get("duplicate_bar")):
        return False
    direction_source = str(result.get("direction_source") or "").upper().strip()
    status = str(result.get("status") or "").upper().strip()
    direction = str(
        result.get("final_trade_signal") or result.get("direction") or "WAIT"
    ).upper().strip()
    valid_confirmation = (
        direction_source == COMMON_PATTERN_ENGINE_ID
        and status == "READY"
        and direction in {"BULLISH", "BEARISH"}
    )
    if not valid_confirmation or direction not in {"BULLISH", "BEARISH"}:
        return False

    state = _market_regime_state_load()
    if not isinstance(state, dict) or bool(state.get("state_load_error")):
        return False
    markets = state.setdefault("markets", {"KOR": {}, "USA": {}})
    if not isinstance(markets, dict):
        return False
    market = markets.setdefault(mode, {})
    if not isinstance(market, dict):
        market = {}
        markets[mode] = market
    now_kst = _as_kst_datetime(now_kst)
    score = _safe_float(result.get("score"), None)
    confidence = _safe_float(result.get("confidence"), 0.0)
    market.update({
        "last_confirmed_direction": direction,
        "last_confirmed_status": status,
        "last_confirmed_score": score,
        "last_confirmed_confidence": confidence,
        "last_confirmed_at": now_kst.isoformat(timespec="seconds"),
        "last_confirmed_direction_source": direction_source,
        "last_confirmed_source_key": str(
            result.get("data_key") or result.get("bar_key") or ""
        ),
        "last_confirmed_sample_count": (
            1 if direction_source == COMMON_PATTERN_ENGINE_ID
            else int((result.get("market_regime_abcd") or {}).get("strategy_switch_confirm_bars") or 2)
        ),
        "last_confirmed_sample_bucket": (
            None if direction_source == COMMON_PATTERN_ENGINE_ID
            else _safe_float((result.get("market_regime_abcd") or {}).get("latest_5m_timestamp"), None)
        ),
        # Display memory survives clean restarts but is never consumed by order routing.
        "restart_display_direction": direction,
        "restart_display_direction_source": direction_source,
        "restart_display_status": status,
        "restart_display_score": score,
        "restart_display_confidence": confidence,
        "restart_display_at": now_kst.isoformat(timespec="seconds"),
        "restart_display_source_key": str(result.get("data_key") or result.get("bar_key") or ""),
    })
    # Keep the strategy's direction latch in the same durable market state
    # used for startup recovery. This is display/strategy continuity only;
    # entry permission remains controlled by the strategy's signal_event.
    plugin_state = market.get("strategy_plugin_state")
    plugin_state = dict(plugin_state) if isinstance(plugin_state, dict) else {}
    plugin_state["last_accepted_direction"] = direction
    plugin_state["last_signal_timestamp"] = _safe_float(
        result.get("latest_1m_timestamp"), now_kst.timestamp()
    )
    plugin_state["last_signal_pattern"] = str(
        result.get("selected_pattern") or "STRATEGY_PLUGIN_V1"
    )
    market["strategy_plugin_state"] = plugin_state

    result["usa_direction_confirmed"] = mode == "USA"
    result["usa_direction_confirmation_count"] = (
        1 if direction_source == COMMON_PATTERN_ENGINE_ID
        else int((result.get("market_regime_abcd") or {}).get("strategy_switch_confirm_bars") or 2)
    ) if mode == "USA" else 0
    return bool(_market_regime_state_save())


def _market_regime_market_state(mode, session_date):
    state = _market_regime_state_load()
    if bool(state.get("state_load_error")):
        return None
    markets = state.setdefault("markets", {"KOR": {}, "USA": {}})
    market = markets.setdefault(mode, {})
    if str(market.get("session_date") or "") != str(session_date):
        # Flash-crash exits are risk latches, not daily direction candidates.
        # Carry both market guards across their respective date boundaries until
        # recovery and a flat KIS balance are confirmed; reset direction state.
        previous_flash_guard = {
            key: market.get(key)
            for key in (
                "kor_flash_crash_active",
                "kor_flash_crash_direction",
                "kor_flash_crash_started_at",
                "kor_flash_crash_last_source_key",
                "kor_flash_crash_reason",
                "kor_flash_crash_cooldown_until",
                "usa_flash_crash_active",
                "usa_flash_crash_direction",
                "usa_flash_crash_started_at",
                "usa_flash_crash_last_source_key",
                "usa_flash_crash_reason",
                "usa_flash_crash_cooldown_until",
            )
        }
        # A Vertex direction cycle may span the NY session-date boundary. Keep the
        # last entry direction so a continuing trend cannot trigger a second
        # BUY merely because the daily direction snapshot was rolled over.
        previous_vertex_entry_direction = str(
            market.get("last_vertex_entry_direction") or ""
        ).upper().strip()
        previous_vertex_snapshot = market.get("last_vertex_pivot_snapshot")
        if (
            isinstance(previous_vertex_snapshot, dict)
            and str(previous_vertex_snapshot.get("algorithm") or "") == "VERTEX_DETECTION_V3"
            and str(previous_vertex_snapshot.get("symbol") or "").upper() == "SOXL"
        ):
            previous_vertex_entry_direction = str(
                market.get("last_vertex_entry_direction") or ""
            ).upper().strip()
        if previous_vertex_entry_direction not in ("BULLISH", "BEARISH"):
            previous_vertex_entry_direction = ""
        previous_vertex_alert_state = {}
        for state_key in (
            "last_vertex_entry_alert_direction",
            "last_vertex_entry_sheet_direction",
            "last_vertex_unheld_sell_telegram_direction",
            "last_vertex_unheld_sell_sheet_direction",
        ):
            saved_direction = str(market.get(state_key) or "").upper().strip()
            if saved_direction in {"BULLISH", "BEARISH"}:
                previous_vertex_alert_state[state_key] = saved_direction
        # Preserve the latest confirmed SOXL inverse-pivot highs snapshot across
        # market-date resets so a process restart can report the true last
        # structure state before fresh candles arrive.
        previous_vertex_state = {}
        # The coordinator owns the alternating signal sequence, not a daily
        # pivot baseline. Preserve it across NY date rollover so BULLISH is
        # still followed by BEARISH (and vice versa) on the next session.
        previous_vertex_coordinator = market.get("usa_vertex_coordinator_state")
        if isinstance(previous_vertex_coordinator, dict):
            previous_vertex_state["usa_vertex_coordinator_state"] = dict(
                previous_vertex_coordinator
            )
        # Keep this process's fresh-bar epoch across NY date rollover. Side
        # engine pivot histories rebuild from the new cycle's completed bars.
        for process_key in (
            "usa_vertex_process_start_timestamp",
            "usa_vertex_fresh_bar_start_timestamp",
        ):
            process_value = market.get(process_key)
            if process_value is not None:
                previous_vertex_state[process_key] = process_value
        previous_pivot_exit_latch = market.get("vertex_pivot_exit_latch")
        if (
            isinstance(previous_pivot_exit_latch, dict)
            and str(previous_pivot_exit_latch.get("direction") or "").upper()
                in {"BULLISH", "BEARISH"}
        ):
            previous_vertex_state["vertex_pivot_exit_latch"] = dict(
                previous_pivot_exit_latch
            )
        previous_vertex_snapshot = market.get("last_vertex_pivot_snapshot")
        if (
            isinstance(previous_vertex_snapshot, dict)
            and str(previous_vertex_snapshot.get("algorithm") or "")
                == "VERTEX_DETECTION_V3"
            and str(previous_vertex_snapshot.get("symbol") or "").upper() == "SOXL"
        ):
            previous_vertex_state["last_vertex_pivot_snapshot"] = dict(
                previous_vertex_snapshot
            )
        previous_vertex_notice_key = str(
            market.get("last_vertex_notice_key") or ""
        ).strip()
        if (
            previous_vertex_notice_key
            and isinstance(previous_vertex_snapshot, dict)
            and str(previous_vertex_snapshot.get("algorithm") or "") == "VERTEX_DETECTION_V3"
            and str(previous_vertex_snapshot.get("symbol") or "").upper() == "SOXL"
        ):
            previous_vertex_state["last_vertex_notice_key"] = (
                previous_vertex_notice_key
            )
        previous_vertex_direction = str(
            market.get("last_vertex_direction") or ""
        ).upper().strip()
        if (
            previous_vertex_direction in ("BULLISH", "BEARISH")
            and isinstance(previous_vertex_snapshot, dict)
            and str(previous_vertex_snapshot.get("algorithm") or "")
                == "VERTEX_DETECTION_V3"
            and str(previous_vertex_snapshot.get("symbol") or "").upper() == "SOXL"
        ):
            previous_vertex_state["last_vertex_direction"] = (
                previous_vertex_direction
            )
        previous_direction = str(market.get("last_confirmed_direction") or "").upper().strip()
        previous_direction_source = str(market.get("last_confirmed_direction_source") or "").upper().strip()
        official_direction_source = "VERTEX_DETECTION_V3" if mode == "KOR" else "PATTERN_DETECT_V1"
        restart_display_direction = str(market.get("restart_display_direction") or "").upper().strip()
        restart_display_source = str(market.get("restart_display_direction_source") or "").upper().strip()
        if not (previous_direction in {"BULLISH", "BEARISH"} and previous_direction_source == official_direction_source):
            if restart_display_direction in {"BULLISH", "BEARISH"} and restart_display_source == official_direction_source:
                previous_direction = restart_display_direction
                previous_direction_source = official_direction_source
            elif mode == "KOR" and bool(market.get("kor_vertex_v3_migration_complete")):
                # Old KOR V3 state: keep its last label, never its historical pivot bars.
                legacy_direction = str(market.get("last_direction") or market.get("last_result_direction") or market.get("last_notified_direction") or "").upper().strip()
                if legacy_direction in {"BULLISH", "BEARISH"}:
                    previous_direction = legacy_direction
                    previous_direction_source = official_direction_source
                else:
                    previous_direction = ""
                    previous_direction_source = ""
            else:
                previous_direction = ""
                previous_direction_source = ""
        if mode == "USA":
            # Never carry retired USA Vertex/STR entry or alert state into score mode.
            previous_vertex_entry_direction = ""
            previous_vertex_alert_state = {}
            previous_vertex_state = {}
        previous_usa_str_state = {}
        for state_key in (
            "usa_steady_trend_reversal_v1_state",
            "usa_str_pending_events",
            "usa_str_process_start_timestamp",
            "usa_str_fresh_bar_start_timestamp",
            "last_usa_str_snapshot_log_key",
            "last_usa_str_accepted_signal_key",
        ):
            saved_value = market.get(state_key)
            if saved_value is not None:
                previous_usa_str_state[state_key] = saved_value

        previous_direction_snapshot = {}
        if previous_direction in ("BULLISH", "BEARISH"):
            previous_direction_snapshot = {
                "last_confirmed_direction": previous_direction,
                "last_confirmed_status": str(market.get("last_confirmed_status") or market.get("restart_display_status") or "READY"),
                "last_confirmed_score": _safe_float(
                    market.get("last_confirmed_score"), None
                ),
                "last_confirmed_confidence": _safe_float(
                    market.get("last_confirmed_confidence"), 0.0
                ),
                "last_confirmed_at": str(
                    market.get("last_confirmed_at") or ""
                ),
                "last_confirmed_direction_source": str(previous_direction_source or ("VERTEX_DETECTION_V3" if mode == "KOR" else "PATTERN_DETECT_V1")),
                "restart_display_direction": previous_direction,
                "restart_display_direction_source": str(previous_direction_source or ("VERTEX_DETECTION_V3" if mode == "KOR" else "PATTERN_DETECT_V1")),
                "restart_display_status": str(market.get("last_confirmed_status") or market.get("restart_display_status") or "RESTORED"),
                "restart_display_score": _safe_float(market.get("last_confirmed_score"), _safe_float(market.get("restart_display_score"), None)),
                "restart_display_confidence": _safe_float(market.get("last_confirmed_confidence"), _safe_float(market.get("restart_display_confidence"), None)),
                "restart_display_at": str(market.get("last_confirmed_at") or market.get("restart_display_at") or market.get("session_date") or ""),
                "restart_display_source_key": str(market.get("last_confirmed_source_key") or market.get("restart_display_source_key") or ""),
                "last_confirmed_source_key": str(
                    market.get("last_confirmed_source_key") or ""
                ),
                "last_confirmed_sample_count": int(
                    _safe_float(market.get("last_confirmed_sample_count"), 0) or 0
                ),
                "last_confirmed_sample_bucket": _safe_float(
                    market.get("last_confirmed_sample_bucket"), None
                ),
            }
            if mode == "USA" and previous_direction_source == USA_STEADY_TREND_REVERSAL_V1_ID:
                # The old two-completed-5m-sample counters belong only to USA VERTEX;
                # do not resurrect them when rolling the official STR state forward.
                previous_direction_snapshot.pop("last_confirmed_sample_count", None)
                previous_direction_snapshot.pop("last_confirmed_sample_bucket", None)

        previous_common_pattern_state = {}
        for common_state_key in (
            "common_pattern_state",
            "strategy_plugin_process_start_timestamp",
            "strategy_plugin_fresh_bar_start_timestamp",
        ):
            common_state_value = market.get(common_state_key)
            if isinstance(common_state_value, dict):
                previous_common_pattern_state[common_state_key] = dict(
                    common_state_value
                )
            elif common_state_value is not None:
                previous_common_pattern_state[common_state_key] = common_state_value

        previous_kor_vertex_state = {}
        saved_kor_coordinator = market.get("kor_vertex_coordinator_state")
        if isinstance(saved_kor_coordinator, dict):
            previous_kor_vertex_state["kor_vertex_coordinator_state"] = dict(
                saved_kor_coordinator
            )
        for process_key in (
            "kor_vertex_process_start_timestamp",
            "kor_vertex_fresh_bar_start_timestamp",
            "kor_vertex_v3_migration_complete",
        ):
            process_value = market.get(process_key)
            if process_value is not None:
                previous_kor_vertex_state[process_key] = process_value
        saved_kor_snapshot = market.get("last_kor_vertex_pivot_snapshot")
        if (
            isinstance(saved_kor_snapshot, dict)
            and str(saved_kor_snapshot.get("algorithm") or "") == "VERTEX_DETECTION_V3"
            and str(saved_kor_snapshot.get("symbol") or "") == "069500"
        ):
            previous_kor_vertex_state["last_kor_vertex_pivot_snapshot"] = dict(
                saved_kor_snapshot
            )

        market = {
            **previous_kor_vertex_state,
            **previous_common_pattern_state,
            "session_date": str(session_date),
            "last_eval_key": "",
            "last_source_key": "",
            "last_direction": "WAIT",
            "last_trade_direction": "",
            "candidate_direction": "",
            "candidate_count": 0,
            "neutral_reference_score": None,
            "neutral_score_exit_triggered": False,
            "pending_initial_direction": "",
            "pending_flip_direction": "",
            "pending_flip_reason": "",
            "last_buy_attempt_ts": 0.0,
            "last_vertex_entry_direction": previous_vertex_entry_direction,
            **previous_vertex_alert_state,
            **previous_vertex_state,
            **previous_usa_str_state,
            "last_notified_direction": "",
            "last_notified_status": "",
            "premarket_direction": "WAIT",
            "premarket_score": None,
            **previous_direction_snapshot,
            "kor_flash_crash_active": bool(
                previous_flash_guard.get("kor_flash_crash_active", False)
            ),
            "kor_flash_crash_direction": str(
                previous_flash_guard.get("kor_flash_crash_direction") or "DOWN"
                if previous_flash_guard.get("kor_flash_crash_active") else ""
            ),
            "kor_flash_crash_started_at": _safe_float(
                previous_flash_guard.get("kor_flash_crash_started_at"), 0.0
            ),
            "kor_flash_crash_last_source_key": str(
                previous_flash_guard.get("kor_flash_crash_last_source_key") or ""
            ),
            "kor_flash_crash_reason": str(
                previous_flash_guard.get("kor_flash_crash_reason") or ""
            ),
            "kor_flash_crash_cooldown_until": _safe_float(
                previous_flash_guard.get("kor_flash_crash_cooldown_until"), 0.0
            ),
            "usa_flash_crash_active": bool(
                previous_flash_guard.get("usa_flash_crash_active", False)
            ),
            "usa_flash_crash_direction": str(
                previous_flash_guard.get("usa_flash_crash_direction") or "DOWN"
                if previous_flash_guard.get("usa_flash_crash_active") else ""
            ),
            "usa_flash_crash_started_at": _safe_float(
                previous_flash_guard.get("usa_flash_crash_started_at"), 0.0
            ),
            "usa_flash_crash_last_source_key": str(
                previous_flash_guard.get("usa_flash_crash_last_source_key") or ""
            ),
            "usa_flash_crash_reason": str(
                previous_flash_guard.get("usa_flash_crash_reason") or ""
            ),
            "usa_flash_crash_cooldown_until": _safe_float(
                previous_flash_guard.get("usa_flash_crash_cooldown_until"), 0.0
            ),
        }
        markets[mode] = market
        _market_regime_state_save()
    return market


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