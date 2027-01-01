"""KOR/USA market-regime state, strategy inputs, and routing runtime."""
from __future__ import annotations

VERSION = "1.01.03"
# 1.01.03: Remove disconnected legacy score and strategy modules; preserve BOS direction and execution safeguards.
# 1.01.01: Export pending-flip cancellation into the rebound runtime namespace; clarify BOS-only diagnostics.
# 12.31.05: Persist the canonical USA BOS strategy identity and reject legacy restart latches.
# 12.31.04: Remove all remaining EMA/ETF-primary fallback wording; keep every USA direction/status path BOS-only.
# 12.30.09: Cancel a stale USA reversal target before SELL when the live direction has changed.
# 12.30.05: Execute confirmed USA EMA+BOS reversals as SELL -> KIS verified-flat -> target ETF BUY.
# 12.30.01: Show each USA ETF's previous-close and previous completed three-minute price changes in DIRECTION diagnostics.
# 12.29.02: Include the USA EMA strategy ID in the shared direction heading accepted by Telegram and TRADING.
# 12.23.04: Add file-log-only SOXL 15m/30m trend context observation; official direction and orders unchanged.
# 12.23.01: Publish USA 5m EMA12/26 trend-only diagnostics; remove all pivot/micro/BOS fields from official direction summary.
# 12.22.14: Include 3m micro-structure direction/trigger/breakout in official USA direction diagnostics.
# 12.22.13: Publish WAIT (not prior-side BUY) while an opposite pre-BOS 3m structure candidate awaits completed 1m follow-through.
# 12.22.12: Keep rapid-structure follow-through candidates inside the official strategy state; discard pending candidates across process restarts.
# 12.22.09: Keep the last confirmed strategy direction during unconfirmed pullbacks; require opposite BOS plus aligned completed 5m trend for reversal.
# 12.22.07: Calculate ETF diagnostic freshness from the actual quote candle timestamp, not KIS response receive time.
# 12.22.06: Restore file-only USA ETF reference diagnostics without changing official direction or orders.

import re
from datetime import datetime, timedelta, timezone, time as dtime
from threading import RLock
from zoneinfo import ZoneInfo

from usa_market_time import usa_session_from_kst, usa_direction_change_window_kst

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

from multi_timeframe_trend_observer import (
    evaluate_multi_timeframe_trend,
    format_multi_timeframe_trend,
)

MARKET_REGIME_ABCD_STATE = {"KOR": {}, "USA": {}}
MARKET_REGIME_ABCD_LOG_KEYS = {"KOR": "", "USA": ""}
USA_MULTI_TIMEFRAME_TREND_OBSERVER_STATE = {"last_log_bucket": None}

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
# Both markets use completed 3m BOS as the only official direction authority.
# EMA12/EMA26 and ETF-universe values remain diagnostic/reference-only for both markets.
KOR_US_CONTEXT_KEYS = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
KOR_US_CONTEXT_DISPLAY_ORDER = ("VIXY", "SOXX", "QQQ", "USO", "IEF", "UUP")

# The strategy plug-in aggregates contiguous completed 1m candles into completed 3m BOS bars.
# KOR source instrument: KODEX 200 (069500); USA source instrument: SOXL.
# KOR rapid move can authorize one extra same-BOS-direction trade cycle; it cannot change direction.
# SOXX rapid movement remains USA risk-only; the independent USA flash guard handles entry protection.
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
    KIS DAY begins at 10:00 KST in both standard and daylight time. In
    standard time its first hour overlaps the NY 20:00~21:00 exchange pause;
    the KIS daytime route remains eligible. GAP, CLOSED, weekends and holidays idle.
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
    """Persist the market-specific BOS-only direction identity for KOR and USA."""
    mode = str(mode or "").upper().strip()
    if mode not in {"KOR", "USA"}:
        return False
    result = result if isinstance(result, dict) else {}
    if result.get("evaluated") is False or bool(result.get("duplicate_bar")):
        return False
    direction_source = str(result.get("direction_source") or "").upper().strip()
    direction_algorithm = str(result.get("direction_algorithm") or "").upper().strip()
    expected_algorithm = (
        "KOR_BOS_3M_ONLY_V1" if mode == "KOR" else "USA_BOS_3M_ONLY_V1"
    )
    status = str(result.get("status") or "").upper().strip()
    direction = str(
        result.get("final_trade_signal") or result.get("direction") or "WAIT"
    ).upper().strip()
    valid_confirmation = (
        direction_source == COMMON_PATTERN_ENGINE_ID
        and direction_algorithm == expected_algorithm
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
        "last_confirmed_direction_algorithm": direction_algorithm,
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
        "restart_display_direction_algorithm": direction_algorithm,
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
    # Persist the market-specific official BOS identity, not a diagnostic label.
    plugin_state["last_signal_pattern"] = expected_algorithm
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
        official_direction_source = COMMON_PATTERN_ENGINE_ID
        expected_direction_algorithm = (
            "KOR_BOS_3M_ONLY_V1" if mode == "KOR" else "USA_BOS_3M_ONLY_V1"
        )
        saved_plugin_state = market.get("strategy_plugin_state")
        saved_plugin_state = saved_plugin_state if isinstance(saved_plugin_state, dict) else {}
        previous_direction_algorithm = str(
            market.get("last_confirmed_direction_algorithm")
            or saved_plugin_state.get("last_signal_pattern")
            or ""
        ).upper().strip()
        restart_display_direction = str(market.get("restart_display_direction") or "").upper().strip()
        restart_display_source = str(market.get("restart_display_direction_source") or "").upper().strip()
        restart_display_algorithm = str(
            market.get("restart_display_direction_algorithm")
            or saved_plugin_state.get("last_signal_pattern")
            or ""
        ).upper().strip()
        previous_direction_valid = (
            previous_direction in {"BULLISH", "BEARISH"}
            and previous_direction_source == official_direction_source
            and previous_direction_algorithm == expected_direction_algorithm
        )
        restart_direction_valid = (
            restart_display_direction in {"BULLISH", "BEARISH"}
            and restart_display_source == official_direction_source
            and restart_display_algorithm == expected_direction_algorithm
        )
        if not previous_direction_valid:
            if restart_direction_valid:
                previous_direction = restart_display_direction
                previous_direction_source = official_direction_source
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
                "last_confirmed_direction_source": str(previous_direction_source or COMMON_PATTERN_ENGINE_ID),
                "last_confirmed_direction_algorithm": expected_direction_algorithm,
                "restart_display_direction": previous_direction,
                "restart_display_direction_source": str(previous_direction_source or COMMON_PATTERN_ENGINE_ID),
                "restart_display_direction_algorithm": expected_direction_algorithm,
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


def _market_regime_timing_price_line(mode, direction, now_kst=None):
    """Return the long ETF reference quote, independent of market direction."""
    mode = str(mode or "").upper().strip()
    direction = str(direction or "").upper().strip()
    if mode not in ("KOR", "USA") or direction not in ("BULLISH", "BEARISH"):
        return "• 현재가: 조회 대상 없음"

    # Timing alerts show a consistent long-ETF reference price in both directions.
    # This is informational only; directional targets and order routing stay unchanged.
    if mode == "KOR":
        ticker = str(KOR_LEV or "").strip()
        name = "KODEX 200"
    else:
        ticker = str(USA_LEV or "").strip()
        name = "SOXL"
    if not ticker:
        return "• 현재가: 조회 대상 없음"

    price = 0.0
    price_fetcher = globals().get("fetch_current_price")
    if callable(price_fetcher):
        try:
            price = _safe_float(price_fetcher(ticker, mode=mode), 0.0)
        except Exception as exc:
            logger = globals().get("log_event_keepalive")
            if callable(logger):
                logger(
                    f"MARKET_TIMING_PRICE_LOOKUP_ERROR_{mode}",
                    f"⚠️ [{mode}] 매매 타이밍 현재가 조회 실패 "
                    f"| {type(exc).__name__}: {str(exc)[:120]}",
                    interval_sec=300,
                )

    quote_now = _as_kst_datetime(now_kst)
    if not (price > 0.0 and price < float("inf")):
        return (
            f"• 현재가: {name} ({ticker}) 조회 불가 "
            f"| 조회 시각: {quote_now:%H:%M:%S} KST"
        )

    price_text = f"₩{price:,.0f}" if mode == "KOR" else f"${price:,.2f}"
    return (
        f"• 현재가: {name} ({ticker}) {price_text} "
        f"| 조회 시각: {quote_now:%H:%M:%S} KST"
    )



def _market_regime_log_confirmed_timing_sheet(mode, direction, message):
    """Write a successfully delivered confirmed timing alert to TRADING history."""
    mode = str(mode or "").upper().strip()
    direction = str(direction or "").upper().strip()
    sheet_logger = globals().get("log_to_all")
    if mode not in ("KOR", "USA") or direction not in ("BULLISH", "BEARISH"):
        return False
    if not callable(sheet_logger):
        logger = globals().get("log_event_keepalive")
        if callable(logger):
            logger(
                f"MARKET_TIMING_SHEET_UNAVAILABLE_{mode}",
                f"⚠️ [{mode}] 확정 매매 타이밍 시트 기록 함수 사용 불가",
                interval_sec=60,
            )
        return False
    try:
        summary_column = globals().get("COL_SUMM", 14)
        sheet_logger(summary_column, str(message or ""), trend_direction=direction)
        return True
    except Exception as exc:
        logger = globals().get("log_event_keepalive")
        if callable(logger):
            logger(
                f"MARKET_TIMING_SHEET_ERROR_{mode}",
                f"⚠️ [{mode}] 확정 매매 타이밍 시트 기록 요청 실패 "
                f"| {type(exc).__name__}: {str(exc)[:160]}",
                interval_sec=60,
            )
        return False



def _market_regime_signal_message(mode, direction, result, action_text):
    local_label = "KST" if mode == "KOR" else "New York"
    score_text = (
        f"점수={result.get('score'):+.1f}/100"
        if isinstance(result.get("score"), (int, float))
        else f"상승={result.get('bull_score', 0)} / 하락={result.get('bear_score', 0)}"
    )
    detail = str(result.get("reason") or result.get("conclusion") or "-")
    ticker = _market_regime_direction_ticker(mode, direction)
    target = {
        KOR_LEV: "KODEX 200", KOR_INV: "KODEX 인버스",
        USA_LEV: "SOXL", USA_INV: "SOXS",
    }.get(ticker, "관망")
    return (
        f"🧭 [{mode} 시장 종합판단] {direction}\n"
        f"• 평가: {score_text} | 가중치={_safe_float(result.get('weight'), 0.0):.1f}/100\n"
        f"• 선택: {target}{f' ({ticker})' if ticker else ''}\n"
        f"• 처리: {action_text}\n"
        f"• 근거: {detail[:420]}\n"
        f"• 평가 주기: 새 데이터 기준 매 1분 | 시각 기준: {local_label}"
    )




def _market_regime_confirmation_progress(mode, result, now_kst=None):
    """Describe the live 2-sample entry/reversal confirmation without changing trade state.

    Status publishing runs immediately before order evaluation. When this result
    carries a new source sample, preview the count that the order evaluator will
    record so the displayed 1/2 or 2/2 matches the sample being reported.
    """
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    direction = str(result.get("direction") or "WAIT").upper().strip()
    if mode not in ("KOR", "USA") or direction not in ("BULLISH", "BEARISH"):
        return "• 진입 확인: 유효한 BULLISH/BEARISH 방향 대기"

    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    confidence = _safe_float(result.get("confidence"), 0.0)
    scoreable = status == "READY" or (
        status == "PARTIAL" and confidence >= 60.0
    )
    if not scoreable:
        return (
            f"• 진입 확인: {direction} 신호는 있으나 판정 품질 미충족 "
            f"(상태={status}, 합의도={confidence:.0f}%)"
        )

    try:
        now_kst = _as_kst_datetime(now_kst)
        _, _, session_date = _market_regime_local_clock(mode, now_kst)
        market_state = _market_regime_market_state(mode, session_date)
        if not isinstance(market_state, dict):
            return "• 진입 확인: 저장 상태 조회 대기"

        pending_reconcile = LIVE_CONFIG.get("_AUTO_ON_POSITION_RECONCILE_PENDING") or {}
        if isinstance(pending_reconcile, dict) and pending_reconcile.get(mode):
            return "• 진입 확인: AUTO ON 기존 보유분 방향 대조 중 — 신규 진입 판정 보류"

        trade_state = _decision_engine_trade_state_load()
        if not isinstance(trade_state, dict) or bool(trade_state.get("state_load_error")):
            return "• 진입 확인: 포지션 상태 조회 대기"
        positions = trade_state.get("positions") or {}
        pending_orders = trade_state.get("pending_orders") or {}
        if isinstance(pending_orders.get(mode), dict):
            return "• 진입 확인: 기존 주문 체결·잔고 대조 대기"

        position = positions.get(mode)
        held_direction = _market_regime_position_direction(position)
        if isinstance(position, dict) and held_direction == direction:
            ticker = str(position.get("ticker") or "기존 ETF")
            return (
                f"• 진입 확인: {ticker} 기존 보유 방향과 일치 "
                "— 중복 신규매수 확인 대상 아님"
            )
        if isinstance(position, dict) and held_direction not in ("BULLISH", "BEARISH"):
            return "• 진입 확인: 기존 포지션 방향 확인 대기"

        pending_flip = str(
            market_state.get("pending_flip_direction") or ""
        ).upper().strip()
        if pending_flip == direction:
            phase = "청산 후 재진입 확인"
        elif isinstance(position, dict):
            phase = "방향 전환 확인"
        else:
            last_trade_direction = str(
                market_state.get("last_trade_direction") or ""
            ).upper().strip()
            if last_trade_direction == direction:
                return (
                    f"• 진입 확인: {direction} 당일 매매 기록 있음 "
                    "— 동일 방향 중복 재진입 없음"
                )
            phase = (
                "방향 전환 재진입 확인"
                if last_trade_direction in ("BULLISH", "BEARISH")
                else "최초 진입 확인"
            )

        required = max(1, int(MARKET_REGIME_REVERSAL_CONFIRM_MINUTES or 2))
        candidate = str(
            market_state.get("candidate_direction") or ""
        ).upper().strip()
        try:
            count = max(0, int(market_state.get("candidate_count") or 0))
        except (TypeError, ValueError, OverflowError):
            count = 0

        source_key = str(
            result.get("data_key") or result.get("bar_key") or ""
        ).strip()
        last_source_key = str(market_state.get("last_source_key") or "").strip()
        if source_key and source_key != last_source_key:
            count = count + 1 if candidate == direction else 1
        elif candidate != direction:
            count = 0
        count = min(required, count)

        if count >= required:
            suffix = "방향 확인 완료 — 실제 주문은 AUTO·시간·잔고·위험 조건 별도"
        elif count > 0:
            suffix = "다음 새 완료 표본 확인 대기"
        else:
            suffix = "새 완료 표본 대기"
        return f"• {phase}: {direction} {count}/{required} — {suffix}"
    except Exception as exc:
        logger = globals().get("log_event_keepalive")
        if callable(logger):
            logger(
                f"MARKET_REGIME_CONFIRMATION_STATUS_ERROR_{mode}",
                f"⚠️ [{mode}] 진입 확인 단계 조회 실패 "
                f"| {type(exc).__name__}: {str(exc)[:120]}",
                interval_sec=300,
            )
        return "• 진입 확인: 상태 조회 대기"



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
    """Use SOXL VERTEX_DETECTION_V3 as the sole official USA direction source."""
    output = dict(result) if isinstance(result, dict) else {}
    vertex_signal = (
        output.get("vertex_detection")
        if isinstance(output.get("vertex_detection"), dict) else {}
    )
    reference = {
        "direction": str(output.get("direction") or "NEUTRAL").upper(),
        "status": str(output.get("status") or "DATA_WAIT").upper(),
        "score": _safe_float(output.get("score"), None),
        "confidence": _safe_float(output.get("confidence"), 0.0),
    }
    direction = str(vertex_signal.get("market_direction") or "WAIT").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
    entry_direction = str(vertex_signal.get("entry_direction") or "").upper().strip()
    if entry_direction not in {"BULLISH", "BEARISH"}:
        entry_direction = ""
    source_key = str(vertex_signal.get("source_key") or "").strip()
    data_status = str(vertex_signal.get("data_status") or "").upper().strip()
    if not data_status:
        data_status = "READY" if source_key else "DATA_WAIT"
    entry_risk = (
        dict(vertex_signal.get("entry_risk"))
        if isinstance(vertex_signal.get("entry_risk"), dict) else {
            "status": "WAIT", "allowed": False,
            "reasons": ["VERTEX_ENTRY_RISK_MISSING"],
        }
    )
    entry_risk_allowed = bool(
        str(entry_risk.get("status") or "").upper() == "ALLOW"
        and entry_risk.get("allowed")
    )
    last_confirmed = str(
        vertex_signal.get("last_confirmed_direction")
        or (vertex_signal.get("vertex") or {}).get("last_confirmed_direction")
        or direction
        or "WAIT"
    ).upper().strip()
    if last_confirmed not in {"BULLISH", "BEARISH"}:
        last_confirmed = "WAIT"
    ready_direction = direction in {"BULLISH", "BEARISH"}
    status = (
        "DATA_WAIT" if data_status == "DATA_WAIT" or not source_key
        else "READY" if ready_direction
        else "WAIT"
    )
    reason = str(
        vertex_signal.get("market_direction_reason")
        or vertex_signal.get("reason")
        or "SOXL 완료 1분봉 Vertex 구조 확정 대기"
    )
    output.update({
        "market": "USA",
        "composite_reference": reference,
        "vertex_detection": vertex_signal,
        "direction_source": "VERTEX_DETECTION_V3",
        "signal_authority": "OFFICIAL",
        "observed_market_direction": direction,
        "last_confirmed_direction": last_confirmed,
        "data_status": data_status,
        "direction": direction,
        "market_direction": direction,
        "final_trade_signal": direction,
        "entry_direction": entry_direction,
        "entry_allowed": bool(entry_direction and entry_risk_allowed),
        "entry_risk": entry_risk,
        "status": status,
        "confidence": 100.0 if ready_direction else 0.0,
        "score": (
            100.0 if direction == "BULLISH"
            else -100.0 if direction == "BEARISH"
            else None
        ),
        "data_key": source_key,
        "bar_key": source_key,
        "evaluated": bool(source_key),
        "duplicate_bar": False,
        "structure_confirmed": bool(
            vertex_signal.get("structure_confirmed")
            and entry_direction in {"BULLISH", "BEARISH"}
        ),
        "reason": reason,
    })
    config = globals().get("LIVE_CONFIG")
    if isinstance(config, dict):
        config["TREND_DIRECTION"] = direction
        config["FINAL_SIGNAL_DIRECTION"] = direction
    return output

def _market_regime_usa_str_status_message(result, now_kst=None):
    """Render legacy STR diagnostics; the live ABCD path uses the shared status formatter."""
    result = result if isinstance(result, dict) else {}
    now_kst = _as_kst_datetime(now_kst)
    direction = str(result.get("direction") or "WAIT").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    strategy = result.get("usa_strategy_signal") if isinstance(result.get("usa_strategy_signal"), dict) else {}
    entry_direction = str(result.get("final_trade_signal") or result.get("direction") or "WAIT").upper().strip()
    contract = strategy.get("trade_signal") if isinstance(strategy.get("trade_signal"), dict) else {}
    entry = contract.get("entry") if isinstance(contract.get("entry"), dict) else {}
    entry_ticker = str(entry.get("ticker") or ("SOXL" if entry_direction == "BULLISH" else "SOXS" if entry_direction == "BEARISH" else "")).upper()
    session = str(strategy.get("session") or get_usa_session(now_kst))
    age = _safe_float(strategy.get("soxl_completed_1m_age_sec"), None)
    count = int(_safe_float(strategy.get("soxl_completed_1m_count"), 0) or 0)
    reference = result.get("composite_reference") if isinstance(result.get("composite_reference"), dict) else {}
    reference_score = _safe_float(reference.get("score"), None)
    reference_direction = str(reference.get("direction") or "NEUTRAL").upper()
    score_text = f"{reference_score:+.2f}/100" if reference_score is not None else "산출 대기"
    label = {"BULLISH": "BULLISH 🟢", "BEARISH": "BEARISH 🔴", "WAIT": "WAIT ⏳"}.get(direction, direction)
    light = "🟢" if direction == "BULLISH" else "🔴" if direction == "BEARISH" else "⚪"
    if status == "DATA_WAIT":
        progress = "• 데이터 상태: SOXL KIS 완료 1분봉 대기/지연 — 신규 방향·주문 판정 보류"
    elif status == "INITIALIZING":
        progress = "• 데이터 상태: STR 초기화 — 완료 5분봉 추세 이력 확보 대기"
    elif entry_direction in {"BULLISH", "BEARISH"}:
        action = "상승 추세의 1분 눌림 후 돌파" if entry_direction == "BULLISH" else "상승 고점 이후 반등 고점 실패"
        progress = f"• 신규 확정 신호: {action} — {entry_ticker} 매수(BUY)"
    elif direction == "BULLISH":
        progress = "• 현재 상태: BULLISH 유지 — 새로운 눌림·돌파 조합 대기 (중복 매수 없음)"
    elif direction == "BEARISH":
        progress = "• 현재 상태: BEARISH 유지 — 다음 상승 추세·눌림·돌파 대기"
    else:
        progress = "• 현재 상태: 완료 5분봉 추세 필터와 1분봉 확인 조건 대기"
    reason = str(result.get("reason") or strategy.get("reason") or "STR V1.1 확인 대기")
    probability = strategy.get("probability") if isinstance(strategy.get("probability"), dict) else {}
    probability_values = (
        probability.get("probabilities")
        if isinstance(probability.get("probabilities"), dict) else {}
    )
    probability_horizons = probability.get("horizons") if isinstance(probability.get("horizons"), dict) else {}
    horizon_lines = []
    for horizon in ("1m", "3m", "5m", "10m"):
        horizon_result = probability_horizons.get(horizon) if isinstance(probability_horizons.get(horizon), dict) else {}
        horizon_prob = horizon_result.get("probabilities") if isinstance(horizon_result.get("probabilities"), dict) else {}
        if horizon_prob:
            horizon_lines.append(
                f"{horizon} U{_safe_float(horizon_prob.get('up'), 0.0):.0f}/"
                f"F{_safe_float(horizon_prob.get('flat'), 0.0):.0f}/"
                f"D{_safe_float(horizon_prob.get('down'), 0.0):.0f}%"
            )
    probability_summary = (
        " / ".join(horizon_lines)
        if horizon_lines else
        f"DATA_WAIT — {str(probability.get('reason') or '학습 표본 대기')}"
    )
    probability_gate = (
        strategy.get("probability_gate")
        if isinstance(strategy.get("probability_gate"), dict) else {}
    )
    probability_gate_status = str(probability_gate.get("status") or "DATA_WAIT")
    age_text = f"{age:.0f}s" if age is not None else "N/A"
    return "\n".join([
        f"{light} [USA] [TRADE SIGNAL] [DECISION ENGINE] [STR V1.1] 최종 매매신호: {label}",
        f"• 알고리즘: {USA_STEADY_TREND_REVERSAL_V1_ID} | 판정 상태: {status} | 세션: {session}",
        f"• 참고 추세(매매신호 아님): {str(result.get('observed_market_direction') or strategy.get('observed_direction') or 'WAIT').upper()}",
        f"• 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST | SOXL 완료 1분봉: {count}개 | 최신 봉 경과: {age_text}",
        progress,
        "• 공식 매매 매핑: BULLISH=SOXL 매수 / BEARISH=SOXS 매수",
        "• 진입 기준: 완료 5분봉 EMA5>EMA13·상승 기울기·효율비 필터 + 완료 1분봉 EMA9 눌림 후 직전 3봉 고점 돌파",
        "• 반전 기준: 상승 고점 이후 눌림을 거친 반등 피봇이 직전 기준 상승봉 고가를 넘지 못하면 BEARISH",
        f"• 6개 ETF 종합 점수는 참고용: {score_text} | 참고 모델 방향: {reference_direction} — 공식 방향 판정에는 미반영",
        f"• PROB(SOXL 전용) 1/3/5/10분 상승·횡보·하락: {probability_summary}",
        f"• PROB 신규진입 게이트: {probability_gate_status} — {str(probability_gate.get('reason') or '방향 신호 대기')}",
        f"• 판단 근거: {reason}",
        "• 실제 KIS 주문은 /auto, 거래 세션, 계좌 잔고 대조, 미체결 주문 확인, 위험관리 조건을 모두 통과해야 합니다.",
    ])


def _market_regime_direction_action(direction, mode=None):
    """Map an official direction to its market-specific ETF entry action."""
    normalized = str(direction or "").upper().strip()
    market = str(mode or "").upper().strip()
    if market == "USA":
        return {
            "BULLISH": "BUY SOXL",
            "BEARISH": "BUY SOXS",
            "WAIT": "WAIT",
            "NEUTRAL": "WAIT",
        }.get(normalized, "WAIT")
    # Preserve the legacy/KOR label contract for existing consumers.
    return {
        "BULLISH": "BUY",
        "BEARISH": "SELL",
        "WAIT": "WAIT",
        "NEUTRAL": "WAIT",
    }.get(normalized, "WAIT")


def _market_regime_status_message(
    mode, result, now_kst=None, include_quality_diagnostics=True
):
    """Build the single strategy plug-in direction status; optionally omit diagnostics."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    direction = str(result.get("final_trade_signal") or result.get("direction") or "WAIT").upper()
    status = str(result.get("status") or "DATA_WAIT").upper()
    if (
        str(result.get("direction_algorithm") or "").upper() == COMMON_PATTERN_ENGINE_ID
        or str(result.get("direction_source") or "").upper() == COMMON_PATTERN_ENGINE_ID
    ):
        now_kst = _as_kst_datetime(now_kst)
        common = result.get("common_pattern_engine")
        common = common if isinstance(common, dict) else {}
        strategy_diagnostics = (
            common.get("diagnostics")
            if isinstance(common.get("diagnostics"), dict) else {}
        )
        rapid_risk_alert_active = bool(strategy_diagnostics.get("soxx_rapid_risk_alert"))
        patterns = common.get("patterns") if isinstance(common.get("patterns"), list) else []
        selected = str(common.get("selected_pattern") or "NO_TRADE")
        candidate = str(common.get("candidate_direction") or "WAIT").upper()
        event = bool(common.get("event"))
        trade_cycle_event = bool(common.get("trade_cycle_event"))
        trade_cycle_kind = str(common.get("trade_cycle_kind") or "").upper()
        trade_cycle_slot = common.get("trade_cycle_slot")
        direction_light = "🟢" if direction == "BULLISH" else "🔴" if direction == "BEARISH" else "🟡"
        # A blue WAIT marks the raw EMA candidate moving against the last confirmed
        # direction while the ETF still agrees with that prior direction. It can
        # appear during the two-bar EMA confirmation window; it is display-only.
        if mode == "USA" and direction == "WAIT":
            previous_direction = str(
                strategy_diagnostics.get("last_confirmed_direction") or "WAIT"
            ).upper().strip()
            ema_candidate_direction = str(
                strategy_diagnostics.get("ema_candidate_direction") or "WAIT"
            ).upper().strip()
            etf_confirmation_direction = str(
                strategy_diagnostics.get("etf_confirmation_direction") or "WAIT"
            ).upper().strip()
            if (
                previous_direction in {"BULLISH", "BEARISH"}
                and ema_candidate_direction in {"BULLISH", "BEARISH"}
                and etf_confirmation_direction in {"BULLISH", "BEARISH"}
                and previous_direction != ema_candidate_direction
                and etf_confirmation_direction == previous_direction
            ):
                direction_light = "🔵"
        if direction == "WAIT":
            target = "WAIT"
        elif mode == "KOR":
            target = "KODEX 레버리지 BUY" if direction == "BULLISH" else "KODEX 인버스 BUY"
        else:
            target = "SOXL BUY" if direction == "BULLISH" else "SOXS BUY"
        price = _safe_float(common.get("current_price"), None)
        price_interval = "3분봉" if mode == "USA" else "1분봉"
        price_line = (
            f"• 기준 종목: {common.get('symbol')} | 최신 완료 {price_interval} 종가={price:,.2f}"
            if price is not None
            else f"• 기준 종목: {common.get('symbol')} | 완료 {price_interval} 가격 대기"
        )
        pattern_line = " | ".join(
            f"{item.get('pattern_id')}={item.get('direction', 'WAIT')}"
            for item in patterns if isinstance(item, dict)
        ) or "패턴 검출 대기"
        def _diag_price(key):
            value = _safe_float(strategy_diagnostics.get(key), None)
            return f"{value:.4f}" if value is not None else "N/A"
        def _diag_pct(key):
            value = _safe_float(strategy_diagnostics.get(key), None)
            return f"{value:+.2f}%" if value is not None else "N/A"
        fast_ema_text = _diag_price("trend_fast_ema")
        slow_ema_text = _diag_price("trend_slow_ema")
        ema_spread_text = _diag_pct("trend_ema_spread_pct")
        slow_slope_text = _diag_pct("trend_slow_ema_slope_pct")
        trend_direction = str(
            strategy_diagnostics.get("trend_direction") or "WAIT"
        )
        trend_candidate_direction = str(
            strategy_diagnostics.get("trend_candidate_direction")
            or strategy_diagnostics.get("ema_candidate_direction")
            or trend_direction
        )
        confirmation_passed = strategy_diagnostics.get(
            "trend_confirmation_passed_bars", 0
        )
        confirmation_required = strategy_diagnostics.get(
            "trend_confirmation_required_bars",
            strategy_diagnostics.get("trend_confirmation_bars", 0),
        )
        trend_diagnostic_line = (
            "• EMA 방향 제안 진단: 완료 3분봉 EMA12/EMA26 "
            + f"| 원시후보={trend_candidate_direction} | EMA 확인상태={trend_direction} "
            f"| EMA12={fast_ema_text} | EMA26={slow_ema_text} "
            f"| 간격={ema_spread_text} | EMA26 기울기={slow_slope_text} "
            f"| 연속확인={confirmation_passed}/{confirmation_required}봉 "
            f"| 완료 데이터={strategy_diagnostics.get('completed_3m_bars', 0)}봉"
        )
        etf_score = _safe_float(strategy_diagnostics.get("etf_reference_score"), None)
        etf_delta = _safe_float(strategy_diagnostics.get("etf_reference_score_delta"), None)
        etf_score_text = f"{etf_score:+.2f}점" if etf_score is not None else "N/A"
        etf_delta_text = f"{etf_delta:+.2f}점" if etf_delta is not None else "N/A"
        def _etf_direction_display_label(value):
            normalized = str(value or "WAIT").upper().strip()
            # BULLISH/BEARISH receive their standard lights in the shared
            # formatter below; add WAIT's marker here because this is a diagnostic field.
            return "🟡WAIT" if normalized == "WAIT" else normalized or "🟡WAIT"

        etf_score_direction_label = _etf_direction_display_label(
            strategy_diagnostics.get("etf_reference_score_direction", "WAIT")
        )
        etf_direction_label = _etf_direction_display_label(
            strategy_diagnostics.get("etf_reference_direction", "WAIT")
        )
        etf_diagnostic_line = (
            "• ETF 유니버스 참고 진단: "
            f"점수={etf_score_text} "
            f"| 참고 점수방향={etf_score_direction_label} "
            f"| 최근변화={etf_delta_text} "
            f"| 변화추세={strategy_diagnostics.get('etf_reference_change_direction', 'WAIT')} "
            f"| ETF 방향={etf_direction_label} "
            + "| 공식 방향 판정에는 반영하지 않음"
        )
        rapid = common.get("rapid_move") if isinstance(common.get("rapid_move"), dict) else {}
        if mode == "KOR":
            rapid_status = str(rapid.get("status") or "WAIT").upper()
            rapid_direction = str(rapid.get("direction") or "WAIT").upper()
            rapid_line = (
                f"• KOR 급등락 추가 감시: {rapid_direction} | 상태={rapid_status} "
                f"| {rapid.get('reason') or '급등락 후속 확정 신호 대기'} "
                "| 방향 변경은 완료 3분봉 BOS만 결정하며, 추가 매매는 BOS와 같은 방향일 때만 허용"
            )
        else:
            rapid_line = (
                f"⚠️ [SOXX RAPID RISK] {rapid.get('direction') or 'WAIT'} "
                f"| {rapid.get('reason') or strategy_diagnostics.get('soxx_rapid_reason') or 'SOXX 급변 기준 미도달'} "
                "| 위험 관찰 전용 — BOS 공식 방향은 변경하지 않음"
                if rapid_risk_alert_active else
                f"• SOXX 급변 위험 감시: {rapid.get('direction') or 'WAIT'} "
                f"| {rapid.get('reason') or '±1.00%/1m, ±1.25%/2m, ±1.50%/3m 미도달'}"
            )
        if mode == "KOR" and trade_cycle_event:
            if trade_cycle_kind == "RAPID_EXTRA":
                cycle_label = "급등락 추가 매매 1회"
            else:
                cycle_label = {
                    1: "장초반 정규 매매 1/3",
                    2: "11:30 정규 매매 2/3",
                    3: "14:30 정규 매매 3/3",
                }.get(trade_cycle_slot, "정규 매매 사이클")
            event_line = (
                f"• 매매 사이클: {cycle_label} | {candidate} "
                "— 기존 보유 매도 → KIS 잔고 0주 확인 → 재매수"
            )
        elif event:
            event_line = f"• 신규 방향 이벤트: 확정 {candidate} — 중간 제어기 통과"
        else:
            event_line = (
                f"• 신규 방향 이벤트: 없음 | 후보={candidate} "
                f"| 제어={common.get('coordinator_status') or 'WAIT'}"
            )
        direction_label = (
            "🔵WAIT"
            if mode == "USA" and direction == "WAIT" and direction_light == "🔵"
            else direction
        )
        if mode in {"USA", "KOR"}:
            def _compact_direction(value):
                normalized = str(value or "WAIT").upper().strip()
                return normalized if normalized in {"BULLISH", "BEARISH"} else "WAIT"

            ema_status = _compact_direction(
                strategy_diagnostics.get("ema_direction") or trend_direction
            )
            bos_status = _compact_direction(
                strategy_diagnostics.get("bos_confirmation_direction", "WAIT")
            )
            if status == "DATA_WAIT":
                short_reason = "완료 3분봉 BOS 데이터 확인 대기"
            elif bos_status not in {"BULLISH", "BEARISH"}:
                short_reason = "BOS 구조 돌파 신호 대기"
            elif bos_status != direction:
                short_reason = "공식 방향과 BOS 진단 불일치 — 확인 대기"
            else:
                short_reason = f"BOS 단독 공식 방향={direction} (EMA 참고={ema_status})"

            algorithm = (
                "KOR_BOS_3M_ONLY_V1" if mode == "KOR"
                else "USA_BOS_3M_ONLY_V1"
            )
            symbol = str(common.get("symbol") or ("069500" if mode == "KOR" else "SOXL"))
            lines = [
                f"{direction_light} [{mode}] [DIRECTION] [{algorithm}] 공식 방향: {direction_label}",
                f"EMA = {ema_status}",
                f"BOS = {bos_status}",
                (
                    f"매매 = {target} | {symbol} {price:,.2f} | "
                    f"{now_kst:%H:%M} KST"
                    if price is not None
                    else f"매매 = {target} | 가격 대기 | {now_kst:%H:%M} KST"
                ),
                f"사유 = {short_reason}",
            ]

            if mode == "USA":
                # ETF Universe remains a diagnostic inventory only.
                etf_universe_message = _market_regime_etf_universe_log_message(
                    "USA", result, now_kst=now_kst,
                )
                etf_universe_lines = etf_universe_message.splitlines()

                def _compact_usa_etf_telegram_row(line):
                    if not line.lstrip().startswith("- "):
                        return line
                    score_index = line.find("점수=")
                    if score_index >= 0:
                        score_separator = line.rfind(" | ", 0, score_index)
                        if score_separator >= 0:
                            return line[:score_separator]
                    return line

                etf_universe_detail = [
                    _compact_usa_etf_telegram_row(line)
                    for line in etf_universe_lines[1:-1]
                ]
                if etf_universe_detail:
                    lines.extend(["", "📊 [ETF UNIVERSE 상세]"])
                    lines.extend(etf_universe_detail)
                if rapid_risk_alert_active:
                    lines.append(
                        f"⚠️ SOXX 급변 위험 = {rapid.get('direction') or 'WAIT'}"
                    )
            else:
                cycle_count = int(
                    _safe_float(
                        strategy_diagnostics.get("daily_direction_change_count"), 0
                    ) or 0
                )
                if trade_cycle_event:
                    if trade_cycle_kind == "RAPID_EXTRA":
                        cycle_label = "급등락 추가 매매 1회"
                    else:
                        cycle_label = {
                            1: "장초반 정규 매매 1/3",
                            2: "11:30 정규 매매 2/3",
                            3: "14:30 정규 매매 3/3",
                        }.get(trade_cycle_slot, "정규 매매 사이클")
                    event_line = (
                        f"• 매매 사이클: {cycle_label} | {candidate} "
                        "— 기존 보유 매도 → KIS 잔고 0주 확인 → 재매수"
                    )
                elif event:
                    event_line = (
                        f"• 공식 방향 갱신: {candidate} — 현재 매매 시간대가 아니므로 주문 없음"
                    )
                else:
                    event_line = (
                        "• 매매 사이클 대기 | "
                        f"오늘 사용={cycle_count}/3 | "
                        f"상태={strategy_diagnostics.get('coordinator_status') or 'WAIT'}"
                    )
                lines.extend([
                    "• 공식 방향 기준: KODEX 200(069500) 완료 3분봉 BOS 단독으로 BULLISH/BEARISH/WAIT를 결정합니다.",
                    "• EMA12/EMA26은 기존 계산을 유지하며 참고 진단으로만 표시합니다. EMA가 BOS 방향을 차단하거나 변경하지 않습니다.",
                    "• ETF 유니버스와 기타 시장 지표는 참고 정보이며 공식 방향에 반영하지 않습니다.",
                    f"• 정규 매매 횟수: 장초반·11:30·14:30 각 1회 | 사용={cycle_count}/3",
                    "• 급등락 추가 매매: "
                    + ("사용" if strategy_diagnostics.get("exception_flip_used") else "미사용")
                    + " (일 1회, BOS 방향과 일치하는 확정 신호만)",
                    event_line,
                    "• 방향 반전 시에도 기존 보유 매도 → KIS 잔고 0주 확인 → 반대 ETF 매수 순서를 유지합니다.",
                    "• AUTO·계좌 대조·미체결 주문·세션·손실 제한 등 기존 주문 보호 조건은 그대로 적용합니다.",
                ])
        else:
            lines = [
                f"{direction_light} [{mode}] [DIRECTION] [{result.get('direction_algorithm') or COMMON_PATTERN_ENGINE_ID}] 공식 방향: {direction_label}",
                f"• 매매 결정: {target} | 상태={status} | 평가 시각={now_kst:%Y-%m-%d %H:%M:%S} KST",
                price_line,
                (
                    f"• 공식 엔진: 완료 3분봉 BOS 단독 "
                    f"| BOS={strategy_diagnostics.get('bos_confirmation_direction', 'WAIT')} "
                    f"| EMA 참고={trend_direction} | 공식방향={direction}"
                    if mode == "USA"
                    else f"• 선택 패턴: {selected} | 추세 편향={common.get('trend_bias') or 'WAIT'}"
                ),
                f"• 판정 근거: {result.get('reason') or '공통 패턴 대기'}",
                *([trend_diagnostic_line, etf_diagnostic_line] if mode == "USA" else []),
                *([
                    "• 공식 방향 기준: SOXL 완료 3분봉 BOS 단독으로 BULLISH/BEARISH/WAIT를 결정합니다.",
                    "• EMA12/EMA26 계산과 임계값은 그대로 유지하며 참고 진단으로만 표시합니다.",
                    "• EMA 또는 ETF 데이터 부족·불일치는 BOS 공식 방향을 차단하지 않습니다. BOS 데이터가 부족·지연되면 DATA_WAIT입니다.",
                    "• ETF 유니버스는 참고 진단 전용이며 SOXX 급변은 별도 위험 관찰입니다. 둘 다 BOS 공식 방향을 변경하지 않습니다.",
                    "• 신규 매수 위험 차단은 별도 USA FLASH CRASH GUARD가 독립적으로 판단합니다."
                ] if mode == "USA" else [
                    f"• 매매 횟수 제한: KST 장초반·11:30·14:30 구간 각 1회 ({common.get('daily_direction_change_count', 0)}/3회) | 공식 방향은 확인 신호에 따라 갱신"
                    + (" + 급등락 추가 1회 사용" if common.get("exception_flip_used") else " | 급등락 추가 1회 가능")
                ]),
                event_line,
                *([f"• 세부 검출: {pattern_line}", rapid_line] if mode == "KOR" else [rapid_line]),
                *([] if mode == "USA" else [
                    "• 15분 단기 추세는 참고 전용이며 공식 방향을 단독 변경하지 않습니다."
                ]),
                *(["• 여섯 ETF 점수는 KOR 참고 맥락이며 KOR 공식 방향을 변경하지 않습니다."] if mode == "KOR" else []),
                "• 주문은 기존 /auto·세션·잔고·미체결·손실 제한·매도 후 잔고 0 확인 절차를 통과해야 합니다.",
            ]
        message = chr(10).join(lines)
        # Color complete direction labels for quick visual scanning.
        # This is display-only; raw direction values used by trading remain unchanged.
        message = re.sub(
            r"(?<![A-Z0-9_])BULLISH(?![A-Z0-9_])",
            "🟢 BULLISH",
            message,
        )
        message = re.sub(
            r"(?<![A-Z0-9_])BEARISH(?![A-Z0-9_])",
            "🔴 BEARISH",
            message,
        )
        # Color every complete WAIT label in the shared Telegram/worksheet message.
        # Keep an explicitly classified blue WAIT; otherwise use the yellow WAIT light.
        # Underscore-delimited machine identifiers such as WAIT_FOR_CONFIRMATION are excluded.
        message = re.sub(
            r"(?<![A-Z0-9_])(?P<existing_light>🔵|🟡)?(?P<direction>WAIT)(?![A-Z0-9_])",
            lambda match: f"{match.group('existing_light') or '🟡'}{match.group('direction')}",
            message,
        )
        return message
    if mode == "USA" and str(result.get("direction_source") or "").upper() in {
        "USA_RAPID_FIRST_CONSENSUS_V1"
    }:
        now_kst = _as_kst_datetime(now_kst)
        score_model = result.get("score_model") if isinstance(result.get("score_model"), dict) else {}
        score = _safe_float(
            result.get("usa_etf_score_reference_score", result.get("score")), None
        )
        bullish_consensus = _safe_float(score_model.get("bullish_consensus"), 0.0)
        bearish_consensus = _safe_float(score_model.get("bearish_consensus"), 0.0)
        consensus_threshold = _safe_float(score_model.get("consensus_threshold"), 60.0)
        score_text = f"{score:+.2f}/100" if score is not None else "N/A"
        target = "SOXL BUY" if direction == "BULLISH" else "SOXS BUY" if direction == "BEARISH" else "WAIT"
        light = "🟢" if direction == "BULLISH" else "🔴" if direction == "BEARISH" else "🟡"
        consensus_line = (
            f"• ETF 합의 점수(급등락 미확정 시 대체 기준): {score_text} | "
            f"BULLISH={bullish_consensus:.1f}% | "
            f"BEARISH={bearish_consensus:.1f}% | 기준={consensus_threshold:.0f}%"
        )
        common = result.get("common_pattern_engine")
        common = common if isinstance(common, dict) else {}
        rapid = common.get("rapid_move") if isinstance(common.get("rapid_move"), dict) else {}
        rapid_line = (
            f"• 급변 위험관찰(공식 방향 영향 없음): {rapid.get('direction') or 'WAIT'} | "
            f"{rapid.get('reason') or '완료 SOXL 1분봉 급변 미확정'}"
        )
        source_pattern = str(
            score_model.get("official_source_pattern")
            or common.get("selected_pattern")
            or "USA_DIRECTION_HOLD"
        )
        reason = str(result.get("reason") or "급등락·ETF 합의 기준 확인 대기")
        pending_direction = str(common.get("pending_direction") or "").upper().strip()
        pending_count = int(_safe_float(common.get("pending_confirmation_count"), 0) or 0)
        reversal_line = (
            f"• 방향 전환 확인: {pending_direction} {pending_count}/2 완료 1분봉 "
            f"| 현재 공식 방향 {direction} 유지"
            if pending_direction in {"BULLISH", "BEARISH"} and pending_count > 0
            else "• 방향 안정화: 완료 3분봉 BOS 단독 판정으로 공식 방향을 확정합니다."
        )
        lines = [
            f"{light} [USA] [DIRECTION] [PATTERN_DETECT_V1] 공식 방향: {direction}",
            f"• 매매 결정: {target} | 상태={status} | 평가 시각={now_kst:%Y-%m-%d %H:%M:%S} KST",
            f"• 공식 선택: {source_pattern} | SOXX 급변 위험관찰={bool(score_model.get('soxx_rapid_risk_alert'))}",
            rapid_line,
            consensus_line,
            f"• 판정 근거: {reason}",
            reversal_line,
            "• 공식 방향: 완료 3분봉 BOS 단독; EMA12/EMA26 및 ETF 유니버스는 참고 진단 전용.",
            "• ETF 유니버스 점수는 참고용이며 공식 방향 판정·진입 신호에 반영하지 않습니다.",
            "• 확정 방향이 없을 때는 마지막으로 확정된 공식 방향을 유지하고, 데이터가 유효하지 않으면 WAIT 합니다.",
            "• 주문은 /auto·세션·잔고·미체결·손실 제한·매도 후 잔고 0 확인 절차를 통과해야 합니다.",
        ]
        return chr(10).join(lines)

    def _price_direction_light(current_price, previous_close, *, inverse_adjustment=False):
        """Use the factor scorer's market-impact orientation for the price light."""
        if current_price is None or previous_close is None or previous_close <= 0.0:
            return "🟡"
        delta = current_price - previous_close
        if inverse_adjustment:
            delta = -delta
        if abs(delta) <= 1e-9:
            return "🟡"
        return "🟢" if delta > 0.0 else "🔴"
    if (
        str(result.get("direction_source") or "").upper() == MARKET_REGIME_ABCD_ID
        and not include_quality_diagnostics
    ):
        now_kst = _as_kst_datetime(now_kst)
        abcd = result.get("market_regime_abcd") if isinstance(result.get("market_regime_abcd"), dict) else {}
        strategy = str(abcd.get("selected_strategy") or "D").upper()
        strategy_names = {
            "A": "A 추세 추종", "B": "B 변동성 확대",
            "C": "C 거래량 돌파", "D": "D 신규 진입 금지",
        }
        observed = str(abcd.get("regime_direction") or abcd.get("candidate_direction") or "WAIT").upper()
        if observed not in {"BULLISH", "BEARISH"}:
            observed = "WAIT"
        final_signal = direction if direction in {"BULLISH", "BEARISH"} else "WAIT"
        if not (
            status == "READY"
            and strategy in {"A", "B", "C"}
            and bool(abcd.get("entry_allowed"))
            and final_signal in {"BULLISH", "BEARISH"}
        ):
            final_signal = "WAIT"
        rapid = abcd.get("rapid") if isinstance(abcd.get("rapid"), dict) else {}
        sideways = abcd.get("sideways") if isinstance(abcd.get("sideways"), dict) else {}
        calibration = abcd.get("calibration") if isinstance(abcd.get("calibration"), dict) else {}
        entry_risk = abcd.get("entry_risk") if isinstance(abcd.get("entry_risk"), dict) else {}
        reason = str(abcd.get("reason") or result.get("reason") or "ABCD 방향 대기")
        session = get_usa_session(now_kst) if mode == "USA" else (
            "REGULAR" if now_kst.weekday() < 5
            and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
            and dtime(9, 0) <= now_kst.time().replace(tzinfo=None) < dtime(15, 30)
            else "CLOSED"
        )
        light = "🟢" if final_signal == "BULLISH" else "🔴" if final_signal == "BEARISH" else "🟡"
        signal_display = (
            f"{strategy}-{light} {final_signal}"
            if final_signal in {"BULLISH", "BEARISH"}
            else "🟡WAIT"
        )
        mapped_ticker = (
            "069500" if mode == "KOR" and final_signal == "BULLISH"
            else "114800" if mode == "KOR" and final_signal == "BEARISH"
            else "SOXL" if mode == "USA" and final_signal == "BULLISH"
            else "SOXS" if mode == "USA" and final_signal == "BEARISH"
            else "WAIT"
        )
        lines = [
            f"{light} [{mode}] [DIRECTION] [DECISION ENGINE] [MARKET REGIME ABCD] 최종 매매신호: {signal_display}",
            f"• 공식 방향: {signal_display} | 판정 상태: {status} | 선택 전략: {strategy} ({strategy_names.get(strategy, strategy)})",
            f"• 시장 레짐: {abcd.get('regime') or 'DATA_WAIT'} | 관측 방향: {observed} | 대상: {mapped_ticker}",
            f"• 진입 확인: ready={bool(abcd.get('entry_signal_ready'))} confirmed={bool(abcd.get('entry_signal_confirmed'))} allowed={bool(abcd.get('entry_allowed'))}",
            f"• 보정: {calibration.get('status') or 'WAIT'} | 1m/3m 표본={min(int(calibration.get('rapid_1m_samples') or 0), int(calibration.get('rapid_3m_samples') or 0))}",
            f"• D 위험 차단: rapid={bool(rapid.get('active'))} sideways={bool(sideways.get('active'))}",
            f"• USA 진입 손실방지: {entry_risk.get('status') or 'N/A'}" if mode == "USA" else "• KOR 진입 위험: 공통 주문·계좌 위험 게이트 적용",
            f"• 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST | 세션: {session}",
            f"• 판정 근거: {reason}",
            "• 공식 방향·워크시트·자동매매는 모두 이 최종 신호 하나를 사용합니다. 실제 주문은 /auto·세션·계좌·주문·위험 게이트를 별도 통과해야 합니다.",
        ]
        lines.insert(
            1,
            f"• 매매 결정: {_market_regime_direction_action(final_signal, mode)}",
        )
        return "\n".join(lines)
    if mode == "USA" and str(result.get("direction_source") or "").upper() == USA_STEADY_TREND_REVERSAL_V1_ID:
        return _market_regime_usa_str_status_message(result, now_kst=now_kst)
    is_usa_vertex_direction = (
        mode == "USA"
        and str(result.get("direction_source") or "") == "VERTEX_DETECTION_V3"
    )
    is_kor_vertex_direction = (
        mode == "KOR"
        and str(result.get("direction_source") or "") == "VERTEX_DETECTION_V3"
    )
    reference = (
        result.get("composite_reference")
        if isinstance(result.get("composite_reference"), dict) else {}
    )
    score = _safe_float(
        reference.get("score") if (is_usa_vertex_direction or is_kor_vertex_direction) else result.get("score"),
        None,
    )
    now_kst = _as_kst_datetime(now_kst)
    if mode == "KOR":
        local_clock = now_kst.time().replace(tzinfo=None)
        trading_day = now_kst.weekday() < 5 and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
        session = "REGULAR" if trading_day and dtime(9, 0) <= local_clock < dtime(15, 30) else "CLOSED"
    else:
        session = get_usa_session(now_kst)
    labels = {
        "BULLISH": "BULLISH 🟢", "BEARISH": "BEARISH 🔴",
        "NEUTRAL": "NEUTRAL 🟡", "WAIT": "WAIT ⏳",
    }
    direction_light = {
        "BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡", "WAIT": "🟡",
    }.get(direction, "🟡")
    score_text = f"{score:+.2f}/100" if score is not None else "산출 불가"
    confidence = _safe_float(
        reference.get("confidence") if (is_usa_vertex_direction or is_kor_vertex_direction) else result.get("confidence"),
        None,
    )
    confidence_text = (
        f"{confidence:.0f}%"
        if status in {"READY", "PARTIAL"} and confidence is not None
        else "산출 보류"
    )
    if is_usa_vertex_direction:
        reference_direction = str(reference.get("direction") or "NEUTRAL").upper()
        reference_confidence = _safe_float(reference.get("confidence"), 0.0)
        reference_confidence_text = (
            f"{reference_confidence:.0f}%"
            if reference.get("status") in {"READY", "PARTIAL"} else "산출 보류"
        )
        vertex_signal = (
            result.get("vertex_detection")
            if isinstance(result.get("vertex_detection"), dict) else {}
        )
        vertex = vertex_signal.get("vertex") if isinstance(vertex_signal.get("vertex"), dict) else {}
        entry_direction = str(vertex_signal.get("entry_direction") or "").upper()
        if direction == "BULLISH":
            if bool(vertex.get("direction_changed")):
                progress = "• 진입 단계: 새 역피봇 고점 상승으로 BULLISH 전환 — 보유 SOXS 매도 후 SOXL 매수(BUY)"
            elif entry_direction == "BULLISH":
                progress = "• 진입 단계: 복원된 BULLISH 방향의 첫 진입 — SOXL 매수(BUY)"
            else:
                progress = "• 진입 단계: BULLISH 유지 — 다음 역피봇 고점 비교 대기 (추가 매수 없음)"
        elif direction == "BEARISH":
            if bool(vertex.get("direction_changed")) and str(vertex.get("trigger_type") or "") == "LOWER_STANDARD_PIVOT_LOW":
                progress = "• 진입 단계: 정피봇 저점 두 개 비교에서 최신 저점 하락 — 보유 SOXL 매도 후 SOXS 매수(BUY)"
            elif bool(vertex.get("direction_changed")):
                progress = "• 진입 단계: 정피봇 저점 하락으로 BEARISH 전환 — 보유 SOXL 매도 후 SOXS 매수(BUY)"
            elif entry_direction == "BEARISH":
                progress = "• 진입 단계: 복원된 BEARISH 방향의 첫 진입 — SOXS 매수(BUY)"
            else:
                progress = "• 진입 단계: BEARISH 유지 — 다음 역피봇 고점 상승 확인 대기 (추가 매수 없음)"
        else:
            last_confirmed = str(
                vertex_signal.get("last_confirmed_direction")
                or vertex.get("last_confirmed_direction")
                or vertex.get("previous_direction")
                or "WAIT"
            ).upper().strip()
            if status == "DATA_WAIT" and last_confirmed in {"BULLISH", "BEARISH"}:
                progress = (
                    f"• 현재 데이터: DATA_WAIT — 마지막 확정 방향 {last_confirmed} 보존 "
                    "| 신규 방향·진입·반전 판정 및 주문 신호 없음"
                )
            else:
                progress = (
                    "• 진입 단계: 역피봇 고점·정피봇 저점 비교 대기 — "
                    + str(vertex.get("reason") or "완료 1분봉 6개(좌4·우2) 피봇 확정 대기")
                )
        previous_pivot = vertex.get("previous_pivot_high")
        latest_pivot = vertex.get("latest_pivot_high")
        previous_pivot_low = vertex.get("previous_pivot_low")
        latest_pivot_low = vertex.get("latest_pivot_low")
        previous_price = _safe_float((previous_pivot or {}).get("price"), None)
        latest_price = _safe_float((latest_pivot or {}).get("price"), None)
        previous_text = f"{previous_price:,.4f}" if previous_price is not None else "N/A"
        latest_text = f"{latest_price:,.4f}" if latest_price is not None else "N/A"
        previous_low_price = _safe_float((previous_pivot_low or {}).get("price"), None)
        latest_low_price = _safe_float((latest_pivot_low or {}).get("price"), None)
        previous_low_text = f"{previous_low_price:,.4f}" if previous_low_price is not None else "N/A"
        latest_low_text = f"{latest_low_price:,.4f}" if latest_low_price is not None else "N/A"
        direction_threshold = _safe_float(vertex.get("minimum_direction_change_pct"), 0.20)
        reversal_threshold = _safe_float(vertex.get("min_pivot_reversal_pct"), 0.25)
        lines = [
            f"{direction_light} [USA] [DIRECTION] [DECISION ENGINE] [VERTEX DETECTION] 최종 방향: {labels.get(direction, direction)}",
            f"• 판정 상태: {status} | 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            progress,
            (
                f"• 마지막 확정 방향: {vertex_signal.get('last_confirmed_direction')}"
                if status == "DATA_WAIT" and vertex_signal.get("last_confirmed_direction")
                else "• 현재 공식 방향은 최신 완료봉으로 확인됨"
            ),
            f"• 역피봇 고점 비교: 이전 {previous_text} → 최신 {latest_text}",
            f"• 정피봇 저점 비교: 이전 {previous_low_text} → 최신 {latest_low_text}",
            f"• 6개 ETF 통합 점수(참고용): {score_text} | 참고 모델 방향: {reference_direction} | 합의도: {reference_confidence_text} — 공식 방향 판정에는 미반영",
            f"• 공식 기준: 역피봇 고점 상승 ≥{direction_threshold:.2f}%=BULLISH | 정피봇 저점 하락 ≥{direction_threshold:.2f}%=BEARISH (반전/반등 {reversal_threshold:.2f}%, 좌4·우2)",
            (
                f"• SOXL 데이터: 완료 1분봉 {vertex_signal.get('soxl_completed_1m_count', 'N/A')}개 "
                f"| 피봇 확인 좌4(후보 포함)·우2 "
                f"| 최신 1분봉 시각 {vertex_signal.get('soxl_completed_bar_timestamp') or vertex_signal.get('soxl_completed_1m_timestamp') or 'N/A'}"
                + (
                    f" | 최신 완료봉 지연 {float(vertex_signal.get('soxl_completed_1m_age_sec')):.0f}초"
                    if _safe_float(vertex_signal.get("soxl_completed_1m_age_sec"), None) is not None
                    else ""
                )
            ),
            (
                f"• 구조 돌파 확인: {vertex.get('trigger_type')} | 기준가={_safe_float(vertex.get('breakout_level'), 0.0):,.4f}"
                if vertex.get("breakout_confirmed") else
                f"• 구조 판정: 역피봇 고점 상승 ≥{direction_threshold:.2f}%=BULLISH | 정피봇 저점 하락 ≥{direction_threshold:.2f}%=BEARISH | 반전/반등 {reversal_threshold:.2f}% · 좌4·우2"
            ),
            "• 항목별 ETF 점수 (참고용 — 최종 방향 및 주문 판정에 미반영)",
            "• 참고 점수 계산: 완료봉 추세 60% + 확인된 1m/5m/15m 모멘텀 40%",
        ]
    elif is_kor_vertex_direction:
        vertex_signal = (
            result.get("vertex_detection")
            if isinstance(result.get("vertex_detection"), dict) else {}
        )
        vertex = vertex_signal.get("vertex") if isinstance(vertex_signal.get("vertex"), dict) else {}
        entry_direction = str(vertex_signal.get("entry_direction") or "").upper()
        previous_high = vertex.get("previous_pivot_high")
        latest_high = vertex.get("latest_pivot_high")
        previous_low = vertex.get("previous_pivot_low")
        latest_low = vertex.get("latest_pivot_low")

        direction_threshold = _safe_float(vertex.get("minimum_direction_change_pct"), 0.15)
        reversal_threshold = _safe_float(vertex.get("min_pivot_reversal_pct"), 0.18)

        def _kor_pivot_text(item):
            if not isinstance(item, dict):
                return "N/A"
            value = _safe_float(item.get("price"), None)
            return f"{value:,.2f}" if value is not None and value > 0 else "N/A"

        if direction == "BULLISH":
            official_basis = "BULLISH — 새 역피봇 고점이 이전보다 상승"
            target = f"KODEX 200 ({KOR_LEV})"
            trade_action = "KODEX 인버스 매도 → 실제 잔고 0주 확인 → KODEX 200 매수(BUY)"
        elif direction == "BEARISH":
            official_basis = "BEARISH — 새 정피봇 저점이 이전보다 하락"
            target = f"KODEX 인버스 ({KOR_INV})"
            trade_action = "KODEX 200 매도 → 실제 잔고 0주 확인 → KODEX 인버스 매수(BUY)"
        else:
            official_basis = "WAIT — 완료 1분봉 피봇 확정 대기"
            target = "관망"
            trade_action = "좌4·우2 완료봉 구조 확정 대기"

        if entry_direction in {"BULLISH", "BEARISH"}:
            progress = f"• 신호: {entry_direction} 신규 확정 — {target} 매수(BUY)"
        elif direction in {"BULLISH", "BEARISH"}:
            progress = f"• 진입 단계: {direction} 유지 — 반대 방향의 다음 확정 버텍스 대기"
        else:
            progress = f"• 판정 대기: {vertex.get('reason') or 'KODEX 200 완료 1분봉 데이터 확인 중'}"

        lines = [
            f"{direction_light} [KOR] [DIRECTION] [DECISION ENGINE] [VERTEX DETECTION V3] 공식 방향: {labels.get(direction, direction)}",
            f"• 판정 상태: {status} | 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            f"• 공식 방향 근거: {official_basis}",
            progress,
            f"• 역피봇 고점: {_kor_pivot_text(previous_high)} → {_kor_pivot_text(latest_high)}",
            f"• 정피봇 저점: {_kor_pivot_text(previous_low)} → {_kor_pivot_text(latest_low)}",
            f"• 판정 기준: KODEX 200 완료 1분봉 6개 구조(좌4·우2), 종가 반전/반등 {reversal_threshold:.2f}%, 피봇 간 방향 변화 {direction_threshold:.2f}%, 최소 간격 3분",
            "• 급변 기준: 완료 1분봉 1분 ±1.00% / 2분 ±1.25% / 3분 ±1.50% — V3 방향 조정기를 통과한 신호만 인정",
            f"• KODEX 200 데이터: 완료 1분봉 {vertex_signal.get('completed_1m_bar_count', 'N/A')}개 | 최신 봉 {vertex_signal.get('completed_1m_bar_timestamp') or 'N/A'} | 지연 {_safe_float(vertex_signal.get('completed_1m_bar_age_sec'), 0.0):.0f}초",
            f"• 점수 엔진은 참고용: {score_text} | 참고 방향={reference.get('direction', 'N/A')} | 합의도={_safe_float(reference.get('confidence'), 0.0):.0f}% — 공식 방향·주문 판정에는 미반영",
            f"• 방향 전환 주문 순서: {trade_action}",
            "• 실제 주문은 /auto, 워크시트 시간, 세션, KIS 잔고·미체결 및 위험 검증을 별도로 통과해야 합니다.",
        ]
    else:
        lines = [
            f"{direction_light} [{mode}] [DIRECTION] [DECISION ENGINE] 총점 {score_text} | 현재 상태: {labels.get(direction, direction)}",
            f"• 판정 상태: {status} | 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            _market_regime_confirmation_progress(mode, result, now_kst=now_kst),
            f"• 방향 합의도: {confidence_text} (가중치 기준 동일 방향 지지율; 예측 확률 아님)",
            "• 항목별 평가 점수 (시장기여 점수 / 전체 가중치)",
            "• 계산 방식: 공통 예측엔진 | 완료봉 추세 60% + 확인된 1m/5m/15m 모멘텀 40% | "
            + (
                "USA 결측 ETF 비중 재배분(QQQ→SOXX→VIXY→IEF→USO→UUP) | "
                if mode == "USA" else "미수신 가중치는 0점 | "
            )
            + "모멘텀 미수신은 추세 점수 사용",
        ]
        if mode == "USA":
            target_ticker = (
                "SOXL" if direction == "BULLISH"
                else "SOXS" if direction == "BEARISH" else "WAIT"
            )
            if direction in {"BULLISH", "BEARISH"}:
                lines.append(
                    f"• 공식 매수 대상: {target_ticker} BUY "
                    "| BULLISH=SOXL · BEARISH=SOXS"
                )
            lines.append("• ETF 신호등: 파랑=신선도 기준 미달·점수 제외 | 첫째=전일 종가 대비 시장방향 환산 | 둘째=직전 로그 가격 대비 상승·하락")
        lines.append("  - 시장방향 역방향 보정: VIXY·USO·UUP (IEF는 정방향)")

    if mode in {"KOR", "USA"}:
        lines.insert(
            1,
            f"• 매매 결정: {_market_regime_direction_action(direction, mode)}",
        )

    if is_kor_vertex_direction:
        return "\n".join(lines)

    factors = details.get("component_scores") if isinstance(details.get("component_scores"), dict) else {}
    weights = details.get("factor_weights") if isinstance(details.get("factor_weights"), dict) else {}
    effective_weights = (
        details.get("effective_factor_weights")
        if isinstance(details.get("effective_factor_weights"), dict) else {}
    )
    rows = details.get("factor_rows") if isinstance(details.get("factor_rows"), dict) else {}
    if mode == "KOR":
        factor_labels = {
            "K200F": "KOSPI200 선물",
            "SAMSUNG": "삼성전자",
            "SK_HYNIX": "SK하이닉스",
            "US_MARKET": "미국시장 종합",
            "FOREIGN_FLOW": "외국인 선물·현물 수급",
            "USDKRW": "원/달러 환율",
        }

        for key in (
            "K200F", "SAMSUNG", "SK_HYNIX",
            "US_MARKET", "FOREIGN_FLOW", "USDKRW",
        ):
            value = _safe_float(factors.get(key), None)
            row = rows.get(key) if isinstance(rows.get(key), dict) else {}
            displayed_contribution = (
                _safe_float(f"{value:.1f}", None)
                if value is not None else None
            )
            contribution_light = (
                "🟢" if displayed_contribution is not None and displayed_contribution > 0.0
                else "🔴" if displayed_contribution is not None and displayed_contribution < 0.0
                else "🟡"
            )
            factor_weight = _safe_float(weights.get(key), 0.0)
            effective_weight = _safe_float(
                effective_weights.get(key, factor_weight), factor_weight
            )
            if value is None:
                reason = str(row.get("reason") or row.get("trend_reason") or "").strip()
                suffix = f"N/A ({reason})" if reason else "N/A"
            else:
                raw_signal_score = _safe_float(row.get("raw_signal_score"), value)
                raw_label = f"{raw_signal_score:+.1f}→{value:+.1f}"
                weight_label = (
                    f"{factor_weight:.0f}%"
                    if abs(factor_weight - round(factor_weight)) < 0.05
                    else f"{factor_weight:.1f}%"
                )
                if effective_weight + 0.001 < factor_weight:
                    weight_label += f"(합의 {effective_weight:.1f}%)"
                weighted_contribution = value * factor_weight / 100.0
                suffix = (
                    f"{raw_label} | {weight_label} 반영 "
                    f"{weighted_contribution:+.2f}점"
                )
            price_suffix = ""
            if key in {"K200F", "SAMSUNG", "SK_HYNIX", "USDKRW"}:
                price = _safe_float(
                    row.get("last_value", row.get("last")), None
                )
                previous_close = _safe_float(row.get("previous_close"), None)
                previous_cycle = str(
                    row.get("previous_close_cycle_key") or ""
                ).strip()
                if price is not None and price > 0:
                    previous_date = (
                        f"{previous_cycle[5:7]}/{previous_cycle[8:10]}"
                        if len(previous_cycle) >= 10
                        and previous_cycle[4:5] == "-"
                        else "전일"
                    )
                    if key == "K200F":
                        if previous_close is not None and previous_close > 0:
                            change = price - previous_close
                            change_pct = change / previous_close * 100.0
                            amount_text = f"{change:+.2f}pt"
                            price_suffix = (
                                f" | {price:,.2f}pt "
                                f"({change_pct:+.2f}%, {amount_text} vs "
                                f"{previous_date} {previous_close:,.2f}pt)"
                            )
                        else:
                            price_suffix = f" | {price:,.2f}pt"
                    elif key == "USDKRW":
                        if previous_close is not None and previous_close > 0:
                            change = price - previous_close
                            change_pct = change / previous_close * 100.0
                            amount_text = (
                                f"+₩{abs(change):,.2f}"
                                if change >= 0 else f"-₩{abs(change):,.2f}"
                            )
                            price_suffix = (
                                f" | ₩{price:,.2f} "
                                f"({change_pct:+.2f}%, {amount_text} vs "
                                f"{previous_date} ₩{previous_close:,.2f})"
                            )
                        else:
                            price_suffix = f" | ₩{price:,.2f}"
                    else:
                        if previous_close is not None and previous_close > 0:
                            change = price - previous_close
                            change_pct = change / previous_close * 100.0
                            amount_text = (
                                f"+₩{abs(change):,.0f}"
                                if change >= 0 else f"-₩{abs(change):,.0f}"
                            )
                            price_suffix = (
                                f" | ₩{price:,.0f} "
                                f"({change_pct:+.2f}%, {amount_text} vs "
                                f"{previous_date} ₩{previous_close:,.0f})"
                            )
                        else:
                            price_suffix = f" | ₩{price:,.0f}"
            lines.append(
                f"  - {contribution_light} {factor_labels[key]}: {suffix}{price_suffix}"
            )
        us_scores = details.get("us_market_scores") if isinstance(details.get("us_market_scores"), dict) else {}
        us_weights = details.get("us_market_weights") if isinstance(details.get("us_market_weights"), dict) else {}
        us_rows = details.get("us_market_rows") if isinstance(details.get("us_market_rows"), dict) else {}
        us_effective_weights = (
            details.get("us_market_effective_weights")
            if isinstance(details.get("us_market_effective_weights"), dict) else {}
        )
    else:
        names = {
            "QQQ": "QQQ 나스닥 ETF", "SOXX": "SOXX 반도체 ETF",
            "VIXY": "VIXY 변동성 ETF", "USO": "USO 원유 ETF",
            "IEF": "IEF 미국채 ETF", "UUP": "UUP 달러 ETF",
        }

        for key in USA_ETF_DISPLAY_ORDER:
            value = _safe_float(factors.get(key), None)
            row = rows.get(key) if isinstance(rows.get(key), dict) else {}
            raw_signal_score = _safe_float(row.get("raw_signal_score"), value)
            # The second light compares this ETF price with the previous logged price.
            # The first light compares with the previous close, market-direction adjusted.
            displayed_contribution = (
                _safe_float(f"{value:.1f}", None)
                if value is not None else None
            )
            contribution_light = (
                "🟢" if displayed_contribution is not None and displayed_contribution > 0.0
                else "🔴" if displayed_contribution is not None and displayed_contribution < 0.0
                else "🟡"
            )
            previous_prices = details.get("previous_logged_prices")
            previous_price = (
                _safe_float(previous_prices.get(key), None)
                if isinstance(previous_prices, dict) else None
            )
            current_price = _safe_float(row.get("last_value"), None)
            trend_light = (
                "🟢" if current_price is not None and previous_price is not None and current_price > previous_price
                else "🔴" if current_price is not None and previous_price is not None and current_price < previous_price
                else "🟡"
            )
            base_weight = _safe_float(weights.get(key), 0.0)
            effective_weight = _safe_float(
                effective_weights.get(key, base_weight), base_weight
            )
            # The total Decision Engine score uses the fixed base factor weight.
            # Effective weight is used only for directional-consensus confidence.
            weighted_contribution = (
                value * base_weight / 100.0 if value is not None else 0.0
            )
            raw_label = (
                f"{raw_signal_score:+.1f}→{value:+.1f}"
                if value is not None and raw_signal_score is not None
                else "N/A"
            )
            weight_label = f"{base_weight:.0f}%"
            if effective_weight + 0.001 < base_weight:
                weight_label += f"(합의 {effective_weight:.1f}%)"
            suffix = (
                f"{raw_label} | {weight_label} 반영 "
                f"{weighted_contribution:+.2f}점"
            )
            price = _safe_float(row.get("last_value"), None)
            previous_close = _safe_float(row.get("previous_close"), None)
            stale_freshness = row.get("freshness_ok") is False
            price_light = (
                "🔵" if stale_freshness else _price_direction_light(
                    price, previous_close,
                    inverse_adjustment=key in MARKET_DIRECTION_INVERSE_ETF_KEYS,
                )
            )
            previous_cycle = str(row.get("previous_close_cycle_key") or "").strip()
            if price is None:
                price_suffix = ""
            elif previous_close is None or previous_close <= 0:
                price_suffix = f" | ${price:,.2f}"
            else:
                price_change = price - previous_close
                price_change_pct = price_change / previous_close * 100.0
                price_change_text = (
                    f"+${abs(price_change):,.2f}"
                    if price_change >= 0
                    else f"-${abs(price_change):,.2f}"
                )
                previous_date = (
                    f"{previous_cycle[5:7]}/{previous_cycle[8:10]}"
                    if len(previous_cycle) >= 10
                    and previous_cycle[4:5] == "-"
                    else "전일"
                )
                price_suffix = (
                    f" | ${price:,.2f} "
                    f"({price_change_pct:+.2f}%, {price_change_text} vs "
                    f"{previous_date} ${previous_close:,.2f})"
                )
            lines.append(
                f"  - {price_light} {trend_light} {names[key]}: {contribution_light} {suffix}{price_suffix}"
            )
        us_scores = factors
        us_weights = weights
        us_rows = rows
        us_effective_weights = effective_weights

    if mode == "KOR" and us_scores:
        lines.append("• 미국시장 세부 항목")
        lines.append("  - ETF 신호등: 파랑=신선도 기준 미달·점수 제외 | 첫째=전일 종가 대비 시장방향 환산 | 둘째=직전 로그 가격 대비 상승·하락")
        names = {
            "QQQ": "QQQ 나스닥 ETF", "SOXX": "SOXX 반도체 ETF",
            "VIXY": "VIXY 변동성 ETF", "USO": "USO 원유 ETF",
            "IEF": "IEF 미국채 ETF", "UUP": "UUP 달러 ETF",
        }

        lines.append("  - 시장방향 역방향 보정: VIXY·USO·UUP (IEF는 정방향)")
        for key in KOR_US_CONTEXT_DISPLAY_ORDER:
            value = _safe_float(us_scores.get(key), None)
            row = us_rows.get(key) if isinstance(us_rows.get(key), dict) else {}
            raw_signal_score = _safe_float(row.get("raw_signal_score"), value)
            displayed_contribution = (
                _safe_float(f"{value:.1f}", None)
                if value is not None else None
            )
            contribution_light = (
                "🟢" if displayed_contribution is not None and displayed_contribution > 0.0
                else "🔴" if displayed_contribution is not None and displayed_contribution < 0.0
                else "🟡"
            )
            base_weight = _safe_float(us_weights.get(key), 0.0)
            effective_weight = _safe_float(
                us_effective_weights.get(key, base_weight), base_weight
            )
            weighted_contribution = (
                value * base_weight / 100.0 if value is not None else 0.0
            )
            raw_label = (
                f"{raw_signal_score:+.1f}→{value:+.1f}"
                if value is not None and raw_signal_score is not None
                else "N/A"
            )
            weight_label = f"{base_weight:.0f}%"
            if effective_weight + 0.001 < base_weight:
                weight_label += f"(합의 {effective_weight:.1f}%)"
            suffix = (
                f"{raw_label} | {weight_label} 반영 "
                f"{weighted_contribution:+.2f}점"
            )
            price = _safe_float(row.get("last_value"), None)
            previous_close = _safe_float(row.get("previous_close"), None)
            stale_freshness = row.get("freshness_ok") is False
            price_light = (
                "🔵" if stale_freshness else _price_direction_light(
                    price, previous_close,
                    inverse_adjustment=key in MARKET_DIRECTION_INVERSE_ETF_KEYS,
                )
            )
            previous_cycle = str(row.get("previous_close_cycle_key") or "").strip()
            if price is None:
                price_suffix = ""
            elif previous_close is None or previous_close <= 0:
                price_suffix = f" | ${price:,.2f}"
            else:
                price_change = price - previous_close
                price_change_pct = price_change / previous_close * 100.0
                price_change_text = (
                    f"+${abs(price_change):,.2f}"
                    if price_change >= 0
                    else f"-${abs(price_change):,.2f}"
                )
                previous_date = (
                    f"{previous_cycle[5:7]}/{previous_cycle[8:10]}"
                    if len(previous_cycle) >= 10
                    and previous_cycle[4:5] == "-"
                    else "전일"
                )
                price_suffix = (
                    f" | ${price:,.2f} "
                    f"({price_change_pct:+.2f}%, {price_change_text} vs "
                    f"{previous_date} ${previous_close:,.2f})"
                )
            lines.append(
                f"  - {price_light} {names[key]}: {contribution_light} {suffix}{price_suffix}"
            )

    # Show trend readiness, sparse-fit quality, and per-route fetch diagnostics.
    if mode == "USA" and include_quality_diagnostics:
        quality_items = []
        for key in USA_ETF_DISPLAY_ORDER:
            value = _safe_float(factors.get(key), None)
            row = rows.get(key) if isinstance(rows.get(key), dict) else {}
            bars = int(_safe_float(row.get("trend_bars"), 0) or 0)
            required = int(_safe_float(row.get("trend_required_bars"), 10) or 10)
            score_text = f"{value:+.1f}점" if value is not None else "N/A"
            trend_ready = "Y" if bool(row.get("trend_ready")) else "N"
            source_exchange = str(row.get("source_exchange") or "-")
            item = (
                f"{key}:{score_text}, ex={source_exchange}, "
                f"trend_ready={trend_ready}, bars={bars}/{required}"
            )
            if row.get("trend_basis") == "SUPPORT_SPARSE_5M_REGRESSION":
                item += ", trend=SUPPORT_SPARSE_5M_REGRESSION"
                trend_r2 = _safe_float(row.get("trend_quality_r2"), None)
                trend_quality = _safe_float(
                    row.get("trend_quality_factor"), None
                )
                signal_quality = _safe_float(
                    row.get("signal_quality_factor"), None
                )
                if trend_r2 is not None and trend_quality is not None:
                    item += (
                        f", R²={trend_r2:.2f}"
                        f", 추세신뢰도={trend_quality * 100:.0f}%"
                    )
                if signal_quality is not None and signal_quality < 0.9999:
                    item += f", 종합신호신뢰도={signal_quality * 100:.0f}%"
            # Route diagnostics explain exchange selection, API response parsing,
            # and actual candle counts without imposing age-based score gates.
            route_diagnostics = row.get("exchange_diagnostics")
            if isinstance(route_diagnostics, list):
                route_summaries = []
                for route in route_diagnostics:
                    if not isinstance(route, dict):
                        continue
                    route_exchange = str(route.get("exchange") or "?")
                    route_status = str(route.get("status") or "UNKNOWN")
                    route_bars = int(_safe_float(route.get("trend_bars"), 0) or 0)
                    route_summary = f"{route_exchange}:{route_status}/{route_bars}x5m"
                    source_timezone = str(route.get("latest_source_timezone") or "").strip()
                    raw_local_clock = str(route.get("latest_raw_local_clock") or "").strip()
                    raw_kst_clock = str(route.get("latest_raw_kst_clock") or "").strip()
                    if source_timezone or raw_local_clock or raw_kst_clock:
                        route_summary += (
                            f" latest_source={source_timezone or '?'}"
                            f" local={raw_local_clock or '-'}"
                            f" kst={raw_kst_clock or '-'}"
                        )
                    for label, fetch_key in (("5m", "five_minute_fetch"), ("1m", "one_minute_fetch")):
                        fetch = route.get(fetch_key)
                        if not isinstance(fetch, dict) or not fetch:
                            continue
                        ok = bool(fetch.get("success"))
                        raw_count = int(_safe_float(fetch.get("raw_rows"), 0) or 0)
                        parsed_count = int(_safe_float(fetch.get("parsed_rows"), 0) or 0)
                        code = str(fetch.get("message_code") or "-")
                        message = str(fetch.get("message") or "").strip()
                        fields = str(fetch.get("output2_fields") or "").strip()
                        detail = (
                            f"{label}={'OK' if ok else 'FAIL'}"
                            f"(raw={raw_count},parsed={parsed_count},code={code}"
                        )
                        if message:
                            detail += f",msg={message[:65]}"
                        if fields and fields != "[]":
                            detail += f",fields={fields[:65]}"
                        route_summary += " " + detail + ")"
                    route_summaries.append(route_summary)
                if route_summaries:
                    item += " routes=[" + ";".join(route_summaries[:4]) + "]"
            route_errors = row.get("exchange_errors")
            if isinstance(route_errors, list) and route_errors:
                item += " route_err=" + ";".join(str(error) for error in route_errors)[:100]
            reason = str(row.get("trend_reason") or "").strip()
            if reason:
                item += f" (추세 사유: {reason[:140]})"
            quality_items.append(item)
        if quality_items:
            lines.append("• 추세 품질 진단: " + " | ".join(quality_items)[:1800])

    source_errors = details.get("source_errors")
    if isinstance(source_errors, dict) and source_errors:
        diagnostic_items = []
        diagnostic_keys = (
            (*KOR_US_CONTEXT_KEYS, "KIS")
            if mode == "KOR" else (*USA_ETF_DISPLAY_ORDER, "KIS")
        )
        for key in diagnostic_keys:
            # ETF collector errors are keyed as ETF:<symbol>; support both
            # that canonical form and the older plain-symbol form.
            message = str(
                source_errors.get(key)
                or source_errors.get(f"ETF:{key}")
                or ""
            ).strip()
            if message:
                diagnostic_items.append(f"{key}: {message[:280]}")
        if diagnostic_items:
            lines.append("• 수집 진단: " + " | ".join(diagnostic_items)[:1600])

    missing = details.get("missing")
    if isinstance(missing, list) and missing:
        lines.append("• 미수신 입력: " + ", ".join(str(item) for item in missing))
    lines.append("• 판단 근거: " + str(result.get("reason") or "없음"))
    if mode == "USA":
        direction_source = str(result.get("direction_source") or "").upper().strip()
        if direction_source == "VERTEX_DETECTION_V3":
            lines.append(
                _market_regime_usa_vertex_detection_basis_line(
                    result.get("vertex_detection")
                )
            )
        elif direction_source == "PATTERN_DETECT_V1":
            official_direction = (
                direction if direction in {"BULLISH", "BEARISH"} else "WAIT"
            )
            lines.append(
                "• 공식 방향 엔진: PATTERN DETECTION ENGINE"
                f" | 공식 방향: {official_direction}"
                " | 기준: SOXL 등록 패턴 감지 결과 (ETF 총점은 참고 전용)"
            )
    lines.append("• 실제 주문: /auto ON 및 독립적인 주문·리스크 조건 통과 시에만 허용")
    return "\n".join(lines)
def _market_regime_notify_fast_usa_timing(result, previous, source_key, now_kst):
    """Send a separate alert-only USA lead signal from two confirmed 1m samples."""
    result = result if isinstance(result, dict) else {}
    previous = previous if isinstance(previous, dict) else {}
    details = result.get("details")
    details = details if isinstance(details, dict) else {}
    signal = result.get("fast_timing_signal") or details.get("fast_timing_signal")
    signal = signal if isinstance(signal, dict) else {}

    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    signal_direction = str(signal.get("direction") or "").upper().strip()
    signal_ready = (
        status in {"READY", "PARTIAL"}
        and bool(signal.get("ready"))
        and signal_direction in {"BULLISH", "BEARISH"}
    )
    if not signal_ready:
        signal_direction = ""

    # A single completed source sample can only be counted once.
    if str(source_key or "") == str(
        previous.get("telegram_fast_last_source_key") or ""
    ):
        hold = str(previous.get("telegram_fast_hold_direction") or "").upper()
        main_direction = str(result.get("direction") or "").upper()
        return False, hold in {"BULLISH", "BEARISH"} and hold != main_direction

    previous["telegram_fast_last_source_key"] = str(source_key or "")
    candidate = str(
        previous.get("telegram_fast_candidate_direction") or ""
    ).upper()
    try:
        candidate_count = max(
            0, int(previous.get("telegram_fast_candidate_count") or 0)
        )
    except (TypeError, ValueError, OverflowError):
        candidate_count = 0

    if signal_direction:
        candidate_count = candidate_count + 1 if candidate == signal_direction else 1
        previous["telegram_fast_candidate_direction"] = signal_direction
        previous["telegram_fast_candidate_count"] = min(2, candidate_count)
        previous["telegram_fast_neutral_count"] = 0
    else:
        previous["telegram_fast_candidate_direction"] = ""
        previous["telegram_fast_candidate_count"] = 0
        try:
            neutral_count = int(previous.get("telegram_fast_neutral_count") or 0) + 1
        except (TypeError, ValueError, OverflowError):
            neutral_count = 1
        previous["telegram_fast_neutral_count"] = min(3, neutral_count)
        if neutral_count >= 3:
            previous.pop("telegram_fast_hold_direction", None)
            previous.pop("telegram_fast_last_alert_direction", None)

    main_direction = str(result.get("direction") or "NEUTRAL").upper().strip()
    hold_direction = str(
        previous.get("telegram_fast_hold_direction") or ""
    ).upper().strip()
    sent = False

    if signal_direction and candidate_count >= 2:
        if signal_direction == main_direction:
            # The full engine has caught up; let its normal alert path proceed.
            previous.pop("telegram_fast_hold_direction", None)
            hold_direction = ""
        else:
            last_fast_alert = str(
                previous.get("telegram_fast_last_alert_direction") or ""
            ).upper()
            if last_fast_alert == signal_direction:
                # Keep suppressing a contradictory full-engine alert, but do not repeat.
                hold_direction = signal_direction
                previous["telegram_fast_hold_direction"] = signal_direction
            else:
                action = "BUY" if signal_direction == "BULLISH" else "SELL"
                label = "매수" if action == "BUY" else "매도"
                icon = "🟢" if action == "BUY" else "🔴"
                fast_score = _safe_float(signal.get("score"), None)
                fast_score_text = (
                    f"{fast_score:+.2f}/100"
                    if fast_score is not None else "산출 불가"
                )
                core_scores = signal.get("core_scores")
                core_scores = core_scores if isinstance(core_scores, dict) else {}
                qqq_score = _safe_float(core_scores.get("QQQ"), None)
                soxx_score = _safe_float(core_scores.get("SOXX"), None)
                core_text = (
                    f"QQQ={qqq_score:+.1f} | SOXX={soxx_score:+.1f}"
                    if qqq_score is not None and soxx_score is not None
                    else "QQQ/SOXX 동시 확인"
                )
                main_score = _safe_float(result.get("score"), None)
                main_score_text = (
                    f"{main_score:+.2f}/100"
                    if main_score is not None else "산출 불가"
                )
                main_light = {
                    "BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡"
                }.get(main_direction, "⚪")
                lines = [
                    f"⚡ {icon} [USA] [DIRECTION] [FAST TIMING] "
                    f"[빠른 매매 타이밍] 조기 {label} 신호 확정",
                    f"• 단기 방향: {icon} {signal_direction} | 선행 신호: {action}",
                    f"• 단기 모멘텀: {fast_score_text} | {core_text}",
                    f"• 종합 Decision Engine: {main_light} {main_direction} "
                    f"| 총점: {main_score_text} | 합의도: "
                    f"{_safe_float(result.get('confidence'), 0.0):.0f}%",
                    _market_regime_timing_price_line(
                        "USA", signal_direction, now_kst=now_kst
                    ),
                    "• 확인 근거: QQQ와 SOXX 모두 KIS 완료 1분·5분 모멘텀이 같은 방향이며 "
                    "서로 다른 완료 1분 표본 2개에서 연속 확인",
                    "• 이 알림은 자동주문을 실행하지 않는 선행 신호입니다. "
                    "실제 주문은 기본 Decision Engine 방향과 기존 /auto·시간·세션·리스크 조건을 "
                    "별도로 통과해야 합니다.",
                ]
                try:
                    message = "\n".join(lines)
                    sent = bool(
                        send_telegram_message(
                            message, apply_direction_light=False
                        )
                    )
                except Exception as exc:
                    sent = False
                    log_event_keepalive(
                        "USA_FAST_TIMING_TELEGRAM_ERROR",
                        f"⚠️ [USA FAST TIMING] Telegram 전송 오류 "
                        f"| {type(exc).__name__}: {exc}",
                        interval_sec=60,
                    )
                if sent:
                    _market_regime_log_confirmed_timing_sheet(
                        "USA", signal_direction, message
                    )
                    now_kst = _as_kst_datetime(now_kst)
                    hold_direction = signal_direction
                    previous.update({
                        "telegram_fast_last_alert_direction": signal_direction,
                        "telegram_fast_hold_direction": signal_direction,
                        "last_timing_action": action,
                        "last_timing_direction": signal_direction,
                        "last_timing_source_key": source_key,
                        "last_timing_at": now_kst.isoformat(timespec="seconds"),
                    })
                    log_to_file(
                        f"✅ [USA FAST TIMING] 조기 {label} 신호 Telegram 전송 "
                        f"| direction={signal_direction} | score={fast_score_text} "
                        f"| source={source_key}"
                    )
                else:
                    # A failed send must not arm the contradictory-alert hold.
                    hold_direction = str(
                        previous.get("telegram_fast_hold_direction") or ""
                    ).upper()

    if hold_direction in {"BULLISH", "BEARISH"} and hold_direction == main_direction:
        previous.pop("telegram_fast_hold_direction", None)
        hold_direction = ""
    suppress_main = (
        hold_direction in {"BULLISH", "BEARISH"}
        and main_direction in {"BULLISH", "BEARISH"}
        and hold_direction != main_direction
    )
    return bool(sent), bool(suppress_main)


def _market_regime_notify_direction_change(mode, result, now_kst=None):
    """Publish canonical Vertex signal transitions for manual and automatic users."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    if mode not in ("KOR", "USA"):
        return False
    direction_source = str(result.get("direction_source") or "").upper().strip()
    # The single plug-in uses _market_regime_publish_status as its only
    # direction publisher. It sends one identical status to Telegram and TRADING.
    if direction_source == COMMON_PATTERN_ENGINE_ID:
        return False
    is_abcd_signal = direction_source == MARKET_REGIME_ABCD_ID
    if bool(result.get("duplicate_bar")):
        return False
    if result.get("evaluated") is False and not is_abcd_signal:
        return False

    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    now_kst = _as_kst_datetime(now_kst)
    source_key = str(result.get("data_key") or result.get("bar_key") or "").strip()
    if not source_key and is_abcd_signal:
        # A missing feed is itself an actionable WAIT transition for manual
        # users. Use a minute-scoped key so it alerts once while data is absent.
        source_key = f"ABCD_WAIT:{mode}:{now_kst:%Y%m%d%H%M}"
        status = "DATA_WAIT"
    if not source_key:
        return False

    state = _market_regime_state_load()
    if bool(state.get("state_load_error")):
        return False
    notifications = state.get("notifications")
    if not isinstance(notifications, dict):
        notifications = {}
        state["notifications"] = notifications
    previous = notifications.get(mode)
    previous = previous if isinstance(previous, dict) else {}

    # The one-minute FAST path must not bypass USA completed-5m confirmation.
    fast_sent, suppress_main_alert = False, False

    if (
        source_key == str(previous.get("telegram_last_source_key") or "")
        and not is_abcd_signal
    ):
        return False

    direction = str(result.get("direction") or "WAIT").upper().strip()
    confidence = _safe_float(result.get("confidence"), 0.0)
    score = _safe_float(result.get("score"), None)

    # ABCD has already completed its own distinct-5m confirmation. Do not
    # impose the retired score/ETF timing thresholds or a second counter here.
    if is_abcd_signal:
        final_signal = str(
            result.get("final_trade_signal") or result.get("direction") or "WAIT"
        ).upper().strip()
        abcd = result.get("market_regime_abcd") if isinstance(result.get("market_regime_abcd"), dict) else {}
        strategy = str(abcd.get("selected_strategy") or "D").upper()
        if (
            status != "READY"
            or final_signal not in {"BULLISH", "BEARISH"}
            or strategy not in {"A", "B", "C"}
            or not bool(abcd.get("entry_allowed"))
        ):
            final_signal = "WAIT"
        last_notified = str(
            previous.get("last_abcd_notified_direction") or ""
        ).upper().strip()
        previous["telegram_last_source_key"] = source_key

        if final_signal == "WAIT":
            previous["telegram_candidate_direction"] = ""
            previous["telegram_candidate_count"] = 0
            startup_wait_sent = LIVE_CONFIG.get("_STARTUP_DIRECTION_WAIT_NOTICE_SENT")
            startup_wait_sent = (
                isinstance(startup_wait_sent, set) and mode in startup_wait_sent
            )
            if last_notified == "WAIT" or (
                last_notified not in {"BULLISH", "BEARISH"} and startup_wait_sent
            ):
                # A startup notice or a prior WAIT transition already covered
                # this state. Repeated WAIT samples must not create alert noise.
                previous["last_abcd_notified_direction"] = "WAIT"
                notifications[mode] = previous
                _market_regime_state_save()
                return False
        elif last_notified == final_signal:
            notifications[mode] = previous
            _market_regime_state_save()
            return False

        regime = str(abcd.get("regime") or "DATA_WAIT")
        reason = str(abcd.get("reason") or result.get("reason") or "ABCD 확정 방향")
        if final_signal == "WAIT":
            message = chr(10).join([
                f"🟡 [{mode}] [DIRECTION] [MARKET REGIME ABCD] 최종 매매신호: 🟡WAIT",
                f"• 신호 변화: {last_notified or '초기 평가'} → WAIT",
                f"• 공식 전략: {strategy} | 시장 레짐: {regime}",
                "• 수동 매매 판단: 신규 방향 진입 대기",
                "• 기존 보유 포지션의 청산 판단은 이 WAIT 신호와 별도로 관리합니다.",
                f"• 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
                f"• 판단 근거: {reason}",
                "• 이 공식 신호는 /auto ON/OFF와 무관하게 수동·자동 매매에 동일하게 적용됩니다.",
            ])
        else:
            ticker = _market_regime_direction_ticker(mode, final_signal)
            light = "🟢" if final_signal == "BULLISH" else "🔴"
            message = chr(10).join([
                f"{light} [{mode}] [DIRECTION] [MARKET REGIME ABCD] 최종 매매신호: {strategy}-{light} {final_signal}",
                f"• 공식 전략: {strategy} | 시장 레짐: {regime}",
                f"• 방향 매핑/매수 대상: {ticker or '-'} | 완료 5분봉 2회 및 보정 조건 통과",
                f"• 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
                f"• 판단 근거: {reason}",
                "• 이 공식 신호는 /auto ON/OFF와 무관하게 수동·자동 매매에 동일하게 적용됩니다.",
                "• 자동주문은 /auto ON 및 세션·잔고·미체결·위험관리 게이트를 통과해야 실행됩니다.",
            ])
        try:
            sent = bool(send_telegram_message(message, apply_direction_light=False))
        except Exception as exc:
            sent = False
            log_event_keepalive(
                f"MARKET_REGIME_ABCD_TELEGRAM_ERROR_{mode}",
                f"⚠️ [{mode}] ABCD 매매신호 알림 전송 실패 "
                f"| {type(exc).__name__}: {str(exc)[:120]}",
                interval_sec=60,
            )
        if sent:
            previous["last_abcd_notified_direction"] = final_signal
            previous["last_abcd_notified_source_key"] = source_key
            if final_signal in {"BULLISH", "BEARISH"}:
                previous["last_timing_direction"] = final_signal
                previous["last_timing_action"] = "BUY" if final_signal == "BULLISH" else "SELL"
                previous["last_timing_source_key"] = source_key
                previous["last_timing_at"] = now_kst.isoformat(timespec="seconds")
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"✅ [{mode}] ABCD 최종 매매신호 알림 전송 "
                    f"| final_signal={final_signal} | strategy={strategy} | source={source_key}"
                )
        notifications[mode] = previous
        _market_regime_state_save()
        return sent

    is_usa_vertex_direction = (
        mode == "USA"
        and str(result.get("direction_source") or "") == "VERTEX_DETECTION_V3"
    )
    is_kor_vertex_direction = (
        mode == "KOR"
        and str(result.get("direction_source") or "") == "VERTEX_DETECTION_V3"
    )
    kor_vertex_signal = (
        result.get("vertex_detection")
        if isinstance(result.get("vertex_detection"), dict) else {}
    )
    kor_vertex_entry = str(kor_vertex_signal.get("entry_direction") or "").upper().strip()
    is_usa_score_direction = (
        mode == "USA"
        and direction_source in {"PATTERN_DETECT_V1", "USA_RAPID_FIRST_CONSENSUS_V1"}
    )
    if mode == "USA" and not (is_usa_vertex_direction or is_usa_score_direction):
        fast_sent, suppress_main_alert = _market_regime_notify_fast_usa_timing(
            result, previous, source_key, now_kst
        )

    usa_consecutive_5m_sample = False
    usa_sample_bucket = None
    if mode == "USA" and not (is_usa_vertex_direction or is_usa_score_direction):
        sample_bucket_value = _safe_float(
            result.get("usa_timing_5m_bucket"), None
        )
        if sample_bucket_value is None:
            alignment_detail = str(
                result.get("usa_timing_5m_diagnostic") or "5분봉 정렬 정보 없음"
            )
            alignment_logger = globals().get("log_event_keepalive")
            if callable(alignment_logger):
                alignment_logger(
                    "USA_TIMING_ALIGNMENT_WAIT",
                    f"⏳ [MARKET TIMING] USA 방향 알림 대기 "
                    f"| 사유={alignment_detail[:240]}",
                    interval_sec=60,
                )
            previous.update({
                "telegram_last_source_key": source_key,
                "telegram_candidate_direction": "",
                "telegram_candidate_count": 0,
                "telegram_neutral_count": 0,
                "telegram_neutral_score": None,
                "telegram_neutral_candidate_action": "",
                "telegram_neutral_candidate_count": 0,
                "telegram_neutral_candidate_deltas": [],
            })
            previous.pop("telegram_last_5m_bucket", None)
            notifications[mode] = previous
            _market_regime_state_save()
            return bool(fast_sent)

        usa_sample_bucket = int(sample_bucket_value)
        previous_bucket_value = _safe_float(
            previous.get("telegram_last_5m_bucket"), None
        )
        if previous_bucket_value is not None:
            previous_bucket = int(previous_bucket_value)
            if usa_sample_bucket <= previous_bucket:
                # Each completed 5m bar is counted once, regardless of 1m refreshes.
                previous["telegram_last_source_key"] = source_key
                notifications[mode] = previous
                _market_regime_state_save()
                return bool(fast_sent)
            usa_consecutive_5m_sample = usa_sample_bucket == previous_bucket + 1

        previous["telegram_last_5m_bucket"] = usa_sample_bucket
        previous["telegram_last_5m_sample_key"] = f"USA5M:{usa_sample_bucket}"

    neutral_reset = {
        "telegram_neutral_count": 0,
        "telegram_neutral_score": None,
        "telegram_neutral_candidate_action": "",
        "telegram_neutral_candidate_count": 0,
        "telegram_neutral_candidate_deltas": [],
    }

    if mode == "USA":
        score_qualifies = is_usa_vertex_direction or (
            score is not None
            and (
                (direction == "BULLISH" and score >= 10.0)
                or (direction == "BEARISH" and score <= -10.0)
            )
        )
        usa_directional_ready = (
            status in {"READY", "PARTIAL"}
            and confidence >= 60.0
            and score_qualifies
        )
        if not usa_directional_ready:
            wait_reason = (
                f"status={status} confidence={confidence:.1f}% "
                f"score={score if score is not None else 'N/A'} "
                f"direction={direction}"
            )
            wait_logger = globals().get("log_event_keepalive")
            if callable(wait_logger):
                wait_logger(
                    "USA_TIMING_DIRECTION_QUALIFICATION_WAIT",
                    f"⏳ [MARKET TIMING] USA 방향 알림 조건 미충족 | {wait_reason}",
                    interval_sec=60,
                )
            previous.update({
                "telegram_last_source_key": source_key,
                "telegram_candidate_direction": "",
                "telegram_candidate_count": 0,
                **neutral_reset,
            })
            notifications[mode] = previous
            _market_regime_state_save()
            return bool(fast_sent)
        directional_ready = True
        neutral_ready = False
    elif is_kor_vertex_direction:
        directional_ready = (
            status == "READY"
            and direction in {"BULLISH", "BEARISH"}
            and kor_vertex_entry == direction
        )
        neutral_ready = False
        if not directional_ready:
            previous["telegram_last_source_key"] = source_key
            previous["telegram_candidate_direction"] = ""
            previous["telegram_candidate_count"] = 0
            notifications[mode] = previous
            _market_regime_state_save()
            return False
    else:
        # Legacy KOR timing fallback applies only to non-V3 result contracts.
        directional_ready = status == "READY" or (
            status == "PARTIAL" and confidence >= 60.0
        )
        neutral_ready = (
            status in {"READY", "PARTIAL"}
            and score is not None
            and confidence >= 60.0
        )

    if direction not in {"BULLISH", "BEARISH", "NEUTRAL"}:
        previous.update({
            "telegram_last_source_key": source_key,
            "telegram_candidate_direction": "",
            "telegram_candidate_count": 0,
            **neutral_reset,
        })
        notifications[mode] = previous
        _market_regime_state_save()
        return bool(fast_sent)
    if direction in {"BULLISH", "BEARISH"} and not directional_ready:
        previous.update({
            "telegram_last_source_key": source_key,
            "telegram_candidate_direction": "",
            "telegram_candidate_count": 0,
            **neutral_reset,
        })
        notifications[mode] = previous
        _market_regime_state_save()
        return bool(fast_sent)
    if direction == "NEUTRAL" and not neutral_ready:
        previous.update({
            "telegram_last_source_key": source_key,
            "telegram_candidate_direction": "",
            "telegram_candidate_count": 0,
            **neutral_reset,
        })
        notifications[mode] = previous
        _market_regime_state_save()
        return bool(fast_sent)

    action = ""
    confirmation_text = ""

    if direction in {"BULLISH", "BEARISH"}:
        candidate = str(
            previous.get("telegram_candidate_direction") or ""
        ).upper()
        try:
            candidate_count = max(
                0, int(previous.get("telegram_candidate_count") or 0)
            )
        except (TypeError, ValueError, OverflowError):
            candidate_count = 0

        if is_kor_vertex_direction:
            candidate_count = 1
            required_samples = 1
            confirmation_text = "KODEX 200 완료 1분봉 V3 피봇 구조 확정"
        elif mode == "USA" and is_usa_score_direction:
            candidate_count = candidate_count + 1 if candidate == direction else 1
            required_samples = USA_TIMING_CONFIRM_BARS
            confirmation_text = (
                "서로 다른 완료 6개 ETF 점수 표본 2개에서 같은 방향 연속 확인"
            )
        elif mode == "USA":
            candidate_count = (
                candidate_count + 1
                if candidate == direction and usa_consecutive_5m_sample
                else 1
            )
            required_samples = USA_TIMING_CONFIRM_BARS
            confirmation_text = (
                "서로 다른 연속 완료 5분봉 2개에서 같은 방향 연속 확인"
            )
        else:
            candidate_count = candidate_count + 1 if candidate == direction else 1
            required_samples = 2
            confirmation_text = "서로 다른 완료 표본 2개에서 같은 방향 연속 확인"

        previous.update({
            "telegram_last_source_key": source_key,
            "telegram_candidate_direction": direction,
            "telegram_candidate_count": min(required_samples, candidate_count),
            **neutral_reset,
        })
        if candidate_count < required_samples:
            if mode == "USA":
                progress_logger = globals().get("log_to_file")
                if callable(progress_logger):
                    progress_logger(
                        f"⏳ [MARKET TIMING] USA {direction} 확인 진행 "
                        f"{candidate_count}/{required_samples} "
                        f"| score={score:+.2f} 합의도={confidence:.0f}% "
                        f"| 5m_bucket={usa_sample_bucket}"
                    )
            notifications[mode] = previous
            _market_regime_state_save()
            return bool(fast_sent)
        # Both USA directions are BUY signals for their mapped leveraged ETF:
        # BULLISH -> SOXL BUY; BEARISH -> SOXS BUY. Any held opposite ETF is
        # handled separately by the shared verified-flat reversal path.
        action = (
            "BUY" if mode == "USA" or direction == "BULLISH" else "SELL"
        )
        if is_kor_vertex_direction:
            action = "BUY"
    else:
        previous.update({
            "telegram_last_source_key": source_key,
            "telegram_candidate_direction": "",
            "telegram_candidate_count": 0,
            **neutral_reset,
        })
        notifications[mode] = previous
        _market_regime_state_save()
        return bool(fast_sent)

    if mode == "KOR":
        windows_getter = globals().get("get_trade_allowed_windows")
        live_config = globals().get("LIVE_CONFIG")
        try:
            if not callable(windows_getter):
                raise RuntimeError("KOR trade-window policy is unavailable")
            settings = live_config if isinstance(live_config, dict) else {}
            kor_window = (windows_getter(settings) or {}).get("KOR") or {}
            cutoff = kor_window.get("end" if action == "BUY" else "sell_end")
            if cutoff is None or not hasattr(cutoff, "strftime"):
                raise RuntimeError("KOR timing alert cutoff is unavailable")
            timing_alert_allowed = now_kst.strftime("%H%M") < cutoff.strftime("%H%M")
        except Exception as exc:
            timing_alert_allowed = False
            log_event_keepalive(
                "KOR_TIMING_ALERT_WINDOW_ERROR",
                f"⚠️ [KOR TIMING] 마감시간 확인 실패 — 타이밍 알림 차단 "
                f"| {type(exc).__name__}: {str(exc)[:120]}",
                interval_sec=300,
            )
        if not timing_alert_allowed:
            previous.update({
                "telegram_candidate_direction": "",
                "telegram_candidate_count": 0,
                **neutral_reset,
            })
            notifications[mode] = previous
            _market_regime_state_save()
            return False

    if suppress_main_alert:
        suppress_logger = globals().get("log_event_keepalive")
        if callable(suppress_logger):
            suppress_logger(
                f"USA_TIMING_MAIN_ALERT_SUPPRESSED_{direction}",
                f"⏭️ [MARKET TIMING] USA 기본 방향 알림 보류 "
                f"| 선행 FAST 알림 방향과 충돌 | 현재={direction}",
                interval_sec=300,
            )
        notifications[mode] = previous
        _market_regime_state_save()
        return bool(fast_sent)

    action_label = "매수 타이밍" if action == "BUY" else "매도 타이밍"
    action_icon = "🟢" if action == "BUY" else "🔴"
    score_text = f"{score:+.2f}/100" if score is not None else "산출 불가"

    previous_timing_action = str(previous.get("last_timing_action") or "").upper()
    previous_alert_direction = str(previous.get("last_timing_direction") or "").upper()
    if previous_timing_action == action and (
        (direction == "NEUTRAL" and previous_alert_direction == "NEUTRAL")
        or (direction != "NEUTRAL" and previous_alert_direction == direction)
    ):
        notifications[mode] = previous
        _market_regime_state_save()
        return False

    if is_kor_vertex_direction:
        vertex = kor_vertex_signal.get("vertex") if isinstance(kor_vertex_signal.get("vertex"), dict) else {}
        structure_label = (
            "새 역피봇 고점 상승 = BULLISH"
            if direction == "BULLISH"
            else "새 정피봇 저점 하락 = BEARISH"
        )
        target_ticker = KOR_LEV if direction == "BULLISH" else KOR_INV
        target_name = "KODEX 200" if direction == "BULLISH" else "KODEX 인버스"
        previous_direction = str(vertex.get("previous_direction") or "").upper()
        switch_line = (
            "• 방향 전환: 기존 반대 ETF 매도 후 실제 잔고 0주 확인 → 새 방향 ETF 매수"
            if previous_direction in {"BULLISH", "BEARISH"} and previous_direction != direction
            else "• 최초 방향 확정: 공식 방향 ETF 매수 신호"
        )
        trigger = str(vertex.get("trigger_type") or "")
        event_label = "급변 1~3분 override" if "RAPID" in trigger else "확정 피봇 구조"
        lines = [
            f"{action_icon} [KOR] [DIRECTION] [VERTEX DETECTION V3] {direction} 방향 확정",
            f"• 공식 기준: {structure_label}",
            f"• 신호: {target_name} ({target_ticker}) 매수(BUY)",
            f"• 확인 방식: {event_label} | 완료 1분봉 6개 구조(좌4·우2) | 피봇 간격 3분",
            "• 급변 기준: 1분 ±1.00% / 2분 ±1.25% / 3분 ±1.50% — 양방향 엔진과 방향 조정기 통과 필요",
            switch_line,
            _market_regime_timing_price_line("KOR", direction, now_kst=now_kst),
            f"• 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            "• 실제 KIS 주문은 /auto, 설정 시간, 세션, 기존 잔고·미체결 및 위험 검증 후 진행됩니다.",
        ]
    elif is_usa_vertex_direction:
        structure_label = (
            "역피봇 고점 상승 = BULLISH"
            if direction == "BULLISH"
            else "정피봇 저점 하락 = BEARISH"
        )
        lines = [
            (
                f"{action_icon} [USA] [DIRECTION] [DECISION ENGINE] "
                f"[매매 타이밍] [VERTEX DETECTION] {direction} 방향 확정"
            ),
            f"• 공식 방향: {structure_label}",
            f"• 방향 확인: {direction} {USA_TIMING_CONFIRM_BARS}/{USA_TIMING_CONFIRM_BARS} 완료 "
            "(서로 다른 연속 완료 5분봉 기준)",
            "• 판정 기준: SOXL 확정 역피봇 고점 2개만 공식 방향 판정에 사용합니다.",
            "• 신규 진입: 새 역피봇 고점으로 방향 전환이 확정되면 AUTO·세션·잔고·미체결·리스크 검증 후 진행",
            f"• 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            "• 이 메시지는 방향 상태 알림이며 신규 매수·매도 주문 지시가 아닙니다.",
        ]
    else:
        if mode == "USA":
            confirmation_line = (
                f"• 방향 확인: {direction} {USA_TIMING_CONFIRM_BARS}/"
                f"{USA_TIMING_CONFIRM_BARS} 완료 (서로 다른 6개 ETF 점수 표본 기준)"
                if is_usa_score_direction else
                f"• 방향 확인: {direction} {USA_TIMING_CONFIRM_BARS}/"
                f"{USA_TIMING_CONFIRM_BARS} 완료 (서로 다른 연속 완료 5분봉 기준)"
            )
            target_ticker = (
                "SOXL" if direction == "BULLISH"
                else "SOXS" if direction == "BEARISH" else "WAIT"
            )
            qualification_line = (
                f"• 공식 매수 대상: {target_ticker} BUY | 총점 방향 임계값 ±10 · 합의도 60% 이상"
            )
        else:
            confirmation_line = (
                f"• 방향 확인: {direction} 2/2 완료 (서로 다른 완료 표본 기준)"
            )
            qualification_line = ""

        lines = [
            f"{action_icon} [{mode}] [DIRECTION] [DECISION ENGINE] [매매 타이밍] {action_label} 확정",
            f"• 시장 판단: {direction} | 알림 동작: {action}",
            f"• 총점: {score_text} | 방향 합의도: {confidence:.0f}%",
            f"• 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST",
            confirmation_line,
            f"• 확인 근거: {confirmation_text}",
        ]
        if qualification_line:
            lines.append(qualification_line)
        lines.append(
            "• 이 메시지는 시장 타이밍 알림이며 실제 주문은 /auto, 워크시트 시간, 세션, 리스크 조건을 별도로 통과해야 합니다."
        )
        lines.insert(3, _market_regime_timing_price_line(mode, direction, now_kst=now_kst))

    message = "\n".join(lines)

    if is_usa_vertex_direction:
        # The official direction/timing update is diagnostic. Only the
        # actionable BUY/SELL event emitted by the Vertex trade adapter is
        # allowed to reach Telegram or the TRADING worksheet.
        logger = globals().get("log_to_file")
        if callable(logger):
            logger("📁 [USA] [DIRECTION TIMING — FILE LOG ONLY]\n" + message)
        previous.update({
            "last_timing_action": action,
            "last_timing_direction": direction,
            "last_timing_source_key": source_key,
            "last_timing_at": now_kst.isoformat(timespec="seconds"),
        })
        notifications[mode] = previous
        _market_regime_state_save()
        return True

    try:
        sent = bool(send_telegram_message(message, apply_direction_light=False))
    except Exception as exc:
        sent = False
        log_event_keepalive(
            f"MARKET_TIMING_TELEGRAM_ERROR_{mode}",
            f"⚠️ [MARKET TIMING] {mode} {action_label} Telegram 오류 "
            f"| {type(exc).__name__}: {exc}",
            interval_sec=60,
        )
    if not sent:
        delivery_logger = globals().get("log_event_keepalive")
        if callable(delivery_logger):
            delivery_logger(
                f"MARKET_TIMING_TELEGRAM_NOT_DELIVERED_{mode}",
                f"⚠️ [MARKET TIMING] {mode} {action_label} 확정 후 Telegram 미전달 "
                f"| direction={direction} score={score_text} "
                f"consensus={confidence:.0f}% source={source_key}",
                interval_sec=60,
            )
        notifications[mode] = previous
        _market_regime_state_save()
        return False

    if not is_usa_vertex_direction:
        _market_regime_log_confirmed_timing_sheet(mode, direction, message)
    previous.update({
        "last_timing_action": action,
        "last_timing_direction": direction,
        "last_timing_source_key": source_key,
        "last_timing_at": now_kst.isoformat(timespec="seconds"),
    })
    notifications[mode] = previous
    _market_regime_state_save()
    sample_label = (
        f" | 5m_bucket={usa_sample_bucket}" if mode == "USA" else ""
    )
    log_to_file(
        f"✅ [MARKET TIMING] {mode} {action_label} Telegram 전송 "
        f"| direction={direction} | score={score_text} | source={source_key}"
        f"{sample_label}"
    )
    return True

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
    title_marker = "[USA] [DIRECTION] [DECISION ENGINE] [STR V1.1]"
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
                "direction_source": USA_STEADY_TREND_REVERSAL_V1_ID,
                "recovered_from_log": True,
            })

    if not matches:
        return None
    matches.sort(key=lambda item: str(item.get("created_at") or ""))
    return matches[-1]


def _market_regime_startup_direction_notice(mode, result=None, now_kst=None):
    """Restore only a matching market BOS identity from the STRATEGY_PLUGIN_V1 runtime."""
    mode = str(mode or "").upper().strip()
    pending = LIVE_CONFIG.get("_STARTUP_DIRECTION_NOTICE_PENDING")
    if mode not in {"KOR", "USA"} or not isinstance(pending, set) or mode not in pending or not _market_regime_mode_selected(mode):
        return False
    now_kst = _as_kst_datetime(now_kst)
    wait_sent = LIVE_CONFIG.get("_STARTUP_DIRECTION_WAIT_NOTICE_SENT")
    if not isinstance(wait_sent, set):
        wait_sent = set()
        LIVE_CONFIG["_STARTUP_DIRECTION_WAIT_NOTICE_SENT"] = wait_sent
    if mode in wait_sent:
        pending.discard(mode)
        LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] = pending
        return False

    if not strategy_is_registered():
        wait_sent.add(mode)
        pending.discard(mode)
        LIVE_CONFIG["_STARTUP_DIRECTION_WAIT_NOTICE_SENT"] = wait_sent
        LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] = pending
        log_to_file(
            f"⏸️ [{mode}] [STARTUP DIRECTION] 전략 모듈 미등록 — 이전 알고리즘 방향 복원 생략 | 공식 방향=WAIT"
        )
        return False

    saved_direction = saved_source = saved_source_key = saved_at = ""
    saved_status = "NOT_RESTORED"
    saved_score = saved_confidence = None
    try:
        state = _market_regime_state_load()
        if isinstance(state, dict) and not bool(state.get("state_load_error")):
            markets = state.get("markets")
            market = markets.get(mode) if isinstance(markets, dict) else None
            market = market if isinstance(market, dict) else {}
            official_source = COMMON_PATTERN_ENGINE_ID
            expected_algorithm = (
                "KOR_BOS_3M_ONLY_V1" if mode == "KOR" else "USA_BOS_3M_ONLY_V1"
            )
            plugin_state = market.get("strategy_plugin_state")
            plugin_state = plugin_state if isinstance(plugin_state, dict) else {}
            snapshots = (
                (
                    market.get("last_confirmed_direction"),
                    market.get("last_confirmed_direction_source"),
                    market.get("last_confirmed_status"),
                    market.get("last_confirmed_score"),
                    market.get("last_confirmed_confidence"),
                    market.get("last_confirmed_at"),
                    market.get("last_confirmed_source_key"),
                    market.get("last_confirmed_direction_algorithm")
                    or plugin_state.get("last_signal_pattern"),
                ),
                (
                    market.get("restart_display_direction"),
                    market.get("restart_display_direction_source"),
                    market.get("restart_display_status"),
                    market.get("restart_display_score"),
                    market.get("restart_display_confidence"),
                    market.get("restart_display_at"),
                    market.get("restart_display_source_key"),
                    market.get("restart_display_direction_algorithm")
                    or plugin_state.get("last_signal_pattern"),
                ),
            )
            for snapshot in snapshots:
                candidate = str(snapshot[0] or "").upper().strip()
                source = str(snapshot[1] or "").upper().strip()
                algorithm = str(snapshot[7] or "").upper().strip()
                if (
                    candidate in {"BULLISH", "BEARISH"}
                    and source == official_source
                    and algorithm == expected_algorithm
                ):
                    saved_direction, saved_source = candidate, source
                    saved_status = str(snapshot[2] or "RESTORED").upper().strip()
                    saved_score = _safe_float(snapshot[3], None)
                    saved_confidence = _safe_float(snapshot[4], None)
                    saved_at = str(snapshot[5] or "")
                    saved_source_key = str(snapshot[6] or "")
                    break
    except Exception as exc:
        log_event_keepalive(f"STARTUP_DIRECTION_STATE_READ_ERROR_{mode}", f"⚠️ [{mode}] 마지막 공식 방향 상태 읽기 실패 | {type(exc).__name__}: {str(exc)[:120]}", interval_sec=120)

    local_hhmm = now_kst.strftime("%H:%M")
    session = get_usa_session(now_kst) if mode == "USA" else (
        "REGULAR"
        if (
            now_kst.weekday() < 5
            and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
            and "09:00" <= local_hhmm < "15:30"
        )
        else "CLOSED"
    )
    direction = saved_direction if saved_direction in {"BULLISH", "BEARISH"} else "WAIT"
    saved_source_display = (
        "KOR_BOS_3M_ONLY_V1" if mode == "KOR" else "USA_BOS_3M_ONLY_V1"
    )
    light = {"BULLISH": "🟢", "BEARISH": "🔴", "WAIT": "🟡"}[direction]
    if mode == "USA":
        guidance = (
            "• 공식 방향 엔진: USA_BOS_3M_ONLY_V1 (완료 3분봉 BOS 단독, SOXL)\n"
            "• 완료 3분봉 BOS 단독으로 BULLISH/BEARISH/WAIT를 결정합니다. EMA12/EMA26은 기존 계산을 유지한 참고 진단입니다.\n"
            "• EMA12/EMA26과 ETF 유니버스는 참고 진단 전용이며 공식 BOS 신호를 차단하지 않습니다.\n"
            "• 방향 매핑: BULLISH=SOXL BUY, BEARISH=SOXS BUY\n"
        )
    else:
        guidance = (
            "• 공식 방향 엔진: KOR_BOS_3M_ONLY_V1 (완료 3분봉 BOS 단독, KODEX 200 069500)\n"
            "• 완료 3분봉 BOS만 BULLISH/BEARISH/WAIT를 결정합니다. EMA12/EMA26은 참고 진단입니다.\n"
            "• EMA/ETF 데이터 부족·불일치는 BOS 공식 방향을 차단하지 않습니다.\n"
            "• 방향 매핑: BULLISH=KODEX 레버리지 BUY, BEARISH=KODEX 인버스 BUY\n"
            "• 장초반·11:30·14:30 정규 사이클과 급등락 추가 1회 제한을 유지합니다.\n"
            "• 계좌·세션·AUTO·주문·손절·위험 관리는 별도 실행 런타임이 유지합니다.\n"
        )
    title = "마지막 공식 방향 복원" if saved_direction else "공식 방향 재계산 대기"
    direction_line = f"• 마지막 확정 방향: {light}{direction}" if saved_direction else "• 마지막 확정 방향: 저장된 공식 방향 없음"
    detail_lines = []
    if saved_at: detail_lines.append(f"• 마지막 확정/저장 시각: {saved_at}")
    if saved_score is not None:
        saved_score_label = "직전 EMA 진단값" if mode == "USA" else "저장 점수"
        detail_lines.append(f"• {saved_score_label}: {saved_score:+.2f}/100")
    if saved_confidence is not None:
        saved_confidence_label = "직전 EMA 진단 신뢰도" if mode == "USA" else "저장 신뢰도"
        detail_lines.append(f"• {saved_confidence_label}: {saved_confidence:.1f}%")
    if saved_source_key: detail_lines.append(f"• 저장 데이터 키: {saved_source_key}")
    message = (
        f"✅ [{mode}] [SYSTEM RESTART] [STARTUP DIRECTION] 재시작 완료 · 분석 엔진 실행 중 | 이전: {title}\n"
        f"• 직전 상태: {light}{direction}\n"
        f"• 최종 매매신호: 🟡WAIT (재시작 후 새 데이터로 확인 전)\n"
        f"{direction_line}\n"
        + guidance
        + ("\n".join(detail_lines) + "\n" if detail_lines else "")
        + f"• 공식 엔진 출처: {saved_source_display} | 저장 상태: {saved_status}\n"
        + f"• 세션: {session} | 평가 시각: {now_kst:%Y-%m-%d %H:%M:%S} KST\n"
        + "• 매매 결정: WAIT (재시작 후 새 데이터로 재확인 전)\n"
        + "• AUTO: OFF (재시작 안전 기본값). 복원 방향은 표시 전용입니다. 재진입·반전·주문을 발생시키지 않으며 AUTO 설정도 변경하지 않습니다.\n"
        + "• 공식 매매신호는 새 완료봉/새 평가 데이터로 다시 확인합니다."
    )

    # Send one identical startup payload to Telegram and TRADING: B shows the restored direction; M stays WAIT.
    telegram_sent_modes = LIVE_CONFIG.setdefault("_STARTUP_DIRECTION_TELEGRAM_SENT", set())
    sheet_sent_modes = LIVE_CONFIG.setdefault("_STARTUP_DIRECTION_SHEET_SENT", set())
    if mode not in telegram_sent_modes:
        try:
            if bool(send_telegram_message(message, apply_direction_light=False)):
                telegram_sent_modes.add(mode)
                log_to_file(
                    f"✅ [{mode}] 재시작 방향 Telegram 전달 확인 | channel=TELEGRAM | display_only=TRUE"
                )
            else:
                log_event_keepalive(
                    f"STARTUP_DIRECTION_TELEGRAM_FILTERED_{mode}",
                    f"⚠️ [{mode}] 재시작 상태 Telegram 미전송 | 필터/전송 결과=False",
                    interval_sec=60,
                )
        except Exception as exc:
            log_event_keepalive(f"STARTUP_DIRECTION_NOTICE_ERROR_{mode}", f"⚠️ [{mode}] 재시작 방향 텔레그램 전송 실패 | {type(exc).__name__}: {str(exc)[:120]}", interval_sec=60)
    sheet_pending_modes = LIVE_CONFIG.setdefault("_STARTUP_DIRECTION_SHEET_PENDING", set())
    if mode not in sheet_sent_modes and mode not in sheet_pending_modes:
        sheet_writer = globals().get("log_to_sheet_col")
        if callable(sheet_writer):
            sheet_pending_modes.add(mode)

            def _startup_sheet_write_completed(success):
                sheet_pending_modes.discard(mode)
                if success:
                    sheet_sent_modes.add(mode)
                    log_to_file(
                        f"✅ [{mode}] 재시작 방향 워크시트 기록 완료 | channel=TRADING | display_only=TRUE"
                    )
                else:
                    log_event_keepalive(
                        f"STARTUP_DIRECTION_SHEET_WRITE_FAILED_{mode}",
                        f"⚠️ [{mode}] 재시작 방향 워크시트 기록 실패 | channel=TRADING | 다음 평가에서 재시도",
                        interval_sec=30,
                    )
                LIVE_CONFIG["_STARTUP_DIRECTION_SHEET_PENDING"] = sheet_pending_modes
                LIVE_CONFIG["_STARTUP_DIRECTION_SHEET_SENT"] = sheet_sent_modes

            try:
                queued = sheet_writer(
                    globals().get("COL_SUMM", 14),
                    message,
                    trend_direction=direction,
                    on_complete=_startup_sheet_write_completed,
                )
                if queued:
                    log_to_file(
                        f"📤 [{mode}] 재시작 방향 워크시트 기록 큐 등록 | channel=TRADING"
                    )
                else:
                    sheet_pending_modes.discard(mode)
                    log_event_keepalive(
                        f"STARTUP_DIRECTION_SHEET_QUEUE_REJECTED_{mode}",
                        f"⚠️ [{mode}] 재시작 상태 워크시트 큐 거부 | 다음 평가에서 재시도",
                        interval_sec=60,
                    )
            except Exception as exc:
                sheet_pending_modes.discard(mode)
                log_event_keepalive(f"STARTUP_DIRECTION_SHEET_ERROR_{mode}", f"⚠️ [{mode}] 재시작 방향 TRADING 기록 실패 | {type(exc).__name__}: {str(exc)[:120]}", interval_sec=60)
        else:
            log_event_keepalive(
                f"STARTUP_DIRECTION_SHEET_WRITER_MISSING_{mode}",
                f"⚠️ [{mode}] 재시작 확인 워크시트 기록 대기 | log_to_sheet_col 함수 없음",
                interval_sec=60,
            )
    LIVE_CONFIG["_STARTUP_DIRECTION_SHEET_PENDING"] = sheet_pending_modes
    LIVE_CONFIG["_STARTUP_DIRECTION_TELEGRAM_SENT"] = telegram_sent_modes
    LIVE_CONFIG["_STARTUP_DIRECTION_SHEET_SENT"] = sheet_sent_modes
    if mode not in telegram_sent_modes or mode not in sheet_sent_modes:
        telegram_status = "SENT" if mode in telegram_sent_modes else "RETRY"
        sheet_status = "SENT" if mode in sheet_sent_modes else "PENDING"
        log_event_keepalive(
            f"STARTUP_DIRECTION_DELIVERY_PENDING_{mode}",
            f"ℹ️ [{mode}] 재시작 방향 채널별 전달 상태 | TELEGRAM={telegram_status} | TRADING={sheet_status}",
            interval_sec=30,
        )
        LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] = pending
        return False
    wait_sent.add(mode)
    pending.discard(mode)
    LIVE_CONFIG["_STARTUP_DIRECTION_WAIT_NOTICE_SENT"] = wait_sent
    LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] = pending
    log_to_file(f"✅ [{mode}] 재시작 방향 안내 전송 완료 | restored={direction} | 표시 전용 · 매매 결정 WAIT · 신규 주문 없음")
    return True

def _market_regime_data_source_log_message(mode, result):
    """Return data provenance for the file log only; never append it to published messages."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    source_rows = (
        details.get("us_market_rows")
        if mode == "KOR"
        else details.get("factor_rows")
    )
    if not isinstance(source_rows, dict):
        return ""
    source_labels = {
        "QQQ": "NASDAQ ETF",
        "SOXX": "반도체 ETF",
        "VIXY": "변동성 ETF",
        "USO": "원유 ETF",
        "IEF": "미국 국채 ETF",
        "UUP": "달러 ETF",
    }
    source_input_keys = (
        tuple(globals().get("KOR_US_CONTEXT_KEYS") or ())
        if mode == "KOR"
        else tuple(globals().get("USA_ETF_DISPLAY_ORDER") or ())
    )
    if not source_input_keys:
        source_input_keys = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
    source_items = []
    for key in source_input_keys:
        row = source_rows.get(key) if isinstance(source_rows.get(key), dict) else {}
        source = str(row.get("source") or "").strip()
        symbol = str(row.get("proxy_symbol") or row.get("symbol") or "").strip()
        if source:
            label = source_labels.get(key, key)
            source_items.append(
                f"{label}({key})={symbol or key}({source})"
            )
    if not source_items:
        return ""
    return f"🔎 [{mode} DATA SOURCE] " + " | ".join(source_items)


def _market_regime_usa_etf_weighted_score(result):
    """Return the read-only six-ETF weighted reference score for USA diagnostics."""
    result = result if isinstance(result, dict) else {}
    reference = result.get("usa_etf_reference_details")
    if not isinstance(reference, dict):
        details = result.get("details")
        reference = details if isinstance(details, dict) else {}
    scores = reference.get("component_scores")
    weights = reference.get("factor_weights")
    if not isinstance(scores, dict) or not isinstance(weights, dict):
        return None

    display_order = tuple(globals().get("USA_ETF_DISPLAY_ORDER") or (
        "SOXX", "VIXY", "QQQ", "USO", "IEF", "UUP"
    ))
    total = 0.0
    weight_total = 0.0
    for key in display_order:
        weight = _safe_float(weights.get(key), None)
        if weight is None or weight < 0.0:
            return None
        if weight <= 0.0:
            continue
        score = _safe_float(scores.get(key), None)
        # A missing score with a non-zero weight means the six-factor total
        # cannot be represented faithfully. score_usa_decision normally
        # redistributes missing weights before publishing this diagnostic.
        if score is None:
            return None
        total += score * weight / 100.0
        weight_total += weight
    if weight_total <= 0.0:
        return None
    return round(total, 2)


def _market_regime_usa_etf_weighted_score_line(current_score, previous_score=None):
    """Format the weighted-score trend; color describes change, not score sign."""
    current = _safe_float(current_score, None)
    previous = _safe_float(previous_score, None)
    if current is None:
        return "• ETF 6종 참고 가중 합산점수: N/A | 직전 대비: 점수 계산 대기"
    if previous is None:
        return (
            f"• ETF 6종 참고 가중 합산점수: {current:+.2f}점 "
            "| 🟡 직전 대비: 비교 기준 저장"
        )

    delta = round(current - previous, 2)
    if delta > 0.0:
        light, label = "🟢", "상승"
    elif delta < 0.0:
        light, label = "🔴", "하락"
    else:
        light, label = "🟡", "보합"
    return (
        f"• ETF 6종 참고 가중 합산점수: {current:+.2f}점 "
        f"| 직전 대비: {delta:+.2f}점 {light} {label}"
    )



def _market_regime_usa_etf_confirmation_snapshot(result, bucket):
    """Build the ETF-universe reference direction for diagnostics only."""
    current_score = _market_regime_usa_etf_weighted_score(result)
    reference = result.get("usa_etf_reference_details") if isinstance(result, dict) else {}
    reference = reference if isinstance(reference, dict) else {}
    reference_status = str(
        reference.get("status")
        or ("READY" if current_score is not None else "DATA_WAIT")
    ).upper().strip()
    reference_direction = str(reference.get("direction") or "WAIT").upper().strip()
    reference_confidence = _safe_float(reference.get("confidence"), 0.0) or 0.0
    core_ready = reference.get("core_etf_ready")
    core_aligned = reference.get("core_etf_aligned")
    core_direction = str(reference.get("core_etf_direction") or "").upper().strip()
    component_scores = (
        reference.get("component_scores")
        if isinstance(reference.get("component_scores"), dict) else {}
    )
    factor_weights = (
        reference.get("factor_weights")
        if isinstance(reference.get("factor_weights"), dict) else {}
    )
    weight_signature = "|".join(
        key for key in USA_ETF_DISPLAY_ORDER
        if _safe_float(component_scores.get(key), None) is not None
        and (_safe_float(factor_weights.get(key), 0.0) or 0.0) > 0.0
    )

    if reference_direction not in {"BULLISH", "BEARISH"}:
        if current_score is not None and reference_confidence >= 60.0:
            if current_score >= 10.0:
                reference_direction = "BULLISH"
            elif current_score <= -10.0:
                reference_direction = "BEARISH"

    score_direction = "WAIT"
    core_etf_directions = reference.get("core_etf_directions")
    core_etf_directions = (
        core_etf_directions if isinstance(core_etf_directions, dict) else {}
    )
    core_qqq_direction = str(
        core_etf_directions.get("QQQ") or "N/A"
    ).upper().strip()
    core_soxx_direction = str(
        core_etf_directions.get("SOXX") or "N/A"
    ).upper().strip()
    core_direction_detail = (
        f"QQQ={core_qqq_direction}, SOXX={core_soxx_direction}"
    )
    core_contract_ok = (
        (core_ready is None or bool(core_ready))
        and (core_aligned is None or bool(core_aligned))
        and (
            core_direction not in {"BULLISH", "BEARISH"}
            or core_direction == reference_direction
        )
    )
    if (
        reference_status == "READY"
        and core_contract_ok
        and reference_confidence >= 60.0
        and current_score is not None
        and current_score >= 10.0
        and reference_direction == "BULLISH"
    ):
        score_direction = "BULLISH"
    elif (
        reference_status == "READY"
        and core_contract_ok
        and reference_confidence >= 60.0
        and current_score is not None
        and current_score <= -10.0
        and reference_direction == "BEARISH"
    ):
        score_direction = "BEARISH"

    # The 3-minute bucket tracks ETF-score movement for diagnostics. Final direction
    # Weighted ETF direction is diagnostic-only and never gates the BOS official direction.
    state_loader = globals().get("_market_regime_state_load")
    state_saver = globals().get("_market_regime_state_save")
    try:
        state = state_loader() if callable(state_loader) else None
    except Exception:
        state = None
    state_available = isinstance(state, dict) and not bool(state.get("state_load_error"))
    saved = (
        state.get("usa_etf_universe_weighted_score")
        if state_available else {}
    )
    saved = saved if isinstance(saved, dict) else {}
    saved_bucket = str(saved.get("bucket") or "")
    saved_score = _safe_float(saved.get("score"), None)
    saved_weight_signature = str(saved.get("weight_signature") or "")
    composition_changed = bool(
        saved_bucket and saved_weight_signature
        and saved_weight_signature != weight_signature
    )

    history = saved.get("score_history")
    history = list(history) if isinstance(history, list) else []
    same_bucket = bool(
        saved_bucket == str(bucket)
        and saved_weight_signature == weight_signature
    )
    previous_score = _safe_float(saved.get("previous_score"), None)
    sampled_score = current_score
    if same_bucket:
        if saved_score is not None:
            sampled_score = saved_score
        # Use the immutable bucket sample for the diagnostic delta while the
        # current_score remains a reference diagnostic; EMA direction is computed separately.
        if not history:
            if previous_score is not None:
                history.append({"bucket": "previous", "score": previous_score})
            if saved_score is not None:
                history.append({"bucket": saved_bucket, "score": saved_score})
    else:
        bucket_gap_seconds = None
        if saved_bucket:
            try:
                from datetime import datetime as _datetime
                bucket_gap_seconds = (
                    _datetime.strptime(str(bucket), "%Y%m%d%H%M")
                    - _datetime.strptime(saved_bucket, "%Y%m%d%H%M")
                ).total_seconds()
            except (TypeError, ValueError, OverflowError):
                bucket_gap_seconds = None
        if (
            bucket_gap_seconds is None
            or bucket_gap_seconds > 240.0
            or bucket_gap_seconds <= 0.0
            or composition_changed
        ):
            history = []
            saved_score = None
            previous_score = None
        else:
            previous_score = saved_score
            if saved_score is not None and (
                not history or str(history[-1].get("bucket") or "") != saved_bucket
            ):
                history.append({"bucket": saved_bucket or "previous", "score": saved_score})
        if current_score is not None and state_available:
            history.append({"bucket": str(bucket), "score": current_score})
            history = history[-4:]
            state["usa_etf_universe_weighted_score"] = {
                "bucket": str(bucket),
                "score": current_score,
                "previous_score": previous_score,
                "score_history": history,
                "reference_status": reference_status,
                "score_direction": reference_direction,
                "confidence": reference_confidence,
                "weight_signature": weight_signature,
                "updated_at": _as_kst_datetime().isoformat(timespec="seconds"),
            }
            if callable(state_saver):
                try:
                    state_saver()
                except Exception:
                    pass

    score_values = [
        _safe_float(item.get("score"), None)
        for item in history if isinstance(item, dict)
    ]
    score_values = [value for value in score_values if value is not None]
    recent_deltas = [
        round(score_values[index] - score_values[index - 1], 2)
        for index in range(1, len(score_values))
    ][-3:]
    latest_delta = recent_deltas[-1] if recent_deltas else None
    change_direction = (
        "BULLISH" if latest_delta is not None and latest_delta > 0.0
        else "BEARISH" if latest_delta is not None and latest_delta < 0.0
        else "FLAT" if latest_delta == 0.0
        else "WAIT"
    )
    delta = latest_delta

    current_score_text = (
        f"{current_score:+.2f}" if current_score is not None else "N/A"
    )

    if reference_status != "READY":
        reason = f"ETF 확인 핵심 입력 미완성({reference_status})"
    elif core_ready is False:
        reason = (
            f"ETF 확인 핵심 QQQ/SOXX 데이터 미준비 ({core_direction_detail})"
        )
    elif core_aligned is False:
        reason = (
            f"ETF 확인 핵심 QQQ/SOXX 방향 불일치 ({core_direction_detail})"
        )
    elif (
        core_direction in {"BULLISH", "BEARISH"}
        and reference_direction in {"BULLISH", "BEARISH"}
        and core_direction != reference_direction
    ):
        reason = (
            "핵심 QQQ/SOXX 방향과 ETF 전체 유니버스 방향 불일치 "
            f"(핵심={core_direction}, 전체 ETF={reference_direction}; "
            f"{core_direction_detail})"
        )
    elif score_direction == "WAIT":
        if (
            core_direction in {"BULLISH", "BEARISH"}
            and reference_direction == "WAIT"
        ):
            threshold_text = (
                "BULLISH 기준=+10점/합의도 60%"
                if core_direction == "BULLISH"
                else "BEARISH 기준=-10점/합의도 60%"
            )
            reason = (
                f"핵심 QQQ/SOXX 방향 일치({core_direction}; "
                f"{core_direction_detail}) | ETF 전체 확정 조건 미충족 "
                f"(종합점수={current_score_text}, "
                f"합의도={reference_confidence:.1f}%, {threshold_text})"
            )
        else:
            reason = (
                "ETF 전체 점수·합의 조건 미충족 "
                f"(종합점수={current_score_text}, "
                f"합의도={reference_confidence:.1f}%, 기준=±10점/60%)"
            )
    else:
        delta_text = (
            f" | 최근 3분 점수 변화={delta:+.2f}점({change_direction})"
            if delta is not None else " | 3분 점수 변화 진단 표본 수집 중"
        )
        reason = (
            f"ETF 유니버스 확인 방향={score_direction} "
            f"(점수={current_score:+.2f}, 합의도={reference_confidence:.1f}%)"
            + delta_text
        )
        if composition_changed:
            reason += " | 입력 구성 변경으로 점수 변화 이력 재수집"

    return {
        "status": reference_status,
        "score": current_score,
        "sample_score": sampled_score,
        "previous_score": previous_score,
        "delta": delta,
        "recent_deltas": recent_deltas,
        "score_direction": score_direction,
        "change_direction": change_direction,
        "direction": score_direction,
        "bypass": False,
        "confidence": reference_confidence,
        "weight_signature": weight_signature,
        "composition_changed": composition_changed,
        "core_etf_ready": core_ready,
        "core_etf_aligned": core_aligned,
        "core_etf_direction": core_direction or reference_direction,
        "core_etf_directions": dict(core_etf_directions),
        "bucket": str(bucket),
        "source_key": str(result.get("data_key") or result.get("bar_key") or ""),
        "reason": reason,
    }

def _market_regime_usa_etf_weighted_score_trend_line(result, bucket):
    """Format the three-minute ETF score-delta diagnostic from the saved sample."""
    confirmation = _market_regime_usa_etf_confirmation_snapshot(result, bucket)
    return _market_regime_usa_etf_weighted_score_line(
        confirmation.get("sample_score", confirmation.get("score")), confirmation.get("previous_score")
    )


def _market_regime_usa_etf_price_change_snapshot(rows, bucket):
    """Compare each ETF price with its own immediately preceding completed 3-minute sample."""
    from datetime import datetime as _datetime

    rows = rows if isinstance(rows, dict) else {}
    bucket = str(bucket or "").strip()
    if not bucket:
        return {}

    state_loader = globals().get("_market_regime_state_load")
    state_saver = globals().get("_market_regime_state_save")
    try:
        state = state_loader() if callable(state_loader) else None
    except Exception:
        state = None
    if not isinstance(state, dict) or bool(state.get("state_load_error")):
        return {}

    current_prices = {}
    for key, row in rows.items():
        row = row if isinstance(row, dict) else {}
        if row.get("freshness_ok") is False:
            continue
        age = _safe_float(row.get("age_sec"), None)
        if age is not None and age > 300.0:
            continue
        price = _safe_float(row.get("last_value", row.get("last")), None)
        if price is not None and price > 0.0:
            current_prices[str(key).upper()] = price

    saved = state.get("usa_etf_price_change_samples")
    saved = saved if isinstance(saved, dict) else {}
    saved_bucket = str(saved.get("bucket") or "")
    saved_prices = saved.get("prices")
    saved_prices = saved_prices if isinstance(saved_prices, dict) else {}
    same_bucket = saved_bucket == bucket

    if same_bucket:
        # Refresh the current bucket with the latest valid price for each symbol.
        # The preceding bucket remains fixed as the comparison baseline.
        sampled_prices = {
            str(key).upper(): value
            for key, raw in saved_prices.items()
            if (value := _safe_float(raw, None)) is not None and value > 0.0
        }
        changed_prices = False
        for key, price in current_prices.items():
            if sampled_prices.get(key) != price:
                sampled_prices[key] = price
                changed_prices = True
        previous_prices = saved.get("previous_prices")
        previous_prices = previous_prices if isinstance(previous_prices, dict) else {}
        if changed_prices:
            state["usa_etf_price_change_samples"] = {
                "bucket": bucket,
                "prices": sampled_prices,
                "previous_prices": previous_prices,
                "updated_at": _as_kst_datetime().isoformat(timespec="seconds"),
            }
            if callable(state_saver):
                try:
                    state_saver()
                except Exception:
                    pass
    else:
        # Only adjacent three-minute samples are comparable. A longer gap starts
        # a new baseline rather than comparing against stale prices.
        previous_prices = {}
        if saved_bucket:
            try:
                bucket_gap_seconds = (
                    _datetime.strptime(bucket, "%Y%m%d%H%M")
                    - _datetime.strptime(saved_bucket, "%Y%m%d%H%M")
                ).total_seconds()
            except (TypeError, ValueError, OverflowError):
                bucket_gap_seconds = None
            if bucket_gap_seconds is not None and 0.0 < bucket_gap_seconds <= 240.0:
                previous_prices = {
                    str(key).upper(): value
                    for key, raw in saved_prices.items()
                    if (value := _safe_float(raw, None)) is not None and value > 0.0
                }
        sampled_prices = current_prices
        state["usa_etf_price_change_samples"] = {
            "bucket": bucket,
            "prices": sampled_prices,
            "previous_prices": previous_prices,
            "updated_at": _as_kst_datetime().isoformat(timespec="seconds"),
        }
        if callable(state_saver):
            try:
                state_saver()
            except Exception:
                pass

    changes = {}
    for key, current_price in sampled_prices.items():
        previous_price = _safe_float(previous_prices.get(key), None)
        change_pct = (
            ((current_price / previous_price) - 1.0) * 100.0
            if previous_price is not None and previous_price > 0.0
            else None
        )
        changes[key] = {"change_pct": change_pct}
    return changes


def _market_regime_etf_universe_log_message(mode, result, now_kst=None):
    """Build the market-input inventory for file logs and Telegram reference details."""
    mode = str(mode or "").upper().strip()
    if mode not in {"KOR", "USA"}:
        return ""
    result = result if isinstance(result, dict) else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    common = result.get("common_pattern_engine")
    common = common if isinstance(common, dict) else {}
    now_kst = _as_kst_datetime(now_kst)
    direction = str(result.get("final_trade_signal") or result.get("direction") or "WAIT").upper().strip()
    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    usa_price_change_samples = {}

    def _row_text(
        key, row, scores, weights, names, *,
        currency="USD", weight_label="가중치", price_decimals=2,
    ):
        row = row if isinstance(row, dict) else {}
        price = _safe_float(row.get("last_value", row.get("last")), None)
        previous_close = _safe_float(row.get("previous_close"), None)
        if previous_close is None:
            previous_close = _safe_float(row.get("previous_regular_close"), None)
        change_pct = ((price / previous_close - 1.0) * 100.0) if (
            price is not None and previous_close is not None and previous_close > 0
        ) else None
        score = _safe_float(
            scores.get(key) if isinstance(scores, dict) else None,
            _safe_float(row.get("score"), _safe_float(row.get("raw_signal_score"), None)),
        )
        weight = _safe_float(weights.get(key), None) if isinstance(weights, dict) else None
        age = _safe_float(row.get("age_sec"), None)
        if mode == "USA":
            if row.get("freshness_ok") is False:
                freshness = "STALE"
            elif row.get("freshness_ok") is True:
                freshness = "FRESH"
            elif age is not None:
                freshness = "FRESH" if age <= 300.0 else "STALE"
            else:
                freshness = "QUOTE" if price is not None else "NO_DATA"
        elif row.get("freshness_ok") is False:
            freshness = "STALE"
        elif row.get("freshness_ok") is True:
            freshness = "FRESH"
        elif age is not None:
            freshness = "FRESH" if age <= (600.0 if key == "FOREIGN_FLOW" else 300.0) else "STALE"
        else:
            freshness = "QUOTE" if price is not None else "NO_DATA"
        price_text = (
            f"{currency} {price:,.{price_decimals}f}" if price is not None else "N/A"
        )
        change_text = f"{change_pct:+.2f}%" if change_pct is not None else "N/A"
        inverse_adjustment = key in MARKET_DIRECTION_INVERSE_ETF_KEYS
        if mode != "USA":
            inverse_adjustment = inverse_adjustment or bool(row.get("inverse_adjustment"))
        market_impact_change_pct = (
            -change_pct if inverse_adjustment and change_pct is not None else change_pct
        )
        # USA ETF change lights describe the ETF's actual price move, not its
        # directional market-impact interpretation. Keep legacy KOR semantics.
        displayed_change_pct = (
            change_pct if mode == "USA" else market_impact_change_pct
        )
        change_light = (
            "🟢" if displayed_change_pct > 0
            else "🔴" if displayed_change_pct < 0
            else "🟡"
        ) if displayed_change_pct is not None else "⚪"
        sample_change = usa_price_change_samples.get(key, {})
        sample_change = sample_change if isinstance(sample_change, dict) else {}
        sample_change_pct = _safe_float(sample_change.get("change_pct"), None)
        sample_change_text = (
            f"{sample_change_pct:+.2f}%" if sample_change_pct is not None else "N/A"
        )
        sample_change_light = (
            "🟢" if sample_change_pct > 0
            else "🔴" if sample_change_pct < 0
            else "🟡"
        ) if sample_change_pct is not None else "⚪"
        score_light = (
            "🟢" if score > 0 else "🔴" if score < 0 else "🟡"
        ) if score is not None else "⚪"
        score_text = f"{score:+.1f}점" if score is not None else "N/A"
        weight_text = (
            f"{weight:.0f}%" if mode == "USA" and weight is not None
            else f"{weight:.1f}%" if weight is not None
            else "N/A"
        )
        age_text = f"{age:.0f}s" if age is not None else "N/A"
        line = (
            f"{names.get(key, key)}({key})={price_text} | {change_light} 전일대비={change_text}"
        )
        if mode == "USA":
            line += f" | {sample_change_light} 직전대비={sample_change_text}"
        line += (
            f" | {score_light} 점수={score_text} | {weight_label}={weight_text} "
            f"| 신선도={freshness} | 경과={age_text}"
        )
        if key == "FOREIGN_FLOW":
            futures = _safe_float(row.get("futures_foreign_net_qty"), None)
            spot = _safe_float(row.get("spot_foreign_net_qty"), None)
            flow_parts = []
            if futures is not None:
                flow_parts.append(f"선물순매수={futures:+,.0f}계약")
            if spot is not None:
                flow_parts.append(f"현물순매수={spot:+,.0f}주")
            if flow_parts:
                line += " | " + " · ".join(flow_parts)
        reason = str(row.get("reason") or "").strip()
        missing_fields = [
            str(item).strip()
            for item in (row.get("missing_fields") or [])
            if str(item).strip()
        ]
        if mode == "USA" and (
            score is None or weight is None or weight <= 0.0
        ):
            detail = reason or " · ".join(missing_fields) or "입력 누락·지연"
            line += f" | 반영=제외 | 사유={detail}"
        elif price is None and score is None and reason:
            line += f" | 사유={reason}"
        return line

    us_names = {
        "QQQ": "나스닥", "SOXX": "반도체", "VIXY": "변동성",
        "USO": "원유", "IEF": "미국채", "UUP": "달러",
    }
    if mode == "USA":
        keys = tuple(globals().get("USA_ETF_DISPLAY_ORDER") or (
            "SOXX", "VIXY", "QQQ", "USO", "IEF", "UUP"
        ))
        rows = details.get("factor_rows") if isinstance(details.get("factor_rows"), dict) else {}
        scores = details.get("component_scores") if isinstance(details.get("component_scores"), dict) else {}
        if not scores:
            scores = details.get("component_values") if isinstance(details.get("component_values"), dict) else {}
        weights = details.get("factor_weights") if isinstance(details.get("factor_weights"), dict) else {}
        # In plug-in-only mode the official strategy consumes the separately calculated
        # ETF-universe direction as its confirmation input. Keep the detailed
        # factor inventory alongside the official result for auditability.
        reference = result.get("usa_etf_reference_details")
        reference = reference if isinstance(reference, dict) else {}
        if not rows:
            rows = reference.get("factor_rows") if isinstance(reference.get("factor_rows"), dict) else {}
        if not scores:
            scores = reference.get("component_scores") if isinstance(reference.get("component_scores"), dict) else {}
        if not weights:
            weights = reference.get("factor_weights") if isinstance(reference.get("factor_weights"), dict) else {}
        price_bucket = now_kst.replace(
            minute=(now_kst.minute // 3) * 3, second=0, microsecond=0,
        ).strftime("%Y%m%d%H%M")
        usa_price_change_samples = _market_regime_usa_etf_price_change_snapshot(
            rows, price_bucket,
        )
        common_diagnostics = (
            common.get("diagnostics")
            if isinstance(common.get("diagnostics"), dict) else {}
        )
        rapid_active = bool(common_diagnostics.get("soxx_rapid_risk_alert"))
        rapid_direction = str(
            common_diagnostics.get("soxx_rapid_direction") or "WAIT"
        ).upper()
        rapid_move_pct = _safe_float(
            common_diagnostics.get("soxx_rapid_move_pct"), None
        )
        rapid_move_text = (
            f"{rapid_move_pct:+.2f}%" if rapid_move_pct is not None else "N/A"
        )
        if rapid_active:
            confirmation_header = (
                f"📊 [USA ETF UNIVERSE] [SOXX RAPID RISK] "
                f"{now_kst:%Y-%m-%d %H:%M:%S} KST | 공식방향={direction} "
                f"| SOXX={rapid_direction}({rapid_move_text})"
            )
            confirmation_reason = (
                "• SOXX 급변은 위험 관찰 전용이며, USA 공식 방향은 완료 3분봉 BOS 단독으로 결정합니다."
            )
        else:
            confirmation_header = (
                f"📊 [USA ETF UNIVERSE] [DIRECTION REFERENCE] "
                f"{now_kst:%Y-%m-%d %H:%M:%S} KST | 공식방향={direction} "
                f"| ETF 참고상태={status}"
            )
            confirmation_reason = (
                "• USA 공식 방향은 완료 3분봉 BOS 단독으로 결정합니다. "
                "ETF 유니버스는 참고용 진단 데이터이며 방향 불일치·데이터 대기는 "
                "공식 방향을 차단하지 않습니다."
            )
        lines = [confirmation_header, confirmation_reason]
        lines.extend(
            "  - " + _row_text(key, rows.get(key), scores, weights, us_names)
            for key in keys
        )
        reference_price = _safe_float(common.get("current_price"), None)
        if reference_price is None:
            reference_price = _safe_float(result.get("soxl_reference_price"), None)
        reference_price_text = (
            f"USD {reference_price:,.2f}" if reference_price is not None else "N/A"
        )
        reference_symbol = str(common.get("symbol") or "SOXL").upper()
        lines.append(
            f"• 방향 기준 종목={reference_symbol} | 기준 시세={reference_price_text} "
            "| 최종 매매 매핑: BULLISH=SOXL BUY / BEARISH=SOXS BUY"
        )
        return "\n".join(lines)

    # KOR market composition is not a KODEX ETF pair: its factor inputs are
    # KOSPI200 futures, Samsung, SK Hynix, the six-ETF U.S. aggregate,
    # foreign flow, and USD/KRW. KODEX 200/inverse are execution instruments only.
    factor_rows = details.get("factor_rows") if isinstance(details.get("factor_rows"), dict) else {}
    factor_scores = details.get("component_scores") if isinstance(details.get("component_scores"), dict) else {}
    factor_weights = details.get("factor_weights") if isinstance(details.get("factor_weights"), dict) else {}
    effective_weights = details.get("effective_factor_weights")
    if isinstance(effective_weights, dict):
        factor_weights = effective_weights
    domestic_names = {
        "K200F": "KOSPI200 선물",
        "SAMSUNG": "삼성전자",
        "SK_HYNIX": "SK하이닉스",
        "FOREIGN_FLOW": "외국인 선물·현물 수급",
        "USDKRW": "원/달러 환율",
    }
    domestic_rows = ("K200F", "SAMSUNG", "SK_HYNIX")
    context_rows = ("FOREIGN_FLOW", "USDKRW")
    lines = [
        f"📊 [KOR MARKET UNIVERSE] {now_kst:%Y-%m-%d %H:%M:%S} KST | 공식방향={direction} | 상태={status}",
        "• 국내 방향 분석 입력 (공식 방향 엔진의 입력 구성과 별도 진단)",
    ]
    for key in domestic_rows:
        decimals = 2 if key == "K200F" else 0
        lines.append(
            "  - " + _row_text(
                key, factor_rows.get(key), factor_scores, factor_weights,
                domestic_names, currency="KRW", price_decimals=decimals,
            )
        )

    us_rows = details.get("us_market_rows") if isinstance(details.get("us_market_rows"), dict) else {}
    us_scores = details.get("us_market_scores") if isinstance(details.get("us_market_scores"), dict) else {}
    us_weights = details.get("us_market_weights") if isinstance(details.get("us_market_weights"), dict) else {}
    us_keys = tuple(globals().get("KOR_US_CONTEXT_DISPLAY_ORDER") or (
        "VIXY", "SOXX", "QQQ", "USO", "IEF", "UUP"
    ))
    us_group_weight = _safe_float(factor_weights.get("US_MARKET"), None)
    group_weight_text = f"{us_group_weight:.1f}%" if us_group_weight is not None else "N/A"
    us_group_score = _safe_float(factor_scores.get("US_MARKET"), None)
    us_group_score_text = f"{us_group_score:+.1f}점" if us_group_score is not None else "N/A"
    us_group_light = (
        "🟢" if us_group_score > 0 else "🔴" if us_group_score < 0 else "🟡"
    ) if us_group_score is not None else "⚪"
    lines.append(
        f"• 미국시장 참고 ETF 6종 (국장 종합 가중치={group_weight_text}; "
        f"{us_group_light} 종합점수={us_group_score_text}; 개별 비중은 미국시장 내부 비중)"
    )
    lines.extend(
        "  - " + _row_text(
            key, us_rows.get(key), us_scores, us_weights, us_names,
            weight_label="미국시장 내 비중",
        )
        for key in us_keys
    )
    lines.append("• 국장 보조 입력")
    for key in context_rows:
        if key == "USDKRW":
            price_currency = "KRW/USD"
        else:
            price_currency = "N/A"
        line = _row_text(
            key, factor_rows.get(key), factor_scores, factor_weights,
            domestic_names, currency=price_currency, price_decimals=2,
        )
        if key == "USDKRW":
            fx_row = factor_rows.get(key) if isinstance(factor_rows.get(key), dict) else {}
            change_15m = _safe_float(fx_row.get("change_15m_pct"), None)
            if change_15m is not None:
                line += f" | 15분변화={change_15m:+.3f}%"
        lines.append("  - " + line)

    kor_price = _safe_float(common.get("current_price"), None)
    if kor_price is None:
        vertex = result.get("vertex_detection")
        vertex = vertex if isinstance(vertex, dict) else {}
        instrument = vertex.get("instrument")
        instrument = instrument if isinstance(instrument, dict) else {}
        kor_price = _safe_float(instrument.get("price"), None)
    kor_price_text = f"KRW {kor_price:,.0f}" if kor_price is not None else "N/A"
    lines.append(
        "• 매매 ETF 매핑(방향 입력이 아닌 실행 대상): "
        f"BULLISH → KODEX 200(069500) BUY | BEARISH → KODEX 인버스(114800) BUY "
        f"| 기준 종가={kor_price_text}"
    )
    return "\n".join(lines)

def _market_regime_log_etf_universe_snapshot(mode, result, now_kst=None):
    """Write USA ETF diagnostics every three minutes and KOR diagnostics every five minutes."""
    mode = str(mode or "").upper().strip()
    if mode not in {"KOR", "USA"}:
        return False
    logger = globals().get("log_to_file")
    if not callable(logger):
        return False
    now_kst = _as_kst_datetime(now_kst)
    bucket_minutes = 3 if mode == "USA" else 5
    bucket = now_kst.replace(
        minute=(now_kst.minute // bucket_minutes) * bucket_minutes,
        second=0, microsecond=0,
    ).strftime("%Y%m%d%H%M")
    live_config = globals().get("LIVE_CONFIG")
    if not isinstance(live_config, dict):
        live_config = {}
    buckets = live_config.setdefault("_ETF_UNIVERSE_LOG_BUCKETS", {})
    if not isinstance(buckets, dict):
        buckets = {}
        live_config["_ETF_UNIVERSE_LOG_BUCKETS"] = buckets
    if str(buckets.get(mode) or "") == bucket:
        return False
    message = _market_regime_etf_universe_log_message(mode, result, now_kst=now_kst)
    if not message:
        return False
    if mode == "USA":
        weighted_score_line = _market_regime_usa_etf_weighted_score_trend_line(
            result, bucket,
        )
        message_lines = message.splitlines()
        if message_lines:
            message_lines.insert(1, weighted_score_line)
            message = "\n".join(message_lines)
    logger(message)
    buckets[mode] = bucket
    return True


def _market_regime_score_diagnostic_log_message(mode, result):
    """Log USA ETF-universe reference inputs beside the BOS-only official direction."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    if (
        mode != "USA"
        or str(result.get("direction_source") or "").upper().strip()
        not in {COMMON_PATTERN_ENGINE_ID, "PATTERN_DETECT_V1", "USA_RAPID_FIRST_CONSENSUS_V1"}
    ):
        return ""

    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    score = _safe_float(
        result.get("usa_etf_score_reference_score", result.get("score")), None
    )
    component_values = details.get("component_values")
    if not isinstance(component_values, dict):
        component_values = details.get("component_scores")
    if not isinstance(component_values, dict):
        component_values = {}
    effective_weights = details.get("unrounded_effective_factor_weights")
    if not isinstance(effective_weights, dict):
        effective_weights = details.get("effective_factor_weights")
    if not isinstance(effective_weights, dict):
        effective_weights = details.get("factor_weights")
    if not isinstance(effective_weights, dict):
        effective_weights = {}

    bullish_consensus = 0.0
    bearish_consensus = 0.0
    for key, value in component_values.items():
        signed_value = _safe_float(value, None)
        if signed_value is None:
            continue
        weight = max(0.0, _safe_float(effective_weights.get(key), 0.0) or 0.0)
        if signed_value > 0.0:
            bullish_consensus += weight
        elif signed_value < 0.0:
            bearish_consensus += weight

    consensus_threshold = 60.0
    bullish_gap = max(0.0, 10.0 - score) if score is not None else None
    bearish_gap = max(0.0, score + 10.0) if score is not None else None
    reference_status = str(
        result.get("usa_etf_score_reference_status")
        or details.get("reference_status")
        or "UNKNOWN"
    ).upper().strip()
    reference_direction = str(
        result.get("usa_etf_score_reference_direction") or "WAIT"
    ).upper().strip()
    if reference_direction not in {"BULLISH", "BEARISH", "WAIT"}:
        reference_direction = "WAIT"

    reference_wait_reasons = []
    if score is None or reference_status not in {"READY", "PARTIAL"}:
        reference_wait_reasons.append(f"점수 데이터 상태={reference_status}")
    elif -10.0 < score < 10.0:
        target_direction = (
            "BEARISH" if score < 0.0
            else "BULLISH" if score > 0.0
            else (
                "BEARISH"
                if bearish_consensus > bullish_consensus
                else "BULLISH"
            )
        )
        gap = bearish_gap if target_direction == "BEARISH" else bullish_gap
        reference_wait_reasons.append(
            f"{target_direction} 참고 점수 기준까지 {gap:.2f}점 부족"
        )
    if score is not None and score >= 10.0 and bullish_consensus < consensus_threshold:
        reference_wait_reasons.append(
            f"BULLISH 참고 합의도 {bullish_consensus:.2f}% < {consensus_threshold:.2f}%"
        )
    elif score is not None and score <= -10.0 and bearish_consensus < consensus_threshold:
        reference_wait_reasons.append(
            f"BEARISH 참고 합의도 {bearish_consensus:.2f}% < {consensus_threshold:.2f}%"
        )
    reference_wait_reason = "; ".join(reference_wait_reasons) or "참고 점수·합의 기준 통과"

    official_direction = str(
        result.get("final_trade_signal") or result.get("direction") or "WAIT"
    ).upper().strip()
    if official_direction not in {"BULLISH", "BEARISH"}:
        official_direction = "WAIT"
    official_wait_reason = (
        "해당 없음"
        if official_direction in {"BULLISH", "BEARISH"}
        else str(
            result.get("reason")
            or "EMA 참고 진단 데이터 대기"
        )[:220]
    )
    score_model = result.get("score_model") if isinstance(result.get("score_model"), dict) else {}
    source_pattern = str(
        score_model.get("official_source_pattern") or "USA_DIRECTION_HOLD"
    )
    common = result.get("common_pattern_engine")
    common = common if isinstance(common, dict) else {}
    rapid = common.get("rapid_move") if isinstance(common.get("rapid_move"), dict) else {}
    rapid_direction = str(rapid.get("direction") or "WAIT").upper()
    rapid_reason = str(rapid.get("reason") or "완료 SOXL 1분봉 급변 미확정")

    score_text = f"{score:+.2f}/100" if score is not None else "N/A"
    bullish_gap_text = f"{bullish_gap:.2f}점" if bullish_gap is not None else "N/A"
    bearish_gap_text = f"{bearish_gap:.2f}점" if bearish_gap is not None else "N/A"
    return (
        "🧮 [USA DIRECTION DIAGNOSTICS] "
        f"공식 엔진=USA_BOS_3M_ONLY_V1 | EMA=DIAGNOSTIC_ONLY | ETF_UNIVERSE=REFERENCE_ONLY | 선택 패턴={source_pattern} | "
        f"RAPID_REFERENCE={rapid_direction} ({rapid_reason[:120]}) | "
        f"ETF 참고 점수={score_text} | "
        f"+10 BULLISH까지={bullish_gap_text} | "
        f"-10 BEARISH까지={bearish_gap_text} | "
        f"BULLISH 합의도={bullish_consensus:.2f}% | "
        f"BEARISH 합의도={bearish_consensus:.2f}% | "
        f"참고 합의 기준={consensus_threshold:.2f}% | "
        f"원시 ETF 점수 방향={reference_direction} | ETF 참고 판정 사유={reference_wait_reason} | "
        f"EMA 참고 진단 사유={official_wait_reason} | "
        f"EMA 참고 방향={official_direction} | BOS 공식 판정 근거={official_wait_reason}"
    )

def _market_regime_publish_status(mode, result, now_kst=None):
    """Publish one canonical direction/status message to TRADING and Telegram."""
    mode = str(mode or "").upper().strip()
    result = result if isinstance(result, dict) else {}
    now_kst = _as_kst_datetime(now_kst)

    if mode in {"KOR", "USA"}:
        try:
            _market_regime_log_etf_universe_snapshot(mode, result, now_kst=now_kst)
        except Exception as etf_log_error:
            logger = globals().get("log_event_keepalive")
            if callable(logger):
                logger(
                    f"ETF_UNIVERSE_LOG_ERROR_{mode}",
                    f"⚠️ [{mode}] ETF 진단 파일 로그 실패 | "
                    f"{type(etf_log_error).__name__}: {str(etf_log_error)[:120]}",
                    interval_sec=300,
                )

    if mode in {"KOR", "USA"}:
        _market_regime_record_confirmed_direction(mode, result, now_kst=now_kst)
        _market_regime_startup_direction_notice(mode, result, now_kst=now_kst)
        _market_regime_notify_direction_change(mode, result, now_kst=now_kst)

    if mode == "USA" and bool(result.get("duplicate_bar")):
        return False

    if mode == "USA":
        live_config = globals().get("LIVE_CONFIG")
        file_logger = globals().get("log_to_file")
        status_builder = globals().get("_market_regime_status_message")
        if isinstance(live_config, dict) and callable(file_logger) and callable(status_builder):
            diagnostic_bucket = now_kst.replace(
                minute=(now_kst.minute // 3) * 3, second=0, microsecond=0
            ).strftime("%Y%m%d%H%M")
            previous_bucket = str(live_config.get("_USA_ABCD_REFERENCE_DIAGNOSTIC_BUCKET") or "")
            if diagnostic_bucket != previous_bucket:
                try:
                    diagnostic_message = status_builder(
                        "USA", result, now_kst=now_kst,
                        include_quality_diagnostics=True,
                    )
                    file_logger(
                        "[USA] [MARKET CONTEXT] [STRATEGY PLUGIN] "
                        f"공식 방향={result.get('direction') or 'WAIT'} "
                        f"| 상태={result.get('status') or 'DATA_WAIT'} "
                        f"| source={result.get('data_key') or result.get('bar_key') or 'NO_DATA'} "
                        f"| 사유={str(result.get('reason') or '전략 모듈 대기')[:240]}\n"
                        + str(diagnostic_message or "")
                    )
                    live_config["_USA_ABCD_REFERENCE_DIAGNOSTIC_BUCKET"] = diagnostic_bucket
                except Exception as exc:
                    event_logger = globals().get("log_event_keepalive")
                    if callable(event_logger):
                        event_logger(
                            "USA_ABCD_REFERENCE_LOG_ERROR",
                            "USA 참고 진단 파일 기록 실패: %s: %s" % (
                                type(exc).__name__, str(exc)[:120]
                            ),
                            interval_sec=300,
                        )

        abcd = result.get("market_regime_abcd") if isinstance(result.get("market_regime_abcd"), dict) else {}
        session = get_usa_session(now_kst)
        wait_reason = str(result.get("reason") or "USA Vertex 방향 대기")
        status_key = (
            str(result.get("data_key") or result.get("bar_key") or abcd.get("source_key") or "").strip()
            or f"WAIT:{session}:{wait_reason.split('(')[0]}"
        )
        state = _market_regime_state_load()
        if not isinstance(state, dict) or bool(state.get("state_load_error")):
            return False
        notifications = state.get("notifications")
        if not isinstance(notifications, dict):
            notifications = {}
            state["notifications"] = notifications
        previous = notifications.get("USA")
        previous = previous if isinstance(previous, dict) else {}
        prior_status_key = (
            previous.get("usa_score_status_key")
            or previous.get("usa_vertex_status_key")
            or ""
        )
        if str(prior_status_key) == status_key:
            return False
        previous["usa_score_status_key"] = status_key
        notifications["USA"] = previous
        _market_regime_state_save()
    elif result.get("evaluated") is False or bool(result.get("duplicate_bar")):
        return False

    if mode == "USA":
        try:
            state = _market_regime_state_load()
            saved_messages = state.get("last_status_messages") if isinstance(state, dict) else None
            saved_usa = saved_messages.get("USA") if isinstance(saved_messages, dict) else None
            prior_prices = saved_usa.get("component_prices") if isinstance(saved_usa, dict) else None
            details = result.get("details") if isinstance(result.get("details"), dict) else {}
            details["previous_logged_prices"] = (
                dict(prior_prices) if isinstance(prior_prices, dict) else {}
            )
            result["details"] = details
        except Exception:
            pass

    message = _market_regime_status_message(
        mode,
        result,
        now_kst=now_kst,
        # Keep the shared Telegram/SUMMARY payload compact; detailed exchange
        # route diagnostics remain available in the dedicated file diagnostic.
        include_quality_diagnostics=False,
    )
    publication_signature = ""
    publication_direction = "WAIT"
    publication_status = str(result.get("status") or "DATA_WAIT").upper().strip()
    if mode in {"KOR", "USA"}:
        publication_source = str(result.get("direction_source") or "").upper().strip()
        if not publication_source:
            publication_source = COMMON_PATTERN_ENGINE_ID
        publication_direction = str(
            result.get("final_trade_signal") or result.get("direction") or "WAIT"
        ).upper().strip()
        if publication_direction not in {"BULLISH", "BEARISH", "WAIT", "NEUTRAL"}:
            publication_direction = "WAIT"
        if publication_direction == "NEUTRAL":
            publication_direction = "WAIT"
        publication_signature = (
            f"{publication_source}|{publication_direction}|{publication_status}"
        )
        live_config = globals().get("LIVE_CONFIG")
        if isinstance(live_config, dict):
            canonical_messages = live_config.setdefault(
                "_DIRECTION_CANONICAL_MESSAGES", {}
            )
            cached_message = canonical_messages.get(mode)
            if (
                isinstance(cached_message, dict)
                and cached_message.get("signature") == publication_signature
                and str(cached_message.get("message") or "").strip()
                and mode != "USA"
            ):
                # Retry both destinations with the very same original payload.
                message = str(cached_message["message"])
            else:
                canonical_messages[mode] = {
                    "signature": publication_signature,
                    "message": str(message),
                }
    if mode == "USA":
        try:
            state = _market_regime_state_load()
            if isinstance(state, dict) and not bool(state.get("state_load_error")):
                saved_messages = state.setdefault("last_status_messages", {})
                if not isinstance(saved_messages, dict):
                    saved_messages = {}
                    state["last_status_messages"] = saved_messages
                saved_messages["USA"] = {
                    "message": str(message or ""),
                    "created_at": now_kst.isoformat(timespec="seconds"),
                    "direction": str(result.get("final_trade_signal") or result.get("direction") or "WAIT").upper(),
                    "status": str(result.get("status") or "DATA_WAIT").upper(),
                    "source_key": str(result.get("data_key") or result.get("bar_key") or ""),
                    "direction_source": str(result.get("direction_source") or ""),
                    "component_prices": {
                        key: _safe_float(row.get("last_value"), None)
                        for key, row in (
                            (result.get("details") or {}).get("factor_rows", {})
                            if isinstance((result.get("details") or {}).get("factor_rows"), dict)
                            else {}
                        ).items()
                        if isinstance(row, dict) and _safe_float(row.get("last_value"), None) is not None
                    },
                }
                if not _market_regime_state_save():
                    log_event_keepalive(
                        "USA_LAST_STATUS_SNAPSHOT_SAVE_FAILED",
                        "⚠️ [USA] 마지막 6개 ETF 점수 공식 상태 메시지 저장 실패",
                        interval_sec=300,
                    )
        except Exception as exc:
            log_event_keepalive(
                "USA_LAST_STATUS_SNAPSHOT_SAVE_ERROR",
                "⚠️ [USA] 마지막 6개 ETF 점수 공식 상태 메시지 저장 오류 "
                f"| {type(exc).__name__}: {str(exc)[:120]}",
                interval_sec=300,
            )

    # This exact payload is fanned out to both destinations. The sheet adapter
    # maps its official direction to B/M/C columns; Telegram displays the same
    # direction, action, score, consensus, and rationale from this message.
    log_to_file(message)
    for _diagnostic_line in (
        _market_regime_score_diagnostic_log_message(mode, result),
        _market_regime_data_source_log_message(mode, result),
    ):
        if _diagnostic_line:
            log_to_file(_diagnostic_line)
    if mode in {"KOR", "USA"}:
        live_config = globals().get("LIVE_CONFIG")
        sheet_writer = globals().get("log_to_sheet_col")
        if isinstance(live_config, dict) and callable(sheet_writer):
            last_signatures = live_config.setdefault(
                "_DIRECTION_SHEET_LAST_SIGNATURES", {}
            )
            pending_signatures = live_config.setdefault(
                "_DIRECTION_SHEET_PENDING_SIGNATURES", {}
            )
            last_write_timestamps = live_config.setdefault(
                "_DIRECTION_SHEET_LAST_WRITE_TS", {}
            )
            last_write_ts = _safe_float(last_write_timestamps.get(mode), 0.0)
            now_write_ts = now_kst.timestamp()
            # Keep TRADING visibly alive when the official direction is
            # unchanged. KOR DATA_WAIT is refreshed only during its cash
            # session; USA READY/DATA_WAIT is refreshed every five minutes
            # because its analysis spans the overnight session. This affects
            # worksheet cadence only, never Telegram cadence or order logic.
            kor_data_wait_heartbeat = bool(
                mode == "KOR"
                and publication_status == "DATA_WAIT"
                and now_kst.weekday() < 5
                and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
                and dtime(9, 0)
                <= now_kst.time().replace(tzinfo=None)
                < dtime(15, 30)
                and now_write_ts - last_write_ts >= 300.0
            )
            usa_direction_heartbeat = bool(
                mode == "USA"
                and publication_status in {"READY", "DATA_WAIT"}
                and now_write_ts - last_write_ts >= 300.0
            )
            signature_changed = last_signatures.get(mode) != publication_signature
            should_write_direction_row = bool(
                signature_changed
                or kor_data_wait_heartbeat
                or usa_direction_heartbeat
            )
            if (
                should_write_direction_row
                and pending_signatures.get(mode) != publication_signature
            ):
                pending_signatures[mode] = publication_signature

                def _direction_sheet_write_completed(success):
                    if pending_signatures.get(mode) != publication_signature:
                        return
                    pending_signatures.pop(mode, None)
                    if success:
                        last_signatures[mode] = publication_signature
                        last_write_timestamps[mode] = now_write_ts
                        sheet_logger = globals().get("log_to_file")
                        if callable(sheet_logger):
                            heartbeat_label = (
                                " | heartbeat=300s"
                                if (
                                    kor_data_wait_heartbeat or usa_direction_heartbeat
                                ) and not signature_changed
                                else ""
                            )
                            sheet_logger(
                                f"✅ [{mode}] 공식 방향 TRADING 워크시트 기록 완료 "
                                f"| direction={publication_direction} | status={publication_status}"
                                f"{heartbeat_label}"
                            )
                    else:
                        event_logger = globals().get("log_event_keepalive")
                        if callable(event_logger):
                            event_logger(
                                f"DIRECTION_SHEET_WRITE_FAILED_{mode}",
                                f"⚠️ [{mode}] 공식 방향 TRADING 워크시트 반영 실패 "
                                f"| direction={publication_direction} | status={publication_status}",
                                interval_sec=60,
                            )

                try:
                    queued = sheet_writer(
                        globals().get("COL_SUMM", 14),
                        message,
                        trend_direction=publication_direction,
                        on_complete=_direction_sheet_write_completed,
                    )
                    if not queued:
                        _direction_sheet_write_completed(False)
                except Exception as sheet_error:
                    _direction_sheet_write_completed(False)
                    event_logger = globals().get("log_event_keepalive")
                    if callable(event_logger):
                        event_logger(
                            f"DIRECTION_SHEET_PUBLISH_ERROR_{mode}",
                            f"⚠️ [{mode}] 공식 방향 워크시트 기록 요청 실패 "
                            f"| {type(sheet_error).__name__}: {str(sheet_error)[:160]}",
                            interval_sec=60,
                        )

            # Telegram uses the same immutable message snapshot as TRADING.
            telegram_sender = globals().get("send_telegram_message")
            telegram_last = live_config.setdefault(
                "_DIRECTION_TELEGRAM_LAST_SIGNATURES", {}
            )
            telegram_pending = live_config.setdefault(
                "_DIRECTION_TELEGRAM_PENDING_SIGNATURES", {}
            )
            if (
                callable(telegram_sender)
                and telegram_last.get(mode) != publication_signature
                and telegram_pending.get(mode) != publication_signature
            ):
                telegram_pending[mode] = publication_signature
                try:
                    telegram_sent = bool(
                        telegram_sender(message, apply_direction_light=False)
                    )
                except Exception as telegram_error:
                    telegram_sent = False
                    event_logger = globals().get("log_event_keepalive")
                    if callable(event_logger):
                        event_logger(
                            f"DIRECTION_TELEGRAM_PUBLISH_ERROR_{mode}",
                            f"⚠️ [{mode}] 공식 방향 Telegram 전송 실패 "
                            f"| {type(telegram_error).__name__}: {str(telegram_error)[:160]}",
                            interval_sec=60,
                        )
                finally:
                    if telegram_pending.get(mode) == publication_signature:
                        telegram_pending.pop(mode, None)
                if telegram_sent:
                    telegram_last[mode] = publication_signature
                else:
                    event_logger = globals().get("log_event_keepalive")
                    if callable(event_logger):
                        event_logger(
                            f"DIRECTION_TELEGRAM_NOT_DELIVERED_{mode}",
                            f"⚠️ [{mode}] 공식 방향 Telegram 미전달 "
                            f"| direction={publication_direction} "
                            f"| status={publication_status}",
                            interval_sec=60,
                        )
    return True


def _market_regime_try_buy(
    mode, direction, reason, now_kst, market_state, signal_key, risk_flip=False
):
    """Submit a BUY only after mode-specific final entry authorization."""
    if direction not in ("BULLISH", "BEARISH"):
        return False
    mode = str(mode or "").upper().strip()
    if mode == "KOR":
        cycle_kind = str(market_state.get("kor_pending_cycle_kind") or "NORMAL_SLOT").upper()
        normal_used = int(_safe_float(market_state.get("kor_normal_cycles_started"), 0) or 0)
        rapid_used = int(_safe_float(market_state.get("kor_rapid_cycles_started"), 0) or 0)
        if cycle_kind == "RAPID_EXTRA" and rapid_used >= 1:
            log_event_keepalive("KOR_RAPID_CYCLE_LIMIT", "🛡️ [KOR] 급등락 추가 매매 1회 한도 사용 — 추가 주문 차단", interval_sec=300)
            return False
        if cycle_kind != "RAPID_EXTRA" and normal_used >= 3:
            log_event_keepalive("KOR_NORMAL_CYCLE_LIMIT", "🛡️ [KOR] 정규 매매 3회 한도 사용 — 추가 주문 차단", interval_sec=300)
            return False
    if str(mode or "").upper().strip() == "USA":
        context = market_state.get("usa_active_entry_context")
        context = context if isinstance(context, dict) else {}
        state = default_usa_position_state(market_state.get("usa_position_state"))
        context_key = str(context.get("signal_key") or "").strip()
        context_source = str(context.get("source_key") or "").strip()
        context_direction = str(context.get("direction") or "").upper().strip()
        risk = context.get("entry_risk") if isinstance(context.get("entry_risk"), dict) else {}
        allowed, gate_reason = usa_can_enter_after_exit(
            state, direction, context_key, context_source,
            signal_timestamp=context.get("signal_timestamp"),
        )
        if (
            not allowed or context_direction != direction
            or str(risk.get("status") or "").upper() != "ALLOW"
            or not bool(risk.get("allowed"))
        ):
            logger = globals().get("log_event_keepalive")
            if callable(logger):
                logger(
                    "USA_FINAL_ENTRY_GATE_BLOCK",
                    "🛡️ [USA ENTRY GATE] 신규 진입 최종 차단 " +
                    f"| direction={direction} | state={state.get('state')} " +
                    f"| state_check={gate_reason} | risk={risk.get('status') or 'MISSING'} " +
                    f"| signal={context_key or 'MISSING'}",
                    interval_sec=30,
                )
            return False
    _flash_guard_prefix = "kor" if mode == "KOR" else "usa"
    _flash_active = bool(
        market_state.get(f"{_flash_guard_prefix}_flash_crash_active")
    )
    _flash_market_direction = str(
        market_state.get(f"{_flash_guard_prefix}_flash_crash_direction") or ""
    ).upper()
    _expected_risk_buy_direction = (
        "BEARISH" if _flash_market_direction == "DOWN"
        else "BULLISH" if _flash_market_direction == "UP"
        else ""
    )
    _risk_flip_allowed = bool(
        risk_flip and _flash_active
        and direction == _expected_risk_buy_direction
    )
    _flash_cooldown_active = time.time() < _safe_float(
        market_state.get(f"{_flash_guard_prefix}_flash_crash_cooldown_until"), 0.0
    )
    if mode in ("KOR", "USA") and (
        (_flash_active or _flash_cooldown_active) and not _risk_flip_allowed
    ):
        _flash_market_label = "국장" if mode == "KOR" else "미국장"
        log_event_keepalive(
            f"{mode}_FLASH_CRASH_BUY_BLOCK",
            f"🛡️ [{mode} 급변 방어] {_flash_market_label} 위험 전환 매수 외 신규 진입 차단",
            interval_sec=60,
        )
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
        mode,
        ticker,
        signal_key,
        direction,
        reason,
        now_kst,
        regime_entry=True,
    )
    fast_state = _decision_engine_trade_state_load()
    position = (fast_state.get("positions") or {}).get(mode)
    pending = (fast_state.get("pending_orders") or {}).get(mode)
    accepted_or_pending = bool(submitted or isinstance(position, dict) or isinstance(pending, dict))
    if accepted_or_pending:
        market_state["last_trade_direction"] = direction
        if mode == "KOR":
            cycle_kind = str(market_state.get("kor_pending_cycle_kind") or "NORMAL_SLOT").upper()
            counted_key = str(market_state.get("kor_last_counted_cycle_key") or "")
            if counted_key != str(signal_key):
                if cycle_kind == "RAPID_EXTRA":
                    market_state["kor_rapid_cycles_started"] = int(_safe_float(market_state.get("kor_rapid_cycles_started"), 0) or 0) + 1
                else:
                    market_state["kor_normal_cycles_started"] = int(_safe_float(market_state.get("kor_normal_cycles_started"), 0) or 0) + 1
                market_state["kor_last_counted_cycle_key"] = str(signal_key)
            market_state["kor_pending_cycle_kind"] = ""
            market_state["kor_pending_cycle_signal_key"] = ""
            market_state["kor_pending_cycle_reason"] = ""
            cycle_logger = globals().get("log_to_file")
            if callable(cycle_logger):
                cycle_logger(
                    "✅ [KOR TRADE CYCLE] BUY 접수/대기 확인 "
                    f"| kind={cycle_kind} | direction={direction} | "
                    f"정규={int(_safe_float(market_state.get('kor_normal_cycles_started'), 0) or 0)}/3 "
                    f"| 급등락 추가={int(_safe_float(market_state.get('kor_rapid_cycles_started'), 0) or 0)}/1 "
                    f"| signal={signal_key}"
                )
        if str(mode or "").upper().strip() == "USA":
            context = market_state.get("usa_active_entry_context") or {}
            usa_state = usa_record_entry_pending(
                market_state.get("usa_position_state"), direction,
                str(context.get("signal_key") or signal_key),
            )
            usa_state["state"] = HOLD_SOXL if direction == "BULLISH" else HOLD_SOXS
            usa_state["held_ticker"] = ticker
            usa_state["requires_fresh_entry"] = False
            usa_state["exit_pending"] = False
            market_state["usa_position_state"] = usa_state
        market_state["pending_initial_direction"] = ""
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        market_state["pending_flip_signal_key"] = ""
        market_state["pending_flip_source_key"] = ""
        market_state["pending_flip_source_timestamp"] = 0.0
        market_state["pending_flip_confirmed"] = False
        market_state["last_trade_at"] = now_kst.isoformat(timespec="seconds")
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


def _market_regime_cancel_stale_usa_pending_flip(mode, direction, market_state, state):
    """Cancel an unsent USA reversal when the current qualified direction changed.

    Never clear or replace an in-flight broker order. Only clear an exit latch
    when its reason belongs to this exact pending reversal; independent risk
    and stop exits remain untouched.
    """
    mode = str(mode or "").upper().strip()
    direction = str(direction or "").upper().strip()
    if mode != "USA" or direction not in {"BULLISH", "BEARISH"}:
        return False
    if not isinstance(market_state, dict) or not isinstance(state, dict):
        return False

    pending_flip = str(market_state.get("pending_flip_direction") or "").upper().strip()
    if pending_flip not in {"BULLISH", "BEARISH"} or pending_flip == direction:
        return False

    pending_orders = state.get("pending_orders") or {}
    pending_order = pending_orders.get("USA") if isinstance(pending_orders, dict) else None
    if isinstance(pending_order, dict):
        # An already-submitted order belongs to the broker/order reconciler.
        # Do not erase its intent or pretend it can be recalled from this path.
        logger = globals().get("log_event_keepalive")
        if callable(logger):
            logger(
                "USA_STALE_FLIP_WAIT_PENDING_ORDER",
                f"⏳ [USA SWITCH] 공식 방향={direction}, 저장 목표={pending_flip} 불일치 "
                "| 기존 KIS 주문 상태 확인 중 — 주문/반전 원장 임의 변경 없이 대기",
                interval_sec=15,
            )
        return True

    pending_reason = str(market_state.get("pending_flip_reason") or "").strip()
    reversal_exit_reasons = {
        pending_reason,
        f"MARKET_REGIME_REVERSAL_TO_{pending_flip}",
        "Decision Engine 추세 반전",
    }
    reversal_exit_reasons.discard("")

    positions = state.get("positions") or {}
    position = positions.get("USA") if isinstance(positions, dict) else None
    if isinstance(position, dict) and bool(position.get("exit_requested")):
        saved_exit_reason = str(position.get("exit_reason") or "").strip()
        if saved_exit_reason in reversal_exit_reasons:
            position["exit_requested"] = False
            position["exit_reason"] = ""
            position.pop("exit_source", None)
            position["last_order_attempt_ts"] = 0.0
            positions["USA"] = position
            state["positions"] = positions

    usa_position_state = default_usa_position_state(
        market_state.get("usa_position_state")
    )
    if (
        bool(usa_position_state.get("exit_pending"))
        and str(usa_position_state.get("exit_reason") or "").strip()
            in reversal_exit_reasons
    ):
        usa_position_state["exit_pending"] = False
        usa_position_state["exit_signal_key"] = ""
        usa_position_state["exit_source_key"] = ""
        usa_position_state["exit_source_timestamp"] = 0.0
        usa_position_state["exit_direction"] = ""
        usa_position_state["exit_reason"] = ""
        usa_position_state["exit_recorded_at"] = 0.0
        market_state["usa_position_state"] = usa_position_state

    market_state["pending_flip_direction"] = ""
    market_state["pending_flip_reason"] = ""
    market_state["pending_flip_signal_key"] = ""
    market_state["pending_flip_source_key"] = ""
    market_state["pending_flip_source_timestamp"] = 0.0
    market_state["pending_flip_confirmed"] = False
    market_state["candidate_direction"] = ""
    market_state["candidate_count"] = 0

    logger = globals().get("log_event_keepalive")
    if callable(logger):
        logger(
            f"USA_STALE_FLIP_CANCEL_{pending_flip}_{direction}",
            f"🛡️ [USA SWITCH] 현재 공식 방향={direction}으로 변경 확인 "
            f"| 과거 반전 목표={pending_flip} 취소 — 청산 주문 전에 기존 보유 유지",
            interval_sec=60,
        )
    return True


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
                reconcile_market_state["pending_flip_signal_key"] = ""
                reconcile_market_state["pending_flip_source_key"] = ""
                reconcile_market_state["pending_flip_source_timestamp"] = 0.0
                reconcile_market_state["pending_flip_confirmed"] = False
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
                reconcile_market_state["pending_flip_signal_key"] = str(
                    (result or {}).get("data_key") or ""
                )
                reconcile_market_state["pending_flip_source_key"] = str(
                    (result or {}).get("data_key")
                    or (result or {}).get("bar_key") or ""
                )
                reconcile_market_state["pending_flip_source_timestamp"] = (
                    usa_source_timestamp(
                        reconcile_market_state["pending_flip_source_key"]
                    )
                )
                reconcile_market_state["pending_flip_confirmed"] = True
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
            reconcile_market_state["pending_flip_signal_key"] = ""
            reconcile_market_state["pending_flip_source_key"] = ""
            reconcile_market_state["pending_flip_source_timestamp"] = 0.0
            reconcile_market_state["pending_flip_confirmed"] = False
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


def _market_regime_usa_neutral_confirmation(market_state, required_samples=2):
    """Count one already-deduplicated READY sample toward a USA neutral exit."""
    if not isinstance(market_state, dict):
        return False
    try:
        required = max(1, int(required_samples))
    except (TypeError, ValueError, OverflowError):
        required = 2
    candidate = str(market_state.get("candidate_direction") or "").upper().strip()
    if candidate == "NEUTRAL":
        count = int(market_state.get("candidate_count") or 0) + 1
    else:
        count = 1
    count = min(required, count)
    market_state["candidate_direction"] = "NEUTRAL"
    market_state["candidate_count"] = count
    return count >= required


def _market_regime_clear_usa_neutral_score_state(market_state):
    """Clear the rolling neutral-score comparison after a non-neutral/invalid sample."""
    if not isinstance(market_state, dict):
        return
    market_state["neutral_reference_score"] = None
    market_state["neutral_score_exit_triggered"] = False


def _market_regime_usa_neutral_score_exit_confirmation(
    market_state, held_direction, score
):
    """Exit a USA ETF only when successive NEUTRAL scores weaken its held direction.

    BULLISH holdings exit on a lower score; BEARISH holdings exit on a higher
    score. Equal or improving scores update the reference and keep the position.
    Once deterioration is confirmed, keep returning True until the caller clears
    the state after direction recovery or a non-scoreable sample.
    """
    if not isinstance(market_state, dict):
        return False
    held = str(held_direction or "").upper().strip()
    if held not in ("BULLISH", "BEARISH"):
        return False
    try:
        current_score = float(score)
    except (TypeError, ValueError, OverflowError):
        market_state["neutral_reference_score"] = None
        market_state["neutral_score_exit_triggered"] = False
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        return False
    if current_score != current_score or abs(current_score) == float("inf"):
        market_state["neutral_reference_score"] = None
        market_state["neutral_score_exit_triggered"] = False
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        return False

    candidate = str(market_state.get("candidate_direction") or "").upper().strip()
    previous_raw = market_state.get("neutral_reference_score")
    try:
        previous_score = float(previous_raw)
        previous_valid = (
            previous_score == previous_score
            and abs(previous_score) != float("inf")
        )
    except (TypeError, ValueError, OverflowError):
        previous_score = None
        previous_valid = False

    try:
        prior_count = max(0, int(market_state.get("candidate_count") or 0))
    except (TypeError, ValueError, OverflowError):
        prior_count = 0

    already_triggered = bool(market_state.get("neutral_score_exit_triggered"))
    if already_triggered:
        should_exit = True
        count = prior_count + 1 if candidate == "NEUTRAL" else 1
    elif candidate == "NEUTRAL" and previous_valid:
        count = prior_count + 1
        if held == "BULLISH":
            should_exit = current_score < previous_score
        else:
            should_exit = current_score > previous_score
    else:
        count = 1
        should_exit = False

    market_state["candidate_direction"] = "NEUTRAL"
    market_state["candidate_count"] = count
    # Roll the baseline on every sample; after a trigger, the sticky flag remains
    # set so the caller can retry an exit that was blocked by /auto or session gates.
    market_state["neutral_reference_score"] = current_score
    market_state["neutral_score_exit_triggered"] = bool(should_exit)
    return bool(should_exit)


def _market_regime_initial_entry_confirmation(
    market_state, direction, required_samples=2
):
    """Require consecutive, distinct valid samples before a first market entry."""
    if not isinstance(market_state, dict):
        return False
    target = str(direction or "").upper().strip()
    if target not in ("BULLISH", "BEARISH"):
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        return False
    try:
        required = max(1, int(required_samples))
    except (TypeError, ValueError, OverflowError):
        required = 2
    candidate = str(market_state.get("candidate_direction") or "").upper().strip()
    try:
        count = int(market_state.get("candidate_count") or 0)
    except (TypeError, ValueError, OverflowError):
        count = 0
    count = count + 1 if candidate == target else 1
    market_state["candidate_direction"] = target
    market_state["candidate_count"] = min(required, count)
    return market_state["candidate_count"] >= required


def _market_regime_strategy_entry_allowed(
    mode, direction, status, direction_algorithm, plugin_entry_allowed,
    initial_confirmation_passed=False, fresh_entry_required=False,
    confirmed_pending_kor_cycle=False,
):
    """Allow only a current BOS direction or a pending KOR cycle after verified exit."""
    if bool(plugin_entry_allowed):
        return True
    market = str(mode or "").upper().strip()
    algorithm = str(direction_algorithm or "").upper().strip()
    expected_algorithm = (
        "KOR_BOS_3M_ONLY_V1" if market == "KOR" else "USA_BOS_3M_ONLY_V1"
    )
    return bool(
        market in {"KOR", "USA"}
        and algorithm == expected_algorithm
        and str(direction or "").upper().strip() in {"BULLISH", "BEARISH"}
        and str(status or "").upper().strip() == "READY"
        and (
            bool(initial_confirmation_passed) if market == "USA"
            else bool(confirmed_pending_kor_cycle)
        )
        and not bool(fresh_entry_required)
    )


def _market_regime_apply_direction(mode, result, now_kst=None):
    """Apply the canonical completed 3m BOS-only direction for both markets."""

    mode = str(mode or "").upper().strip()
    if not MARKET_REGIME_TRADING_ENABLED or mode not in ("KOR", "USA"):
        return False
    if not _market_regime_mode_selected(mode):
        return False
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_engine_window_active(mode, now_kst):
        return False
    local_now, local_clock, session_date = _market_regime_local_clock(mode, now_kst)
    minute_key = local_now.strftime("%Y%m%d%H%M")
    result = result if isinstance(result, dict) else {}
    source_key = str(result.get("data_key") or result.get("bar_key") or "").strip()
    market_state = _market_regime_market_state(mode, session_date)
    if market_state is None:
        return False

    def _discard_unexecuted_kor_cycle_when_auto_off():
        if mode != "KOR" or not bool(globals().get("OBSERVATION_MODE", False)):
            return False
        market_state["kor_pending_cycle_kind"] = ""
        market_state["kor_pending_cycle_signal_key"] = ""
        market_state["kor_pending_cycle_reason"] = ""
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        _market_regime_state_save()
        log_event_keepalive(
            "KOR_TRADE_CYCLE_AUTO_OFF_DISCARDED",
            "ℹ️ [KOR TRADE CYCLE] AUTO OFF — 미실행 매매 사이클 폐기, AUTO ON 후 과거 신호 재생 금지",
            interval_sec=300,
        )
        return True

    if mode == "KOR" and str(result.get("direction_source") or "").upper() == MARKET_REGIME_ABCD_ID:
        # Retire the previous Vertex-era KOR flash-flip latch. ABCD D now owns
        # rapid/sideways no-entry decisions; stale legacy latches must not
        # independently block or reverse the canonical direction.
        legacy_flash_active = bool(market_state.get("kor_flash_crash_active"))
        for key, value in {
            "kor_flash_crash_active": False,
            "kor_flash_crash_direction": "",
            "kor_flash_crash_started_at": 0.0,
            "kor_flash_crash_reason": "",
            "kor_flash_crash_cooldown_until": 0.0,
        }.items():
            market_state[key] = value
        if legacy_flash_active:
            log_event_keepalive(
                "KOR_LEGACY_FLASH_DIRECTION_RETIRED",
                "ℹ️ [KOR] 기존 Vertex 급변 방향/매수 차단 래치 해제 — Market Regime ABCD D가 신규 진입 위험을 통합 판단",
                interval_sec=86400,
            )
    if not source_key:
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        _market_regime_clear_usa_neutral_score_state(market_state)
        market_state["last_direction"] = "WAIT"
        market_state["last_result_direction"] = "WAIT"
        _market_regime_state_save()
        return False
    if str(market_state.get("last_source_key") or "") == source_key:
        return False
    market_state["last_source_key"] = source_key
    market_state["last_eval_key"] = minute_key
    market_state["last_score"] = result.get("score")
    market_state["last_result_direction"] = str(result.get("direction") or "WAIT").upper()

    if mode == "KOR":
        # The worksheet order window is also the KOR direction-to-order time boundary.
        _kor_trade_window = get_trade_allowed_windows(LIVE_CONFIG)["KOR"]
        entry_start = _kor_trade_window["start"]
        close_start = _kor_trade_window["end"]
        # Market-timing evaluation continues outside the order window.
        # Actual BUY/SELL submission remains protected by independent order gates.
    else:
        # USA direction management runs on every supported data session.
        # The final order gate applies the centralized blackout timetable and session calendar.
        entry_start = None

    fast_state = _decision_engine_trade_state_load()
    if bool(fast_state.get("state_load_error")):
        _market_regime_state_save()
        return False
    if _decision_engine_reconcile_pending(mode, fast_state) == "WAIT":
        _market_regime_state_save()
        return False

    # Reconcile pre-existing KIS strategy ETF holdings before considering another entry.
    _startup_adopter = globals().get("_account_adopt_startup_strategy_holding")
    if callable(_startup_adopter):
        _startup_adopter(mode, fast_state, now_kst)
    position = (fast_state.get("positions") or {}).get(mode)
    _startup_blocks = LIVE_CONFIG.get("_ACCOUNT_ADOPTION_BLOCKS") or {}
    _startup_block = (
        _startup_blocks.get(mode) if isinstance(_startup_blocks, dict) else None
    )
    if _startup_block and not isinstance(position, dict):
        _block_reason = str(_startup_block.get("reason") or "ACCOUNT_RECONCILIATION")
        _block_tickers = ", ".join(_startup_block.get("tickers") or [])
        log_event_keepalive(
            f"MARKET_REGIME_STARTUP_HOLDING_BLOCK_{mode}",
            f"🛡️ [{mode}] 기존 계좌 보유분 상태 미확정 | {_block_tickers or '종목 확인 중'} "
            f"| {_block_reason} | 신규 자동진입 보류",
            interval_sec=120,
        )
        _market_regime_state_save()
        return False
    if isinstance((fast_state.get("pending_orders") or {}).get(mode), dict):
        _market_regime_state_save()
        return False
    held_direction = _market_regime_position_direction(position)
    if not isinstance(position, dict):
        # A completed exit must not leave the previous holding's neutral-score
        # trigger active for a later, unrelated entry.
        _market_regime_clear_usa_neutral_score_state(market_state)

    direction = str(result.get("direction") or "WAIT").upper().strip()
    status = str(result.get("status") or "DATA_WAIT").upper().strip()
    confidence = _safe_float(result.get("confidence"), 0.0)
    strategy_entry_allowed = bool(result.get("entry_allowed"))
    usa_position_state = market_state.get("usa_position_state")
    usa_position_state = (
        usa_position_state if isinstance(usa_position_state, dict) else {}
    )
    fresh_entry_required = bool(
        usa_position_state.get("requires_fresh_entry")
        or usa_position_state.get("exit_pending")
    )

    def _strategy_entry_gate(
        confirmed_initial_usa=False,
        confirmed_reversal_after_exit=False,
        confirmed_pending_kor_cycle=False,
    ):
        gate_requires_fresh_entry = bool(
            fresh_entry_required and not confirmed_reversal_after_exit
        )
        if _market_regime_strategy_entry_allowed(
            mode,
            direction,
            status,
            direction_algorithm,
            strategy_entry_allowed,
            initial_confirmation_passed=confirmed_initial_usa,
            fresh_entry_required=gate_requires_fresh_entry,
            confirmed_pending_kor_cycle=confirmed_pending_kor_cycle,
        ):
            return False
        log_event_keepalive(
            f"{mode}_STRATEGY_ENTRY_NOT_ALLOWED",
            f"⏸️ [{mode}] 전략 방향은 확인됐지만 신규 BUY 승인 조건(entry_allowed 또는 USA 최초 완료봉 확인)을 충족하지 않아 대기",
            interval_sec=60,
        )
        _market_regime_state_save()
        return True
    scoreable_status = status in {"READY", "PARTIAL"} and (
        status != "PARTIAL" or confidence >= 60.0
    )
    # Explicit /auto on authorizes an immediate exit-only reconciliation of
    # retained opposite-direction holdings before normal two-sample flip logic.
    if _market_regime_auto_on_mismatch_exit(
        mode, direction, result, now_kst, fast_state
    ):
        _market_regime_state_save()
        return False
    # Both markets use BOS-only official direction; EMA/ETF are diagnostic and cannot gate or reverse it.
    pending_flip = str(market_state.get("pending_flip_direction") or "").upper().strip()
    if (
        scoreable_status
        and _market_regime_cancel_stale_usa_pending_flip(
            mode, direction, market_state, fast_state
        )
    ):
        _decision_engine_trade_state_save()
        _market_regime_state_save()
        return False


    direction_algorithm = str(
        result.get("direction_algorithm") or ""
    ).upper().strip()
    bos_only_event = bool(
        (
            (mode == "USA" and direction_algorithm == "USA_BOS_3M_ONLY_V1")
            or (mode == "KOR" and direction_algorithm == "KOR_BOS_3M_ONLY_V1")
        )
        and result.get("signal_event")
    )
    event_driven_direction = bool(
        str(result.get("direction_source") or "").upper() == "VERTEX_DETECTION_V3"
        or direction_algorithm in {
            COMMON_PATTERN_ENGINE_ID,
            "USA_BOS_3M_ONLY_V1",
            "KOR_BOS_3M_ONLY_V1",
        }
    )
    # Accepted completed 3m BOS direction is an immediate event; SOXX rapid-risk
    # observations never participate in the official direction or entry gate.
    structure_immediate = bool(
        event_driven_direction
        and (
            result.get("structure_confirmed")
            or bos_only_event
        )
    )

    if (
        mode == "KOR"
        and event_driven_direction
        and bool(result.get("signal_event"))
        and not bool(result.get("trade_cycle_event"))
    ):
        market_state["last_direction"] = direction
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        log_event_keepalive(
            f"KOR_DIRECTION_UPDATE_NO_TRADE_{direction}",
            f"🧭 [KOR DIRECTION] 공식 방향 {direction} 갱신 — 이번 시간대 매매 횟수 제한 유지, 주문 없음",
            interval_sec=60,
        )
        _market_regime_state_save()
        return False

    # A scheduled KOR cycle survives the SELL/reconciliation boundary. It is
    # consumed only by the corresponding accepted BUY or explicitly discarded
    # when AUTO is OFF; it never needs a second event from the already-used slot.
    kor_cycle_pending = bool(
        mode == "KOR"
        and str(market_state.get("kor_pending_cycle_signal_key") or "").strip()
        and str(market_state.get("kor_pending_cycle_kind") or "").upper()
            in {"NORMAL_SLOT", "RAPID_EXTRA"}
    )

    # Discard legacy CASH requests; neutral exits use the two-sample confirmation below.
    pending_flip = str(market_state.get("pending_flip_direction") or "").upper().strip()
    if pending_flip == "CASH":
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        pending_flip = ""
        _market_regime_state_save()

    # A confirmed USA reversal is a two-leg switch:
    # SELL the held ETF -> verify both KIS ETF balances are zero -> BUY the
    # target ETF from the still-current direction, using a fresh post-exit bar.
    if pending_flip in ("BULLISH", "BEARISH") and mode == "USA":
        if isinstance(position, dict):
            ticker = str(position.get("ticker") or "").upper().strip()
            held_now = _market_regime_position_direction(position)
            if held_now == pending_flip:
                # The account already reached the requested side; adopt it and
                # retire the stale switch latch rather than selling the target.
                market_state["last_trade_direction"] = pending_flip
                market_state["pending_flip_direction"] = ""
                market_state["pending_flip_reason"] = ""
                market_state["pending_flip_signal_key"] = ""
                market_state["pending_flip_source_key"] = ""
                market_state["pending_flip_source_timestamp"] = 0.0
                market_state["pending_flip_confirmed"] = False
                _market_regime_state_save()
                return True
            position_state = default_usa_position_state(
                market_state.get("usa_position_state")
            )
            if (
                not bool(position_state.get("exit_pending"))
                or str(position_state.get("held_ticker") or "").upper() != ticker
            ):
                market_state["usa_position_state"] = usa_prepare_exit(
                    position_state,
                    held_ticker=ticker,
                    signal_key=str(
                        market_state.get("pending_flip_signal_key")
                        or result.get("data_key") or source_key
                    ),
                    source_key=str(
                        market_state.get("pending_flip_source_key") or source_key
                    ),
                    source_time=(
                        _safe_float(
                            market_state.get("pending_flip_source_timestamp"), 0.0
                        )
                        or usa_source_timestamp(
                            market_state.get("pending_flip_source_key") or source_key
                        )
                    ),
                    reason=str(
                        market_state.get("pending_flip_reason")
                        or "USA_DIRECTION_REVERSAL"
                    ),
                    now_timestamp=now_kst.timestamp(),
                )
            _decision_engine_process_exit(
                mode, ticker,
                str(market_state.get("pending_flip_reason") or "Decision Engine 추세 반전"),
                now_kst,
            )
            _market_regime_state_save()
            return False

        reconciler = globals().get("_market_regime_usa_reconcile_position_state")
        if callable(reconciler):
            reconciler(now_kst=now_kst, source_key=source_key)
            refreshed_state = _market_regime_market_state("USA", session_date)
            if isinstance(refreshed_state, dict):
                market_state = refreshed_state

        position_state = default_usa_position_state(
            market_state.get("usa_position_state")
        )
        # A missing order-ledger position is never proof of a completed SELL.
        # Keep the target latched until a fresh KIS snapshot verifies both sides flat.
        if position_state.get("state") != CASH_WAIT:
            log_event_keepalive(
                "USA_REVERSAL_WAIT_SELL_RECONCILIATION",
                "⏳ [USA SWITCH] 기존 ETF 매도 후 KIS 잔고 0주 확인 대기 "
                f"| target={pending_flip} | state={position_state.get('state')} "
                "| 미체결/잔고 불일치 동안 반대 BUY 금지",
                interval_sec=30,
            )
            _market_regime_state_save()
            return False

        if not scoreable_status:
            log_event_keepalive(
                "USA_REVERSAL_WAIT_DIRECTION_REFRESH",
                f"⏳ [USA SWITCH] 매도·잔고 0주 확인 완료 | 목표={pending_flip} "
                "| 최신 공식 방향 READY 표본 대기",
                interval_sec=60,
            )
            _market_regime_state_save()
            return False

        if direction == "NEUTRAL":
            neutral_confirmed = _market_regime_usa_neutral_confirmation(
                market_state, MARKET_REGIME_REVERSAL_CONFIRM_MINUTES
            )
            if neutral_confirmed:
                market_state["pending_flip_direction"] = ""
                market_state["pending_flip_reason"] = ""
                market_state["pending_flip_signal_key"] = ""
                market_state["pending_flip_source_key"] = ""
                market_state["pending_flip_source_timestamp"] = 0.0
                market_state["pending_flip_confirmed"] = False
                market_state["candidate_direction"] = ""
                market_state["candidate_count"] = 0
                log_event_keepalive(
                    "USA_REVERSAL_CANCEL_NEUTRAL",
                    "🟡 [USA SWITCH] 청산 후 공식 방향 NEUTRAL 2회 확인 — 반대 ETF 신규매수 취소",
                    interval_sec=60,
                )
            else:
                log_event_keepalive(
                    "USA_REVERSAL_WAIT_NEUTRAL",
                    "⏸️ [USA SWITCH] 청산 후 공식 방향 NEUTRAL 1/2회 — 목표 ETF 매수 대기",
                    interval_sec=60,
                )
            _market_regime_state_save()
            return False

        if direction in {"BULLISH", "BEARISH"} and direction != pending_flip:
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["pending_flip_signal_key"] = ""
            market_state["pending_flip_source_key"] = ""
            market_state["pending_flip_source_timestamp"] = 0.0
            market_state["pending_flip_confirmed"] = False
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            log_event_keepalive(
                "USA_REVERSAL_CANCEL_DIRECTION_CHANGED",
                f"🟡 [USA SWITCH] 청산 후 공식 방향이 {direction}으로 변경 — "
                f"기존 목표 {pending_flip} 매수 취소",
                interval_sec=60,
            )
            _market_regime_state_save()
            return False

        if direction != pending_flip:
            log_event_keepalive(
                "USA_REVERSAL_WAIT_TARGET_DIRECTION",
                f"⏳ [USA SWITCH] KIS 잔고 0주 확인 완료 | 목표={pending_flip} "
                f"| 현재 공식 방향={direction} — 목표 방향 유지 확인 대기",
                interval_sec=60,
            )
            _market_regime_state_save()
            return False

        # Backward compatibility: a persisted latch created before this release
        # was already a confirmed reversal, but may not contain the new metadata.
        pending_flip_confirmed = bool(market_state.get("pending_flip_confirmed"))
        if not pending_flip_confirmed:
            pending_flip_confirmed = bool(
                direction_algorithm == "USA_BOS_3M_ONLY_V1"
                and status == "READY"
                and direction == pending_flip
            )
            if pending_flip_confirmed:
                market_state["pending_flip_signal_key"] = str(
                    market_state.get("pending_flip_signal_key")
                    or result.get("data_key") or source_key
                )
                market_state["pending_flip_source_key"] = str(
                    market_state.get("pending_flip_source_key") or source_key
                )
                market_state["pending_flip_source_timestamp"] = (
                    _safe_float(
                        market_state.get("pending_flip_source_timestamp"), 0.0
                    )
                    or usa_source_timestamp(source_key)
                )
                market_state["pending_flip_confirmed"] = True
                _market_regime_state_save()

        if not pending_flip_confirmed:
            log_event_keepalive(
                "USA_REVERSAL_WAIT_CONFIRMATION_LATCH",
                "⏳ [USA SWITCH] 반전 신호 확정 이력 확인 전 — 목표 ETF 매수 대기",
                interval_sec=60,
            )
            _market_regime_state_save()
            return False

        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        signal_key = (
            f"USA:{session_date}:REGIME_FLIP:{source_key}:{pending_flip}"
        )
        reason = str(
            market_state.get("pending_flip_reason")
            or result.get("reason") or "BOS 단독 방향 반전 후 기존 ETF 청산 완료"
        )
        # The signal that authorized the SELL is latched, but BUY requires a
        # later completed source sample (usa_can_enter_after_exit) and fresh
        # SOXL risk=ALLOW; this avoids a new direction-change event and a
        # same-bar sell/buy race.
        if _strategy_entry_gate(
            confirmed_initial_usa=True,
            confirmed_reversal_after_exit=True,
        ):
            return False
        accepted = _market_regime_try_buy(
            mode, pending_flip, reason, now_kst, market_state, signal_key
        )
        if not accepted:
            log_event_keepalive(
                "USA_REVERSAL_TARGET_BUY_WAIT",
                f"⏳ [USA SWITCH] {pending_flip} 방향 유지 — 목표 ETF BUY 최종 게이트/주문 가능 상태 대기",
                interval_sec=30,
            )
        return accepted

    if pending_flip in ("BULLISH", "BEARISH"):
        if isinstance(position, dict):
            ticker = str(position.get("ticker") or "").upper().strip()
            _decision_engine_process_exit(
                mode, ticker,
                str(market_state.get("pending_flip_reason") or "Decision Engine 추세 반전"),
                now_kst,
            )
            _market_regime_state_save()
            return False

        if not scoreable_status:
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False
        if direction == "NEUTRAL":
            # Preserve the pending reversal through one temporary neutral sample,
            # but cancel the new-side entry after two distinct neutral samples.
            neutral_confirmed = _market_regime_usa_neutral_confirmation(
                market_state, MARKET_REGIME_REVERSAL_CONFIRM_MINUTES
            )
            if neutral_confirmed:
                market_state["pending_flip_direction"] = ""
                market_state["pending_flip_reason"] = ""
                market_state["candidate_direction"] = ""
                market_state["candidate_count"] = 0
                log_event_keepalive(
                    f"MARKET_REGIME_FLIP_CANCEL_NEUTRAL_{mode}",
                    f"🟡 [{mode}] 뉴트럴 2회 연속 확인 — 반대 ETF 신규 진입 취소, 현금 대기",
                    interval_sec=60,
                )
            else:
                log_event_keepalive(
                    f"MARKET_REGIME_FLIP_WAIT_NEUTRAL_{mode}",
                    f"⏸️ [{mode}] 뉴트럴 1/{MARKET_REGIME_REVERSAL_CONFIRM_MINUTES}회 — "
                    "반대 ETF 진입은 잠시 대기",
                    interval_sec=60,
                )
            _market_regime_state_save()
            return False
        if direction != pending_flip:
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False
        if event_driven_direction and not structure_immediate and not kor_cycle_pending:
            # USA and ordinary KOR direction changes still require a fresh accepted
            # event. A persisted KOR scheduled cycle is the exception: its SELL
            # already consumed the slot, so the reconciled-flat BUY must resume.
            _market_regime_state_save()
            return False

        # A renewed non-neutral target breaks any pending neutral sequence.
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        if mode == "KOR" and local_clock < entry_start:
            _market_regime_state_save()
            return False
        if mode == "USA" and _daily_single_trade_adopt_matching_account_holding(
            mode, fast_state, pending_flip, now_kst
        ):
            market_state["last_trade_direction"] = pending_flip
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return True
        if kor_cycle_pending and _discard_unexecuted_kor_cycle_when_auto_off():
            return False
        signal_key = (
            str(market_state.get("kor_pending_cycle_signal_key") or "").strip()
            if kor_cycle_pending else ""
        ) or f"{mode}:{session_date}:REGIME_FLIP:{source_key}:{pending_flip}"
        reason = (
            str(market_state.get("kor_pending_cycle_reason") or "").strip()
            if kor_cycle_pending else ""
        ) or str(market_state.get("pending_flip_reason") or result.get("reason") or "종합 시장점수 반전")
        if _strategy_entry_gate(
            confirmed_pending_kor_cycle=bool(
                mode == "KOR"
                and direction_algorithm == "KOR_BOS_3M_ONLY_V1"
                and kor_cycle_pending
            )
        ):
            return False
        return _market_regime_try_buy(
            mode, pending_flip, reason, now_kst, market_state, signal_key
        )

    # A persistent Vertex/BOS direction is status context, never a new trade.
    # Only a newly accepted strategy event may initiate or reverse a position.
    if event_driven_direction and not structure_immediate:
        market_state["last_direction"] = direction
        _market_regime_state_save()
        return False

    # READY or consensus-qualified PARTIAL samples may participate in decisions.
    if not scoreable_status:
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        _market_regime_clear_usa_neutral_score_state(market_state)
        _market_regime_state_save()
        return False

    # In AUTO, first bring an opposite-direction SOXL/SOXS account holding
    # under the Decision Engine ledger. The normal two-sample reversal logic
    # then sells it; no reverse BUY can happen before the SELL is reconciled.
    if (
        mode == "USA"
        and not isinstance(position, dict)
        and direction in ("BULLISH", "BEARISH")
        and _daily_single_trade_adopt_opposite_account_holding(
            mode, fast_state, direction, now_kst
        )
    ):
        position = (fast_state.get("positions") or {}).get(mode)
        held_direction = _market_regime_position_direction(position)

    # If no opposite position was adopted, adopt matching-direction shares
    # without adding to the position.
    if (
        mode == "USA"
        and not isinstance(position, dict)
        and direction in ("BULLISH", "BEARISH")
        and _daily_single_trade_adopt_matching_account_holding(
            mode, fast_state, direction, now_kst
        )
    ):
        position = (fast_state.get("positions") or {}).get(mode)
        held_direction = _market_regime_position_direction(position)
        market_state["last_trade_direction"] = held_direction

    market_state["last_direction"] = direction

    if isinstance(position, dict):
        if mode == "USA" and held_direction in ("BULLISH", "BEARISH"):
            transition_action = _market_regime_usa_transition_action(
                held_direction, direction
            )
            if transition_action == "HOLD":
                # The held trend has resumed; discard any unfinished neutral-score comparison.
                market_state["candidate_direction"] = ""
                market_state["candidate_count"] = 0
                _market_regime_clear_usa_neutral_score_state(market_state)
                _market_regime_state_save()
                return False

            if direction == "NEUTRAL":
                previous_neutral_score = market_state.get("neutral_reference_score")
                current_neutral_score = result.get("score")
                neutral_exit_confirmed = _market_regime_usa_neutral_score_exit_confirmation(
                    market_state, held_direction, current_neutral_score
                )
                count = int(market_state.get("candidate_count") or 1)
                ticker = str(position.get("ticker") or "").upper().strip()

                try:
                    current_display = f"{float(current_neutral_score):+.2f}"
                except (TypeError, ValueError, OverflowError):
                    current_display = "N/A"
                if previous_neutral_score is None:
                    score_comparison = f"첫 NEUTRAL 점수 {current_display} 저장"
                else:
                    try:
                        score_comparison = (
                            f"점수 {float(previous_neutral_score):+.2f} → {current_display}"
                        )
                    except (TypeError, ValueError, OverflowError):
                        score_comparison = f"현재 점수 {current_display}"

                if not neutral_exit_confirmed:
                    hold_reason = (
                        "상승 보유 점수 반등/유지"
                        if held_direction == "BULLISH"
                        else "하락 보유 점수 하락/유지"
                    )
                    log_event_keepalive(
                        f"MARKET_REGIME_NEUTRAL_HOLD_{mode}",
                        f"⏸️ [{mode}] {ticker or 'ETF'} NEUTRAL 점수 확인 {count}회 "
                        f"| {score_comparison} — {hold_reason}, 기존 포지션 보유",
                        interval_sec=60,
                    )
                    _market_regime_state_save()
                    return False

                neutral_exit_reason = "MARKET_REGIME_NEUTRAL_SCORE_DETERIORATION"
                if ticker:
                    # Notify once, but retry the exit manager on every fresh neutral
                    # score while the trigger remains sticky and an exit is pending.
                    if not _market_regime_exit_request_matches(
                        position, neutral_exit_reason
                    ):
                        log_event_keepalive(
                            f"MARKET_REGIME_NEUTRAL_EXIT_{mode}",
                            f"🟡 [{mode}] {held_direction} 보유 중 NEUTRAL 점수 악화 확인 "
                            f"| {score_comparison} — {ticker} 청산 요청 저장",
                            interval_sec=300,
                        )
                    _decision_engine_process_exit(
                        mode, ticker, neutral_exit_reason, now_kst
                    )
                _market_regime_state_save()
                return False

            # Opposite-direction reversal uses its existing two-sample confirmation;
            # discard the neutral-score baseline before counting the reversal.
            _market_regime_clear_usa_neutral_score_state(market_state)

            if transition_action != "FLIP":
                market_state["candidate_direction"] = ""
                market_state["candidate_count"] = 0
                _market_regime_state_save()
                return False

            # The Decision Engine's BULLISH/BEARISH classification is the
            # entry/flip threshold; no separate ±35 strong-trend gate is applied.
            target = direction
            candidate = str(market_state.get("candidate_direction") or "")
            if candidate == target:
                market_state["candidate_count"] = int(market_state.get("candidate_count") or 0) + 1
            else:
                market_state["candidate_direction"] = target
                market_state["candidate_count"] = 1
            _market_regime_state_save()

            if (
                not structure_immediate
                and int(market_state.get("candidate_count") or 0)
                    < MARKET_REGIME_REVERSAL_CONFIRM_MINUTES
            ):
                return False

            market_state["pending_flip_direction"] = target
            market_state["pending_flip_reason"] = str(
                result.get("reason") or "BOS 단독 반대 방향 신호 확정"
            )
            market_state["pending_flip_signal_key"] = str(
                result.get("data_key") or source_key
            )
            market_state["pending_flip_source_key"] = source_key
            market_state["pending_flip_source_timestamp"] = usa_source_timestamp(
                source_key
            )
            market_state["pending_flip_confirmed"] = True
            _market_regime_state_save()
            ticker = str(position.get("ticker") or "").upper().strip()
            _decision_engine_process_exit(
                mode, ticker, f"MARKET_REGIME_REVERSAL_TO_{target}", now_kst
            )
            _market_regime_state_save()
            return False

        # KOR BOS-confirmed direction and scheduled cycles bypass the retired score-based delay.
        if direction not in ("BULLISH", "BEARISH"):
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False
        if direction == held_direction:
            if mode == "KOR" and bool(result.get("trade_cycle_event")):
                cycle_kind = str(result.get("trade_cycle_kind") or "NORMAL_SLOT").upper()
                normal_used = int(_safe_float(market_state.get("kor_normal_cycles_started"), 0) or 0)
                rapid_used = int(_safe_float(market_state.get("kor_rapid_cycles_started"), 0) or 0)
                if (cycle_kind == "RAPID_EXTRA" and rapid_used >= 1) or (
                    cycle_kind != "RAPID_EXTRA" and normal_used >= 3
                ):
                    _market_regime_state_save()
                    return False
                signal_key = (
                    f"KOR:{session_date}:CYCLE:{cycle_kind}:"
                    f"{result.get('trade_cycle_slot') or 'RAPID'}:{source_key}:{direction}"
                )
                market_state["kor_pending_cycle_kind"] = cycle_kind
                market_state["kor_pending_cycle_signal_key"] = signal_key
                market_state["kor_pending_cycle_reason"] = (
                    f"KOR {'급등락 추가' if cycle_kind == 'RAPID_EXTRA' else '정규 시간대'} "
                    f"재매매 — {result.get('trade_cycle_slot') or 'rapid'}"
                )
                market_state["pending_flip_direction"] = direction
                market_state["pending_flip_reason"] = "KOR_SCHEDULED_TRADE_CYCLE"
                market_state["candidate_direction"] = ""
                market_state["candidate_count"] = 0
                ticker = str(position.get("ticker") or "").upper().strip()
                log_event_keepalive(
                    f"KOR_TRADE_CYCLE_SELL_{cycle_kind}_{session_date}",
                    f"🔁 [KOR TRADE CYCLE] {cycle_kind} | {ticker} 매도 요청 → 실제 잔고 0주 확인 후 {direction} 재매수",
                    interval_sec=30,
                )
                _decision_engine_process_exit(
                    "KOR", ticker, "KOR_SCHEDULED_TRADE_CYCLE", now_kst
                )
                _market_regime_state_save()
                return False
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return False

        candidate = str(market_state.get("candidate_direction") or "")
        if candidate == direction:
            market_state["candidate_count"] = int(market_state.get("candidate_count") or 0) + 1
        else:
            market_state["candidate_direction"] = direction
            market_state["candidate_count"] = 1
        _market_regime_state_save()

        if (
            not structure_immediate
            and int(market_state.get("candidate_count") or 0)
                < MARKET_REGIME_REVERSAL_CONFIRM_MINUTES
        ):
            return False

        market_state["pending_flip_direction"] = direction
        if mode == "KOR" and bool(result.get("trade_cycle_event")):
            cycle_kind = str(result.get("trade_cycle_kind") or "NORMAL_SLOT").upper()
            normal_used = int(_safe_float(market_state.get("kor_normal_cycles_started"), 0) or 0)
            rapid_used = int(_safe_float(market_state.get("kor_rapid_cycles_started"), 0) or 0)
            if (cycle_kind == "RAPID_EXTRA" and rapid_used >= 1) or (
                cycle_kind != "RAPID_EXTRA" and normal_used >= 3
            ):
                market_state["pending_flip_direction"] = ""
                _market_regime_state_save()
                return False
            signal_key = (
                f"KOR:{session_date}:CYCLE:{cycle_kind}:"
                f"{result.get('trade_cycle_slot') or 'RAPID'}:{source_key}:{direction}"
            )
            market_state["kor_pending_cycle_kind"] = cycle_kind
            market_state["kor_pending_cycle_signal_key"] = signal_key
            market_state["kor_pending_cycle_reason"] = str(result.get("reason") or "KOR 방향 전환")
            market_state["pending_flip_reason"] = "KOR_SCHEDULED_TRADE_CYCLE"
        else:
            market_state["pending_flip_reason"] = str(result.get("reason") or "서로 다른 데이터 표본에서 반대 방향 2회 확인")
        _market_regime_state_save()
        ticker = str(position.get("ticker") or "").upper().strip()
        _decision_engine_process_exit(
            mode, ticker, f"MARKET_REGIME_REVERSAL_TO_{direction}", now_kst
        )
        _market_regime_state_save()
        return False

    if direction not in ("BULLISH", "BEARISH"):
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["last_direction"] = "WAIT"
        _market_regime_state_save()
        return False

    # Any READY BULLISH/BEARISH Decision Engine direction may open the mapped ETF.

    last_trade_direction = str(market_state.get("last_trade_direction") or "").upper().strip()
    if last_trade_direction in ("BULLISH", "BEARISH") and direction == last_trade_direction:
        if mode == "KOR" and bool(result.get("trade_cycle_event")):
            cycle_kind = str(result.get("trade_cycle_kind") or "NORMAL_SLOT").upper()
            normal_used = int(_safe_float(market_state.get("kor_normal_cycles_started"), 0) or 0)
            rapid_used = int(_safe_float(market_state.get("kor_rapid_cycles_started"), 0) or 0)
            if (cycle_kind == "RAPID_EXTRA" and rapid_used >= 1) or (
                cycle_kind != "RAPID_EXTRA" and normal_used >= 3
            ):
                _market_regime_state_save()
                return False
            signal_key = (
                f"KOR:{session_date}:CYCLE:{cycle_kind}:"
                f"{result.get('trade_cycle_slot') or 'RAPID'}:{source_key}:{direction}"
            )
            market_state["kor_pending_cycle_kind"] = cycle_kind
            market_state["kor_pending_cycle_signal_key"] = signal_key
            market_state["kor_pending_cycle_reason"] = (
                f"KOR {'급등락 추가' if cycle_kind == 'RAPID_EXTRA' else '정규 시간대'} 재진입"
            )
            market_state["pending_flip_direction"] = direction
            market_state["pending_flip_reason"] = "KOR_SCHEDULED_TRADE_CYCLE"
            if _discard_unexecuted_kor_cycle_when_auto_off():
                return False
            _market_regime_state_save()
            if _strategy_entry_gate():
                return False
            return _market_regime_try_buy(
                mode, direction, market_state["kor_pending_cycle_reason"],
                now_kst, market_state, signal_key,
            )
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        _market_regime_state_save()
        return False

    if last_trade_direction in ("BULLISH", "BEARISH") and direction != last_trade_direction:
        candidate = str(market_state.get("candidate_direction") or "")
        if candidate == direction:
            market_state["candidate_count"] = int(market_state.get("candidate_count") or 0) + 1
        else:
            market_state["candidate_direction"] = direction
            market_state["candidate_count"] = 1
        if (
            not structure_immediate
            and int(market_state.get("candidate_count") or 0) < MARKET_REGIME_REVERSAL_CONFIRM_MINUTES
        ):
            _market_regime_state_save()
            return False
        market_state["pending_flip_direction"] = direction
        if mode == "USA":
            market_state["pending_flip_reason"] = str(
                result.get("reason") or "USA BOS 단독 방향 반전"
            )
            market_state["pending_flip_signal_key"] = str(
                result.get("data_key") or source_key
            )
            market_state["pending_flip_source_key"] = source_key
            market_state["pending_flip_source_timestamp"] = usa_source_timestamp(
                source_key
            )
            market_state["pending_flip_confirmed"] = True
        if mode == "KOR" and bool(result.get("trade_cycle_event")):
            cycle_kind = str(result.get("trade_cycle_kind") or "NORMAL_SLOT").upper()
            normal_used = int(_safe_float(market_state.get("kor_normal_cycles_started"), 0) or 0)
            rapid_used = int(_safe_float(market_state.get("kor_rapid_cycles_started"), 0) or 0)
            if (cycle_kind == "RAPID_EXTRA" and rapid_used >= 1) or (
                cycle_kind != "RAPID_EXTRA" and normal_used >= 3
            ):
                market_state["pending_flip_direction"] = ""
                _market_regime_state_save()
                return False
            signal_key = (
                f"KOR:{session_date}:CYCLE:{cycle_kind}:"
                f"{result.get('trade_cycle_slot') or 'RAPID'}:{source_key}:{direction}"
            )
            market_state["kor_pending_cycle_kind"] = cycle_kind
            market_state["kor_pending_cycle_signal_key"] = signal_key
            market_state["kor_pending_cycle_reason"] = str(result.get("reason") or "KOR 방향 전환")
            market_state["pending_flip_reason"] = "KOR_SCHEDULED_TRADE_CYCLE"
        else:
            market_state["pending_flip_reason"] = str(result.get("reason") or "청산 후 반대 방향 2회 확인")
        _market_regime_state_save()
        if mode == "KOR" and local_clock < entry_start:
            _market_regime_state_save()
            return False
        if mode == "USA" and _daily_single_trade_adopt_matching_account_holding(
            mode, fast_state, direction, now_kst
        ):
            market_state["last_trade_direction"] = direction
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["candidate_direction"] = ""
            market_state["candidate_count"] = 0
            _market_regime_state_save()
            return True
        reentry_key = (
            str(market_state.get("kor_pending_cycle_signal_key") or "").strip()
            if mode == "KOR" else ""
        ) or f"{mode}:{session_date}:REGIME_REENTRY:{source_key}:{direction}"
        reentry_reason = (
            str(market_state.get("kor_pending_cycle_reason") or "").strip()
            if mode == "KOR" else ""
        ) or market_state["pending_flip_reason"]
        if mode == "KOR" and _discard_unexecuted_kor_cycle_when_auto_off():
            return False
        if _strategy_entry_gate():
            return False
        return _market_regime_try_buy(
            mode, direction, reentry_reason, now_kst, market_state, reentry_key
        )

    # Ordinary Decision Engine entries need two completed samples. A newly
    # confirmed SOXL Vertex Detection is already the trigger and bypasses that delay.
    if not structure_immediate and not _market_regime_initial_entry_confirmation(
        market_state, direction, MARKET_REGIME_REVERSAL_CONFIRM_MINUTES
    ):
        count = int(market_state.get("candidate_count") or 1)
        log_event_keepalive(
            f"MARKET_REGIME_INITIAL_CONFIRM_{mode}",
            f"⏳ [{mode}] 최초 진입 {direction} {count}/"
            f"{MARKET_REGIME_REVERSAL_CONFIRM_MINUTES}회 확인 — 매수 대기",
            interval_sec=60,
        )
        _market_regime_state_save()
        return False
    market_state["candidate_direction"] = ""
    market_state["candidate_count"] = 0
    _market_regime_state_save()


    # AUTO state does not change direction confirmation or signal processing.
    # The downstream broker executor alone decides whether a KIS order is sent.
    if mode == "KOR" and local_clock < entry_start:
        _market_regime_state_save()
        return False
    signal_key = f"{mode}:{session_date}:REGIME_INITIAL:{source_key}:{direction}"
    if mode == "KOR" and _discard_unexecuted_kor_cycle_when_auto_off():
        return False
    if mode == "KOR":
        market_state["kor_pending_cycle_kind"] = "NORMAL_SLOT"
        market_state["kor_pending_cycle_signal_key"] = signal_key
        market_state["kor_pending_cycle_reason"] = str(result.get("reason") or "KOR 최초 진입")
        market_state["pending_flip_direction"] = direction
        market_state["pending_flip_reason"] = "KOR_SCHEDULED_TRADE_CYCLE"
        _market_regime_state_save()
    # A persistent BOS-only direction can outlive its one-time signal_event (for
    # example, when AUTO was OFF at the original transition). For a flat USA account,
    # authorize it only after two distinct fresh completed 3m source samples above.
    confirmed_initial_usa_entry = bool(
        mode == "USA"
        and direction_algorithm == "USA_BOS_3M_ONLY_V1"
        and status == "READY"
        and not strategy_entry_allowed
        and not structure_immediate
        and not fresh_entry_required
    )
    if confirmed_initial_usa_entry:
        log_event_keepalive(
            "USA_BOS_ONLY_INITIAL_ENTRY_CONFIRMED",
            f"✅ [USA BOS 최초 진입] 지속 {direction} 방향 확인 "
            f"| 완료 3분봉 {MARKET_REGIME_REVERSAL_CONFIRM_MINUTES}개 신규 표본 확인 "
            "| ETF Universe는 참고 전용 | KIS·계좌·세션·위험 게이트 통과 후 매수",
            interval_sec=60,
        )
    if _strategy_entry_gate(
        confirmed_initial_usa=confirmed_initial_usa_entry
    ):
        return False
    return _market_regime_try_buy(
        mode, direction, str(result.get("reason") or "시장 종합점수 최초 판단"),
        now_kst, market_state, signal_key
    )


def _market_regime_common_pattern_snapshot(
    mode, bars_1m, bars_5m=None, now_kst=None, regular_session=False,
    usa_etf_confirmation=None, usa_soxx_rapid_risk_alert=None,
):
    """Evaluate the shared engine on recent completed bars in a rolling 120-minute window."""
    from datetime import datetime as _datetime, timedelta as _timedelta, timezone as _timezone
    from zoneinfo import ZoneInfo as _ZoneInfo
    mode = str(mode or "").upper().strip()
    if mode not in {"KOR", "USA"}:
        return {
            "engine_id": COMMON_PATTERN_ENGINE_ID,
            "version": COMMON_PATTERN_ENGINE_VERSION,
            "market": mode,
            "status": "DATA_WAIT",
            "candidate_direction": "WAIT",
            "direction": "WAIT",
            "event": False,
            "reason": "지원하지 않는 시장 프로파일",
            "source_key": "",
            "patterns": [],
            "shadow_only": False,
            "broker_order_submitted": False,
        }

    # Keep the common evaluator usable in isolated runtime tests as well as
    # the server's rebound namespace; do not assume a server-local datetime helper.
    kst_zone = _timezone(_timedelta(hours=9))
    if now_kst is None:
        now_kst = _datetime.now(kst_zone)
    elif isinstance(now_kst, _datetime):
        now_kst = (
            now_kst.replace(tzinfo=kst_zone)
            if now_kst.tzinfo is None
            else now_kst.astimezone(kst_zone)
        )
    elif isinstance(now_kst, str):
        try:
            parsed = _datetime.fromisoformat(now_kst.replace("Z", "+00:00"))
            now_kst = (
                parsed.replace(tzinfo=kst_zone)
                if parsed.tzinfo is None
                else parsed.astimezone(kst_zone)
            )
        except ValueError:
            now_kst = _datetime.now(kst_zone)
    else:
        now_kst = _datetime.now(kst_zone)
    now_ts = now_kst.timestamp()
    session_date = (
        now_kst.strftime("%Y%m%d")
        if mode == "KOR"
        else now_kst.astimezone(_ZoneInfo("America/New_York")).strftime("%Y%m%d")
    )
    market_state_getter = globals().get("_market_regime_market_state")
    market_state = (
        market_state_getter(mode, session_date)
        if callable(market_state_getter)
        else {}
    )
    if not isinstance(market_state, dict):
        return {
            "engine_id": COMMON_PATTERN_ENGINE_ID,
            "version": COMMON_PATTERN_ENGINE_VERSION,
            "market": mode,
            "status": "DATA_WAIT",
            "candidate_direction": "WAIT",
            "direction": "WAIT",
            "event": False,
            "reason": "공통 패턴 상태 저장소 확인 실패",
            "source_key": "",
            "patterns": [],
            "shadow_only": False,
            "broker_order_submitted": False,
        }

    process_start_ts = float(COMMON_PATTERN_PROCESS_START_TS or 0.0)
    fresh_bar_start = float((int(process_start_ts // 60) + 1) * 60)
    state_start_key = "strategy_plugin_process_start_timestamp"
    cutoff_key = "strategy_plugin_fresh_bar_start_timestamp"
    saved_start = float(market_state.get(state_start_key) or 0.0)
    if saved_start > 0.0 and abs(saved_start - process_start_ts) < 0.5:
        fresh_bar_start = float(
            market_state.get(cutoff_key) or fresh_bar_start
        )
    else:
        previous = market_state.get("strategy_plugin_state")
        previous = previous if isinstance(previous, dict) else {}
        expected_strategy_id = (
            "KOR_BOS_3M_ONLY_V1" if mode == "KOR" else "USA_BOS_3M_ONLY_V1"
        )
        if str(previous.get("last_signal_pattern") or "") != expected_strategy_id:
            # Historical EMA/ETF/Vertex/common-pattern latches are not BOS-only state.
            previous = {}
        # Preserve the accepted direction/spacing controller, but never restore
        # old pivot bars or historical pattern snapshots across process restarts.
        market_state["strategy_plugin_state"] = {
            key: previous[key]
            for key in (
                "last_accepted_direction",
                "last_signal_timestamp",
                "last_candidate_key",
                "last_signal_pattern",
                "direction_change_window_key",
                "direction_change_count",
                "direction_change_slots_used",
                "exception_flip_used",
                "last_10m_processed_timestamp",
                "pending_10m_direction",
                "pending_10m_count",
                "kor_pending_direction",
                "kor_pending_count",
                "kor_pending_timestamp",
            )
            if key in previous
        }
        market_state[state_start_key] = process_start_ts
        market_state[cutoff_key] = fresh_bar_start

    session_zone = kst_zone if mode == "KOR" else _ZoneInfo("America/New_York")

    change_window_key = ""
    change_window_active = True
    if mode == "USA":
        change_window_key, change_window_active = usa_direction_change_window_kst(
            now_kst
        )

    rolling_lookback_seconds = 120.0 * 60.0

    def _fresh_completed(rows, interval_seconds):
        selected = {}
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            try:
                stamp = float(row.get("timestamp") or 0.0)
                close = float(row.get("close") or 0.0)
            except (TypeError, ValueError, OverflowError):
                continue
            # Use elapsed time rather than calendar date: USA KIS sessions can
            # cross both KST and New York midnight without a trading-session break.
            if (
                stamp <= 0.0
                or close <= 0.0
                or stamp < now_ts - rolling_lookback_seconds
                or stamp + interval_seconds > now_ts
            ):
                continue
            selected[stamp] = dict(row)
        return [selected[key] for key in sorted(selected)]

    fresh_1m = _fresh_completed(bars_1m, 60.0)
    fresh_5m = _fresh_completed(bars_5m, 300.0) if isinstance(bars_5m, list) else None
    kor_rapid_diagnostics = None
    if mode == "KOR" and fresh_1m:
        try:
            from kor_rapid_move import evaluate_kor_rapid_move
            rapid_state = market_state.get("kor_rapid_move_state")
            rapid_state = rapid_state if isinstance(rapid_state, dict) else {}
            latest_rapid_bar_ts = _safe_float(fresh_1m[-1].get("timestamp"), 0.0)
            last_resolved_rapid_ts = _safe_float(
                rapid_state.get("last_resolved_timestamp"), 0.0
            )
            if latest_rapid_bar_ts > last_resolved_rapid_ts:
                kor_rapid_diagnostics = evaluate_kor_rapid_move(
                    fresh_1m, state=rapid_state, now_ts=now_ts
                )
                next_rapid_state = kor_rapid_diagnostics.get("state")
                if isinstance(next_rapid_state, dict):
                    market_state["kor_rapid_move_state"] = dict(next_rapid_state)
            else:
                kor_rapid_diagnostics = {
                    "status": "UNCHANGED",
                    "entry_confirmed": False,
                    "direction": "WAIT",
                    "state": rapid_state,
                    "reason": "동일 완료 1분봉 급등락 중복 평가 방지",
                }
        except Exception as rapid_error:
            kor_rapid_diagnostics = {
                "status": "ERROR",
                "entry_confirmed": False,
                "direction": "WAIT",
                "reason": f"KOR 급등락 추가 사이클 진단 실패: {type(rapid_error).__name__}",
            }
    prior_state = market_state.get("strategy_plugin_state")
    prior_state = dict(prior_state) if isinstance(prior_state, dict) else {}
    # The publisher also records every confirmed official direction in the
    # market snapshot. Use it to repair a missing plug-in latch, but only when
    # it belongs to this official strategy and this market/session state.
    saved_direction = str(market_state.get("last_confirmed_direction") or "").upper().strip()
    saved_source = str(market_state.get("last_confirmed_direction_source") or "").upper().strip()
    expected_strategy_id = (
        "KOR_BOS_3M_ONLY_V1" if mode == "KOR" else "USA_BOS_3M_ONLY_V1"
    )
    saved_algorithm = str(
        market_state.get("last_confirmed_direction_algorithm")
        or prior_state.get("last_signal_pattern")
        or ""
    ).upper().strip()
    if (
        saved_source == COMMON_PATTERN_ENGINE_ID
        and saved_algorithm == expected_strategy_id
        and saved_direction in {"BULLISH", "BEARISH"}
        and prior_state.get("last_accepted_direction") not in {"BULLISH", "BEARISH"}
    ):
        prior_state["last_accepted_direction"] = saved_direction
        prior_state["last_signal_pattern"] = expected_strategy_id
        market_state["strategy_plugin_state"] = dict(prior_state)
    kor_windows = {}
    if mode == "KOR":
        try:
            kor_windows = get_trade_allowed_windows(LIVE_CONFIG).get("KOR", {})
        except Exception:
            kor_windows = {}

    def _clock_minutes(value, fallback):
        try:
            return int(value.hour) * 60 + int(value.minute)
        except (AttributeError, TypeError, ValueError, OverflowError):
            return fallback

    evaluated = evaluate_common_pattern(
        mode,
        fresh_1m,
        fresh_5m,
        now_ts=now_ts,
        state=prior_state if isinstance(prior_state, dict) else {},
        session_date=session_date,
        direction_change_window_key=change_window_key or session_date,
        change_window_active=change_window_active,
        regular_session=bool(regular_session),
        kor_entry_start_minutes=_clock_minutes(kor_windows.get("start"), 9 * 60),
        kor_entry_end_minutes=_clock_minutes(kor_windows.get("end"), 15 * 60 + 20),
        usa_etf_confirmation=(usa_etf_confirmation if mode == "USA" else None),
        usa_soxx_rapid_risk_alert=(
            usa_soxx_rapid_risk_alert if mode == "USA" else None
        ),
        kor_rapid_move=(kor_rapid_diagnostics if mode == "KOR" else None),
    )
    next_state = evaluated.get("state")
    if isinstance(next_state, dict):
        market_state["strategy_plugin_state"] = dict(next_state)
    latest_ts = float(evaluated.get("latest_1m_timestamp") or 0.0)
    selected_pattern = str(evaluated.get("selected_pattern") or "")
    source_key = str(evaluated.get("source_key") or "").strip() or (
        f"{mode}:{COMMON_PATTERN_ENGINE_ID}:1m:{int(latest_ts)}"
        if latest_ts > 0.0 else ""
    )
    evaluated["source_key"] = source_key
    evaluated["fresh_bar_start_timestamp"] = fresh_bar_start
    evaluated["fresh_1m_bar_count"] = len(fresh_1m)
    evaluated["fresh_5m_bar_count"] = len(fresh_5m or [])
    evaluated["shadow_only"] = False
    evaluated["broker_order_submitted"] = False
    _market_regime_state_save()
    return evaluated


def _market_regime_kor_vertex_detection_snapshot(domestic, now_kst=None):
    """Run the shared V3 split engines against completed KODEX 200 1m candles."""
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    session_date = now_kst.strftime("%Y%m%d")
    local_clock = now_kst.time().replace(tzinfo=None)
    trading_day = (
        now_kst.weekday() < 5
        and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
    )
    market_state = _market_regime_market_state("KOR", session_date)
    if not isinstance(market_state, dict):
        market_state = {}
        state_unavailable = True
    else:
        state_unavailable = False
    coordinator_state = market_state.get("kor_vertex_coordinator_state")
    if not isinstance(coordinator_state, dict):
        coordinator_state = default_usa_vertex_coordinator_state()
        market_state["kor_vertex_coordinator_state"] = coordinator_state
    previous_direction = str(
        coordinator_state.get("last_emitted_direction") or ""
    ).upper().strip()
    if previous_direction not in {"BULLISH", "BEARISH"}:
        previous_direction = ""

    def _wait(reason, diagnostics=None):
        diagnostics = diagnostics if isinstance(diagnostics, dict) else {}
        vertex = {
            "algorithm": "VERTEX_DETECTION_V3",
            "symbol": "069500",
            "timeframe": "1M_4L_2R",
            "direction": "WAIT",
            "previous_direction": previous_direction or "WAIT",
            "last_confirmed_direction": previous_direction or "WAIT",
            "ready": False,
            "new_vertex": False,
            "direction_changed": False,
            "entry_direction": "",
            "trigger_type": "DATA_WAIT",
            "reason": str(reason or "KODEX 200 완료 1분봉 대기"),
            "diagnostic": (
                "VERTEX_DETECTION_V3 | KOR | KODEX 200 완료 1분봉 대기 "
                f"| last_confirmed={previous_direction or 'WAIT'} | {reason}"
            ),
        }
        trade_signal = make_strategy_signal(
            market="KOR",
            strategy_id=USA_VERTEX_DETECTION_STRATEGY_ID,
            source_key="",
            status="WAIT",
            reason=str(reason or "KODEX 200 완료 1분봉 대기"),
            evidence={
                "summary": str(reason or "KODEX 200 완료 1분봉 대기"),
                "observations": [{"symbol": "069500", "structure": "VERTEX_V3_DATA_WAIT"}],
                "confirmation": vertex["diagnostic"],
            },
        )
        return {
            "ready": False,
            "market_direction": "WAIT",
            "last_confirmed_direction": previous_direction or "WAIT",
            "data_status": "DATA_WAIT",
            "market_direction_reason": str(reason or "KODEX 200 완료 1분봉 대기"),
            "entry_direction": "",
            "source_key": "",
            "setup_key": "",
            "structure_confirmed": False,
            "vertex": vertex,
            "instrument": {"symbol": "069500", "name": "KODEX 200"},
            "reason": str(reason or "KODEX 200 완료 1분봉 대기"),
            "session": "REGULAR" if trading_day and dtime(9, 0) <= local_clock < dtime(15, 30) else "CLOSED",
            "completed_1m_bar_count": diagnostics.get("one_minute_count", 0),
            "completed_1m_bar_timestamp": diagnostics.get("latest_1m_timestamp"),
            "completed_1m_bar_age_sec": diagnostics.get("latest_1m_age_sec"),
            "trade_signal": trade_signal,
            "rapid_move": None,
        }

    if state_unavailable:
        return _wait("KOR Vertex 상태 파일 확인 불가 — 방향 판정 보류")
    if not (trading_day and dtime(9, 0) <= local_clock < dtime(15, 30)):
        return _wait("국장 정규장 외 시간 — KODEX 200 정규장 완료봉으로만 방향 판정")

    index_etf = (
        domestic.get("index_etf")
        if isinstance(domestic, dict) and isinstance(domestic.get("index_etf"), dict)
        else {}
    )
    raw_bars = index_etf.get("minute_bars")
    if not isinstance(raw_bars, list):
        return _wait("KIS KODEX 200 완료 1분봉 데이터 없음")

    process_start_ts = globals().get("KOR_VERTEX_PROCESS_START_TS")
    fresh_bar_start_ts = _market_regime_kor_vertex_reset_for_process_start(
        market_state, process_start_ts
    )
    bars_1m = _market_regime_kor_vertex_filter_process_bars(
        raw_bars, fresh_bar_start_ts, now_ts=now_ts
    )
    count = len(bars_1m)
    latest_1m = bars_1m[-1] if bars_1m else {}
    latest_ts = _safe_float(latest_1m.get("timestamp"), 0.0)
    age = max(0.0, now_ts - (latest_ts + 60.0)) if latest_ts > 0 else 999999.0
    reported_age = _safe_float(index_etf.get("age_sec"), age)
    if count < 6:
        return _wait(
            f"KODEX 200 재시작 이후 완료 1분봉 부족({count}/6) — 좌4·우2 구조 확정 대기",
            {"one_minute_count": count, "latest_1m_timestamp": latest_ts},
        )
    if latest_ts <= 0.0 or age > KOR_VERTEX_MAX_BAR_AGE_SEC or reported_age > KOR_VERTEX_MAX_BAR_AGE_SEC:
        return _wait(
            f"KODEX 200 완료 1분봉 지연({max(age, reported_age):.0f}s) — 방향 판정 보류",
            {
                "one_minute_count": count,
                "latest_1m_timestamp": latest_ts,
                "latest_1m_age_sec": max(age, reported_age),
            },
        )

    price = _safe_float(index_etf.get("last"), 0.0)
    if price <= 0.0:
        price = _safe_float(latest_1m.get("close"), 0.0)
    if price <= 0.0:
        return _wait("KODEX 200 현재가 조회 불가")
    source_key = f"KODEX200:1m:{int(latest_ts)}"
    live_config = globals().get("LIVE_CONFIG")
    live_config = live_config if isinstance(live_config, dict) else {}

    def _enabled(key):
        value = live_config.get(key, True)
        if isinstance(value, str):
            return value.strip().upper() in {"TRUE", "1", "Y", "YES", "ON"}
        return bool(value)

    rapid_move = evaluate_usa_rapid_move(bars_1m, now_ts=now_ts)
    if isinstance(rapid_move, dict):
        rapid_move = dict(rapid_move)
        rapid_move["reason"] = str(rapid_move.get("reason") or "").replace(
            "SOXL", "KODEX 200"
        )
    reversal_pct = _safe_float(live_config.get("KOR_VERTEX_REVERSAL_PERCENT"), 0.18)
    if not 0.05 <= reversal_pct <= 5.0:
        reversal_pct = 0.18
    direction_change_pct = _safe_float(
        live_config.get("KOR_VERTEX_MIN_DIRECTION_CHANGE_PERCENT"), 0.15
    )
    if not 0.05 <= direction_change_pct <= 5.0:
        direction_change_pct = 0.15

    direction_signal = analyze_usa_vertex_detection(
        bars_1m,
        soxl_price=price,
        source_key=source_key,
        bullish_state=(
            market_state.get("kor_vertex_bullish_state")
            if isinstance(market_state.get("kor_vertex_bullish_state"), dict) else {}
        ),
        bearish_state=(
            market_state.get("kor_vertex_bearish_state")
            if isinstance(market_state.get("kor_vertex_bearish_state"), dict) else {}
        ),
        coordinator_state=coordinator_state,
        bullish_enabled=_enabled("KOR_VERTEX_BULLISH_ENABLED"),
        bearish_enabled=_enabled("KOR_VERTEX_BEARISH_ENABLED"),
        rapid_move=rapid_move,
        min_pivot_reversal_pct=reversal_pct,
        min_direction_change_pct=direction_change_pct,
    )

    def _translate(value):
        if isinstance(value, str):
            return value.replace("SOXL", "KODEX 200").replace("SOXS", "KODEX 인버스")
        if isinstance(value, list):
            return [_translate(item) for item in value]
        if isinstance(value, dict):
            return {key: _translate(item) for key, item in value.items()}
        return value

    bullish_result = direction_signal.get("bullish_engine") or {}
    bearish_result = direction_signal.get("bearish_engine") or {}
    coordinator_result = direction_signal.get("coordinator") or {}
    next_bullish = bullish_result.get("state")
    next_bearish = bearish_result.get("state")
    next_coordinator = coordinator_result.get("state")
    if isinstance(next_bullish, dict):
        next_bullish = dict(next_bullish)
        next_bullish["cycle_key"] = session_date
        market_state["kor_vertex_bullish_state"] = next_bullish
    if isinstance(next_bearish, dict):
        next_bearish = dict(next_bearish)
        next_bearish["cycle_key"] = session_date
        market_state["kor_vertex_bearish_state"] = next_bearish
    if isinstance(next_coordinator, dict):
        market_state["kor_vertex_coordinator_state"] = dict(next_coordinator)

    vertex = (
        dict(direction_signal.get("vertex"))
        if isinstance(direction_signal.get("vertex"), dict) else {}
    )
    direction = str(direction_signal.get("market_direction") or "WAIT").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
    entry_direction = str(direction_signal.get("entry_direction") or "").upper().strip()
    vertex.update({
        "algorithm": "VERTEX_DETECTION_V3",
        "symbol": "069500",
        "timeframe": "1M_4L_2R",
        "direction": direction,
        "last_confirmed_direction": (
            direction if direction in {"BULLISH", "BEARISH"} else previous_direction or "WAIT"
        ),
        "completed_1m_bar_count": count,
        "completed_1m_bar_timestamp": latest_ts,
        "completed_1m_bar_age_sec": round(age, 1),
    })

    prior_snapshot = market_state.get("last_kor_vertex_pivot_snapshot")
    prior_snapshot = prior_snapshot if isinstance(prior_snapshot, dict) else {}
    snapshot = {
        **prior_snapshot,
        "algorithm": "VERTEX_DETECTION_V3",
        "symbol": "069500",
        "version": 1,
        "direction_architecture": "INDEPENDENT_BULLISH_ENGINE__INDEPENDENT_BEARISH_ENGINE__COORDINATOR",
        "timeframe": "1M_4L_2R",
        "cycle_key": session_date,
        "direction": direction if direction in {"BULLISH", "BEARISH"} else previous_direction,
        "high": vertex.get("latest_pivot_high"),
        "low": vertex.get("latest_pivot_low"),
        "pivot_highs": list(vertex.get("pivot_highs") or []),
        "pivot_lows": list(vertex.get("pivot_lows") or []),
        "source_key": source_key,
        "entry_direction": entry_direction,
        "history_updated_at": now_kst.isoformat(timespec="seconds"),
    }
    market_state["last_kor_vertex_pivot_snapshot"] = snapshot
    market_state["kor_vertex_last_source_key"] = source_key
    _market_regime_state_save()

    trade_signal = _translate(
        direction_signal.get("trade_signal")
        if isinstance(direction_signal.get("trade_signal"), dict) else {}
    )
    trade_signal["market"] = "KOR"
    trade_entry = trade_signal.get("entry") if isinstance(trade_signal.get("entry"), dict) else {}
    trade_entry = dict(trade_entry)
    trade_entry["ticker"] = (
        KOR_LEV if entry_direction == "BULLISH"
        else KOR_INV if entry_direction == "BEARISH"
        else ""
    )
    trade_signal["entry"] = trade_entry
    evidence = trade_signal.get("evidence") if isinstance(trade_signal.get("evidence"), dict) else {}
    evidence = dict(evidence)
    observations = evidence.get("observations")
    observations = (
        [dict(item) for item in observations if isinstance(item, dict)]
        if isinstance(observations, list) else []
    )
    if observations:
        observations[0].update({"symbol": "069500", "price": price, "currency": "₩"})
    else:
        observations = [{
            "symbol": "069500", "structure": vertex.get("structure_pattern"),
            "price": price, "currency": "₩",
        }]
    evidence["observations"] = observations
    trade_signal["evidence"] = evidence

    reason = str(
        direction_signal.get("market_direction_reason")
        or direction_signal.get("reason")
        or "KODEX 200 V3 피봇 확인 대기"
    ).replace("SOXL", "KODEX 200").replace("SOXS", "KODEX 인버스")
    vertex["reason"] = reason
    vertex["diagnostic"] = str(vertex.get("diagnostic") or "").replace(
        "SOXL", "KODEX 200"
    ).replace("SOXS", "KODEX 인버스")
    return {
        "ready": direction in {"BULLISH", "BEARISH"},
        "market_direction": direction,
        "market_direction_reason": reason,
        "last_confirmed_direction": vertex["last_confirmed_direction"],
        "entry_direction": entry_direction,
        "exit_bullish_position": bool(direction_signal.get("exit_bullish_position")),
        "exit_bearish_position": bool(direction_signal.get("exit_bearish_position")),
        "setup_key": str(direction_signal.get("setup_key") or ""),
        "source_key": source_key,
        "structure_confirmed": bool(entry_direction in {"BULLISH", "BEARISH"}),
        "vertex": vertex,
        "bullish_engine": _translate(bullish_result),
        "bearish_engine": _translate(bearish_result),
        "coordinator": _translate(coordinator_result),
        "instrument": {"symbol": "069500", "name": "KODEX 200", "price": price},
        "reason": reason,
        "session": "REGULAR",
        "cycle_key": session_date,
        "completed_1m_bar_count": count,
        "completed_1m_bar_timestamp": latest_ts,
        "completed_1m_bar_age_sec": round(age, 1),
        "rapid_move": rapid_move,
        "trade_signal": trade_signal,
    }


def _market_regime_kor_str_observer_snapshot(domestic, now_kst=None):
    """Run KOR RAPID -> STR -> KOR PROB/risk as an observation-only pipeline."""
    from kor_str_engine import ENGINE_ID as KOR_STR_ENGINE_ID, analyze_kor_steady_trend_reversal_v1
    from kor_str_probability_engine import (
        ENGINE_ID as KOR_PROB_ENGINE_ID,
        evaluate_kor_probability_gate,
        evaluate_kor_str_probabilities,
    )
    from kor_entry_loss_prevention import evaluate_kor_entry_risk
    from kor_rapid_move import ENGINE_ID as KOR_RAPID_ENGINE_ID, evaluate_kor_rapid_move

    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    session_date = now_kst.strftime("%Y%m%d")
    local_clock = now_kst.time().replace(tzinfo=None)
    market_state = _market_regime_market_state("KOR", session_date)
    if not isinstance(market_state, dict):
        return {
            "engine": KOR_STR_ENGINE_ID, "status": "DATA_WAIT",
            "observed_direction": "WAIT", "primary_engine": "NONE",
            "reason": "KOR 전략 상태 파일 확인 불가 — 관찰 보류",
        }

    if not (
        now_kst.weekday() < 5
        and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
        and dtime(9, 0) <= local_clock < dtime(15, 30)
    ):
        return {
            "engine": KOR_STR_ENGINE_ID, "status": "DATA_WAIT",
            "observed_direction": "WAIT", "primary_engine": "NONE",
            "reason": "한국 정규장 외 시간 — KODEX 200 STR 관찰 대기",
        }

    index_etf = (
        domestic.get("index_etf")
        if isinstance(domestic, dict) and isinstance(domestic.get("index_etf"), dict)
        else {}
    )
    reader = globals().get("_symbol_market_db_get_bars")
    bars = []
    if callable(reader):
        try:
            bars = reader(
                "069500", 1, max_bars=600,
                now_ts=now_ts, cycle_key=session_date,
            )
        except Exception as exc:
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(f"⚠️ [KOR STR OBSERVER] KODEX DB 읽기 실패: {type(exc).__name__}")
    if not bars:
        bars = index_etf.get("minute_bars") if isinstance(index_etf.get("minute_bars"), list) else []

    selected = {}
    for row in list(bars or []):
        if not isinstance(row, dict):
            continue
        stamp = _safe_float(row.get("timestamp"), 0.0)
        close = _safe_float(row.get("close"), 0.0)
        if stamp > 0.0 and close > 0.0 and stamp + 60.0 <= now_ts:
            selected[int(stamp)] = dict(row)
    bars_1m = [selected[key] for key in sorted(selected)][-600:]
    if not bars_1m:
        return {
            "engine": KOR_STR_ENGINE_ID, "status": "DATA_WAIT",
            "observed_direction": "WAIT", "primary_engine": "NONE",
            "reason": "KODEX 200 완료 1분봉 없음",
            "completed_1m_count": 0,
        }

    latest = bars_1m[-1]
    latest_ts = _safe_float(latest.get("timestamp"), 0.0)
    age = max(0.0, now_ts - (latest_ts + 60.0))
    reported_age = _safe_float(index_etf.get("age_sec"), age)
    if age > 180.0 or reported_age > 180.0:
        return {
            "engine": KOR_STR_ENGINE_ID, "status": "DATA_WAIT",
            "observed_direction": "WAIT", "primary_engine": "NONE",
            "reason": f"KODEX 200 완료 1분봉 지연({max(age, reported_age):.0f}s)",
            "completed_1m_count": len(bars_1m),
            "completed_1m_age_sec": round(max(age, reported_age), 1),
        }

    source_key = f"KODEX200:1m:{int(latest_ts)}"
    process_start = _safe_float(globals().get("KOR_STR_PROCESS_START_TS"), 0.0)
    saved_start = _safe_float(market_state.get("kor_str_process_start_timestamp"), 0.0)
    if process_start > 0.0 and (
        saved_start <= 0.0 or abs(saved_start - process_start) >= 0.5
    ):
        market_state.pop("kor_steady_trend_reversal_v1_state", None)
        market_state.pop("kor_rapid_move_state", None)
        market_state.pop("kor_str_pending_events", None)
        market_state["kor_str_process_start_timestamp"] = process_start
        market_state["last_kor_str_observer_source_key"] = ""
        if isinstance(globals().get("KOR_STR_PROBABILITY_CACHE"), dict):
            globals()["KOR_STR_PROBABILITY_CACHE"].clear()

    previous_str_state = market_state.get("kor_steady_trend_reversal_v1_state")
    previous_str_state = previous_str_state if isinstance(previous_str_state, dict) else {}
    rapid_state = market_state.get("kor_rapid_move_state")
    rapid_state = rapid_state if isinstance(rapid_state, dict) else {}

    rapid = evaluate_kor_rapid_move(
        bars_1m, state=rapid_state, now_ts=now_ts
    )
    next_rapid_state = rapid.get("state")
    if isinstance(next_rapid_state, dict):
        market_state["kor_rapid_move_state"] = dict(next_rapid_state)

    # Always advance STR's candle watermark, even while RAPID owns priority.
    # Events observed under a RAPID hold are deliberately consumed, not replayed.
    observation = analyze_kor_steady_trend_reversal_v1(
        bars_1m,
        state=previous_str_state,
        source_key=source_key,
        bootstrap=not bool(previous_str_state.get("initialized")),
    )
    next_str_state = observation.get("state")
    if isinstance(next_str_state, dict):
        next_str_state = dict(next_str_state)
        market_state["kor_steady_trend_reversal_v1_state"] = next_str_state

    rapid_priority = bool(rapid.get("priority_hold"))
    rapid_event = rapid.get("event") if isinstance(rapid.get("event"), dict) else None
    str_events = [
        dict(item) for item in (observation.get("events") or [])
        if isinstance(item, dict)
    ]
    if not str_events and isinstance(observation.get("event"), dict):
        str_events = [dict(observation["event"])]

    if rapid_event:
        # A confirmed shock resets the continuation baseline. A fresh STR
        # pullback must form after this rapid event.
        if isinstance(next_str_state, dict):
            next_str_state["direction"] = str(rapid_event.get("direction") or "WAIT")
            next_str_state["last_signal_timestamp"] = latest_ts
            next_str_state["last_signal_key"] = str(rapid_event.get("signal_key") or "")
            next_str_state["peak_candle"] = None
            next_str_state["reference_candle"] = None
            next_str_state["pullback_seen_after_peak"] = False
            market_state["kor_steady_trend_reversal_v1_state"] = next_str_state

    if rapid_priority:
        primary_engine = "RAPID"
        event = rapid_event
        observed_direction = str(rapid.get("direction") or "WAIT").upper()
        reason = str(rapid.get("reason") or "RAPID 우선 확인 대기")
        entry_confirmed = bool(rapid.get("entry_confirmed"))
    else:
        primary_engine = "STR"
        event = str_events[0] if str_events else None
        observed_direction = str(observation.get("direction") or "WAIT").upper()
        reason = str(event.get("reason") if event else observation.get("reason") or "STR 신규 신호 대기")
        entry_confirmed = bool(event)

    if observed_direction not in {"BULLISH", "BEARISH"}:
        observed_direction = "WAIT"

    # PROB is fitted only from persisted KODEX 200 completed minutes. The
    # current-day bars above drive STR; multi-session history drives PROB.
    probability_bars = []
    if callable(reader):
        try:
            probability_bars = reader(
                "069500", 1, max_bars=20000, now_ts=now_ts, cycle_key=None
            )
        except Exception:
            probability_bars = []
    probability_selected = {}
    for row in list(probability_bars or []):
        if not isinstance(row, dict):
            continue
        stamp = _safe_float(row.get("timestamp"), 0.0)
        close = _safe_float(row.get("close"), 0.0)
        if stamp > 0.0 and close > 0.0 and stamp + 60.0 <= now_ts:
            probability_selected[int(stamp)] = dict(row)
    probability_bars = [probability_selected[key] for key in sorted(probability_selected)]

    cache = globals().get("KOR_STR_PROBABILITY_CACHE")
    signature = (
        int(_safe_float(probability_bars[-1].get("timestamp"), 0.0)) if probability_bars else 0,
        len(probability_bars),
        int(_safe_float(probability_bars[0].get("timestamp"), 0.0)) if probability_bars else 0,
    )
    if (
        isinstance(cache, dict)
        and tuple(cache.get("signature") or ()) == signature
        and isinstance(cache.get("result"), dict)
    ):
        probability = dict(cache["result"])
    else:
        probability = evaluate_kor_str_probabilities(probability_bars)
        probability["bar_count"] = len(probability_bars)
        if isinstance(cache, dict):
            cache.clear()
            cache.update({"signature": signature, "result": dict(probability)})

    direction_for_gate = str(event.get("direction") or "").upper() if event else ""
    probability_gate = (
        evaluate_kor_probability_gate(probability, direction_for_gate)
        if entry_confirmed and direction_for_gate in {"BULLISH", "BEARISH"}
        else {
            "allowed": False, "status": "WAIT",
            "reason": "RAPID/STR 신규 진입 신호 대기",
        }
    )
    risk = (
        evaluate_kor_entry_risk(bars_1m, direction_for_gate, now_ts=now_ts)
        if entry_confirmed and direction_for_gate in {"BULLISH", "BEARISH"}
        else {
            "engine": "KOR_ENTRY_LOSS_PREVENTION_V1",
            "status": "WAIT", "allowed": False,
            "risk_score": 100, "reasons": ["NO_CONFIRMED_ENTRY_EVENT"],
        }
    )
    entry_allowed = bool(
        entry_confirmed
        and probability_gate.get("allowed")
        and str(risk.get("status") or "").upper() == "ALLOW"
        and bool(risk.get("allowed"))
    )

    ticker = (
        "069500" if direction_for_gate == "BULLISH"
        else "114800" if direction_for_gate == "BEARISH"
        else ""
    )
    contract_entry = (
        {
            "direction": direction_for_gate,
            "ticker": ticker,
            "signal_key": str(event.get("signal_key") or ""),
            "reason_code": str(event.get("event_type") or primary_engine),
            "reason": str(event.get("reason") or reason),
        }
        if event and direction_for_gate in {"BULLISH", "BEARISH"} else {}
    )
    trade_signal = make_strategy_signal(
        market="KOR",
        strategy_id=(KOR_RAPID_ENGINE_ID if primary_engine == "RAPID" else KOR_STR_ENGINE_ID),
        source_key=source_key,
        status="READY" if entry_confirmed else "WAIT",
        entry=contract_entry,
        reason=reason,
        evidence={
            "summary": f"KOR {primary_engine} | {observed_direction}",
            "observations": [{
                "symbol": "069500",
                "structure": str((rapid.get("category") if primary_engine == "RAPID" else (event or {}).get("event_type")) or "STR_OBSERVATION"),
                "price": _safe_float(latest.get("close"), None),
                "currency": "₩",
            }],
            "confirmation": (
                "RAPID 급변 최초 감지 후 다음 완료 1분봉 후속 확인"
                if primary_engine == "RAPID"
                else "완료 5분봉 EMA5/EMA13 추세 + 1분봉 EMA9 눌림/돌파 또는 실패 반등"
            ),
            "probability": probability,
            "probability_gate": probability_gate,
            "entry_risk": risk,
        },
    )

    market_state["last_kor_str_observer_source_key"] = source_key
    if source_key != str(market_state.get("last_kor_str_observer_logged_key") or ""):
        logger = globals().get("log_to_file")
        if callable(logger):
            probs = probability.get("probabilities") if isinstance(probability.get("probabilities"), dict) else {}
            logger(
                "👁️ [KOR] [STR+RAPID+PROB OBSERVER] "
                f"primary={primary_engine} | STR={observation.get('status')}/{observed_direction} "
                f"| RAPID={rapid.get('status')}/{rapid.get('category')} "
                f"| PROB={probability.get('status')} "
                f"UP={probs.get('up', '-')}% FLAT={probs.get('flat', '-')}% "
                f"DOWN={probs.get('down', '-')}% "
                f"| entry_allowed={entry_allowed} "
                f"| gate={str(probability_gate.get('reason') or '')[:90]} "
                f"| risk={risk.get('status')}:{risk.get('risk_score', '-')}"
            )
        market_state["last_kor_str_observer_logged_key"] = source_key
        saver = globals().get("_market_regime_state_save")
        if callable(saver):
            saver()

    return {
        "engine": KOR_STR_ENGINE_ID,
        "rapid_engine": KOR_RAPID_ENGINE_ID,
        "probability_engine": KOR_PROB_ENGINE_ID,
        "status": str(observation.get("status") or "WAIT"),
        "observed_direction": observed_direction,
        "primary_engine": primary_engine,
        "rapid": rapid,
        "str": {key: value for key, value in observation.items() if key != "state"},
        "event": dict(event) if isinstance(event, dict) else None,
        "probability": probability,
        "probability_gate": probability_gate,
        "entry_risk": risk,
        "entry_allowed": entry_allowed,
        "entry_signal_confirmed": entry_confirmed,
        "source_key": source_key,
        "completed_1m_count": len(bars_1m),
        "completed_1m_timestamp": latest_ts,
        "completed_1m_age_sec": round(age, 1),
        "reason": reason,
        "trade_signal": trade_signal,
        "observation_only": True,
    }


def _market_regime_common_pattern_direction_fields(mode, evaluation):
    """Adapt the common engine result to the existing one-direction market contract."""
    mode = str(mode or "").upper().strip()
    evaluation = evaluation if isinstance(evaluation, dict) else {}
    direction = str(evaluation.get("direction") or "WAIT").upper().strip()
    evaluation_status = str(evaluation.get("status") or "DATA_WAIT").upper().strip()
    if direction not in {"BULLISH", "BEARISH"} or evaluation_status == "DATA_WAIT":
        direction = "WAIT"
    candidate = str(evaluation.get("candidate_direction") or "WAIT").upper().strip()
    if candidate not in {"BULLISH", "BEARISH"}:
        candidate = "WAIT"
    event = bool(
        evaluation.get("event")
        and candidate in {"BULLISH", "BEARISH"}
        and candidate == direction
    )
    trade_cycle_event = bool(
        mode == "KOR"
        and evaluation.get("trade_cycle_event")
        and evaluation.get("entry_allowed")
        and candidate in {"BULLISH", "BEARISH"}
        and candidate == direction
    )
    source_key = str(evaluation.get("source_key") or "").strip()
    common_status = str(evaluation.get("status") or "DATA_WAIT").upper().strip()
    status = (
        "READY" if direction in {"BULLISH", "BEARISH"}
        else "DATA_WAIT" if common_status == "DATA_WAIT" or not source_key
        else "WAIT"
    )
    selected_pattern = str(evaluation.get("selected_pattern") or "NO_TRADE")
    expected_algorithm = (
        "KOR_BOS_3M_ONLY_V1" if mode == "KOR" else "USA_BOS_3M_ONLY_V1"
    )
    reason = str(evaluation.get("reason") or "공통 패턴 방향 확인 대기")
    try:
        latest_ts = float(evaluation.get("latest_1m_timestamp") or 0.0)
    except (TypeError, ValueError, OverflowError):
        latest_ts = 0.0
    previous_direction = str(
        evaluation.get("previous_direction") or "WAIT"
    ).upper().strip()
    if previous_direction not in {"BULLISH", "BEARISH"}:
        previous_direction = "WAIT"
    vertex = {
        "algorithm": expected_algorithm,
        "direction": direction,
        "candidate_direction": candidate,
        "direction_changed": event and previous_direction != direction,
        "trigger_type": selected_pattern,
        "reason": reason,
        "last_confirmed_direction": direction if direction != "WAIT" else previous_direction,
        "completed_1m_bar_count": evaluation.get("fresh_1m_bar_count", 0),
        "completed_5m_bar_count": evaluation.get("fresh_5m_bar_count", 0),
        "completed_10m_bar_count": evaluation.get("completed_10m_bars", 0),
        "pending_direction": evaluation.get("pending_direction", ""),
        "pending_confirmation_count": evaluation.get("pending_confirmation_count", 0),
        "daily_direction_change_count": evaluation.get("daily_direction_change_count", 0),
        "exception_flip_used": evaluation.get("exception_flip_used", False),
        "completed_1m_bar_timestamp": latest_ts or None,
        "structure_confirmed": event,
        "trade_cycle_event": trade_cycle_event,
        "trade_cycle_kind": str(evaluation.get("trade_cycle_kind") or ""),
        "trade_cycle_slot": evaluation.get("trade_cycle_slot"),
    }
    market_direction_payload = {
        "algorithm": expected_algorithm,
        "market": mode,
        "symbol": "069500" if mode == "KOR" else "SOXL",
        "market_direction": direction,
        "last_confirmed_direction": vertex["last_confirmed_direction"],
        "entry_direction": candidate if event else "",
        "structure_confirmed": event,
        "reason": reason,
        "source_key": source_key,
        "vertex": vertex,
        "pattern": evaluation,
    }
    # Keep the historical source labels as compatibility aliases for existing
    # persisted state and notification consumers. The actual active algorithm
    # is always explicitly identified by direction_algorithm below.
    legacy_source = COMMON_PATTERN_ENGINE_ID
    return {
        "direction_source": legacy_source,
        "direction_algorithm": expected_algorithm,
        "common_pattern_engine": evaluation,
        "vertex_detection": market_direction_payload,
        "pattern_detect_v1": evaluation if mode == "USA" else None,
        "pattern_state": common_status,
        "pattern_valid": direction in {"BULLISH", "BEARISH"},
        "score_model": {
            "direction_engine": expected_algorithm,
            "pattern_detectors": [
                {
                    "pattern_id": item.get("pattern_id"),
                    "priority": item.get("priority"),
                    "direction": item.get("direction"),
                }
                for item in evaluation.get("patterns", [])
                if isinstance(item, dict)
            ],
            "reference_scores_do_not_override": True,
        },
        "direction": direction,
        "market_direction": direction,
        "final_trade_signal": direction,
        "last_confirmed_direction": vertex["last_confirmed_direction"],
        "entry_direction": candidate if event else "",
        "entry_allowed": bool(event and evaluation.get("entry_allowed")),
        "structure_confirmed": event,
        "signal_event": event,
        "trade_cycle_event": trade_cycle_event,
        "trade_cycle_kind": str(evaluation.get("trade_cycle_kind") or ""),
        "trade_cycle_slot": evaluation.get("trade_cycle_slot"),
        "status": status,
        **(
            {
                "score": evaluation.get("score"),
                "confidence": (
                    evaluation.get("confidence")
                    if isinstance(evaluation.get("confidence"), (int, float))
                    else 0.0
                ),
            }
            if mode == "USA"
            else {
                "confidence": 100.0 if direction in {"BULLISH", "BEARISH"} else 0.0
            }
        ),
        "data_status": "READY" if source_key else "DATA_WAIT",
        "data_key": source_key,
        "bar_key": source_key,
        "evaluated": bool(source_key),
        "duplicate_bar": False,
        "signal_authority": "OFFICIAL",
        "reason": reason,
        "current_price": evaluation.get("current_price"),
        "latest_3m_timestamp": evaluation.get("latest_3m_timestamp"),
        "diagnostics": (
            dict(evaluation.get("diagnostics"))
            if isinstance(evaluation.get("diagnostics"), dict) else {}
        ),
    }


def _market_regime_kor_result(now_kst, market):
    """Score only KIS KOSPI200 futures, Samsung, Hynix and the compact US context."""
    now_ts = now_kst.timestamp()
    local_clock = now_kst.time().replace(tzinfo=None)
    is_kor_regular = bool(
        now_kst.weekday() < 5
        and now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS
        and dtime(9, 0) <= local_clock < dtime(15, 30)
    )
    domestic = _market_regime_fetch_kor_bluechips(force=False)
    us_market = _market_regime_fetch_kor_us_context(force=False, now_ts=now_ts)
    domestic = dict(domestic) if isinstance(domestic, dict) else {}
    snapshot = {
        "off_session": not is_kor_regular,
        "usa_session": get_usa_session(now_kst),
        "futures": domestic.get("futures"),
        "stocks": domestic.get("stocks") if isinstance(domestic.get("stocks"), dict) else {},
        "us_market": us_market if isinstance(us_market, dict) else {},
        "foreign_flow": (
            dict(market.get("flow_context"))
            if isinstance(market, dict) and isinstance(market.get("flow_context"), dict)
            else None
        ),
        "foreign_flow_history": [
            dict(item)
            for item in (market.get("flow_history") or [])
            if isinstance(item, dict)
        ] if isinstance(market, dict) else [],
        "usdkrw": (
            dict(market.get("fx_context"))
            if isinstance(market, dict) and isinstance(market.get("fx_context"), dict)
            else None
        ),
    }
    key_parts = []
    for item in (
        snapshot.get("futures"),
        snapshot["stocks"].get("SAMSUNG"),
        snapshot["stocks"].get("SK_HYNIX"),
        *(snapshot["us_market"].get(key) for key in KOR_US_CONTEXT_KEYS),
        snapshot.get("foreign_flow"),
        snapshot.get("usdkrw"),
    ):
        stamp = _safe_float((item or {}).get("timestamp"), 0.0)
        key_parts.append(str(int(stamp) // 60) if stamp > 0 else "NA")
    session_key = (
        f"KOR_{'REGULAR' if is_kor_regular else 'OFF'}:"
        f"USA_{snapshot['usa_session']}"
    )
    data_bar_key = ":".join(key_parts)
    # A session transition must trigger a fresh score even when the market
    # feeds have not produced a new completed bar at that exact boundary.
    if data_bar_key.replace("NA", "") == "":
        completed_bar_key = (
            f"NO_DATA:{session_key}:{now_kst.strftime('%Y%m%d%H%M')}"
        )
    else:
        completed_bar_key = f"{session_key}:{data_bar_key}"
    result = {
        "market": "KOR",
        "direction": "WAIT",
        "status": "WAIT" if completed_bar_key else "DATA_WAIT",
        "score": None,
        "confidence": 0.0,
        "reason": "NO_STRATEGY_REGISTERED",
        "data_key": completed_bar_key,
        "bar_key": completed_bar_key,
        "evaluated": bool(completed_bar_key),
        "score_model": {},
    }
    # Independent KOR crash-risk assessment; never changes the baseline score.
    assessor = globals().get("_kor_crash_warning_assess")
    if callable(assessor) and isinstance(result, dict):
        try:
            result["_kor_crash_warning"] = assessor(
                snapshot, result, now_ts=now_ts
            )
        except Exception as exc:
            logger = globals().get("log_event_keepalive")
            if callable(logger):
                logger(
                    "KOR_CRASH_WARNING_ASSESS_ERROR",
                    f"⚠️ [KOR CRASH EARLY WARNING] 계산 오류 "
                    f"| {type(exc).__name__}: {str(exc)[:120]}",
                    interval_sec=300,
                )
    index_etf = domestic.get("index_etf")
    index_bars = (
        index_etf.get("minute_bars")
        if isinstance(index_etf, dict) else None
    )
    index_age = _safe_float((index_etf or {}).get("age_sec"), 9999.0)
    if (
        is_kor_regular
        and isinstance(index_bars, list)
        and index_age <= 120.0
    ):
        result["flash_crash"] = evaluate_kor_flash_crash(index_bars)
    else:
        result["flash_crash"] = {
            "ready": False, "warning": False, "confirmed": False,
            "recovered": False, "reason": "정규장 KODEX 200 완료봉 대기",
        }

    # Keep the former KOR composite score as diagnostic context only.
    composite_reference = {
        "direction": str(result.get("direction") or "NEUTRAL").upper(),
        "status": str(result.get("status") or "DATA_WAIT").upper(),
        "score": _safe_float(result.get("score"), None),
        "confidence": _safe_float(result.get("confidence"), 0.0),
    }
    # The shared pattern engine now owns official KOR direction. KODEX 200
    # remains the primary input; old Vertex/STR observers are no longer signal sources.
    # Prefer the cumulative KODEX 200 SQLite feed over the short in-memory
    # domestic snapshot. The latter can lag even while the symbol DB already
    # contains the latest completed minute; never silently evaluate that stale
    # copy when a newer persisted candle is available.
    common_index_bars = (
        index_bars if is_kor_regular and isinstance(index_bars, list) else []
    )
    common_bar_reader = globals().get("_symbol_market_db_get_bars")
    common_db_bar_count = 0
    common_db_latest_ts = 0.0
    common_memory_latest_ts = _safe_float(
        (common_index_bars[-1] if common_index_bars else {}).get("timestamp"), 0.0
    )
    if is_kor_regular and callable(common_bar_reader):
        try:
            db_bars = common_bar_reader(
                "069500", 1, max_bars=180,
                now_ts=now_kst.timestamp(), cycle_key=None,
                source_session="REGULAR",
            )
            if isinstance(db_bars, list):
                common_db_bar_count = len(db_bars)
                common_db_latest_ts = _safe_float(
                    (db_bars[-1] if db_bars else {}).get("timestamp"), 0.0
                )
                if common_db_latest_ts >= common_memory_latest_ts and db_bars:
                    common_index_bars = db_bars
        except Exception as db_exc:
            log_event_keepalive(
                "KOR_COMMON_PATTERN_DB_READ_ERROR",
                f"⚠️ [KOR DIRECTION] 069500 SQLite 조회 실패 "
                f"| {type(db_exc).__name__}: {str(db_exc)[:120]} "
                "| 기존 KIS 메모리 봉 사용",
                interval_sec=300,
            )
    common_evaluation = _market_regime_common_pattern_snapshot(
        "KOR",
        common_index_bars,
        now_kst=now_kst,
        regular_session=is_kor_regular,
    )
    common_evaluation["bar_source"] = (
        "069500_SQLITE" if common_db_latest_ts >= common_memory_latest_ts
        and common_db_latest_ts > 0 else "KIS_MEMORY"
    )
    common_evaluation["db_bar_count"] = common_db_bar_count
    common_evaluation["db_latest_1m_timestamp"] = common_db_latest_ts
    common_evaluation["memory_latest_1m_timestamp"] = common_memory_latest_ts
    source_logger = globals().get("log_event_keepalive")
    if callable(source_logger):
        source_logger(
            "KOR_COMMON_PATTERN_DATA_SOURCE",
            "📡 [KOR DIRECTION] 공통엔진 데이터 출처 "
            f"| source={common_evaluation['bar_source']} "
            f"| DB={common_db_bar_count} bars/{common_db_latest_ts:.0f} "
            f"| memory={common_memory_latest_ts:.0f} "
            f"| selected={_safe_float((common_index_bars[-1] if common_index_bars else {}).get('timestamp'), 0.0):.0f}",
            interval_sec=60,
        )
    result["kor_str_observation"] = {
        "status": "DISABLED",
        "observed_direction": "WAIT",
        "primary_engine": "NONE",
        "reason": "STRATEGY_PLUGIN_ONLY",
    }
    result["composite_reference"] = composite_reference
    result.update(
        _market_regime_common_pattern_direction_fields(
            "KOR", common_evaluation
        )
    )
    if isinstance(result.get("score_model"), dict):
        result["score_model"]["composite_reference_only"] = True
    config = globals().get("LIVE_CONFIG")
    if isinstance(config, dict):
        config["TREND_DIRECTION"] = result["direction"]
        config["FINAL_SIGNAL_DIRECTION"] = result["direction"]
    return result


def _market_regime_flash_flip_action(mode, market_state, now_kst, risk, recovering=False):
    """Apply market protection; USA is liquidation-only, KOR keeps its existing pair flow."""
    mode = str(mode or "").upper().strip()
    prefix = "kor" if mode == "KOR" else "usa"
    if mode not in ("KOR", "USA"):
        return "잘못된 시장"

    market_direction = str(
        market_state.get(f"{prefix}_flash_crash_direction") or ""
    ).upper()
    if market_direction not in ("DOWN", "UP"):
        return "급변 방향 확인 대기"

    long_ticker = KOR_LEV if mode == "KOR" else USA_LEV
    inverse_ticker = KOR_INV if mode == "KOR" else USA_INV
    # A market DOWN move hurts the long ETF; a market UP move hurts the inverse ETF.
    sell_ticker = long_ticker if market_direction == "DOWN" else inverse_ticker
    buy_ticker = inverse_ticker if market_direction == "DOWN" else long_ticker
    sell_direction = "BULLISH" if sell_ticker == long_ticker else "BEARISH"
    buy_direction = "BEARISH" if buy_ticker == inverse_ticker else "BULLISH"

    fast_state = _decision_engine_trade_state_load()
    if (
        not isinstance(fast_state, dict)
        or bool(fast_state.get("state_load_error"))
    ):
        log_event_keepalive(
            f"{mode}_FLASH_FLIP_STATE_WAIT",
            f"🛡️ [{mode} 급변 전환] 주문 상태 확인 실패 — 반대 ETF 매수 보류",
            interval_sec=60,
        )
        return "주문 상태 확인 실패 — 전환 대기"

    pending_orders = fast_state.get("pending_orders") or {}
    if isinstance(pending_orders.get(mode), dict):
        _decision_engine_reconcile_pending(mode, fast_state)
        refreshed = _decision_engine_trade_state_load()
        if (
            not isinstance(refreshed, dict)
            or bool(refreshed.get("state_load_error"))
            or isinstance((refreshed.get("pending_orders") or {}).get(mode), dict)
        ):
            return "기존 매도/매수 주문 체결 확인 대기"
        fast_state = refreshed

    position = (fast_state.get("positions") or {}).get(mode)
    ticker = (
        str(position.get("ticker") or "").upper().strip()
        if isinstance(position, dict) else ""
    )
    held_direction = _market_regime_position_direction(position)
    holdings = _decision_engine_market_holdings(mode)
    if holdings is None:
        log_event_keepalive(
            f"{mode}_FLASH_FLIP_BALANCE_WAIT",
            f"🛡️ [{mode} 급변 전환] KIS 실제 잔고 확인 실패 — 매수 보류",
            interval_sec=60,
        )
        return "KIS 잔고 확인 실패 — 전환 대기"

    sell_qty = _decision_engine_holding_qty(mode, holdings, sell_ticker)
    buy_qty = _decision_engine_holding_qty(mode, holdings, buy_ticker)

    if recovering:
        # Recovery closes the temporary protective ETF before normal strategy
        # control resumes. Do not open the other side on a recovery-only signal.
        if isinstance(position, dict):
            if ticker in (long_ticker, inverse_ticker):
                _decision_engine_process_exit(
                    mode, ticker,
                    f"{mode}_FLASH_CRASH:RECOVERY:{market_direction}:"
                    + str(market_state.get(f"{prefix}_flash_crash_last_source_key") or "CONFIRMED"),
                    now_kst,
                )
                return f"{ticker} 회복 청산 요청 — 잔고 확인 대기"
            return "다른 포지션 관리 중 — 급변 잠금 유지"
        if sell_qty > 0 or buy_qty > 0:
            return (
                f"계좌 잔고 미청산 확인 — {sell_ticker}={sell_qty}주, "
                f"{buy_ticker}={buy_qty}주; 자동 해제 보류"
            )
        market_state[f"{prefix}_flash_crash_active"] = False
        market_state[f"{prefix}_flash_crash_direction"] = ""
        market_state[f"{prefix}_flash_crash_reason"] = ""
        market_state[f"{prefix}_flash_crash_cooldown_until"] = now_kst.timestamp() + 180.0
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        market_state["pending_initial_direction"] = ""
        _market_regime_state_save()
        log_to_file(
            f"🟡 [{mode} 급변 방어 해제] {sell_ticker}/{buy_ticker} 잔고 모두 0주 "
            "— 일반 Decision Engine으로 복귀, 3분 추가 대기"
        )
        return "회복 및 양쪽 잔고 0주 확인 — 3분 후 일반 매매 재개"

    # USA protective flash-crash handling is liquidation-only. KOR keeps its
    # existing inverse-pair policy, but USA must wait for a fresh STR/RAPID entry.
    if mode == "USA":
        if isinstance(position, dict) and ticker == sell_ticker and held_direction == sell_direction:
            source_key = str(market_state.get(f"{prefix}_flash_crash_last_source_key") or "FLASH_CRASH")
            market_state["usa_position_state"] = usa_prepare_exit(
                market_state.get("usa_position_state"), held_ticker=ticker,
                signal_key=f"USA_FLASH_EXIT:{market_direction}:{source_key}",
                source_key=source_key, source_time=usa_source_timestamp(source_key),
                reason=f"USA_FLASH_CRASH:{market_direction}", now_timestamp=now_kst.timestamp(),
            )
            _decision_engine_process_exit(
                mode, ticker, f"USA_FLASH_CRASH:{market_direction}:{source_key}", now_kst
            )
            _market_regime_state_save()
            return f"{sell_ticker} 청산만 요청 — 실제 잔고 0주 확인 후 CASH_WAIT"
        if isinstance(position, dict):
            return f"{ticker or '기존 포지션'} 관리 중 — USA 반대 ETF 자동매수 금지"
        if sell_qty > 0 or buy_qty > 0:
            return (
                f"잔고 상태 확인 필요 — {sell_ticker}={sell_qty}주, {buy_ticker}={buy_qty}주; "
                "신규 진입 보류"
            )
        usa_state = usa_reconcile_position(
            market_state.get("usa_position_state"), None,
            source_key=str(market_state.get(f"{prefix}_flash_crash_last_source_key") or ""),
            now_timestamp=now_kst.timestamp(),
        )
        usa_state["broker_flat_verified_at"] = now_kst.timestamp()
        market_state["usa_position_state"] = usa_state
        market_state["last_trade_direction"] = ""
        market_state["last_vertex_entry_direction"] = ""
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        _market_regime_state_save()
        return "CASH_WAIT — 급변 방어 종료, 새로운 독립 STR/RAPID 진입 신호 대기"

    # An old adverse KOR ETF must be fully sold before the inverse ETF can be bought.
    if isinstance(position, dict):
        if ticker == sell_ticker and held_direction == sell_direction:
            _decision_engine_process_exit(
                mode, ticker,
                f"{mode}_FLASH_CRASH:{market_direction}:"
                + str(market_state.get(f"{prefix}_flash_crash_last_source_key") or "CONFIRMED"),
                now_kst,
            )
            return f"{sell_ticker} 매도 요청 — 실제 잔고 0주 확인 후 {buy_ticker} 매수"
        if ticker == buy_ticker and held_direction == buy_direction:
            if buy_qty > 0:
                return f"{buy_ticker} 기존 보유 확인 — 추가 매수 없음"
            return f"{buy_ticker} 내부 포지션과 실제 잔고 불일치 — 추가 주문 보류"
        return f"{ticker or '기존 포지션'} 상태 확인 필요 — 반대 ETF 매수 보류"

    if sell_qty > 0:
        return f"{sell_ticker} 계좌 잔고 {sell_qty}주 미청산 — {buy_ticker} 매수 대기"
    if buy_qty > 0:
        if mode == "USA":
            _daily_single_trade_adopt_matching_account_holding(
                mode, fast_state, buy_direction, now_kst
            )
        return f"{buy_ticker} 기존 계좌 보유 {buy_qty}주 확인 — 중복 매수 안 함"

    reason_key = str(
        market_state.get(f"{prefix}_flash_crash_reason")
        or risk.get("reason") or "급변 확정"
    )
    source_key = str(
        market_state.get(f"{prefix}_flash_crash_last_source_key")
        or risk.get("source_key") or "CONFIRMED"
    )
    session_date = str(market_state.get("session_date") or now_kst.strftime("%Y%m%d"))
    signal_key = (
        f"{mode}:{session_date}:FLASH_FLIP:{market_direction}:{source_key}:{buy_ticker}"
    )
    reason = (
        f"{reason_key} — 급변 방향 {market_direction}, "
        f"{sell_ticker} 청산 확인 후 {buy_ticker} 반대 ETF 진입"
    )
    submitted = _market_regime_try_buy(
        mode, buy_direction, reason, now_kst, market_state, signal_key,
        risk_flip=True,
    )
    return (
        f"{buy_ticker} 반대 ETF 매수 주문/체결 확인 진행"
        if submitted else f"{buy_ticker} 매수 조건 미충족 또는 주문 대기"
    )


def _market_regime_apply_kor_flash_crash(result, now_kst=None):
    """Switch KOR ETFs after confirmed one-minute market direction changes."""
    now_kst = _as_kst_datetime(now_kst)
    risk = result.get("flash_crash") if isinstance(result, dict) else {}
    risk = risk if isinstance(risk, dict) else {}
    market_state = _market_regime_market_state("KOR", now_kst.strftime("%Y%m%d"))
    if market_state is None:
        return False

    active = bool(market_state.get("kor_flash_crash_active"))
    active_direction = str(market_state.get("kor_flash_crash_direction") or "").upper()
    confirmed_down = bool(risk.get("ready") and risk.get("confirmed_down"))
    confirmed_up = bool(risk.get("ready") and risk.get("confirmed_up"))
    new_direction = str(risk.get("direction") or "").upper()
    if confirmed_down and not confirmed_up:
        new_direction = "DOWN"
    elif confirmed_up and not confirmed_down:
        new_direction = "UP"
    elif confirmed_down and confirmed_up and new_direction not in ("DOWN", "UP"):
        new_direction = "UP" if _safe_float(risk.get("change_3m_pct"), 0.0) > 0 else "DOWN"
    if new_direction not in ("DOWN", "UP"):
        new_direction = ""

    newly_confirmed = bool(
        new_direction and (not active or new_direction != active_direction)
    )
    if newly_confirmed:
        active = True
        active_direction = new_direction
        market_state["kor_flash_crash_active"] = True
        market_state["kor_flash_crash_direction"] = active_direction
        market_state["kor_flash_crash_started_at"] = now_kst.timestamp()
        market_state["kor_flash_crash_last_source_key"] = str(risk.get("source_key") or "")
        market_state["kor_flash_crash_reason"] = str(
            risk.get("reason_up" if active_direction == "UP" else "reason_down")
            or risk.get("reason") or "KODEX 200 급변"
        )
        market_state["kor_flash_crash_cooldown_until"] = 0.0
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        market_state["pending_flip_direction"] = ""
        market_state["pending_flip_reason"] = ""
        market_state["pending_initial_direction"] = ""
        _market_regime_state_save()

    if not active:
        return False

    recovered = bool(
        risk.get("ready")
        and risk.get("recovered_up" if active_direction == "UP" else "recovered_down")
    )
    action = _market_regime_flash_flip_action(
        "KOR", market_state, now_kst, risk,
        recovering=bool(recovered and not newly_confirmed),
    )

    if newly_confirmed:
        movement = "급등" if active_direction == "UP" else "급락"
        target_sell = KOR_LEV if active_direction == "DOWN" else KOR_INV
        target_buy = KOR_INV if active_direction == "DOWN" else KOR_LEV
        send_telegram_message(
            f"🔴 [KOR][DIRECTION FLIP] KODEX 200 {movement} 확정"
            f"\n• 1분 기준 지표: {_safe_float(risk.get('price'), 0.0):,.0f}원"
            f" | 3분: {_safe_float(risk.get('change_3m_pct'), 0.0):+.2f}%"
            f" | 5분: {_safe_float(risk.get('change_5m_pct'), 0.0):+.2f}%"
            f"\n• 실행 순서: {target_sell} 매도 → 실제 잔고 0주 확인 → {target_buy} 매수"
            f"\n• 현재 처리: {action}"
        )
        log_to_file(
            f"🔴 [KOR DIRECTION FLIP] {active_direction} | "
            f"SELL {target_sell} -> verified flat -> BUY {target_buy} | {action}"
        )
    return True



def _market_regime_abcd_observe(
    mode, now_kst=None, publish_to_sheet=True
):
    """Evaluate ABCD as the official direction source for both markets."""
    mode_value = str(mode or "").upper().strip()
    if mode_value not in {"KOR", "USA"}:
        return {
            "ready": False, "status": "DATA_WAIT", "direction": "WAIT",
            "final_trade_signal": "WAIT", "reason": "지원하지 않는 시장",
        }
    normalizer = globals().get("_as_kst_datetime")
    if callable(normalizer):
        now_kst = normalizer(now_kst)
    elif now_kst is None:
        now_kst = datetime.now(timezone.utc)
    now_ts = _safe_float(now_kst.timestamp(), 0.0)
    symbol = "069500" if mode_value == "KOR" else "SOXL"
    tickers = (
        {"BULLISH": "069500", "BEARISH": "114800"}
        if mode_value == "KOR" else
        {"BULLISH": "SOXL", "BEARISH": "SOXS"}
    )
    reader = globals().get("_symbol_market_db_get_bars")
    state_store = globals().get("MARKET_REGIME_ABCD_STATE")
    if not isinstance(state_store, dict):
        state_store = {"KOR": {}, "USA": {}}
    previous_state = state_store.get(mode_value)
    raw_bars = []
    read_error = ""
    if callable(reader):
        try:
            raw_bars = reader(
                symbol, 1, max_bars=MARKET_REGIME_ABCD_LOOKBACK_BARS,
                now_ts=now_ts, cycle_key=None,
            ) or []
        except Exception as exc:
            read_error = f"{type(exc).__name__}: {str(exc)[:120]}"
    else:
        read_error = "KIS 심볼 분봉 DB 조회기 미설치"
    calibration_upsert = globals().get("_market_regime_calibration_upsert_bars")
    if callable(calibration_upsert) and raw_bars:
        try:
            calibration_upsert(
                symbol, mode_value, raw_bars,
                source="KIS_LIVE", now_ts=now_ts,
            )
        except Exception as exc:
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"⚠️ [CALIBRATION STORE] {mode_value} 실시간 KIS 봉 저장 실패 "
                    f"| {type(exc).__name__}: {str(exc)[:140]}"
                )

    calibration_bars = []
    calibration_getter = globals().get("_market_regime_calibration_get_status")
    if callable(calibration_getter):
        try:
            calibration_status = calibration_getter(
                symbol, mode_value,
                max_bars=MARKET_REGIME_ABCD_LOOKBACK_BARS,
                now_ts=now_ts,
            )
            if isinstance(calibration_status, dict):
                candidate_bars = calibration_status.get("bars")
                if isinstance(candidate_bars, list):
                    calibration_bars = candidate_bars
        except Exception as exc:
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"⚠️ [CALIBRATION STORE] {mode_value} 보정 이력 조회 실패 "
                    f"| {type(exc).__name__}: {str(exc)[:140]}"
                )
    # Empty/missing history falls back only to the limited live KIS cache.
    # The detector still requires all 60-session/sample/freshness gates;
    # the fallback cannot silently mark a short cache as fully calibrated.
    if not calibration_bars:
        calibration_bars = list(raw_bars or [])

    evaluator = globals().get("evaluate_market_regime_abcd")
    if not callable(evaluator):
        result = {
            "ready": False, "status": "DATA_WAIT", "direction": "WAIT",
            "final_trade_signal": "WAIT", "reason": "ABCD detector 미설치",
            "selected_strategy": "D", "strategy_id": "D_NO_TRADE_V1",
        }
    else:
        result = evaluator(
            raw_bars, mode_value, now_ts=now_ts, previous_state=previous_state,
            calibration_bars=calibration_bars,
        )
    result = dict(result) if isinstance(result, dict) else {
        "ready": False, "status": "DATA_WAIT", "direction": "WAIT",
        "final_trade_signal": "WAIT", "reason": "ABCD detector 반환값 오류",
    }
    if read_error:
        result.update({
            "ready": False,
            "status": "DATA_WAIT",
            "selected_strategy": "D",
            "strategy_id": "D_NO_TRADE_V1",
            "direction": "WAIT",
            "final_trade_signal": "WAIT",
            "entry_allowed": False,
            "risk_block": True,
            "risk_type": "DATA_WAIT",
            "reason": read_error,
        })

    regime_direction = str(
        result.get("regime_direction") or result.get("candidate_direction")
        or result.get("direction") or ""
    ).upper().strip()
    if regime_direction not in {"BULLISH", "BEARISH"}:
        regime_direction = ""

    # USA keeps the existing independent entry-loss-prevention filter.
    # It is a risk gate on the ABCD signal, not a competing direction engine.
    if mode_value == "USA":
        entry_risk = {
            "status": "NOT_EVALUATED",
            "allowed": False,
            "reasons": ["ABCD_ENTRY_SIGNAL_NOT_READY"],
        }
        if bool(result.get("entry_allowed")) and regime_direction:
            risk_evaluator = globals().get("evaluate_usa_entry_risk")
            if callable(risk_evaluator):
                try:
                    evaluated_risk = risk_evaluator(
                        raw_bars, regime_direction, now_ts=now_ts,
                    )
                    if isinstance(evaluated_risk, dict):
                        entry_risk = dict(evaluated_risk)
                    else:
                        entry_risk = {
                            "status": "WAIT", "allowed": False,
                            "reasons": ["INVALID_ENTRY_RISK_RESULT"],
                        }
                except Exception as exc:
                    entry_risk = {
                        "status": "WAIT", "allowed": False,
                        "reasons": [f"ENTRY_RISK_ERROR:{type(exc).__name__}"],
                    }
            else:
                entry_risk = {
                    "status": "WAIT", "allowed": False,
                    "reasons": ["USA_ENTRY_RISK_EVALUATOR_MISSING"],
                }
        entry_risk_allowed = bool(
            str(entry_risk.get("status") or "").upper() == "ALLOW"
            and entry_risk.get("allowed")
        )
        result["entry_risk"] = entry_risk
        result["entry_risk_allowed"] = entry_risk_allowed
        if bool(result.get("entry_allowed")) and not entry_risk_allowed:
            risk_reasons = entry_risk.get("reasons")
            risk_reason = ", ".join(
                str(item) for item in (risk_reasons or [])[:4]
            ) or str(entry_risk.get("status") or "USA_ENTRY_RISK_WAIT")
            result["entry_allowed"] = False
            result["reason"] = (
                f"ABCD 방향 {regime_direction} 확인 — USA 진입 손실방지 차단: "
                f"{risk_reason}"
            )

    # The worksheet and the outer Decision Engine must share the same
    # fail-closed final signal, including the requirement for a real source bar.
    abcd_source_key = str(result.get("source_key") or "").strip()
    entry_allowed = bool(
        result.get("ready")
        and abcd_source_key
        and result.get("entry_allowed")
        and regime_direction in {"BULLISH", "BEARISH"}
        and not read_error
    )
    final_trade_signal = regime_direction if entry_allowed else "WAIT"
    result["regime_direction"] = regime_direction or "WAIT"
    result["direction"] = final_trade_signal
    result["final_trade_signal"] = final_trade_signal
    result["signal_authority"] = "OFFICIAL"
    result["observation_only"] = False
    result["entry_allowed"] = entry_allowed

    next_state = result.get("state")
    if isinstance(next_state, dict):
        state_store[mode_value] = dict(next_state)

    result.update({
        "market": mode_value,
        "market_data_symbol": symbol,
        "entry_ticker_by_direction": tickers,
        "entry_ticker": tickers.get(final_trade_signal, ""),
    })
    log_keys = globals().get("MARKET_REGIME_ABCD_LOG_KEYS")
    if not isinstance(log_keys, dict):
        log_keys = {"KOR": "", "USA": ""}
    rapid = result.get("rapid") if isinstance(result.get("rapid"), dict) else {}
    sideways = result.get("sideways") if isinstance(result.get("sideways"), dict) else {}
    rapid_events = rapid.get("events") if isinstance(rapid.get("events"), list) else []
    if rapid.get("active") and rapid_events:
        last_event = rapid_events[-1]
        log_key = (
            f"RAPID:{last_event.get('timestamp')}:{last_event.get('horizon_minutes')}:"
            f"{final_trade_signal}"
        )
    elif sideways.get("active"):
        log_key = f"SIDEWAYS:{result.get('latest_5m_timestamp')}:{final_trade_signal}"
    else:
        log_key = (
            f"{result.get('source_key') or result.get('status') or 'DATA_WAIT'}:"
            f"{result.get('selected_strategy', 'D')}:"
            f"{final_trade_signal}:"
            f"{bool(result.get('entry_signal_ready'))}:"
            f"{bool(result.get('entry_allowed'))}:"
            f"{str((result.get('entry_risk') or {}).get('status') or '')}"
        )
    if log_keys.get(mode_value) != log_key:
        formatter = globals().get("format_market_regime_abcd")
        logger = globals().get("log_to_file")
        if callable(formatter) and callable(logger):
            logger(formatter(result))
        log_keys[mode_value] = log_key

    sheet_writer = globals().get("log_market_regime_abcd_to_sheet")
    if publish_to_sheet and callable(sheet_writer):
        try:
            sheet_writer(result, now_kst=now_kst)
        except Exception as exc:
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"⚠️ [TRADING_SHEET][ABCD] {mode_value} publisher error: "
                    f"{type(exc).__name__}: {str(exc)[:160]}"
                )
    return result


def _market_regime_abcd_direction_result(result):
    """Replace every official market-direction field with the one ABCD final signal."""
    output = dict(result) if isinstance(result, dict) else {}
    abcd = output.get("market_regime_abcd")
    abcd = dict(abcd) if isinstance(abcd, dict) else {}
    market = str(output.get("market") or abcd.get("market") or "").upper().strip()
    final_signal = str(
        abcd.get("final_trade_signal") or abcd.get("direction") or "WAIT"
    ).upper().strip()
    if (
        market not in {"KOR", "USA"}
        or not bool(abcd.get("ready"))
        or not bool(abcd.get("entry_allowed"))
        or final_signal not in {"BULLISH", "BEARISH"}
    ):
        final_signal = "WAIT"

    source_key = str(abcd.get("source_key") or "").strip()
    observed_direction = str(
        abcd.get("regime_direction") or abcd.get("candidate_direction") or "WAIT"
    ).upper().strip()
    if observed_direction not in {"BULLISH", "BEARISH"}:
        observed_direction = "WAIT"
    data_ready = bool(abcd.get("ready")) and bool(source_key)
    if not data_ready:
        final_signal = "WAIT"
    status = (
        "DATA_WAIT" if not data_ready
        else "READY" if final_signal in {"BULLISH", "BEARISH"}
        else "WAIT"
    )
    reason = str(abcd.get("reason") or "MARKET REGIME ABCD 신호 대기")
    if final_signal == "WAIT" and observed_direction in {"BULLISH", "BEARISH"}:
        reason = (
            f"관측 방향={observed_direction}, 최종 매매신호=WAIT — {reason}"
        )

    output.update({
        "market": market,
        "direction_source": MARKET_REGIME_ABCD_ID,
        "observed_market_direction": observed_direction,
        "last_confirmed_direction": final_signal,
        "direction": final_signal,
        "market_direction": final_signal,
        "final_trade_signal": final_signal,
        "entry_direction": final_signal,
        "entry_allowed": final_signal in {"BULLISH", "BEARISH"},
        "status": status,
        "data_status": "READY" if data_ready else "DATA_WAIT",
        "confidence": 100.0 if final_signal in {"BULLISH", "BEARISH"} else 0.0,
        "score": (
            100.0 if final_signal == "BULLISH"
            else -100.0 if final_signal == "BEARISH"
            else None
        ),
        "data_key": source_key,
        "bar_key": source_key,
        "evaluated": data_ready,
        "duplicate_bar": False,
        "structure_confirmed": final_signal in {"BULLISH", "BEARISH"},
        "reason": reason,
        "market_regime_abcd": abcd,
        "signal_authority": "OFFICIAL",
    })
    abcd["final_trade_signal"] = final_signal
    abcd["direction"] = final_signal
    abcd["signal_authority"] = "OFFICIAL"
    config = globals().get("LIVE_CONFIG")
    if isinstance(config, dict):
        config["TREND_DIRECTION"] = final_signal
        config["FINAL_SIGNAL_DIRECTION"] = final_signal
    return output


def _market_regime_kor_tick(now_kst=None, market=None):
    """Publish and route the KOR STRATEGY_PLUGIN_V1 official direction."""
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_mode_selected("KOR"):
        return None
    if not _market_regime_engine_window_active("KOR", now_kst):
        return _market_regime_engine_window_wait_result("KOR", now_kst)
    # _market_regime_kor_result already maps the registered strategy plug-in
    # result from completed KODEX 200 bars into the canonical direction contract.
    result = _market_regime_kor_result(now_kst, market)
    warning = result.pop("_kor_crash_warning", None) if isinstance(result, dict) else None
    publisher = globals().get("_kor_crash_warning_publish")
    if isinstance(warning, dict) and callable(publisher):
        try:
            publisher(warning, now_kst=now_kst)
        except Exception as exc:
            logger = globals().get("log_event_keepalive")
            if callable(logger):
                logger(
                    "KOR_CRASH_WARNING_PUBLISH_ERROR",
                    f"⚠️ [KOR CRASH EARLY WARNING] 알림 처리 오류 "
                    f"| {type(exc).__name__}: {str(exc)[:120]}",
                    interval_sec=300,
                )
    # The ABCD D gate is the single rapid/sideways no-trade authority.
    # Legacy KOR crash/Vertex calculations remain diagnostic-only.
    _market_regime_publish_status("KOR", result, now_kst=now_kst)
    _market_regime_apply_direction("KOR", result, now_kst=now_kst)
    return result


def _market_regime_usa_flash_crash_snapshot(now_kst=None):
    """Build bidirectional USA risk from completed SOXX and QQQ 1m candles."""
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    session = get_usa_session(now_kst)

    def _empty_result(reason, soxx=None, qqq=None):
        return {
            "ready": False,
            "profile": "USA",
            "symbol": "SOXX",
            "warning": False,
            "warning_down": False,
            "warning_up": False,
            "confirmed": False,
            "confirmed_down": False,
            "confirmed_up": False,
            "emergency": False,
            "emergency_down": False,
            "emergency_up": False,
            "recovered": False,
            "recovered_down": False,
            "recovered_up": False,
            "direction": "",
            "reason": reason,
            "reason_down": reason,
            "reason_up": reason,
            "session": session,
            "soxx": soxx if isinstance(soxx, dict) else {},
            "qqq": qqq if isinstance(qqq, dict) else {},
        }

    if session not in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        return _empty_result(f"미국장 활성 세션 아님({session})")

    bar_reader = globals().get("_symbol_market_db_get_bars")
    evaluator = globals().get("evaluate_kor_flash_crash")
    if not callable(bar_reader) or not callable(evaluator):
        return _empty_result("KIS 1분봉 DB 또는 급변 감지기 미설치")

    def _read_risk(symbol):
        try:
            bars = bar_reader(
                symbol, 1, max_bars=240,
                now_ts=now_ts, cycle_key=None,
            )
        except Exception as exc:
            return {
                "ready": False,
                "warning": False,
                "confirmed": False,
                "recovered": False,
                "reason": f"{symbol} 1분봉 DB 오류: {type(exc).__name__}",
                "symbol": symbol,
                "session": session,
            }
        if not isinstance(bars, list) or len(bars) < 20:
            return {
                "ready": False,
                "warning": False,
                "confirmed": False,
                "recovered": False,
                "reason": (
                    f"{symbol} 완료 1분봉 부족"
                    f"({len(bars) if isinstance(bars, list) else 0}/20)"
                ),
                "symbol": symbol,
                "session": session,
            }
        try:
            latest_stamp = float(bars[-1].get("timestamp") or 0)
        except (TypeError, ValueError, AttributeError):
            latest_stamp = 0.0
        # Market DB timestamps identify the start of each completed minute.
        age_sec = (
            max(0.0, now_ts - (latest_stamp + 60.0))
            if latest_stamp > 0 else 999999.0
        )
        if age_sec > 180.0:
            return {
                "ready": False,
                "warning": False,
                "confirmed": False,
                "recovered": False,
                "reason": f"{symbol} 완료 1분봉 오래됨({age_sec:.0f}s)",
                "age_sec": age_sec,
                "symbol": symbol,
                "session": session,
            }
        try:
            risk = evaluator(bars, profile="USA")
            risk = dict(risk) if isinstance(risk, dict) else {}
        except Exception as exc:
            return {
                "ready": False,
                "warning": False,
                "confirmed": False,
                "recovered": False,
                "reason": f"{symbol} 급변 감지 계산 오류: {type(exc).__name__}",
                "symbol": symbol,
                "session": session,
            }
        risk["age_sec"] = age_sec
        risk["symbol"] = symbol
        risk["session"] = session
        return risk

    soxx = _read_risk("SOXX")
    qqq = _read_risk("QQQ")
    if not bool(soxx.get("ready")):
        return _empty_result(
            str(soxx.get("reason") or "SOXX 완료 1분봉 대기"),
            soxx=soxx,
            qqq=qqq,
        )

    # SOXX remains the primary trigger. QQQ may confirm only an emergency
    # move in the same direction while SOXX is already warning that way.
    qqq_confirms_down = bool(
        qqq.get("ready")
        and qqq.get("emergency_down")
        and soxx.get("warning_down")
    )
    qqq_confirms_up = bool(
        qqq.get("ready")
        and qqq.get("emergency_up")
        and soxx.get("warning_up")
    )

    confirmed_down = bool(soxx.get("confirmed_down") or qqq_confirms_down)
    confirmed_up = bool(soxx.get("confirmed_up") or qqq_confirms_up)

    if confirmed_down and not confirmed_up:
        direction = "DOWN"
    elif confirmed_up and not confirmed_down:
        direction = "UP"
    else:
        direction = str(soxx.get("direction") or "").upper()
        if direction not in ("DOWN", "UP"):
            direction = ""

    reason_down = str(
        soxx.get("reason_down") or soxx.get("reason") or "SOXX 하락 확정 조건 미충족"
    )
    reason_up = str(
        soxx.get("reason_up") or soxx.get("reason") or "SOXX 상승 확정 조건 미충족"
    )
    if qqq_confirms_down:
        reason_down += f" / QQQ 교차확인: {qqq.get('reason_down') or qqq.get('reason') or '급격한 하락'}"
    if qqq_confirms_up:
        reason_up += f" / QQQ 교차확인: {qqq.get('reason_up') or qqq.get('reason') or '급격한 상승'}"

    if direction == "DOWN":
        reason = reason_down
    elif direction == "UP":
        reason = reason_up
    else:
        reason = str(soxx.get("reason") or "SOXX 급변 확정 조건 미충족")

    warning_down = bool(soxx.get("warning_down"))
    warning_up = bool(soxx.get("warning_up"))
    emergency_down = bool(soxx.get("emergency_down") or qqq_confirms_down)
    emergency_up = bool(soxx.get("emergency_up") or qqq_confirms_up)
    recovered_down = bool(soxx.get("recovered_down"))
    recovered_up = bool(soxx.get("recovered_up"))

    return {
        "ready": True,
        "profile": "USA",
        "symbol": "SOXX",
        "price": soxx.get("price"),
        "timestamp": soxx.get("timestamp"),
        "source_key": str(soxx.get("source_key") or ""),
        "change_1m_pct": soxx.get("change_1m_pct"),
        "change_3m_pct": soxx.get("change_3m_pct"),
        "change_5m_pct": soxx.get("change_5m_pct"),
        "drawdown_15m_pct": soxx.get("drawdown_15m_pct"),
        "runup_15m_pct": soxx.get("runup_15m_pct"),
        "volume_ratio": soxx.get("volume_ratio"),
        "warning": bool(warning_down or warning_up),
        "warning_down": warning_down,
        "warning_up": warning_up,
        "confirmed": bool(confirmed_down or confirmed_up),
        "confirmed_down": confirmed_down,
        "confirmed_up": confirmed_up,
        "emergency": bool(emergency_down or emergency_up),
        "emergency_down": emergency_down,
        "emergency_up": emergency_up,
        "recovered": bool(recovered_down or recovered_up),
        "recovered_down": recovered_down,
        "recovered_up": recovered_up,
        "direction": direction,
        "reason": reason,
        "reason_down": reason_down,
        "reason_up": reason_up,
        "session": session,
        "soxx": soxx,
        "qqq": qqq,
    }


def _market_regime_apply_usa_flash_crash(result, now_kst=None):
    """Maintain USA flash risk as a warning-only latch, separate from official direction."""
    now_kst = _as_kst_datetime(now_kst)
    risk = result.get("flash_crash") if isinstance(result, dict) else {}
    risk = risk if isinstance(risk, dict) else {}
    _ny_now, _ny_clock, market_date = _market_regime_local_clock("USA", now_kst)
    market_state = _market_regime_market_state("USA", market_date)
    if market_state is None:
        return False

    active = bool(market_state.get("usa_flash_crash_active"))
    active_direction = str(
        market_state.get("usa_flash_crash_direction") or ""
    ).upper()
    confirmed_down = bool(risk.get("ready") and risk.get("confirmed_down"))
    confirmed_up = bool(risk.get("ready") and risk.get("confirmed_up"))
    new_direction = str(risk.get("direction") or "").upper()
    if confirmed_down and not confirmed_up:
        new_direction = "DOWN"
    elif confirmed_up and not confirmed_down:
        new_direction = "UP"
    elif confirmed_down and confirmed_up and new_direction not in ("DOWN", "UP"):
        new_direction = (
            "UP" if _safe_float(risk.get("change_3m_pct"), 0.0) > 0 else "DOWN"
        )
    if new_direction not in ("DOWN", "UP"):
        new_direction = ""

    newly_confirmed = bool(
        new_direction and (not active or new_direction != active_direction)
    )
    if newly_confirmed:
        active = True
        active_direction = new_direction
        market_state["usa_flash_crash_active"] = True
        market_state["usa_flash_crash_direction"] = active_direction
        market_state["usa_flash_crash_started_at"] = now_kst.timestamp()
        market_state["usa_flash_crash_last_source_key"] = str(
            risk.get("source_key") or risk.get("timestamp") or "CONFIRMED"
        )
        market_state["usa_flash_crash_reason"] = str(
            risk.get("reason_up" if active_direction == "UP" else "reason_down")
            or risk.get("reason") or "SOXX 급변"
        )
        market_state["usa_flash_crash_cooldown_until"] = 0.0
        # Do not touch candidate_direction/count, pending flips, or official
        # last_direction. Those belong exclusively to the Decision Engine.
        _market_regime_state_save()

    if not active:
        return False

    recovered = bool(
        risk.get("ready")
        and risk.get("recovered_up" if active_direction == "UP" else "recovered_down")
    )
    if recovered and not newly_confirmed:
        market_state["usa_flash_crash_active"] = False
        market_state["usa_flash_crash_direction"] = ""
        market_state["usa_flash_crash_reason"] = ""
        market_state["usa_flash_crash_cooldown_until"] = now_kst.timestamp() + 180.0
        _market_regime_state_save()
        log_to_file(
            "🟡 [USA FLASH WARNING RECOVERY] 급변 경고 해제 "
            "— 기존 보유 방향 유지, 공식 Decision Engine으로 복귀; 신규 매수 3분 대기"
        )
        return False

    if newly_confirmed:
        movement = "급등" if active_direction == "UP" else "급락"
        official_direction = str(
            result.get("direction") or "NEUTRAL"
        ).upper().strip()
        composite_reference = (
            result.get("composite_reference")
            if isinstance(result.get("composite_reference"), dict) else {}
        )
        official_score = _safe_float(composite_reference.get("score"), None)
        official_score_text = (
            f"{official_score:+.2f}/100"
            if official_score is not None else "산출 불가"
        )
        direction_light = {
            "BULLISH": "🟢",
            "BEARISH": "🔴",
            "NEUTRAL": "🟡",
        }.get(official_direction, "⚪")
        reason = str(
            risk.get("reason_up" if active_direction == "UP" else "reason_down")
            or risk.get("reason") or "SOXX 급변 확정"
        )
        soxl_quote = _market_regime_usa_soxl_reference_quote()
        soxl_quote_text = _market_regime_usa_soxl_quote_text(soxl_quote)
        message = "\n".join([
            f"⚠️ [USA] [FLASH WARNING] SOXX {movement} 위험 확정",
            f"• 단기 위험 방향: {active_direction} | SOXL 현재가: {soxl_quote_text}",
            f"• 급변 감지 변화(SOXX): 1분 {_safe_float(risk.get('change_1m_pct'), 0.0):+.2f}% "
            f"| 3분 {_safe_float(risk.get('change_3m_pct'), 0.0):+.2f}% "
            f"| 5분 {_safe_float(risk.get('change_5m_pct'), 0.0):+.2f}%",
            f"• 공식 방향(SOXL 역피봇): {direction_light} {official_direction}",
            f"• 6개 ETF 참고 점수: {official_score_text} (방향·주문 판정에 미반영)",
            f"• 감지 근거: {reason}",
            "• 처리: 급변 경고 전용 — 공식 방향과 2회 확인 카운터를 변경하지 않습니다.",
            "• 주문: Flash 신호로 SOXL/SOXS 자동 전환·청산·매수를 실행하지 않습니다.",
            "• 안전조치: 급변 경고 활성 및 회복 후 3분 동안 신규 매수를 차단합니다.",
        ])
        try:
            sent = bool(
                send_telegram_message(message, apply_direction_light=False)
            )
        except Exception as exc:
            sent = False
            log_event_keepalive(
                "USA_FLASH_WARNING_TELEGRAM_ERROR",
                f"⚠️ [USA FLASH WARNING] Telegram 전송 오류 "
                f"| {type(exc).__name__}: {str(exc)[:120]}",
                interval_sec=60,
            )
        log_to_file(
            f"⚠️ [USA FLASH WARNING] {active_direction} | "
            f"official={official_direction} | score={official_score_text} "
            f"| telegram_sent={sent} "
            f"| source={market_state.get('usa_flash_crash_last_source_key') or '-'}"
        )
    return True






def _market_regime_notify_usa_rapid_move(rapid_move, now_kst=None):
    """Notify once per rapid-move episode and describe its official Vertex/order effect."""
    rapid_move = rapid_move if isinstance(rapid_move, dict) else {}
    if not bool(rapid_move.get("ready")):
        return False

    _local_now, _local_clock, session_date = _market_regime_local_clock(
        "USA", _as_kst_datetime(now_kst)
    )
    market_state = _market_regime_market_state("USA", session_date)
    if not isinstance(market_state, dict):
        return False

    category = str(rapid_move.get("category") or "").upper().strip()
    active_direction = str(
        market_state.get("usa_rapid_move_active_direction") or ""
    ).upper().strip()
    if category == "NORMAL":
        if active_direction:
            market_state["usa_rapid_move_active_direction"] = ""
            market_state["usa_rapid_move_active_source_key"] = str(
                rapid_move.get("source_key") or ""
            )
            _market_regime_state_save()
        return False

    if category not in {"RAPID_DOWN", "RAPID_UP"}:
        return False
    direction = str(rapid_move.get("direction") or "").upper().strip()
    if direction not in {"BULLISH", "BEARISH"}:
        return False
    source_key = str(rapid_move.get("source_key") or "").strip()
    if not source_key:
        return False

    # Rapid-move Telegram output is a confirmed signal notice only when the
    # corresponding side engine is enabled and the coordinator accepted it.
    live_config = globals().get("LIVE_CONFIG")
    if not isinstance(live_config, dict):
        live_config = {}
    enable_key = (
        "USA_VERTEX_BULLISH_ENABLED" if direction == "BULLISH"
        else "USA_VERTEX_BEARISH_ENABLED"
    )
    raw_enabled = live_config.get(enable_key, True)
    enabled = (
        str(raw_enabled).strip().upper() in {"TRUE", "1", "Y", "YES", "ON"}
        if isinstance(raw_enabled, str) else bool(raw_enabled)
    )
    coordinator = market_state.get("usa_vertex_coordinator_state")
    coordinator = coordinator if isinstance(coordinator, dict) else {}
    expected_signal_key = f"{direction}:RAPID:{source_key}"
    if (
        not enabled
        or str(coordinator.get("last_emitted_direction") or "").upper() != direction
        or str(coordinator.get("last_signal_key") or "") != expected_signal_key
        or active_direction == direction
    ):
        return False
    next_allowed_direction = str(
        coordinator.get("next_allowed_direction")
        or ("BEARISH" if direction == "BULLISH" else "BULLISH")
    ).upper().strip()

    movement = "급락" if direction == "BEARISH" else "급등"
    light = "🔴" if direction == "BEARISH" else "🟢"
    horizon = int(_safe_float(rapid_move.get("horizon_minutes"), 0.0))
    threshold = _safe_float(rapid_move.get("threshold_pct"), 0.0)
    move_pct = _safe_float(rapid_move.get("move_pct"), 0.0)
    price = _safe_float(rapid_move.get("price"), None)
    price_text = "$" + f"{price:,.2f}" if price is not None and price > 0 else "N/A"
    message = "\n".join([
        f"🚨 [USA] {light} [RAPID MOVE] SOXL {movement} 감지",
        f"• SOXL 현재가: {price_text}",
        f"• 감지 구간: {horizon}분 변화 {move_pct:+.2f}% (기준 ±{threshold:.2f}%)",
        f"• 완료봉 변화: 1분 {_safe_float(rapid_move.get('change_1m_pct'), 0.0):+.2f}% "
        f"| 2분 {_safe_float(rapid_move.get('change_2m_pct'), 0.0):+.2f}% "
        f"| 3분 {_safe_float(rapid_move.get('change_3m_pct'), 0.0):+.2f}%",
        "• 판정 기준: 1분 ±1.00% / 2분 ±1.25% / 3분 ±1.50% (3분까지만)",
        "• 처리: 해당 방향 전용 엔진의 급변 신호를 중간 제어 장치가 순서에 맞게 채택했습니다.",
        f"• 중간 제어장치: {USA_VERTEX_COORDINATOR_ID} | 다음 허용 신호: {next_allowed_direction}",
        "• 반대 방향 엔진은 이 급변으로 신호를 만들지 않으며, 다음 신호는 반대 엔진만 허용됩니다.",
        "• USA /auto on: 보유 ETF 청산 후 실제 양쪽 잔고 0주 확인 시 CASH_WAIT, 이후 독립 신규 신호만 진입 검사합니다.",
        "• /auto off: 신호·알림 기록만 수행하며 실제 주문은 하지 않습니다. 기존 세션·잔고·미체결·위험 보호는 유지합니다.",
    ])
    sender = globals().get("send_telegram_message")
    if not callable(sender):
        return False
    try:
        sent = bool(sender(message, apply_direction_light=False))
    except Exception as exc:
        sent = False
        logger = globals().get("log_event_keepalive")
        if callable(logger):
            logger(
                "USA_RAPID_MOVE_TELEGRAM_ERROR",
                f"⚠️ [USA RAPID MOVE] Telegram 전송 오류 "
                f"| {type(exc).__name__}: {str(exc)[:120]}",
                interval_sec=60,
            )
    if not sent:
        return False

    market_state["usa_rapid_move_active_direction"] = direction
    market_state["usa_rapid_move_active_source_key"] = source_key
    _market_regime_state_save()
    logger = globals().get("log_to_file")
    if callable(logger):
        logger(
            f"🚨 [USA RAPID MOVE] {direction} | SOXL | "
            f"horizon={horizon}m | move={move_pct:+.2f}% | "
            f"threshold=±{threshold:.2f}% | source={source_key} | "
            "accepted by the independent side engine and alternation coordinator; AUTO/order gates remain enforced"
        )
    return True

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



def _market_regime_usa_str_event_diagnostic(pending_event, observation):
    """Return the pending event reason or the observation reason during WAIT."""
    event = pending_event if isinstance(pending_event, dict) else {}
    observed = observation if isinstance(observation, dict) else {}
    return str(event.get("reason") or observed.get("reason") or "")

def _market_regime_usa_str_make_trade_signal(
    event, source_key, latest_price=None, wait_reason="",
    probability_result=None, probability_gate=None,
):
    """Translate one STR event and its SOXL-only PROB gate into the trade contract."""
    if not isinstance(event, dict):
        reason = str(wait_reason or "STR V1.1 신규 방향 신호 대기")
        return make_strategy_signal(
            market="USA",
            strategy_id=USA_STEADY_TREND_REVERSAL_V1_ID,
            source_key=source_key,
            status="WAIT",
            reason=reason,
            evidence={
                "summary": reason,
                "observations": [{"symbol": "SOXL", "structure": "STR_V1_1_WAIT", "price": latest_price}],
                "confirmation": "완료 1분봉·완료 5분봉만 사용",
            },
        )

    direction = str(event.get("direction") or "").upper().strip()
    ticker = str(event.get("entry_ticker") or "").upper().strip()
    expected_ticker = "SOXL" if direction == "BULLISH" else "SOXS" if direction == "BEARISH" else ""
    if direction not in {"BULLISH", "BEARISH"} or ticker != expected_ticker:
        reason = "STR V1.1 방향·주문 종목 불일치 — fail-closed"
        return make_strategy_signal(
            market="USA",
            strategy_id=USA_STEADY_TREND_REVERSAL_V1_ID,
            source_key=source_key,
            status="WAIT",
            reason=reason,
            evidence={"summary": reason, "observations": [], "confirmation": "ticker validation failed"},
        )

    signal_key = str(event.get("signal_key") or "").strip()
    reason = str(event.get("reason") or "STR V1.1 방향 전환 확인")
    previous_direction = str(event.get("previous_direction") or "WAIT").upper().strip()
    exit_by_direction = {
        "BULLISH": {
            "triggered": direction == "BEARISH",
            "signal_direction": direction if direction == "BEARISH" else "",
            "signal_key": signal_key,
            "reason_code": "STR_FAILED_REBOUND" if direction == "BEARISH" else "",
            "reason": reason if direction == "BEARISH" else "",
        },
        "BEARISH": {
            "triggered": direction == "BULLISH",
            "signal_direction": direction if direction == "BULLISH" else "",
            "signal_key": signal_key,
            "reason_code": "STR_PULLBACK_BREAKOUT" if direction == "BULLISH" else "",
            "reason": reason if direction == "BULLISH" else "",
        },
    }
    reference = event.get("reference_candle")
    rebound = event.get("rebound_candle")
    observation = {
        "symbol": "SOXL",
        "structure": str(event.get("event_type") or "STR_SIGNAL"),
        "price": latest_price,
        "currency": "$",
    }
    if isinstance(reference, dict):
        observation["levels"] = {"reference_high": _safe_float(reference.get("high"), None)}
    if isinstance(rebound, dict):
        observation.setdefault("levels", {})["rebound_high"] = _safe_float(rebound.get("high"), None)

    return make_strategy_signal(
        market="USA",
        strategy_id=USA_STEADY_TREND_REVERSAL_V1_ID,
        source_key=source_key,
        status="READY",
        entry={
            "direction": direction,
            "ticker": ticker,
            "signal_key": signal_key,
            "reason_code": str(event.get("event_type") or "STR_DIRECTION_CHANGE"),
            "reason": reason,
        },
        exit_by_direction=exit_by_direction,
        reason=reason,
        evidence={
            "summary": f"STR V1.1 {previous_direction} → {direction} | {event.get('event_type') or 'CONFIRMED'}",
            "observations": [observation],
            "confirmation": (
                "완료 5분봉 추세 필터 + 완료 1분봉 눌림/돌파 또는 실패 반등 확인; "
                "PROB는 신규 진입만 제한하고 반대 구조 청산에는 적용하지 않음"
            ),
            "probability": dict(probability_result) if isinstance(probability_result, dict) else {},
            "probability_gate": dict(probability_gate) if isinstance(probability_gate, dict) else {
                "allowed": False, "status": "DATA_WAIT",
                "reason": "PROB 확률 데이터 없음 — 신규 진입 차단",
            },
        },
    )


def _market_regime_usa_str_probability_snapshot(now_ts=None, bar_reader=None):
    """Return cached SOXL-only PROB estimates from completed minute bars."""
    try:
        reader = bar_reader if callable(bar_reader) else globals().get(
            "_symbol_market_db_get_bars"
        )
        if not callable(reader):
            raise RuntimeError("SOXL SQLite minute-bar reader unavailable")
        current_ts = _safe_float(now_ts, time.time())
        rows = reader(
            "SOXL", 1, max_bars=6000, now_ts=current_ts, cycle_key=None
        )
        selected = {}
        for row in list(rows or []):
            if not isinstance(row, dict):
                continue
            stamp = _safe_float(row.get("timestamp"), 0.0)
            close = _safe_float(row.get("close"), 0.0)
            if stamp <= 0.0 or stamp + 60.0 > current_ts or close <= 0.0:
                continue
            selected[int(stamp)] = dict(row)
        bars = [selected[key] for key in sorted(selected)]
        latest_timestamp = (
            _safe_float(bars[-1].get("timestamp"), 0.0) if bars else 0.0
        )
        signature = (
            int(latest_timestamp),
            len(bars),
            int(_safe_float(bars[0].get("timestamp"), 0.0)) if bars else 0,
        )
        cache = globals().get("USA_STR_PROBABILITY_CACHE")
        if (
            isinstance(cache, dict)
            and tuple(cache.get("signature") or ()) == signature
            and isinstance(cache.get("result"), dict)
        ):
            return dict(cache["result"])
        from str_probability_engine import evaluate_str_probabilities
        result = evaluate_str_probabilities(bars)
        result["source"] = "SOXL_KIS_COMPLETED_1M_ONLY"
        result["bar_count"] = len(bars)
        if isinstance(cache, dict):
            cache.clear()
            cache.update({
                "signature": signature,
                "result": dict(result),
            })
        return result
    except Exception as exc:
        logger = globals().get("log_event_keepalive")
        if callable(logger):
            logger(
                "USA_STR_PROBABILITY_ERROR",
                f"⚠️ [USA STR+PROB] 계산 실패 | {type(exc).__name__}: {str(exc)[:160]}",
                interval_sec=180,
            )
        return {
            "engine": "STR_PROBABILITY_V1",
            "status": "DATA_WAIT",
            "reason": f"PROB 계산 오류({type(exc).__name__})",
            "probabilities": {},
            "horizons": {},
        }


def _market_regime_usa_steady_trend_reversal_snapshot(
    snapshot, now_kst=None, allow_trade_signals=True
):
    """Always observe STR V1.1; only queue executable events while AUTO is ON."""
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    session = get_usa_session(now_kst)
    _local_now, _local_clock, session_date = _market_regime_local_clock("USA", now_kst)
    market_state = _market_regime_market_state("USA", session_date)
    if not isinstance(market_state, dict):
        return {
            "ready": False, "market_direction": "WAIT", "observed_direction": "WAIT",
            "data_status": "DATA_WAIT", "status": "DATA_WAIT",
            "reason": "STR 상태 파일 확인 불가 — 신규 방향/주문 판정 보류",
            "source_key": "", "trade_signal": None, "evaluated": False, "duplicate_bar": False,
        }

    process_start_ts = _safe_float(globals().get("USA_STR_PROCESS_START_TS"), 0.0)
    fresh_bar_start = float((int(process_start_ts // 60) + 1) * 60) if process_start_ts > 0 else 0.0
    saved_process_start = _safe_float(market_state.get("usa_str_process_start_timestamp"), 0.0)
    process_restarted = bool(
        process_start_ts > 0.0 and
        (saved_process_start <= 0.0 or abs(saved_process_start - process_start_ts) >= 0.5)
    )
    if process_restarted:
        # Never replay an old STR event after a process restart.
        market_state.pop("usa_steady_trend_reversal_v1_state", None)
        market_state.pop("usa_str_pending_events", None)
        market_state["usa_str_process_start_timestamp"] = process_start_ts
        market_state["usa_str_fresh_bar_start_timestamp"] = fresh_bar_start
        market_state["last_usa_str_snapshot_log_key"] = ""
        _market_regime_state_save()
    else:
        fresh_bar_start = _safe_float(
            market_state.get("usa_str_fresh_bar_start_timestamp"), fresh_bar_start
        )

    try:
        from market_regime_strategy import usa_market_cycle_key
        cycle_key = usa_market_cycle_key(now_ts) or None
    except Exception:
        cycle_key = None

    def _wait(reason, *, source_key="", count=0, age=None, state_direction="WAIT"):
        trade_signal = _market_regime_usa_str_make_trade_signal(
            None, source_key, wait_reason=reason
        )
        return {
            "ready": False,
            "market_direction": "WAIT",
            "observed_direction": state_direction if state_direction in {"BULLISH", "BEARISH"} else "WAIT",
            "last_confirmed_direction": state_direction if state_direction in {"BULLISH", "BEARISH"} else "WAIT",
            "data_status": "DATA_WAIT",
            "status": "DATA_WAIT",
            "reason": str(reason),
            "source_key": source_key,
            "session": session,
            "cycle_key": str(cycle_key or ""),
            "soxl_completed_1m_count": count,
            "soxl_completed_1m_age_sec": age,
            "trade_signal": trade_signal,
            "vertex": {"new_vertex": False, "direction_changed": False, "entry_direction": ""},
            "evaluated": False,
            "duplicate_bar": False,
        }

    previous_state = market_state.get("usa_steady_trend_reversal_v1_state")
    if (
        not isinstance(previous_state, dict)
        or str(previous_state.get("cycle_key") or "") != str(cycle_key or "")
    ):
        previous_state = {}
        market_state.pop("usa_str_pending_events", None)
    previous_direction = str(previous_state.get("direction") or "WAIT").upper().strip()
    if previous_direction not in {"BULLISH", "BEARISH"}:
        previous_direction = "WAIT"

    if session not in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        return _wait(f"미국장 STR 감시 가능 세션 아님({session})", state_direction=previous_direction)
    if not cycle_key:
        return _wait("미국 거래 사이클 키 확인 불가 — 이전 날짜 분봉 재사용 차단", state_direction=previous_direction)

    bar_reader = globals().get("_symbol_market_db_get_bars")
    if not callable(bar_reader):
        return _wait("SOXL KIS SQLite 1분봉 조회기 미설치", state_direction=previous_direction)
    try:
        raw_bars = bar_reader("SOXL", 1, max_bars=1600, now_ts=now_ts, cycle_key=cycle_key)
    except Exception as exc:
        return _wait(f"SOXL KIS 완료 1분봉 조회 오류({type(exc).__name__})", state_direction=previous_direction)

    fresh_bars = []
    for row in list(raw_bars or []):
        if not isinstance(row, dict):
            continue
        stamp = _safe_float(row.get("timestamp"), 0.0)
        close = _safe_float(row.get("close"), 0.0)
        # Use completed bars from the current market cycle for 5m EMA/efficiency warm-up.
        # STR bootstrap only advances the watermark and never replays their old signals.
        if stamp <= 0.0 or stamp + 60.0 > now_ts or close <= 0.0:
            continue
        fresh_bars.append(dict(row))
    fresh_bars.sort(key=lambda item: _safe_float(item.get("timestamp"), 0.0))
    by_timestamp = {int(_safe_float(item.get("timestamp"), 0.0)): item for item in fresh_bars}
    bars_1m = [by_timestamp[key] for key in sorted(by_timestamp)][-1600:]
    latest = bars_1m[-1] if bars_1m else {}
    latest_timestamp = _safe_float(latest.get("timestamp"), 0.0)
    age = max(0.0, now_ts - (latest_timestamp + 60.0)) if latest_timestamp > 0 else 999999.0
    max_age = _safe_float(globals().get("USA_STR_SOXL_MAX_BAR_AGE_SEC"), 180.0)
    if not bars_1m:
        return _wait("재시작 이후 SOXL 완료 1분봉 대기", state_direction=previous_direction)
    if age > max_age:
        return _wait(
            f"SOXL 완료 1분봉 지연({age:.0f}s)",
            count=len(bars_1m), age=round(age, 1), state_direction=previous_direction,
        )

    source_key = f"SOXL:1m:{int(latest_timestamp)}"
    quote = snapshot.get("SOXL") if isinstance(snapshot, dict) else {}
    quote = quote if isinstance(quote, dict) else {}
    price = _safe_float(quote.get("last"), 0.0) or _safe_float(latest.get("close"), 0.0)
    if price <= 0:
        return _wait("SOXL 현재가 조회 불가", source_key=source_key, count=len(bars_1m), age=round(age, 1), state_direction=previous_direction)

    # PROB is trained from completed SOXL minutes only. It has no SOXX or
    # sub-minute lead/latency input and is cached until the next completed bar.
    probability_result = _market_regime_usa_str_probability_snapshot(
        now_ts=now_ts, bar_reader=bar_reader
    )

    observation = analyze_steady_trend_reversal_v1(
        bars_1m,
        state=previous_state,
        source_key=source_key,
        bootstrap=bool(not previous_state.get("initialized")),
    )
    next_state = observation.get("state")
    previous_watermark = _safe_float(previous_state.get("last_processed_timestamp"), 0.0)
    if isinstance(next_state, dict):
        next_state = dict(next_state)
        next_state["cycle_key"] = str(cycle_key)
        next_state["process_start_timestamp"] = process_start_ts
        market_state["usa_steady_trend_reversal_v1_state"] = next_state

    pending_events = market_state.get("usa_str_pending_events")
    pending_events = [dict(item) for item in pending_events if isinstance(item, dict)] if isinstance(pending_events, list) else []
    pending_keys = {str(item.get("signal_key") or "") for item in pending_events}
    new_events = [item for item in (observation.get("events") or []) if isinstance(item, dict)]
    if not new_events and isinstance(observation.get("event"), dict):
        new_events = [observation["event"]]
    if not allow_trade_signals:
        # Observer mode advances STR's model state but discards all actionable queues.
        pending_events = []
        market_state.pop("usa_str_pending_events", None)
    from str_probability_engine import evaluate_probability_gate
    for event in new_events:
        event_key = str(event.get("signal_key") or "").strip()
        event_direction = str(event.get("direction") or "").upper().strip()
        event_with_probability = dict(event)
        event_with_probability["probability"] = dict(probability_result)
        event_with_probability["probability_gate"] = evaluate_probability_gate(
            probability_result, event_direction
        )
        if allow_trade_signals and event_key and event_key not in pending_keys:
            pending_events.append(event_with_probability)
            pending_keys.add(event_key)
        if event_key and event_key != str(market_state.get("last_usa_str_snapshot_log_key") or ""):
            logger = globals().get("log_to_file")
            if callable(logger):
                prefix = (
                    "🧭 [USA] [STR V1.1] [ENTRY CANDIDATE] "
                    if allow_trade_signals else
                    "👁️ [USA] [STR V1.1] [ENTRY CANDIDATE — AUTO OFF] "
                )
                event_gate = event_with_probability.get("probability_gate") or {}
                logger(
                    prefix
                    + f"candidate={event.get('direction')}:{event.get('entry_ticker')} | "
                    + f"type={event.get('event_type')} | "
                    + f"PROB={event_gate.get('status', 'DATA_WAIT')} "
                    + f"| final signal is resolved after PROB/risk gates | "
                    + f"{event.get('reason')}"
                )
            market_state["last_usa_str_snapshot_log_key"] = event_key

    pending_events = pending_events[-50:] if allow_trade_signals else []
    if allow_trade_signals:
        market_state["usa_str_pending_events"] = pending_events
    if (
        _safe_float((next_state or {}).get("last_processed_timestamp"), 0.0) > previous_watermark
        or new_events or not allow_trade_signals
    ):
        _market_regime_state_save()

    observed_direction = str(observation.get("direction") or "WAIT").upper().strip()
    if observed_direction not in {"BULLISH", "BEARISH"}:
        observed_direction = "WAIT"
    pending_event = pending_events[0] if allow_trade_signals and pending_events else (new_events[0] if new_events else None)
    signal_direction = str(pending_event.get("direction") or "").upper().strip() if pending_event else ""
    previous_event_direction = str(pending_event.get("previous_direction") or "WAIT").upper().strip() if pending_event else ""
    from str_probability_engine import evaluate_probability_gate
    probability_gate = (
        evaluate_probability_gate(probability_result, signal_direction)
        if signal_direction in {"BULLISH", "BEARISH"}
        else {
            "allowed": False,
            "status": "WAIT",
            "direction": signal_direction,
            "reason": "STR 방향 진입 신호 대기",
        }
    )
    trade_signal = _market_regime_usa_str_make_trade_signal(
        pending_event,
        source_key,
        latest_price=_safe_float(latest.get("close"), price),
        wait_reason=str(observation.get("reason") or "STR V1.1 신규 신호 대기"),
        probability_result=probability_result,
        probability_gate=probability_gate,
    )
    entry_key = str((trade_signal.get("entry") or {}).get("signal_key") or "") if isinstance(trade_signal, dict) else ""
    entry_risk = (
        evaluate_usa_entry_risk(
            bars_1m, signal_direction, now_ts=now_ts
        )
        if signal_direction in {"BULLISH", "BEARISH"} else None
    )
    adapter_meta = {
        "new_vertex": bool(pending_event),
        "bootstrap": False,
        "direction_changed": bool(pending_event and previous_event_direction != signal_direction),
        "previous_direction": previous_event_direction,
        "entry_direction": signal_direction,
        "direction": signal_direction or observed_direction,
        "pivot_key": entry_key,
        "event_type": str(pending_event.get("event_type") or "") if pending_event else "",
        "trigger_type": str(pending_event.get("event_type") or "") if pending_event else "",
        "diagnostic": _market_regime_usa_str_event_diagnostic(pending_event, observation),
    }
    contract_entry = trade_signal.get("entry") if isinstance(trade_signal.get("entry"), dict) else {}
    contract_evidence = trade_signal.get("evidence") if isinstance(trade_signal.get("evidence"), dict) else {}
    contract_probability_gate = (
        contract_evidence.get("probability_gate")
        if isinstance(contract_evidence.get("probability_gate"), dict) else {}
    )
    final_signal_ready = bool(
        str(trade_signal.get("status") or "").upper() == "READY"
        and str(contract_entry.get("direction") or "").upper() in {"BULLISH", "BEARISH"}
        and bool(contract_probability_gate.get("allowed"))
        and isinstance(entry_risk, dict)
        and str(entry_risk.get("status") or "").upper() == "ALLOW"
        and bool(entry_risk.get("allowed"))
    )
    final_trade_signal = (
        str(contract_entry.get("direction") or "").upper()
        if final_signal_ready else "WAIT"
    )
    return {
        "ready": final_signal_ready,
        "market_direction": final_trade_signal,
        "final_trade_signal": final_trade_signal,
        "final_signal_ready": final_signal_ready,
        "observed_direction": observed_direction,
        "last_confirmed_direction": final_trade_signal,
        "entry_direction": signal_direction,
        "data_status": str(observation.get("status") or "WAIT").upper(),
        "status": "READY" if observed_direction in {"BULLISH", "BEARISH"} else str(observation.get("status") or "WAIT").upper(),
        "reason": str(pending_event.get("reason") if pending_event else observation.get("reason") or "STR V1.1 방향 대기"),
        "source_key": source_key,
        "session": session,
        "cycle_key": str(cycle_key),
        "soxl_age_sec": round(age, 1),
        "soxl_source_timestamp": latest_timestamp,
        "soxl_completed_bar_timestamp": latest_timestamp,
        "soxl_completed_bar_close": _safe_float(latest.get("close"), 0.0),
        "soxl_completed_1m_count": len(bars_1m),
        "soxl_completed_1m_age_sec": round(age, 1),
        "trade_signal": trade_signal,
        "entry_risk": entry_risk,
        "vertex": adapter_meta,
        "steady_trend_reversal_v1": {key: value for key, value in observation.items() if key != "state"},
        "probability": probability_result,
        "probability_gate": probability_gate,
        "evaluated": str(observation.get("status") or "").upper() != "DUPLICATE_BAR",
        "duplicate_bar": str(observation.get("status") or "").upper() == "DUPLICATE_BAR",
        "observation_only": not bool(allow_trade_signals),
        "observed_events": [dict(item) for item in new_events],
    }



def _market_regime_usa_rapid_move_snapshot(now_kst=None):
    """Classify only completed SOXL 1-minute bars for the independent RAPID strategy."""
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    session = get_usa_session(now_kst)
    if session not in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
        return {"ready": False, "confirmed": False, "category": "DATA_WAIT",
                "direction": "WAIT", "reason": f"RAPID 감시 가능 세션 아님({session})",
                "session": session, "cycle_key": "", "priority_hold": False}
    try:
        from market_regime_strategy import usa_market_cycle_key
        cycle_key = usa_market_cycle_key(now_ts) or None
    except Exception:
        cycle_key = None
    if not cycle_key:
        return {"ready": False, "confirmed": False, "category": "DATA_WAIT",
                "direction": "WAIT", "reason": "RAPID 거래 사이클 키 확인 불가",
                "session": session, "cycle_key": "", "priority_hold": False}
    reader = globals().get("_symbol_market_db_get_bars")
    if not callable(reader):
        return {"ready": False, "confirmed": False, "category": "DATA_WAIT",
                "direction": "WAIT", "reason": "RAPID SOXL KIS 1분봉 조회기 미설치",
                "session": session, "cycle_key": str(cycle_key), "priority_hold": False}
    try:
        raw = reader("SOXL", 1, max_bars=1600, now_ts=now_ts, cycle_key=cycle_key)
    except Exception as exc:
        return {"ready": False, "confirmed": False, "category": "DATA_WAIT",
                "direction": "WAIT", "reason": f"RAPID 분봉 조회 오류({type(exc).__name__})",
                "session": session, "cycle_key": str(cycle_key), "priority_hold": False}
    completed = []
    for row in list(raw or []):
        if not isinstance(row, dict):
            continue
        stamp = _safe_float(row.get("timestamp"), 0.0)
        close = _safe_float(row.get("close"), 0.0)
        if stamp > 0 and stamp + 60.0 <= now_ts and close > 0:
            completed.append(dict(row))
    completed.sort(key=lambda item: _safe_float(item.get("timestamp"), 0.0))
    by_ts = {int(_safe_float(item.get("timestamp"), 0.0)): item for item in completed}
    bars = [by_ts[key] for key in sorted(by_ts)][-1600:]
    result = dict(evaluate_usa_rapid_move(bars, now_ts=now_ts) or {})
    result.update({
        "session": session,
        "cycle_key": str(cycle_key),
        "completed_1m_count": len(bars),
        "latest_completed_1m_timestamp": _safe_float(bars[-1].get("timestamp"), 0.0) if bars else 0.0,
        "latest_completed_1m_close": _safe_float(bars[-1].get("close"), 0.0) if bars else 0.0,
        "entry_risk_by_direction": {
            "BULLISH": evaluate_usa_entry_risk(bars, "BULLISH", now_ts=now_ts),
            "BEARISH": evaluate_usa_entry_risk(bars, "BEARISH", now_ts=now_ts),
        },
    })
    result["priority_hold"] = str(result.get("category") or "").upper() in {
        "RAPID_DOWN", "RAPID_UP", "MIXED"
    }
    return result


def _market_regime_usa_rapid_move_strategy_signal(rapid_move, now_kst=None, allow_trade_signals=True):
    """Observe RAPID continuously; require one next completed bar before opposite-side entry."""
    rapid = dict(rapid_move) if isinstance(rapid_move, dict) else {}
    now_kst = _as_kst_datetime(now_kst)
    _local_now, _local_clock, session_date = _market_regime_local_clock("USA", now_kst)
    state = _market_regime_market_state("USA", session_date)
    if not isinstance(state, dict):
        return None

    process_start_ts = _safe_float(globals().get("USA_RAPID_PROCESS_START_TS"), 0.0)
    saved_process_start = _safe_float(state.get("usa_rapid_process_start_timestamp"), 0.0)
    process_restarted = bool(
        process_start_ts > 0.0
        and (saved_process_start <= 0.0 or abs(saved_process_start - process_start_ts) >= 0.5)
    )
    if process_restarted:
        # A restart must never turn a pre-restart reversal candidate into a delayed order.
        state.pop("usa_rapid_pending_events", None)
        state.pop("usa_rapid_reversal_candidate", None)
        state["usa_rapid_move_active_direction"] = ""
        state["usa_rapid_move_active_source_key"] = ""
        state["usa_rapid_process_start_timestamp"] = process_start_ts

    category = str(rapid.get("category") or "DATA_WAIT").upper().strip()
    cycle_key = str(rapid.get("cycle_key") or "").strip()
    saved_cycle = str(state.get("usa_rapid_cycle_key") or "").strip()
    if cycle_key and saved_cycle and cycle_key != saved_cycle:
        state.pop("usa_rapid_pending_events", None)
        state.pop("usa_rapid_reversal_candidate", None)
        state["usa_rapid_move_active_direction"] = ""
    if cycle_key:
        state["usa_rapid_cycle_key"] = cycle_key

    changed = bool(process_restarted or (cycle_key and cycle_key != saved_cycle))
    pending = state.get("usa_rapid_pending_events")
    pending = [dict(item) for item in pending if isinstance(item, dict)] if isinstance(pending, list) else []
    if not allow_trade_signals and (pending or state.get("usa_rapid_pending_events") is not None):
        # AUTO1 OFF cannot retain an executable order.
        pending = []
        state.pop("usa_rapid_pending_events", None)
        changed = True

    active = str(state.get("usa_rapid_move_active_direction") or "").upper()
    if active not in {"BULLISH", "BEARISH"}:
        active = ""
    new_event = None
    confirmed_candidate_event = None
    exit_only_candidate = None
    candidate = state.get("usa_rapid_reversal_candidate")
    if not isinstance(candidate, dict):
        candidate = None

    current_ts = _safe_float(
        rapid.get("latest_completed_1m_timestamp") or rapid.get("timestamp"), 0.0
    )
    current_close = _safe_float(
        rapid.get("latest_completed_1m_close") or rapid.get("price"), None
    )

    # If AUTO1 is switched OFF while a candidate is pending, irrevocably downgrade
    # that candidate to observation-only. Turning AUTO1 back ON cannot replay it.
    if candidate is not None and not allow_trade_signals and bool(candidate.get("trade_authorized")):
        candidate["trade_authorized"] = False
        state["usa_rapid_reversal_candidate"] = candidate
        changed = True

    candidate_resolved = False
    candidate_confirmed = False
    candidate_cancel_reason = ""
    if candidate is not None:
        candidate_ts = _safe_float(candidate.get("timestamp"), 0.0)
        candidate_close = _safe_float(candidate.get("close"), None)
        delta_sec = current_ts - candidate_ts if current_ts > 0.0 and candidate_ts > 0.0 else 0.0
        if delta_sec > 0.0:
            candidate_resolved = True
            if 0.0 < delta_sec <= 90.0 and current_close is not None and candidate_close is not None:
                candidate_direction = str(candidate.get("direction") or "").upper()
                continuation_pct = (
                    (current_close / candidate_close - 1.0) * 100.0
                    if candidate_close else 0.0
                )
                minimum_continuation_pct = max(
                    0.0,
                    _safe_float(
                        globals().get("USA_RAPID_REVERSAL_CONFIRM_MIN_PCT"), 0.10
                    ),
                )
                candidate_confirmed = (
                    continuation_pct <= -minimum_continuation_pct
                    if candidate_direction == "BEARISH"
                    else continuation_pct >= minimum_continuation_pct
                )
                if candidate_confirmed:
                    confirmed_candidate_event = dict(candidate)
                    confirmed_candidate_event.update({
                        "event_type": "RAPID_MOVE",
                        "reversal_confirmed": True,
                        "confirmation_timestamp": current_ts,
                        "confirmation_close": current_close,
                        "confirmation_change_pct": continuation_pct,
                        "confirmation_min_change_pct": minimum_continuation_pct,
                        "reason": (
                            f"{candidate.get('reason') or 'RAPID 반대 급변'} | "
                            f"다음 완료 1분봉 종가 {current_close:.4f}가 "
                            f"후보봉 종가 {candidate_close:.4f}보다 "
                            f"{'낮아' if candidate_direction == 'BEARISH' else '높아'} "
                            "반대 방향 지속 확인"
                        ),
                    })
                else:
                    candidate_cancel_reason = (
                        "다음 완료 1분봉 종가가 후보 방향으로 이어지지 않음"
                    )
            else:
                candidate_cancel_reason = (
                    f"다음 완료 1분봉 데이터 공백/시간 초과(delta={delta_sec:.0f}s)"
                )
            state.pop("usa_rapid_reversal_candidate", None)
            changed = True
        elif (
            candidate_ts > 0.0
            and now_kst.timestamp() - (candidate_ts + 60.0) > 180.0
        ):
            candidate_resolved = True
            candidate_cancel_reason = "반전 확인봉 지연 — 후보 만료"
            state.pop("usa_rapid_reversal_candidate", None)
            changed = True

    if candidate_resolved and candidate_confirmed and confirmed_candidate_event is not None:
        active = str(confirmed_candidate_event.get("direction") or "").upper()
        state["usa_rapid_move_active_direction"] = active
        state["usa_rapid_move_active_source_key"] = str(
            confirmed_candidate_event.get("source_key") or ""
        )
        candidate_authorized = bool(confirmed_candidate_event.get("trade_authorized"))
        if allow_trade_signals and candidate_authorized:
            signal_key = str(confirmed_candidate_event.get("signal_key") or "")
            if signal_key == str(state.get("last_usa_rapid_accepted_signal_key") or ""):
                confirmed_candidate_event = None
            elif signal_key and signal_key not in {
                str(item.get("signal_key") or "") for item in pending
            }:
                pending.append(dict(confirmed_candidate_event))
                state["last_usa_rapid_signal_key"] = signal_key
                state["usa_rapid_pending_events"] = pending[-50:]
        log_prefix = (
            "🚨 [USA] [RAPID MOVE] [REVERSAL CONFIRMED] "
            if allow_trade_signals and candidate_authorized
            else "👁️ [USA] [RAPID MOVE] [OBSERVATION ONLY — REVERSAL CONFIRMED] "
        )
        logger = globals().get("log_to_file")
        if confirmed_candidate_event is not None and callable(logger):
            logger(
                f"{log_prefix}{confirmed_candidate_event.get('direction')} | "
                f"candidate={confirmed_candidate_event.get('move_pct', 0.0):+.2f}% "
                f"| next_close={current_close:.4f} | {confirmed_candidate_event.get('reason')}"
            )
        changed = True
    elif candidate_resolved and candidate is not None:
        logger = globals().get("log_to_file")
        if callable(logger):
            logger(
                "⏸️ [USA] [RAPID MOVE] [REVERSAL CANCELLED] "
                f"{candidate.get('direction')} | {candidate_cancel_reason} "
                "| 기존 반대 ETF 매수는 취소하고 다음 급변 신호 대기"
            )
        changed = True
        if category == "NORMAL":
            active = ""
            state["usa_rapid_move_active_direction"] = ""

    # Start a new event only when no prior reversal candidate was resolved on this bar.
    if (
        not candidate_resolved
        and candidate is None
        and category in {"RAPID_UP", "RAPID_DOWN"}
        and bool(rapid.get("confirmed"))
    ):
        direction = str(rapid.get("direction") or "").upper()
        if direction in {"BULLISH", "BEARISH"} and direction != active:
            stamp = _safe_float(rapid.get("timestamp") or rapid.get("latest_completed_1m_timestamp"), 0.0)
            key = f"{USA_RAPID_MOVE_V1_ID}:{int(stamp)}:{direction}"
            previous = active
            if previous not in {"BULLISH", "BEARISH"}:
                previous = str(
                    state.get("last_trade_direction")
                    or state.get("last_confirmed_direction")
                    or "WAIT"
                ).upper()
            if previous not in {"BULLISH", "BEARISH"}:
                previous = "WAIT"
            ticker = "SOXL" if direction == "BULLISH" else "SOXS"
            event = {
                "direction": direction,
                "previous_direction": previous,
                "signal_key": key,
                "timestamp": stamp,
                "source_key": str(rapid.get("source_key") or ""),
                "entry_ticker": ticker,
                "event_type": "RAPID_MOVE",
                "reason": str(rapid.get("reason") or "SOXL 급등락 신호 확정"),
                "horizon_minutes": int(_safe_float(rapid.get("horizon_minutes"), 0.0)),
                "threshold_pct": _safe_float(rapid.get("threshold_pct"), 0.0),
                "move_pct": _safe_float(rapid.get("move_pct"), 0.0),
                "close": current_close,
            }
            state["usa_rapid_move_active_direction"] = direction
            state["usa_rapid_move_active_source_key"] = str(rapid.get("source_key") or "")
            state["last_usa_rapid_observed_signal_key"] = key
            active = direction
            changed = True

            candidate = dict(event)
            candidate.update({
                "event_type": "RAPID_REVERSAL_CANDIDATE",
                "trade_authorized": bool(allow_trade_signals),
                "started_at": now_kst.isoformat(timespec="seconds"),
            })
            state["usa_rapid_reversal_candidate"] = candidate
            if previous in {"BULLISH", "BEARISH"} and previous != direction:
                # On a true reversal, request the held-side SELL first. The opposite
                # BUY remains blocked until the next completed 1m close follows through.
                pending = []
                state.pop("usa_rapid_pending_events", None)
                exit_only_candidate = dict(candidate)
                log_prefix = (
                    "🚨 [USA] [RAPID MOVE] [REVERSAL CANDIDATE] "
                    if allow_trade_signals
                    else "👁️ [USA] [RAPID MOVE] [OBSERVATION ONLY — REVERSAL CANDIDATE] "
                )
                detail = "기존 방향 매도 우선, 반대 ETF 매수는 다음 완료 1분봉 확인 후"
            else:
                # The first shock is also a candidate, never a chase BUY on its
                # own. Wait for one contiguous completed bar in the same direction.
                log_prefix = (
                    "🚨 [USA] [RAPID MOVE] [ENTRY CANDIDATE] "
                    if allow_trade_signals
                    else "👁️ [USA] [RAPID MOVE] [OBSERVATION ONLY — ENTRY CANDIDATE] "
                )
                detail = "급변 직후 추격 매수 금지 — 다음 완료 1분봉 지속성 확인 후 진입"
            logger = globals().get("log_to_file")
            if callable(logger):
                logger(
                    f"{log_prefix}{direction} | previous={previous} "
                    f"| {event['horizon_minutes']}m {event['move_pct']:+.2f}% "
                    f"| {detail}"
                )

    if category == "NORMAL" and candidate is None and not candidate_confirmed:
        active = ""
        state["usa_rapid_move_active_direction"] = ""
        changed = True

    pending = pending[-50:]
    if allow_trade_signals:
        if pending:
            state["usa_rapid_pending_events"] = pending
        else:
            state.pop("usa_rapid_pending_events", None)
    elif pending or state.get("usa_rapid_pending_events") is not None:
        pending = []
        state.pop("usa_rapid_pending_events", None)
        changed = True

    if changed:
        _market_regime_state_save()

    candidate_waiting = isinstance(state.get("usa_rapid_reversal_candidate"), dict)
    is_exit_only = exit_only_candidate is not None
    if is_exit_only:
        event = exit_only_candidate
    elif candidate_waiting:
        event = None
    elif confirmed_candidate_event is not None:
        candidate_authorized = bool(confirmed_candidate_event.get("trade_authorized"))
        event = (
            pending[0]
            if allow_trade_signals and candidate_authorized and pending
            else None
        )
    elif new_event is not None:
        event = pending[0] if allow_trade_signals and pending else (
            new_event if not allow_trade_signals else None
        )
    else:
        event = pending[0] if allow_trade_signals and pending else None

    category_direction = str(rapid.get("direction") or "").upper()
    if is_exit_only or candidate_waiting:
        direction = "WAIT"
    elif event:
        direction = str(event.get("direction") or "").upper()
    else:
        direction = (
            category_direction
            if category in {"RAPID_UP", "RAPID_DOWN"}
            else "WAIT"
        )
    if direction not in {"BULLISH", "BEARISH", "WAIT"}:
        direction = "WAIT"

    ts = _safe_float(
        rapid.get("latest_completed_1m_timestamp") or rapid.get("timestamp"), 0.0
    )
    source_key = f"RAPID:SOXL:1m:{int(ts)}" if ts > 0 else ""
    price = _safe_float(
        rapid.get("latest_completed_1m_close") or rapid.get("price"), None
    )
    if is_exit_only:
        reason = (
            f"{event.get('reason') or 'RAPID 반대 급변'} | "
            "반전 후보: 기존 보유 ETF 우선 매도, 다음 완료 1분봉 확인 대기"
        )
    elif candidate_waiting:
        waiting_candidate = state.get("usa_rapid_reversal_candidate") or {}
        reason = (
            f"{waiting_candidate.get('direction')} 반전 후보 확인 대기 | "
            "다음 완료 1분봉 종가가 후보 방향으로 이어져야 신규 진입"
        )
    elif candidate_resolved and candidate_cancel_reason:
        reason = f"RAPID 반전 후보 취소 | {candidate_cancel_reason}"
    else:
        reason = str(event.get("reason") if event else rapid.get("reason") or "RAPID 신호 대기")

    event_direction = str(event.get("direction") or "").upper() if event else ""
    ticker = str(event.get("entry_ticker") or "").upper() if event else ""
    previous = str(event.get("previous_direction") or "WAIT").upper() if event else "WAIT"
    key = str(event.get("signal_key") or "") if event else ""
    exits = {
        "BULLISH": {
            "triggered": event_direction == "BEARISH",
            "signal_direction": event_direction if event_direction == "BEARISH" else "",
            "signal_key": key,
            "reason_code": "RAPID_MOVE_REVERSAL" if event_direction == "BEARISH" else "",
            "reason": reason if event_direction == "BEARISH" else "",
        },
        "BEARISH": {
            "triggered": event_direction == "BULLISH",
            "signal_direction": event_direction if event_direction == "BULLISH" else "",
            "signal_key": key,
            "reason_code": "RAPID_MOVE_REVERSAL" if event_direction == "BULLISH" else "",
            "reason": reason if event_direction == "BULLISH" else "",
        },
    }

    initial_observation_only = bool(new_event is not None and not allow_trade_signals)
    actionable_confirmed_event = bool(
        event is not None
        and not is_exit_only
        and not candidate_waiting
        and (
            (confirmed_candidate_event is not None and allow_trade_signals
             and bool(confirmed_candidate_event.get("trade_authorized")))
            or (confirmed_candidate_event is None and (allow_trade_signals or initial_observation_only))
        )
    )
    exit_only_ready = bool(is_exit_only and rapid.get("ready"))
    signal_ready = bool(
        exit_only_ready
        or (actionable_confirmed_event and rapid.get("ready"))
    )

    if signal_ready:
        if is_exit_only:
            entry = {
                "direction": "",
                "ticker": "",
                "signal_key": "",
                "reason_code": "RAPID_REVERSAL_CANDIDATE_EXIT",
                "reason": reason,
            }
            confirmation = (
                "RAPID 반대 급변 1차 감지 — 기존 보유 ETF 매도 우선, "
                "반대 ETF 신규 매수는 다음 완료 1분봉 확인 후"
            )
            summary = f"RAPID REVERSAL CANDIDATE {previous} → {event_direction}"
            strategy_event_type = "RAPID_REVERSAL_CANDIDATE"
        else:
            entry = {
                "direction": event_direction,
                "ticker": ticker,
                "signal_key": key,
                "reason_code": "RAPID_MOVE",
                "reason": reason,
            }
            if event.get("reversal_confirmed"):
                confirmation = (
                    f"반대 방향 급변 후 다음 완료 1분봉 종가 확인 "
                    f"| 확인 종가={_safe_float(event.get('confirmation_close'), 0.0):.4f}"
                )
            else:
                confirmation = (
                    f"완료 1분봉 {int(_safe_float(event.get('horizon_minutes'), 0.0))}분 "
                    f"{_safe_float(event.get('move_pct'), 0.0):+.2f}% "
                    f"(기준 ±{_safe_float(event.get('threshold_pct'), 0.0):.2f}%)"
                )
            summary = f"RAPID MOVE {previous} → {event_direction}"
            strategy_event_type = "RAPID_MOVE"
        contract = make_strategy_signal(
            market="USA",
            strategy_id=USA_RAPID_MOVE_V1_ID,
            source_key=source_key,
            status="READY",
            entry=entry,
            exit_by_direction=exits,
            reason=reason,
            evidence={
                "summary": summary,
                "observations": [{
                    "symbol": "SOXL",
                    "structure": category,
                    "price": price,
                    "currency": "$",
                    "levels": {
                        "1m_pct": _safe_float(rapid.get("change_1m_pct"), 0.0),
                        "2m_pct": _safe_float(rapid.get("change_2m_pct"), 0.0),
                        "3m_pct": _safe_float(rapid.get("change_3m_pct"), 0.0),
                    },
                }],
                "confirmation": confirmation,
            },
        )
    else:
        contract = make_strategy_signal(
            market="USA",
            strategy_id=USA_RAPID_MOVE_V1_ID,
            source_key=source_key,
            status="WAIT",
            reason=reason,
            evidence={
                "summary": reason,
                "observations": [{
                    "symbol": "SOXL",
                    "structure": category,
                    "price": price,
                    "currency": "$",
                }],
                "confirmation": (
                    "반대 급변 다음 완료 1분봉 종가 확인 대기"
                    if candidate_waiting
                    else "1m ±1.00% / 2m ±1.25% / 3m ±1.50%"
                ),
            },
        )

    vertex_direction = event_direction if event else (
        str((state.get("usa_rapid_reversal_candidate") or {}).get("direction") or "")
        if candidate_waiting else direction
    )
    vertex_previous = (
        str(event.get("previous_direction") or "WAIT").upper()
        if event else str(
            (state.get("usa_rapid_reversal_candidate") or {}).get("previous_direction") or "WAIT"
        ).upper()
    )
    vertex = {
        "new_vertex": bool(signal_ready and (is_exit_only or event)),
        "bootstrap": False,
        "direction_changed": bool(signal_ready and (is_exit_only or event)),
        "previous_direction": vertex_previous,
        "entry_direction": event_direction if signal_ready and not is_exit_only else "",
        "direction": vertex_direction,
        "pivot_key": key or str(
            (state.get("usa_rapid_reversal_candidate") or {}).get("signal_key") or ""
        ),
        "event_type": (
            "RAPID_REVERSAL_CANDIDATE"
            if is_exit_only or candidate_waiting
            else strategy_event_type if signal_ready else ""
        ),
        "trigger_type": (
            "RAPID_REVERSAL_CANDIDATE"
            if is_exit_only or candidate_waiting
            else strategy_event_type if signal_ready else ""
        ),
        "diagnostic": reason,
    }
    observed_event = (
        dict(event) if event else
        dict(confirmed_candidate_event) if confirmed_candidate_event else
        dict(state.get("usa_rapid_reversal_candidate") or {})
        if candidate_waiting else None
    )
    return {
        "ready": bool(signal_ready),
        "market_direction": direction,
        "observed_direction": (
            event_direction if event else
            str((state.get("usa_rapid_reversal_candidate") or {}).get("direction") or direction)
            if candidate_waiting else direction
        ),
        "last_confirmed_direction": (
            str((state.get("usa_rapid_reversal_candidate") or {}).get("previous_direction") or "WAIT")
            if is_exit_only or candidate_waiting
            else direction
        ),
        "entry_direction": event_direction if signal_ready and not is_exit_only else "",
        "data_status": "READY" if rapid.get("ready") else "DATA_WAIT",
        "status": str(contract.get("status") or "WAIT"),
        "reason": reason,
        "source_key": source_key,
        "session": str(rapid.get("session") or get_usa_session(now_kst)),
        "cycle_key": cycle_key,
        "trade_signal": contract,
        "entry_risk": (
            (rapid.get("entry_risk_by_direction") or {}).get(event_direction)
            if signal_ready and not is_exit_only and isinstance(rapid.get("entry_risk_by_direction"), dict)
            else None
        ),
        "vertex": vertex,
        "rapid_move": rapid,
        "pending_event": event if signal_ready and not is_exit_only else None,
        "priority_hold": bool(
            pending or candidate_waiting or is_exit_only or candidate_confirmed
            or category in {"RAPID_DOWN", "RAPID_UP", "MIXED"}
        ),
        "evaluated": bool(rapid.get("ready")),
        "duplicate_bar": False,
        "observation_only": bool(
            not allow_trade_signals
            or (
                confirmed_candidate_event is not None
                and not bool(confirmed_candidate_event.get("trade_authorized"))
            )
        ),
        "observed_event": observed_event,
        "reversal_candidate_pending": bool(candidate_waiting or is_exit_only),
    }



def _market_regime_usa_rapid_clear_pending_if_accepted(signal, now_kst=None):
    """Clear RAPID queue only after the target side is accepted or adopted."""
    signal = signal if isinstance(signal, dict) else {}
    contract = signal.get("trade_signal") if isinstance(signal.get("trade_signal"), dict) else {}
    entry = contract.get("entry") if isinstance(contract.get("entry"), dict) else {}
    direction = str(entry.get("direction") or "").upper()
    key = str(entry.get("signal_key") or "")
    if direction not in {"BULLISH", "BEARISH"} or not key:
        return False
    _local_now, _local_clock, session_date = _market_regime_local_clock("USA", _as_kst_datetime(now_kst))
    state = _market_regime_market_state("USA", session_date)
    if not isinstance(state, dict):
        return False
    trade_state = _decision_engine_trade_state_load()
    if not isinstance(trade_state, dict) or trade_state.get("state_load_error"):
        return False
    position = (trade_state.get("positions") or {}).get("USA")
    accepted = (
        str(state.get("last_vertex_entry_direction") or "").upper() == direction
        or str(state.get("last_trade_direction") or "").upper() == direction
        or _market_regime_position_direction(position) == direction
    )
    pending = state.get("usa_rapid_pending_events")
    if not accepted or not isinstance(pending, list) or not pending:
        return False
    if str((pending[0] or {}).get("signal_key") or "") != key:
        return False
    state["usa_rapid_pending_events"] = pending[1:]
    state["last_usa_rapid_accepted_signal_key"] = key
    _market_regime_state_save()
    return True


def _market_regime_usa_clear_strategy_pending(strategy_name, now_kst=None):
    """Clear only one disabled strategy's queued signals; do not alter broker orders."""
    strategy = str(strategy_name or "").upper().strip()
    _local_now, _local_clock, session_date = _market_regime_local_clock("USA", _as_kst_datetime(now_kst))
    state = _market_regime_market_state("USA", session_date)
    if not isinstance(state, dict):
        return False
    if strategy not in {"STR", "AUTO", USA_STEADY_TREND_REVERSAL_V1_ID}:
        return False
    # Re-enable starts with a fresh completed-bar bootstrap; never replay
    # structural events accumulated while AUTO was OFF.
    state.pop("usa_str_pending_events", None)
    state.pop("usa_steady_trend_reversal_v1_state", None)
    state["last_usa_str_snapshot_log_key"] = ""
    _market_regime_state_save()
    return True


def _market_regime_usa_rapid_direction_result(result, strategy_signal):
    """Publish RAPID as the first-priority USA observer direction."""
    output = dict(result) if isinstance(result, dict) else {}
    strategy = strategy_signal if isinstance(strategy_signal, dict) else {}
    output["composite_reference"] = {
        "direction": str(output.get("direction") or "NEUTRAL").upper(),
        "status": str(output.get("status") or "DATA_WAIT").upper(),
        "score": _safe_float(output.get("score"), None),
        "confidence": _safe_float(output.get("confidence"), 0.0),
    }
    direction = str(strategy.get("market_direction") or "WAIT").upper()
    if direction not in {"BULLISH", "BEARISH"}:
        direction = "WAIT"
    output.update({
        "direction_source": USA_RAPID_MOVE_V1_ID,
        "direction": direction,
        "last_confirmed_direction": direction,
        "data_status": str(strategy.get("data_status") or "DATA_WAIT"),
        "status": (
            "READY" if strategy.get("entry_direction") in {"BULLISH", "BEARISH"}
            else "DATA_WAIT" if strategy.get("data_status") == "DATA_WAIT"
            else "WAIT"
        ),
        "confidence": 100.0 if direction in {"BULLISH", "BEARISH"} else 0.0,
        "score": 100.0 if direction == "BULLISH" else -100.0 if direction == "BEARISH" else None,
        "data_key": str(strategy.get("source_key") or ""),
        "bar_key": str(strategy.get("source_key") or ""),
        "evaluated": bool(strategy.get("evaluated")),
        "duplicate_bar": False,
        "structure_confirmed": bool(strategy.get("entry_direction")),
        "reason": str(strategy.get("reason") or "RAPID 급등락 신호 대기"),
        "usa_strategy_signal": strategy,
    })
    return output


def _market_regime_usa_steady_trend_reversal_direction_result(result):
    """Expose one actionable USA trade signal; keep observed trend diagnostic-only."""
    output = dict(result) if isinstance(result, dict) else {}
    strategy = (
        output.get("usa_strategy_signal")
        if isinstance(output.get("usa_strategy_signal"), dict) else {}
    )
    reference = {
        "direction": str(output.get("direction") or "NEUTRAL").upper(),
        "status": str(output.get("status") or "DATA_WAIT").upper(),
        "score": _safe_float(output.get("score"), None),
        "confidence": _safe_float(output.get("confidence"), 0.0),
    }
    observed_direction = str(
        strategy.get("observed_direction") or "WAIT"
    ).upper().strip()
    if observed_direction not in {"BULLISH", "BEARISH"}:
        observed_direction = "WAIT"

    contract = (
        strategy.get("trade_signal")
        if isinstance(strategy.get("trade_signal"), dict) else {}
    )
    entry = contract.get("entry") if isinstance(contract.get("entry"), dict) else {}
    evidence = contract.get("evidence") if isinstance(contract.get("evidence"), dict) else {}
    probability_gate = (
        evidence.get("probability_gate")
        if isinstance(evidence.get("probability_gate"), dict) else {}
    )
    entry_risk = (
        strategy.get("entry_risk")
        if isinstance(strategy.get("entry_risk"), dict) else {}
    )
    candidate_direction = str(entry.get("direction") or "").upper().strip()
    probability_allowed = bool(probability_gate.get("allowed"))
    risk_allowed = (
        str(entry_risk.get("status") or "").upper() == "ALLOW"
        and bool(entry_risk.get("allowed"))
    )
    final_signal_ready = bool(
        str(contract.get("status") or "").upper() == "READY"
        and candidate_direction in {"BULLISH", "BEARISH"}
        and probability_allowed
        and risk_allowed
    )
    final_signal = candidate_direction if final_signal_ready else "WAIT"

    data_status = str(strategy.get("data_status") or "DATA_WAIT").upper().strip()
    source_key = str(strategy.get("source_key") or "").strip()
    output["composite_reference"] = reference
    output["direction_source"] = USA_STEADY_TREND_REVERSAL_V1_ID
    output["observed_market_direction"] = observed_direction
    output["last_confirmed_direction"] = final_signal
    output["data_status"] = data_status
    output["direction"] = final_signal
    output["final_trade_signal"] = final_signal
    output["entry_direction"] = final_signal
    output["entry_allowed"] = final_signal_ready
    output["status"] = (
        "DATA_WAIT" if data_status == "DATA_WAIT"
        else "INITIALIZING" if data_status == "INITIALIZING"
        else "READY" if final_signal_ready
        else "WAIT"
    )
    output["confidence"] = 100.0 if final_signal_ready else 0.0
    output["score"] = (
        100.0 if final_signal == "BULLISH"
        else -100.0 if final_signal == "BEARISH"
        else None
    )
    output["data_key"] = source_key
    output["bar_key"] = source_key
    output["evaluated"] = bool(strategy.get("evaluated"))
    output["duplicate_bar"] = bool(strategy.get("duplicate_bar"))
    output["structure_confirmed"] = final_signal_ready

    if final_signal_ready:
        reason = str(entry.get("reason") or contract.get("reason") or strategy.get("reason") or "")
    elif candidate_direction in {"BULLISH", "BEARISH"} and not probability_allowed:
        reason = str(
            probability_gate.get("reason")
            or "PROB 확률 조건 미충족 — 최종 매매신호 WAIT"
        )
    elif candidate_direction in {"BULLISH", "BEARISH"} and not risk_allowed:
        risk_reasons = entry_risk.get("reasons")
        reason = (
            "진입 손실방지 조건 미충족 — 최종 매매신호 WAIT"
            + (": " + ", ".join(str(item) for item in risk_reasons[:4]) if isinstance(risk_reasons, list) and risk_reasons else "")
        )
    else:
        reason = str(strategy.get("reason") or "STR V1.1 신규 진입 이벤트 대기 — 최종 매매신호 WAIT")
    output["reason"] = reason
    strategy["final_trade_signal"] = final_signal
    strategy["final_signal_ready"] = final_signal_ready

    # All shared display/automation direction fields read the same canonical signal.
    live_config = globals().get("LIVE_CONFIG")
    if isinstance(live_config, dict):
        live_config["TREND_DIRECTION"] = final_signal
        live_config["FINAL_SIGNAL_DIRECTION"] = final_signal
    return output

def _market_regime_usa_str_clear_pending_if_accepted(signal, now_kst=None):
    """Remove the first queued STR event only after the target side is accepted or adopted."""
    signal = signal if isinstance(signal, dict) else {}
    contract = signal.get("trade_signal") if isinstance(signal.get("trade_signal"), dict) else {}
    entry = contract.get("entry") if isinstance(contract.get("entry"), dict) else {}
    direction = str(entry.get("direction") or "").upper().strip()
    signal_key = str(entry.get("signal_key") or "").strip()
    if direction not in {"BULLISH", "BEARISH"} or not signal_key:
        return False
    _local_now, _local_clock, session_date = _market_regime_local_clock("USA", _as_kst_datetime(now_kst))
    market_state = _market_regime_market_state("USA", session_date)
    if not isinstance(market_state, dict):
        return False
    blocked_signal_key = str(
        market_state.get("usa_str_probability_blocked_signal_key") or ""
    ).strip()
    if blocked_signal_key and blocked_signal_key == signal_key:
        pending = market_state.get("usa_str_pending_events")
        if isinstance(pending, list):
            market_state["usa_str_pending_events"] = [
                item for item in pending
                if str((item or {}).get("signal_key") or "") != signal_key
            ]
        market_state["last_usa_str_probability_blocked_signal_key"] = signal_key
        market_state.pop("usa_str_probability_blocked_signal_key", None)
        _market_regime_state_save()
        return True
    fast_state = _decision_engine_trade_state_load()
    if not isinstance(fast_state, dict) or bool(fast_state.get("state_load_error")):
        return False
    position = (fast_state.get("positions") or {}).get("USA")
    accepted = bool(
        str(market_state.get("last_vertex_entry_direction") or "").upper() == direction
        or str(market_state.get("last_trade_direction") or "").upper() == direction
        or _market_regime_position_direction(position) == direction
    )
    if not accepted:
        return False
    pending = market_state.get("usa_str_pending_events")
    if not isinstance(pending, list) or not pending:
        return False
    first = pending[0] if isinstance(pending[0], dict) else {}
    if str(first.get("signal_key") or "") != signal_key:
        return False
    market_state["usa_str_pending_events"] = pending[1:]
    market_state["last_usa_str_accepted_signal_key"] = signal_key
    _market_regime_state_save()
    return True


def _market_regime_usa_vertex_detection_snapshot(snapshot, now_kst=None):
    """Run isolated BULLISH/BEARISH engines and the coordinator on completed SOXL 1m candles."""
    now_kst = _as_kst_datetime(now_kst)
    now_ts = now_kst.timestamp()
    try:
        from market_regime_strategy import usa_market_cycle_key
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
            and str(saved_snapshot.get("timeframe") or "") == "1M_4L_2R"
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

    rapid_move = evaluate_usa_rapid_move([], now_ts=now_ts)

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
            "timeframe": "1M_4L_2R",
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
            "rapid_move": rapid_move,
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
    rapid_move = evaluate_usa_rapid_move(bars_1m, now_ts=now_ts)
    count = len(bars_1m)
    latest_1m = bars_1m[-1] if count and isinstance(bars_1m[-1], dict) else {}
    minimum_bars = 6
    if count < minimum_bars:
        return _wait(
            f"SOXL 완료 1분봉 부족({count}/{minimum_bars}) — "
            "재시작 이후 새 분봉만 사용 — 역피봇 고점·정피봇 저점 확정은 좌4·우2 필요",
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
            live_config.get("KOR_VERTEX_REVERSAL_PERCENT"), 0.18
        ),
        min_direction_change_pct=_safe_float(
            live_config.get("KOR_VERTEX_MIN_DIRECTION_CHANGE_PERCENT"), 0.15
        ),
        bullish_state=bullish_engine_state,
        bearish_state=bearish_engine_state,
        coordinator_state=coordinator_state,
        bullish_enabled=bullish_enabled,
        bearish_enabled=bearish_enabled,
        rapid_move=rapid_move,
    )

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
        "timeframe": "1M_4L_2R",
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
    entry_risk = {
        "status": "NOT_EVALUATED",
        "allowed": False,
        "reasons": ["VERTEX_DIRECTION_NOT_CONFIRMED"],
    }
    if direction in {"BULLISH", "BEARISH"}:
        try:
            evaluated_risk = evaluate_usa_entry_risk(
                bars_1m, direction, now_ts=now_ts,
            )
            if isinstance(evaluated_risk, dict):
                entry_risk = dict(evaluated_risk)
        except Exception as risk_exc:
            entry_risk = {
                "status": "WAIT",
                "allowed": False,
                "reasons": [f"VERTEX_ENTRY_RISK_ERROR:{type(risk_exc).__name__}"],
            }
    direction_signal.update({
        "ready": direction in {"BULLISH", "BEARISH"},
        "market_direction": direction,
        "last_confirmed_direction": vertex["last_confirmed_direction"],
        "market_direction_reason": reason,
        "entry_direction": str(direction_signal.get("entry_direction") or ""),
        "data_status": "READY",
        "entry_risk": entry_risk,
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
        "rapid_move": rapid_move,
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
        "timeframe": "1M_4L_2R",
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

    if bool(vertex.get("new_vertex")) and str(vertex.get("event_type") or "").upper() != "RAPID_MOVE":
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
    if str(vertex.get("event_type") or "").upper() == "RAPID_MOVE":
        # Rapid moves have their own accepted-event notice; do not mislabel
        # them as a newly detected inverse-high or standard-low pivot.
        return False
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
        "• 기준: 완료 1분봉 6개 | 좌측 4개(후보 봉 포함) + 우측 2개 완료 후 피봇 확정",
        f"• 이전 {pivot_name}: {previous_price:,.4f}",
        f"• 새 {pivot_name}: {latest_price:,.4f}",
        f"• 비교 결과: {comparison} ({change_pct:+.4f}%)",
        f"• 현재 방향: {direction} {'전환' if direction_changed else '유지'}",
        f"• 매매 방향: {action}",
        f"• 중간 제어장치: {USA_VERTEX_COORDINATOR_ID} | 양쪽 엔진 관측 중, 다음 공식 신호만 {next_allowed_direction} 허용",
        f"• SOXL 참고 시세: {quote_text}",
        f"• 공식 기준: 피봇 간 방향 변화 { _safe_float(vertex.get('minimum_direction_change_pct'), 0.20):.2f}% | 반전/반등 { _safe_float(vertex.get('min_pivot_reversal_pct'), 0.25):.2f}% | 좌4·우2 · 3분 간격",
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


def _market_regime_apply_usa_strategy_signal(signal, now_kst=None):
    """Legacy STR execution adapter retained for compatibility; not called by the official USA route."""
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
    strategy_switches = {
        USA_STEADY_TREND_REVERSAL_V1_ID: "AUTO_ENABLED",
    }
    required_switch = strategy_switches.get(strategy_marker)
    live_config = globals().get("LIVE_CONFIG")
    strategy_enabled = bool(
        required_switch and isinstance(live_config, dict)
        and live_config.get(required_switch, False)
    )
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

    # Candidate signals remain diagnostics only here. SELL is recorded only
    # when a real held position is sent through the exit path; BUY is recorded
    # only after the shared position-state and loss-prevention gates allow it.

    is_new_vertex = bool(vertex.get("new_vertex"))
    is_bootstrap_vertex = bool(vertex.get("bootstrap"))
    file_logger = globals().get("log_to_file")
    if callable(file_logger) and (is_new_vertex or is_bootstrap_vertex):
        file_logger(format_strategy_snapshot(trade_signal))

    # STR V1.1 owns official trade notifications; retired Vertex notices are disabled.
    structure_notifier = None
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
            "timeframe": "1M_4L_2R",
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

    if not strategy_enabled:
        if callable(file_logger):
            file_logger(
                f"👁️ [USA TRADE ADAPTER] {strategy_marker or 'UNKNOWN'} "
                f"signal recorded in observation-only mode "
                f"| required_switch={required_switch or 'NONE'} | KIS order blocked"
            )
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
    prior_position_state = default_usa_position_state(market_state.get("usa_position_state"))
    reconciled_ticker = (
        str(position.get("ticker") or "").upper().strip()
        if isinstance(position, dict) else ""
    )
    if reconciled_ticker:
        market_state["usa_position_state"] = usa_reconcile_position(
            prior_position_state, reconciled_ticker,
            source_key=source_key, now_timestamp=now_kst.timestamp(),
        )
    else:
        # A missing ledger position alone is NOT proof of CASH_WAIT. The
        # periodic reconciler must first verify both KIS ETF balances are zero.
        market_state["usa_position_state"] = prior_position_state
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

    rapid_reversal_candidate = (
        str(vertex.get("event_type") or "").upper() == "RAPID_REVERSAL_CANDIDATE"
    )
    rapid_candidate_direction = str(vertex.get("direction") or "").upper().strip()
    adoption_direction = entry_direction or (
        rapid_candidate_direction
        if rapid_reversal_candidate and rapid_candidate_direction in {"BULLISH", "BEARISH"}
        else ""
    )
    if not isinstance(position, dict) and adoption_direction:
        adopter = globals().get("_daily_single_trade_adopt_opposite_account_holding")
        if callable(adopter):
            try:
                adopter("USA", fast_state, adoption_direction, now_kst)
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
                    adopter("USA", fast_state, adoption_direction, now_kst)
                except Exception as exc:
                    if callable(file_logger):
                        file_logger(
                            f"⚠️ [USA SWING STRUCTURE] 기존 동일방향 잔고 인수 실패 "
                            f"| {type(exc).__name__}: {str(exc)[:120]}"
                        )
            fast_state = _decision_engine_trade_state_load()
            position = (fast_state.get("positions") or {}).get("USA")

    held_direction = _market_regime_position_direction(position)
    if isinstance(position, dict):
        held_ticker_for_state = str(position.get("ticker") or "").upper().strip()
        if held_ticker_for_state:
            market_state["usa_position_state"] = usa_reconcile_position(
                market_state.get("usa_position_state"), held_ticker_for_state,
                source_key=source_key, now_timestamp=now_kst.timestamp(),
            )

    # AUTO ON startup reconciliation is a three-minute stability window only
    # for an account holding opposite to the current official direction. A
    # matching SOXL/SOXS holding is adopted and kept without a duplicate BUY.
    auto_reconcile_pending = LIVE_CONFIG.get("_AUTO_ON_POSITION_RECONCILE_PENDING")
    auto_target_direction = str(
        signal.get("market_direction") or ""
    ).upper().strip()
    if auto_target_direction not in {"BULLISH", "BEARISH"}:
        auto_target_direction = str(
            vertex.get("direction") or entry_direction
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

    # No old-side SELL event is recorded for an unheld ticker.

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
                and stale_exit_reason.startswith(("USA_VERTEX_DETECTION:", "USA_STRATEGY:"))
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
                        "🛡️ [USA STR EXIT CANCELLED] 실제 보유 종목과 공식 방향 일치 "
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
        reason = f"USA_STRATEGY:{exit_code}:{exit_event_key}"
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
            market_state["usa_position_state"] = usa_prepare_exit(
                market_state.get("usa_position_state"),
                held_ticker=str(position.get("ticker") or "").upper().strip(),
                signal_key=exit_event_key, source_key=source_key,
                source_time=usa_source_timestamp(source_key),
                reason=reason, now_timestamp=now_kst.timestamp(),
            )
            # A reversal signal requests liquidation only; it never pre-authorizes
            # the opposite ETF entry. The broker flat reconciliation creates CASH_WAIT.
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
                    (
                        "RAPID 반대 급변 감지 — 기존 ETF 청산만 요청, 실제 잔고 0주 확인 후 CASH_WAIT"
                    )
                    if strategy_marker == USA_RAPID_MOVE_V1_ID
                    else (
                        "STR 방향 반전 — 기존 보유 ETF 청산만 요청, 잔고 0주 확인 후 CASH_WAIT"
                    )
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
        # Do not advance the pivot baseline on the SELL leg. A separate new
        # completed-bar event is required after the broker confirms CASH_WAIT.
        _market_regime_state_save()
        return True

    if not entry_direction:
        market_state["vertex_entry_candidate_direction"] = ""
        market_state["vertex_entry_candidate_count"] = 0
        market_state["vertex_entry_candidate_key"] = ""
        _market_regime_state_save()
        return False

    evidence = trade_signal.get("evidence") if isinstance(trade_signal.get("evidence"), dict) else {}
    probability_gate = (
        evidence.get("probability_gate")
        if isinstance(evidence.get("probability_gate"), dict) else {}
    )
    if not bool(probability_gate.get("allowed")):
        gate_reason = str(
            probability_gate.get("reason")
            or "PROB 확률 데이터/검증 부족 — 신규 진입 차단"
        )
        blocked_signal_key = str(entry.get("signal_key") or source_key).strip()
        previous_gate = market_state.get("usa_last_probability_entry_gate")
        previous_gate = previous_gate if isinstance(previous_gate, dict) else {}
        market_state["usa_last_probability_entry_gate"] = {
            "direction": entry_direction,
            "status": str(probability_gate.get("status") or "DATA_WAIT"),
            "reason": gate_reason,
            "source_key": source_key,
            "signal_key": blocked_signal_key,
            "updated_at": now_kst.isoformat(timespec="seconds"),
        }
        market_state["usa_str_probability_blocked_signal_key"] = blocked_signal_key
        if (
            callable(file_logger)
            and str(previous_gate.get("signal_key") or "") != blocked_signal_key
        ):
            file_logger(
                "⏸️ [USA STR+PROB] 신규 진입 차단 "
                f"| direction={entry_direction} | {gate_reason} "
                "| 해당 STR 진입 후보는 소모 처리; 새 STR 이벤트 대기 "
                "| 구조 청산/보호 로직은 PROB와 독립"
            )
        _market_regime_state_save()
        return False
    market_state.pop("usa_last_probability_entry_gate", None)

    signal_key = str(entry.get("signal_key") or source_key).strip()
    signal_timestamp = usa_source_timestamp(signal_key) or usa_source_timestamp(source_key)
    risk = signal.get("entry_risk") if isinstance(signal.get("entry_risk"), dict) else {}
    position_state = default_usa_position_state(market_state.get("usa_position_state"))
    can_enter, state_reason = usa_can_enter_after_exit(
        position_state, entry_direction, signal_key, source_key,
        signal_timestamp=signal_timestamp,
    )
    risk_allowed = (
        str(risk.get("status") or "").upper() == "ALLOW"
        and bool(risk.get("allowed"))
    )
    if not can_enter or not risk_allowed:
        market_state["usa_position_state"] = usa_record_entry_rejected(
            position_state, signal_key
        )
        market_state["usa_last_entry_gate_decision"] = {
            "signal_key": signal_key, "source_key": source_key,
            "direction": entry_direction,
            "state": position_state.get("state"),
            "state_check": state_reason,
            "risk_status": str(risk.get("status") or "MISSING"),
            "risk_score": _safe_float(risk.get("risk_score"), 100.0),
            "risk_reasons": list(risk.get("reasons") or []),
            "created_at": now_kst.isoformat(timespec="seconds"),
        }
        if strategy_marker == USA_RAPID_MOVE_V1_ID:
            pending_events = market_state.get("usa_rapid_pending_events")
            if isinstance(pending_events, list):
                market_state["usa_rapid_pending_events"] = [
                    item for item in pending_events
                    if str((item or {}).get("signal_key") or "") != signal_key
                ]
            candidate = market_state.get("usa_rapid_reversal_candidate")
            if isinstance(candidate, dict) and str(candidate.get("signal_key") or "") == signal_key:
                market_state.pop("usa_rapid_reversal_candidate", None)
        elif strategy_marker == USA_STEADY_TREND_REVERSAL_V1_ID:
            pending_events = market_state.get("usa_str_pending_events")
            if isinstance(pending_events, list):
                market_state["usa_str_pending_events"] = [
                    item for item in pending_events
                    if str((item or {}).get("signal_key") or "") != signal_key
                ]
        if callable(file_logger):
            file_logger(
                "🛡️ [USA ENTRY LOSS PREVENTION] 진입 후보 소모·주문 차단 " +
                f"| direction={entry_direction} | state={position_state.get('state')} " +
                f"| state_check={state_reason} | risk={risk.get('status') or 'MISSING'} " +
                f"| score={_safe_float(risk.get('risk_score'), 100.0):.0f}/100 " +
                f"| reasons={','.join(str(item) for item in (risk.get('reasons') or [])[:5])} " +
                f"| signal={signal_key}"
            )
        _market_regime_state_save()
        return False

    market_state["usa_active_entry_context"] = {
        "direction": entry_direction, "signal_key": signal_key,
        "source_key": source_key, "signal_timestamp": signal_timestamp,
        "entry_risk": dict(risk),
    }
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
        "reason": str(
            entry.get("reason") or trade_signal.get("reason")
            or (
                "RAPID V1 급변 후속 확인 신호"
                if strategy_marker == USA_RAPID_MOVE_V1_ID
                else "STR V1.1 추세·반전 진입 신호"
            )
        ),
        "direction_source": strategy_marker,
        "structure_confirmed": True,
    }
    before_direction = str(market_state.get("candidate_direction") or "")
    before_count = _safe_float(market_state.get("candidate_count"), 0.0)
    try:
        _market_regime_apply_direction("USA", trade_result, now_kst=now_kst)
    finally:
        market_state.pop("usa_active_entry_context", None)

    refreshed_state = _market_regime_market_state("USA", session_date) or {}
    refreshed_trade_state = _decision_engine_trade_state_load()
    refreshed_position = (
        (refreshed_trade_state.get("positions") or {}).get("USA")
        if isinstance(refreshed_trade_state, dict) else None
    )
    refreshed_pending = (
        (refreshed_trade_state.get("pending_orders") or {}).get("USA")
        if isinstance(refreshed_trade_state, dict) else None
    )
    confirmed = bool(
        str(refreshed_state.get("last_trade_direction") or "").upper() == entry_direction
        or _market_regime_position_direction(refreshed_position) == entry_direction
        or isinstance(refreshed_pending, dict)
    )
    setup_key = str(entry.get("signal_key") or source_key)
    last_cycle_entry_direction = str(
        refreshed_state.get("last_vertex_entry_direction") or ""
    ).upper().strip()
    if confirmed and last_cycle_entry_direction == entry_direction:
        if callable(file_logger):
            file_logger(
                f"⏭️ [USA STR CYCLE GUARD] 동일 방향 사이클의 최초 매수/진입은 이미 처리됨 "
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
            if strategy_marker == USA_RAPID_MOVE_V1_ID:
                pattern = "급변 이후 다음 완료 1분봉 후속 확인"
            else:
                pattern = (
                    "완료 5분봉 상승 추세의 1분 눌림·돌파"
                    if entry_direction == "BULLISH"
                    else "상승 고점 이후 반등 고점 실패"
                )
            event = make_trade_event(
                trade_signal,
                action="BUY",
                ticker=ticker,
                direction=entry_direction,
                reason_code=str(entry.get("reason_code") or "STR_V1_1_ENTRY"),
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



def _market_regime_apply_usa_vertex_detection(signal, now_kst=None):
    """Legacy compatibility alias; delegates to the STR-only USA adapter."""
    return _market_regime_apply_usa_strategy_signal(signal, now_kst=now_kst)



def _market_regime_usa_reconcile_manual_sell(sold_tickers, now_kst=None):
    """Move a manually liquidated USA strategy ETF into verified CASH_WAIT.

    A manual /se order is not a Decision Engine SELL order, so its fill must be
    reconciled explicitly. Never clear the strategy ledger from the order
    acknowledgement alone: wait for a post-fill KIS snapshot and verify both
    SOXL and SOXS are flat first.
    """
    sold = sorted({
        str(item or "").upper().strip()
        for item in (sold_tickers or [])
        if str(item or "").upper().strip() in {"SOXL", "SOXS"}
    })
    if not sold:
        return False

    live_config = globals().get("LIVE_CONFIG")
    live_config = live_config if isinstance(live_config, dict) else {}
    last_sell_times = live_config.get("_LAST_SELL_FILL_TS")
    last_sell_times = last_sell_times if isinstance(last_sell_times, dict) else {}
    fill_timestamp = _safe_float(last_sell_times.get("USA"), 0.0) or 0.0

    balance_waiter = globals().get("_wait_for_fresh_account_balance")
    if not callable(balance_waiter):
        log_event_keepalive(
            "USA_MANUAL_SELL_BALANCE_HELPER_MISSING",
            "🛑 [USA MANUAL SELL] 사후 KIS 잔고 검증 함수 없음 — 내부 포지션 유지",
            interval_sec=60,
        )
        return False

    try:
        balance_check = balance_waiter(
            "USA",
            after_ts=fill_timestamp,
            timeout_sec=90.0,
            max_age_sec=15.0,
            poll_interval_sec=0.5,
        )
    except Exception as exc:
        balance_check = {
            "ok": False,
            "reason": f"{type(exc).__name__}: {exc}",
        }

    if not isinstance(balance_check, dict) or not balance_check.get("ok"):
        reason = (
            str((balance_check or {}).get("reason") or "FRESH_POST_SELL_BALANCE_TIMEOUT")
            if isinstance(balance_check, dict) else "FRESH_POST_SELL_BALANCE_TIMEOUT"
        )
        log_event_keepalive(
            "USA_MANUAL_SELL_WAIT_FRESH_BALANCE",
            f"⏳ [USA MANUAL SELL] 매도 후 새 KIS 잔고 확인 대기 — 내부 HOLD 상태 유지 | {reason}",
            interval_sec=60,
        )
        send_telegram_message(
            "⏳ [USA 수동 매도] 매도 주문은 접수됐지만 새 KIS 잔고를 확인하지 못했습니다.\n"
            "• SOXL/SOXS 잔고 0주 확인 전에는 CASH_WAIT으로 바꾸거나 반대 ETF를 매수하지 않습니다."
        )
        return False

    # The waiter checks response timing; this adapter additionally requires a
    # complete, verified KIS account snapshot before using the holdings.
    holdings = _decision_engine_market_holdings("USA")
    if holdings is None:
        log_event_keepalive(
            "USA_MANUAL_SELL_UNVERIFIED_BALANCE",
            "🛑 [USA MANUAL SELL] KIS 계좌 스냅샷 미검증 — 내부 HOLD 상태 유지",
            interval_sec=60,
        )
        return False

    soxl_qty = _decision_engine_holding_qty("USA", holdings, "SOXL")
    soxs_qty = _decision_engine_holding_qty("USA", holdings, "SOXS")
    if soxl_qty > 0 or soxs_qty > 0:
        log_event_keepalive(
            "USA_MANUAL_SELL_NOT_FLAT",
            f"⏳ [USA MANUAL SELL] 수동 매도 후 잔여 보유 확인 — CASH_WAIT 보류 "
            f"| SOXL={soxl_qty:g}주 | SOXS={soxs_qty:g}주",
            interval_sec=30,
        )
        return False

    trade_state = _decision_engine_trade_state_load()
    if (
        not isinstance(trade_state, dict)
        or bool(trade_state.get("state_load_error"))
    ):
        return False
    pending_orders = (trade_state.get("pending_orders") or {}).get("USA")
    if isinstance(pending_orders, dict):
        log_event_keepalive(
            "USA_MANUAL_SELL_PENDING_ORDER_BLOCK",
            "🛑 [USA MANUAL SELL] Decision Engine 미해결 주문 존재 — 내부 포지션 정리 보류",
            interval_sec=60,
        )
        return False

    now_kst = _as_kst_datetime(now_kst)
    _local_now, _local_clock, session_date = _market_regime_local_clock(
        "USA", now_kst
    )
    market_state = _market_regime_market_state("USA", session_date)
    if not isinstance(market_state, dict):
        return False

    positions = trade_state.setdefault("positions", {})
    position = positions.get("USA")
    position_ticker = (
        str(position.get("ticker") or "").upper().strip()
        if isinstance(position, dict) else ""
    )
    if position_ticker and position_ticker not in {"SOXL", "SOXS"}:
        return False
    if isinstance(position, dict):
        positions["USA"] = None
        if not _decision_engine_trade_state_save():
            log_event_keepalive(
                "USA_MANUAL_SELL_LEDGER_SAVE_FAILED",
                "🛑 [USA MANUAL SELL] Decision Engine 보유 원장 저장 실패 — 자동 진입 보류",
                interval_sec=60,
            )
            return False

    balance_timestamp = _safe_float(
        (balance_check or {}).get("timestamp"), 0.0
    ) or 0.0
    exit_timestamp = fill_timestamp or balance_timestamp or now_kst.timestamp()
    sold_label = "+".join(sold)
    source_key = f"MANUAL_SELL:{sold_label}:{int(exit_timestamp)}"
    previous = default_usa_position_state(
        market_state.get("usa_position_state")
    )
    held_ticker = (
        previous.get("held_ticker")
        if previous.get("held_ticker") in {"SOXL", "SOXS"}
        else (position_ticker if position_ticker in {"SOXL", "SOXS"} else sold[0])
    )
    prepared = usa_prepare_exit(
        previous,
        held_ticker=held_ticker,
        signal_key=source_key,
        source_key=source_key,
        source_time=exit_timestamp,
        reason="MANUAL_SELL",
        now_timestamp=now_kst.timestamp(),
    )
    current = usa_reconcile_position(
        prepared,
        None,
        source_key=source_key,
        now_timestamp=now_kst.timestamp(),
    )
    current["broker_flat_verified_at"] = balance_timestamp or now_kst.timestamp()
    current["manual_exit_verified_at"] = balance_timestamp or now_kst.timestamp()
    current["manual_exit_ticker"] = sold_label
    market_state["usa_position_state"] = current

    # A manual full liquidation is a new flat baseline, not an outstanding
    # automatic reversal. The next distinct completed BOS-only signal may enter.
    for key, value in {
        "pending_flip_direction": "",
        "pending_flip_reason": "",
        "pending_flip_signal_key": "",
        "pending_flip_source_key": "",
        "pending_flip_source_timestamp": 0.0,
        "pending_flip_confirmed": False,
        "pending_initial_direction": "",
        "last_trade_direction": "",
        "last_vertex_entry_direction": "",
        "vertex_entry_candidate_direction": "",
        "vertex_entry_candidate_count": 0,
        "vertex_entry_candidate_key": "",
        "candidate_direction": "",
        "candidate_count": 0,
    }.items():
        market_state[key] = value
    market_state.pop("usa_active_entry_context", None)
    _market_regime_state_save()

    log_event_keepalive(
        "USA_MANUAL_SELL_CASH_WAIT_CONFIRMED",
        f"✅ [USA MANUAL SELL] KIS 실제 잔고 0주 확인 — CASH_WAIT 전환 "
        f"| SOXL=0 | SOXS=0 | 다음 새 완료 BOS 단독 신호 대기 | sold={sold_label}",
        interval_sec=30,
    )
    send_telegram_message(
        "✅ [USA 수동 매도 잔고 확인] SOXL·SOXS 모두 0주 확인\n"
        "• Decision Engine 내부 보유 상태를 CASH_WAIT으로 정리했습니다.\n"
        "• 다음에 새로 확정되는 BULLISH 신호는 SOXL, BEARISH 신호는 SOXS 자동매수 대상입니다.\n"
        "• AUTO ON 및 기존 계좌·세션·위험 게이트는 그대로 적용됩니다."
    )
    return True


def _market_regime_usa_reconcile_position_state(now_kst=None, source_key=""):
    """Reconcile HOLD/CASH_WAIT from the order ledger on every USA tick."""
    now_kst = _as_kst_datetime(now_kst)
    _local_now, _local_clock, session_date = _market_regime_local_clock("USA", now_kst)
    market_state = _market_regime_market_state("USA", session_date)
    if not isinstance(market_state, dict):
        return False

    trade_state = _decision_engine_trade_state_load()
    if not isinstance(trade_state, dict) or bool(trade_state.get("state_load_error")):
        return False
    if isinstance((trade_state.get("pending_orders") or {}).get("USA"), dict):
        if _decision_engine_reconcile_pending("USA", trade_state) == "WAIT":
            return False
        trade_state = _decision_engine_trade_state_load()
        if (
            not isinstance(trade_state, dict)
            or bool(trade_state.get("state_load_error"))
            or isinstance((trade_state.get("pending_orders") or {}).get("USA"), dict)
        ):
            return False

    position = (trade_state.get("positions") or {}).get("USA")
    ticker = (
        str(position.get("ticker") or "").upper().strip()
        if isinstance(position, dict) else ""
    )
    previous = default_usa_position_state(market_state.get("usa_position_state"))

    # A ledger-flat transition is not enough by itself. Confirm BOTH leveraged
    # ETFs are zero in a fresh KIS balance snapshot before declaring CASH_WAIT.
    if not ticker and previous.get("state") in {HOLD_SOXL, HOLD_SOXS}:
        holdings = _decision_engine_market_holdings("USA")
        if holdings is None:
            return False
        soxl_qty = _decision_engine_holding_qty("USA", holdings, "SOXL")
        soxs_qty = _decision_engine_holding_qty("USA", holdings, "SOXS")
        if soxl_qty > 0 and soxs_qty > 0:
            previous["broker_balance_conflict"] = {
                "SOXL": soxl_qty, "SOXS": soxs_qty,
                "checked_at": now_kst.isoformat(timespec="seconds"),
            }
            market_state["usa_position_state"] = previous
            logger = globals().get("log_event_keepalive")
            if callable(logger):
                logger(
                    "USA_POSITION_BOTH_SIDES_BALANCE_CONFLICT",
                    f"🛑 [USA POSITION] 양쪽 ETF 잔고 동시 확인 — 신규 주문 차단 "
                    f"| SOXL={soxl_qty} SOXS={soxs_qty} | CASH_WAIT 미확정",
                    interval_sec=60,
                )
            _market_regime_state_save()
            return False
        if soxl_qty > 0 or soxs_qty > 0:
            ticker = "SOXL" if soxl_qty > 0 else "SOXS"
            previous["broker_balance_conflict"] = {
                "SOXL": soxl_qty, "SOXS": soxs_qty,
                "checked_at": now_kst.isoformat(timespec="seconds"),
            }
        else:
            previous["broker_flat_verified_at"] = now_kst.timestamp()
            previous.pop("broker_balance_conflict", None)

    current = usa_reconcile_position(
        previous, ticker, source_key=source_key,
        now_timestamp=now_kst.timestamp(),
    )
    market_state["usa_position_state"] = current

    became_cash = (
        previous.get("state") in {HOLD_SOXL, HOLD_SOXS}
        and not ticker
        and not current.get("exit_pending")
        and _safe_float(current.get("broker_flat_verified_at"), 0.0) > 0.0
    )
    if became_cash:
        market_state["last_trade_direction"] = ""
        market_state["last_vertex_entry_direction"] = ""
        pending_target = str(
            market_state.get("pending_flip_direction") or ""
        ).upper().strip()
        preserve_confirmed_flip = bool(
            pending_target in {"BULLISH", "BEARISH"}
            and str(market_state.get("pending_flip_reason") or "").strip()
        )
        if not preserve_confirmed_flip:
            market_state["pending_flip_direction"] = ""
            market_state["pending_flip_reason"] = ""
            market_state["pending_flip_signal_key"] = ""
            market_state["pending_flip_source_key"] = ""
            market_state["pending_flip_source_timestamp"] = 0.0
            market_state["pending_flip_confirmed"] = False
        elif not market_state.get("pending_flip_confirmed"):
            market_state["pending_flip_confirmed"] = True
        market_state["pending_initial_direction"] = ""
        market_state["candidate_direction"] = ""
        market_state["candidate_count"] = 0
        logger = globals().get("log_event_keepalive")
        if callable(logger):
            logger(
                "USA_POSITION_CASH_WAIT_CONFIRMED",
                "⏸️ [USA POSITION] KIS/주문 원장 SOXL·SOXS 잔고 0주 확인 — CASH_WAIT 진입 "
                + (
                    f"| 확정 반전 목표={pending_target} 보존 | 새 완료봉·진입위험 ALLOW 후 목표 ETF BUY"
                    if preserve_confirmed_flip
                    else "| 반전 대상 없음 | 일반 청산 후 새 독립 진입 신호 대기"
                ),
                interval_sec=60,
            )
    if current != previous or became_cash:
        _market_regime_state_save()
    return True

def _market_regime_usa_direction_priority(
    score,
    score_status,
    bullish_consensus,
    bearish_consensus,
    rapid_move,
    latest_bar_timestamp,
    state=None,
):
    """Fail closed: the retired rapid/ETF-only USA direction path cannot signal.

    The live USA strategy uses completed SOXL 3m BOS as the sole official direction.
    EMA and ETF values are diagnostics only. This legacy helper cannot determine
    official direction; a fresh SOXX rapid move is returned only as risk observation.
    """
    state_out = dict(state) if isinstance(state, dict) else {}
    latest_ts = _safe_float(latest_bar_timestamp, 0.0) or 0.0
    status_in = str(score_status or "DATA_WAIT").upper().strip()
    score_value = _safe_float(score, None)
    bull_weight = max(0.0, _safe_float(bullish_consensus, 0.0) or 0.0)
    bear_weight = max(0.0, _safe_float(bearish_consensus, 0.0) or 0.0)
    rapid = rapid_move if isinstance(rapid_move, dict) else {}
    rapid_direction = str(rapid.get("direction") or "").upper().strip()
    rapid_ts = _safe_float(rapid.get("timestamp"), 0.0) or 0.0
    rapid_key = str(rapid.get("source_key") or "").strip()
    rapid_age = _safe_float(rapid.get("age_sec"), None)
    rapid_fresh = bool(
        rapid.get("ready")
        and rapid.get("confirmed")
        and str(rapid.get("symbol") or "SOXX").upper().strip() == "SOXX"
        and rapid_direction in {"BULLISH", "BEARISH"}
        and latest_ts > 0.0
        and rapid_ts > 0.0
        and abs(rapid_ts - latest_ts) <= 1.0
        and rapid_key == str(int(latest_ts))
        and (rapid_age is None or 0.0 <= rapid_age <= 180.0)
    )
    for key in (
        "usa_official_pending_reversal_direction",
        "usa_official_pending_reversal_count",
        "usa_official_pending_reversal_bar_timestamp",
    ):
        state_out.pop(key, None)
    return {
        "candidate_direction": "WAIT",
        "direction": "WAIT",
        "previous_direction": "WAIT",
        "status": "DATA_WAIT" if status_in not in {"READY", "PARTIAL"} else "WAIT",
        "event": False,
        "coordinator_status": "LEGACY_DIRECTION_PATH_DISABLED",
        "reason": (
            "레거시 USA 급변/ETF 단독 방향 경로 비활성화 — "
            "완료 3분봉 BOS 단독 공식 방향 경로에서만 판정합니다."
        ),
        "score": score_value,
        "bullish_consensus": round(bull_weight, 4),
        "bearish_consensus": round(bear_weight, 4),
        "consensus_threshold": 60.0,
        "selected_pattern": "LEGACY_DIRECTION_PATH_DISABLED",
        "rapid_override": False,
        "rapid_move": {},
        "risk_observation": dict(rapid) if rapid_fresh else {},
        "pending_direction": "",
        "pending_confirmation_count": 0,
        "state": state_out,
    }

def _market_regime_usa_strategy_display_fields(pattern_result, completed_5m_bars=None):
    """Build truthful USA direction diagnostics from the official strategy result."""
    pattern_result = pattern_result if isinstance(pattern_result, dict) else {}
    diagnostics = (
        pattern_result.get("diagnostics")
        if isinstance(pattern_result.get("diagnostics"), dict) else {}
    )
    trend_data = (
        diagnostics.get("trend_data")
        if isinstance(diagnostics.get("trend_data"), dict) else {}
    )
    trend_bias = str(diagnostics.get("trend_direction") or diagnostics.get("trend") or "WAIT").upper().strip()
    if trend_bias not in {"BULLISH", "BEARISH"}:
        trend_bias = "WAIT"

    # Prefer the completed 5m close used by the strategy's own trend calculation.
    current_price = _safe_float(trend_data.get("close"), None)
    if current_price is None:
        current_price = _safe_float(pattern_result.get("current_price"), None)
    if current_price is None:
        for bar in reversed(completed_5m_bars or []):
            if not isinstance(bar, dict):
                continue
            candidate_price = _safe_float(bar.get("close"), None)
            if candidate_price is not None and candidate_price > 0:
                current_price = candidate_price
                break

    status = str(pattern_result.get("status") or "WAIT").upper().strip()
    direction = str(pattern_result.get("direction") or "WAIT").upper().strip()
    selected_pattern = str(
        pattern_result.get("selected_pattern") or "NO_STRATEGY_REGISTERED"
    ).strip()
    reason = str(pattern_result.get("reason") or "").strip()
    if status == "ERROR":
        coordinator_status = "STRATEGY_ERROR"
    elif (
        selected_pattern == "NO_STRATEGY_REGISTERED"
        or reason == "NO_STRATEGY_REGISTERED"
    ):
        coordinator_status = "NO_STRATEGY_REGISTERED"
    elif status == "DATA_WAIT":
        coordinator_status = "DATA_WAIT"
    elif status == "READY" and direction in {"BULLISH", "BEARISH"}:
        coordinator_status = "STRATEGY_CONFIRMED"
    else:
        coordinator_status = "WAIT_FOR_CONFIRMATION"

    return {
        "current_price": current_price,
        "trend_bias": trend_bias,
        "coordinator_status": coordinator_status,
    }


def _market_regime_usa_tick(now_kst=None, force_fetch=False, allow_fetch=True):
    now_kst = _as_kst_datetime(now_kst)
    if not _market_regime_mode_selected("USA"):
        return None
    tick_started = time.perf_counter()
    if not _market_regime_engine_window_active("USA", now_kst):
        return _market_regime_engine_window_wait_result("USA", now_kst)
    session = get_usa_session(now_kst)
    fetch_started = time.perf_counter()
    snapshot = _market_regime_fetch_usa_snapshot(
        force=force_fetch, allow_fetch=True, range_period="5d", now_ts=now_kst.timestamp()
    )
    fetch_elapsed = time.perf_counter() - fetch_started
    snapshot = dict(snapshot) if isinstance(snapshot, dict) else {}
    # This tick is entered only during a valid USA trading session. Data age
    # does not block or discount scores; incomplete inputs remain unavailable.
    completed_bar_parts = []
    for key in USA_ETF_INPUT_KEYS:
        item = snapshot.get(key)
        stamp = _safe_float((item or {}).get("timestamp"), 0.0)
        completed_bar_parts.append(
            str(int(stamp) // 60) if stamp > 0 else "NA"
        )
    completed_bar_key = ":".join(completed_bar_parts)
    if completed_bar_key.replace("NA", "") == "":
        completed_bar_key = (
            "NO_DATA:" + now_kst.astimezone(ZoneInfo("America/New_York")).strftime("%Y%m%d%H%M")
        )
    score_started = time.perf_counter()
    result = {
        "market": "USA",
        "direction": "WAIT",
        "status": "WAIT" if completed_bar_key else "DATA_WAIT",
        "score": None,
        "confidence": 0.0,
        "reason": "NO_STRATEGY_REGISTERED",
        "data_key": completed_bar_key,
        "bar_key": completed_bar_key,
        "evaluated": bool(completed_bar_key),
        "score_model": {},
        "usa_timing_3m_bucket": "DISABLED",
        "usa_timing_5m_diagnostic": "NOT_USED_BY_BOS_ONLY_ENGINE",
    }
    # Completed 3m BOS determines USA direction; EMA and ETF are diagnostic-only.
    # A mismatch or unavailable ETF confirmation must leave the official result at WAIT.
    try:
        from forecast_engine import score_usa_decision

        reference_result = score_usa_decision(
            snapshot, now_ts=now_kst.timestamp(),
        )
        reference_rows = (
            reference_result.get("factor_rows")
            if isinstance(reference_result.get("factor_rows"), dict) else {}
        )
        reference_rows = {
            key: dict(value) for key, value in reference_rows.items()
            if isinstance(value, dict)
        }
        for key in USA_ETF_INPUT_KEYS:
            source_row = snapshot.get(key)
            if not isinstance(source_row, dict):
                reference_rows.setdefault(key, {})
                continue
            row = reference_rows.setdefault(key, dict(source_row))
            if _safe_float(row.get("last_value"), None) is None:
                row["last_value"] = source_row.get("last_value", source_row.get("last"))
            if _safe_float(row.get("previous_close"), None) is None:
                row["previous_close"] = (
                    source_row.get("previous_close")
                    if _safe_float(source_row.get("previous_close"), None) is not None
                    else source_row.get("previous_regular_close")
                )
            # Freshness must follow the market candle timestamp, not the
            # time the KIS response was received. A successful fetch may still
            # contain an old completed bar (notably UUP/IEF/VIXY).
            age = _market_regime_usa_etf_quote_age(
                source_row, now_kst.timestamp(),
            )
            if age is not None:
                row["age_sec"] = age
                row["freshness_ok"] = age <= 300.0
            else:
                # Do not mistake receive-age for quote-age when no bar time
                # is available. Unknown freshness remains explicitly unknown.
                row["age_sec"] = None
                row["freshness_ok"] = None
        result["usa_etf_reference_details"] = {
            "status": str(reference_result.get("status") or "DATA_WAIT"),
            "score": _safe_float(reference_result.get("score"), None),
            "direction": str(reference_result.get("direction") or "WAIT").upper(),
            "confidence": _safe_float(reference_result.get("confidence"), 0.0),
            "factor_rows": reference_rows,
            "component_scores": (
                reference_result.get("component_scores")
                if isinstance(reference_result.get("component_scores"), dict) else {}
            ),
            "factor_weights": (
                reference_result.get("factor_weights")
                if isinstance(reference_result.get("factor_weights"), dict) else {}
            ),
            "core_etf_ready": reference_result.get("core_etf_ready"),
            "core_etf_aligned": reference_result.get("core_etf_aligned"),
            "core_etf_direction": reference_result.get("core_etf_direction"),
        }
    except Exception as reference_exc:
        # A diagnostic failure must not affect the official strategy result.
        result["usa_etf_reference_details"] = {
            "status": "REFERENCE_ERROR",
            "factor_rows": {
                key: dict(snapshot[key]) for key in USA_ETF_INPUT_KEYS
                if isinstance(snapshot.get(key), dict)
            },
            "component_scores": {},
            "factor_weights": {},
        }
        reference_logger = globals().get("log_event_keepalive")
        if callable(reference_logger):
            reference_logger(
                "USA_ETF_REFERENCE_DIAGNOSTIC_ERROR",
                "⚠️ [USA ETF UNIVERSE] 참고 점수 계산 실패 — 공식 방향·주문 영향 없음 "
                f"| {type(reference_exc).__name__}: {str(reference_exc)[:140]}",
                interval_sec=300,
            )
    usa_etf_bucket = now_kst.replace(
        minute=(now_kst.minute // 3) * 3, second=0, microsecond=0
    ).strftime("%Y%m%d%H%M")
    usa_etf_confirmation = _market_regime_usa_etf_confirmation_snapshot(
        result, usa_etf_bucket,
    )
    result["usa_etf_confirmation"] = dict(usa_etf_confirmation)
    result["flash_crash"] = _market_regime_usa_flash_crash_snapshot(now_kst=now_kst)

    score_elapsed = time.perf_counter() - score_started

    # Adaptive scoring is disabled in plug-in-only mode.
    shadow_elapsed = 0.0

    # STRATEGY_PLUGIN_V1 executes the BOS-only USA strategy; EMA/ETF are diagnostic-only.
    etf_reference = {
        "direction": str(result.get("direction") or "WAIT").upper().strip(),
        "status": str(result.get("status") or "DATA_WAIT").upper().strip(),
        "confidence": _safe_float(result.get("confidence"), 0.0),
        "score": _safe_float(result.get("score"), 0.0),
        "reason": str(result.get("reason") or ""),
    }
    bar_reader = globals().get("_symbol_market_db_get_bars")
    common_bars_1m = []
    common_bars_5m = []
    soxx_rapid_bars_1m = []
    if callable(bar_reader):
        try:
            common_bars_1m = bar_reader(
                "SOXL", 1, max_bars=180,
                now_ts=now_kst.timestamp(), cycle_key=None,
            )
        except Exception:
            common_bars_1m = []
        try:
            common_bars_5m = bar_reader(
                "SOXL", 5, max_bars=36,
                now_ts=now_kst.timestamp(), cycle_key=None,
            )
        except Exception:
            common_bars_5m = []
        try:
            # SOXX is the highest-priority semiconductor shock source. Use its
            # own KIS completed 1m candles, independently of SOXL EMA readiness.
            soxx_rapid_bars_1m = bar_reader(
                "SOXX", 1, max_bars=20,
                now_ts=now_kst.timestamp(), cycle_key=None,
            )
        except Exception as rapid_data_exc:
            soxx_rapid_bars_1m = []
            rapid_logger = globals().get("log_event_keepalive")
            if callable(rapid_logger):
                rapid_logger(
                    "USA_SOXX_RAPID_DATA_READ_ERROR",
                    "⚠️ [SOXX RAPID] 완료 1분봉 조회 실패 — BOS 단독 공식 방향 경로는 유지하며 EMA/ETF는 참고 진단 "
                    f"| {type(rapid_data_exc).__name__}: {str(rapid_data_exc)[:120]}",
                    interval_sec=300,
                )

    try:
        soxx_rapid_risk_alert = evaluate_usa_rapid_move(
            soxx_rapid_bars_1m,
            now_ts=now_kst.timestamp(),
            symbol="SOXX",
        )
    except Exception as rapid_eval_exc:
        soxx_rapid_risk_alert = {
            "ready": False,
            "confirmed": False,
            "category": "DATA_WAIT",
            "direction": "WAIT",
            "symbol": "SOXX",
            "reason": (
                f"SOXX 급변 계산 실패 — BOS 단독 공식 방향 경로 유지 "
                f"({type(rapid_eval_exc).__name__})"
            ),
        }
    result["usa_soxx_rapid_risk_alert"] = dict(soxx_rapid_risk_alert)
    if bool(soxx_rapid_risk_alert.get("confirmed")):
        rapid_logger = globals().get("log_event_keepalive")
        if callable(rapid_logger):
            rapid_logger(
                f"USA_SOXX_RAPID_RISK_{soxx_rapid_risk_alert.get('source_key')}",
                "⚠️ [USA SOXX RAPID RISK] "
                f"관찰방향={soxx_rapid_risk_alert.get('direction')} "
                f"| 변화={soxx_rapid_risk_alert.get('move_pct')}% "
                f"| 구간={soxx_rapid_risk_alert.get('horizon_minutes')}분 "
                f"| 기준=±{soxx_rapid_risk_alert.get('threshold_pct')}% "
                "| 위험 관찰 전용=TRUE | 공식 방향·매매신호 변경=FALSE",
                interval_sec=60,
            )

    common_evaluation = _market_regime_common_pattern_snapshot(
        "USA",
        common_bars_1m,
        common_bars_5m,
        now_kst=now_kst,
        regular_session=(session == "REGULAR"),
        usa_etf_confirmation=usa_etf_confirmation,
        usa_soxx_rapid_risk_alert=soxx_rapid_risk_alert,
    )
    # The shared 10m structure snapshot is retained for diagnostics. The
    # single registered strategy plug-in below owns the official USA direction.
    score_details = result.get("details") if isinstance(result.get("details"), dict) else {}
    component_values = score_details.get("component_values")
    if not isinstance(component_values, dict):
        component_values = score_details.get("component_scores")
    if not isinstance(component_values, dict):
        component_values = {}
    effective_weights = score_details.get("unrounded_effective_factor_weights")
    if not isinstance(effective_weights, dict):
        effective_weights = score_details.get("effective_factor_weights")
    if not isinstance(effective_weights, dict):
        effective_weights = score_details.get("factor_weights")
    if not isinstance(effective_weights, dict):
        effective_weights = {}
    bullish_consensus = bearish_consensus = 0.0
    for component_key, component_value in component_values.items():
        signed_value = _safe_float(component_value, None)
        weight = max(0.0, _safe_float(effective_weights.get(component_key), 0.0) or 0.0)
        if signed_value is not None and signed_value > 0:
            bullish_consensus += weight
        elif signed_value is not None and signed_value < 0:
            bearish_consensus += weight
    latest_consensus_bar = _safe_float(
        common_evaluation.get("latest_1m_timestamp"), 0.0
    ) or 0.0

    # The registered strategy uses completed 3m BOS as the sole official direction.
    # Missing EMA/ETF diagnostics do not block BOS; missing/stale BOS data remains DATA_WAIT.
    pattern_result = common_evaluation if isinstance(common_evaluation, dict) else {}
    pattern_candidate = str(
        pattern_result.get("candidate_direction") or "WAIT"
    ).upper().strip()
    pattern_direction = str(pattern_result.get("direction") or "WAIT").upper().strip()
    pattern_valid = bool(
        pattern_direction in {"BULLISH", "BEARISH"}
        and str(pattern_result.get("status") or "").upper() == "READY"
    )
    if not pattern_valid:
        pattern_candidate = "WAIT"
        pattern_direction = "WAIT"
    previous_pattern_direction = str(
        pattern_result.get("previous_direction") or "WAIT"
    ).upper().strip()
    if previous_pattern_direction not in {"BULLISH", "BEARISH"}:
        previous_pattern_direction = "WAIT"
    pattern_event = bool(pattern_valid and pattern_result.get("event"))
    pattern_status = str(
        pattern_result.get("status") or ("READY" if pattern_valid else "WAIT")
    ).upper()
    selected_source_pattern = str(
        pattern_result.get("selected_pattern") or "NO_STRATEGY_REGISTERED"
    )
    pattern_reason = str(
        pattern_result.get("reason") or "전략 플러그인 등록 대기"
    )
    pattern_source_key = str(pattern_result.get("source_key") or "")
    display_fields = _market_regime_usa_strategy_display_fields(
        pattern_result, common_bars_5m,
    )
    common_evaluation = {
        **pattern_result,
        "direction": pattern_direction,
        "candidate_direction": pattern_candidate,
        "previous_direction": previous_pattern_direction,
        "status": pattern_status,
        "event": pattern_event,
        **display_fields,
        "reason": pattern_reason,
        "latest_1m_timestamp": _safe_float(
            pattern_result.get("latest_1m_timestamp"), latest_consensus_bar
        ) or latest_consensus_bar,
        "source_key": pattern_source_key,
        "selected_pattern": selected_source_pattern,
        "patterns": pattern_result.get("patterns") or [],
        "rapid_move": {},
        "state": pattern_result.get("state") or {},
        "consensus_score": None,
        "bullish_consensus": 0.0,
        "bearish_consensus": 0.0,
        "consensus_threshold": None,
        "etf_reference_only": True,
        "etf_confirmation_filter_enabled": False,
        "etf_can_block_official_direction": False,
        "etf_can_override_official_direction": False,
        "official_direction_confirmation": "BOS_ONLY",
        "ema_confirmation_filter_enabled": False,
    }
    official_engine_id = COMMON_PATTERN_ENGINE_ID
    common_fields = _market_regime_common_pattern_direction_fields(
        "USA", common_evaluation
    )
    soxx_rapid_diagnostics = (
        pattern_result.get("diagnostics")
        if isinstance(pattern_result.get("diagnostics"), dict) else {}
    )
    soxx_rapid_risk_alert_active = bool(
        soxx_rapid_diagnostics.get("soxx_rapid_risk_alert")
    )
    official_direction_algorithm = "USA_BOS_3M_ONLY_V1"
    common_fields["direction_source"] = official_engine_id
    common_fields["direction_algorithm"] = official_direction_algorithm
    common_fields["data_key"] = pattern_source_key
    common_fields["bar_key"] = pattern_source_key
    common_fields["score_model"]["etf_score_reference_only"] = True
    common_fields["score_model"]["etf_confirmation_filter_enabled"] = False
    common_fields["score_model"]["etf_can_block_official_direction"] = False
    common_fields["score_model"]["ema_confirmation_filter_enabled"] = False
    common_fields["score_model"]["ema_is_primary_engine"] = False
    common_fields["score_model"]["ema_can_block_official_direction"] = False
    common_fields["score_model"]["ema_confirmation_bypassed"] = True
    common_fields["score_model"]["etf_confirmation_bypassed"] = True
    common_fields["score_model"]["etf_can_override_official_direction"] = False
    common_fields["score_model"]["direction_engine"] = official_direction_algorithm
    common_fields["score_model"]["official_direction_basis"] = official_direction_algorithm
    common_fields["score_model"]["etf_consensus_role"] = (
        "REFERENCE_ONLY"
    )
    common_fields["score_model"]["ema_role"] = (
        "DIAGNOSTIC_ONLY"
    )
    common_fields["score_model"]["rapid_move_priority"] = False
    common_fields["score_model"]["rapid_override"] = False
    common_fields["score_model"]["official_source_pattern"] = selected_source_pattern
    result.update({
        "usa_etf_score_reference_direction": usa_etf_confirmation.get("direction", "WAIT"),
        "usa_etf_score_reference_status": usa_etf_confirmation.get("status", "DATA_WAIT"),
        "usa_etf_score_reference_confidence": usa_etf_confirmation.get("confidence", 0.0),
        "usa_etf_score_reference_score": usa_etf_confirmation.get("score"),
        "usa_etf_score_reference_reason": usa_etf_confirmation.get("reason", "ETF 확인 자료 대기"),
        "usa_etf_confirmation_direction": usa_etf_confirmation.get("direction", "WAIT"),
        "usa_etf_confirmation_status": usa_etf_confirmation.get("status", "DATA_WAIT"),
        "usa_etf_confirmation_confidence": usa_etf_confirmation.get("confidence", 0.0),
        "usa_etf_confirmation_score": usa_etf_confirmation.get("score"),
        "usa_etf_confirmation_reason": usa_etf_confirmation.get("reason", "ETF 확인 자료 대기"),
        "usa_soxx_rapid_direction": soxx_rapid_risk_alert.get("direction", "WAIT"),
        "usa_soxx_rapid_category": soxx_rapid_risk_alert.get("category", "DATA_WAIT"),
        "usa_soxx_rapid_reason": soxx_rapid_risk_alert.get("reason", "SOXX 급변 자료 대기"),
        "usa_soxx_rapid_risk_alert_active": soxx_rapid_risk_alert_active,
        "score_engine_direction": "WAIT",
        **common_fields,
    })
    common_pattern = common_evaluation
    pattern_state = str(
        common_evaluation.get("coordinator_status")
        or common_evaluation.get("status")
        or "WAIT"
    ).upper().strip()
    pattern_valid = bool(result.get("pattern_valid"))
    final_direction = str(result.get("direction") or "WAIT").upper().strip()
    bos_only_ready_for_initial_entry = bool(
        official_direction_algorithm == "USA_BOS_3M_ONLY_V1"
        and str(common_evaluation.get("status") or "").upper().strip() == "READY"
        and final_direction in {"BULLISH", "BEARISH"}
    )
    scoreable_direction = bool(
        final_direction in {"BULLISH", "BEARISH"}
        and (
            (
                common_fields.get("signal_event")
                and common_fields.get("entry_allowed")
            )
            or bos_only_ready_for_initial_entry
        )
    )
    score_direction = final_direction
    score_timestamp = _safe_float(
        common_evaluation.get("latest_1m_timestamp"), 0.0
    )
    scorer_data_key = str(result.get("scorer_data_key") or completed_bar_key or "").strip()
    score_source_key = str(
        common_fields.get("data_key")
        or f"{COMMON_PATTERN_ENGINE_ID}:{scorer_data_key}"
    )
    result["scorer_data_key"] = scorer_data_key
    result["data_key"] = score_source_key
    result["bar_key"] = score_source_key
    result["pattern_state"] = pattern_state
    result["pattern_valid"] = pattern_valid
    result["score_model"] = dict(result.get("score_model") or {})
    result["score_model"].update({
        "direction_engine": official_direction_algorithm,
        "pattern_detectors": [
            {
                "pattern_id": item.get("pattern_id"),
                "priority": item.get("priority"),
                "direction": item.get("direction"),
            }
            for item in common_pattern.get("patterns", [])
            if isinstance(item, dict)
        ],
        "etf_score_reference_only": True,
        "etf_confirmation_filter_enabled": False,
        "etf_can_block_official_direction": False,
        "ema_confirmation_filter_enabled": False,
        "ema_is_primary_engine": False,
        "ema_can_block_official_direction": False,
        "ema_confirmation_bypassed": True,
        "etf_confirmation_bypassed": True,
        "etf_can_override_official_direction": False,
        "official_direction_basis": official_direction_algorithm,
        "etf_consensus_role": "REFERENCE_ONLY",
        "ema_role": "DIAGNOSTIC_ONLY",
        "rapid_move_priority": False,
        "soxx_rapid_risk_alert": soxx_rapid_risk_alert_active,
        "official_source_pattern": selected_source_pattern,
        "bullish_consensus": 0.0,
        "bearish_consensus": 0.0,
        "consensus_threshold": None,
    })

    # Observer-only diagnostics: capture completed SOXL bars and compare the
    # live official direction with each component and later realized price moves.
    # This code has no path to the signal result, Telegram, worksheet, or broker.
    try:
        soxl_diagnostic = observe_soxl_diagnostic(
            common_bars_1m,
            common_evaluation,
            result,
            now_ts=now_kst.timestamp(),
            log_dir=globals().get("LOG_DIR"),
        )
        write_reason = str(soxl_diagnostic.get("reason") or "")
        if write_reason.startswith("DIAGNOSTIC_WRITE_ERROR"):
            diagnostic_error_logger = globals().get("log_event_keepalive")
            if callable(diagnostic_error_logger):
                diagnostic_error_logger(
                    "SOXL_DIAGNOSTIC_WRITE_ERROR",
                    "⚠️ [SOXL AUTO DIAGNOSTICS] JSONL 기록 실패 — 공식 방향·주문 경로는 유지 "
                    f"| {write_reason[:200]}",
                    interval_sec=300,
                )
        if soxl_diagnostic.get("should_alert"):
            diagnostic_logger = globals().get("log_to_file")
            if callable(diagnostic_logger):
                diagnostic_logger(
                    "🧪 [SOXL AUTO DIAGNOSTICS] "
                    f"version={SOXL_DIAGNOSTIC_VERSION} "
                    f"| direction={result.get('direction')} "
                    f"| pattern={common_evaluation.get('selected_pattern')} "
                    f"| issues={soxl_diagnostic.get('alert_summary')} "
                    f"| detail="
                    + " | ".join(
                        f"{item.get('code')}: {item.get('detail')}"
                        for item in soxl_diagnostic.get("issues", [])
                        if isinstance(item, dict)
                    )[:900]
                )
    except Exception as diagnostic_exc:
        diagnostic_error_logger = globals().get("log_event_keepalive")
        if callable(diagnostic_error_logger):
            diagnostic_error_logger(
                "SOXL_DIAGNOSTIC_RUNTIME_ERROR",
                "⚠️ [SOXL AUTO DIAGNOSTICS] 기록 오류 — 공식 방향·주문 경로는 유지 "
                f"| {type(diagnostic_exc).__name__}: {str(diagnostic_exc)[:160]}",
                interval_sec=300,
            )

    # Read-only 15m/30m context: isolated from the official signal,
    # Telegram/worksheet publication, and all order routes.
    observer_state = globals().get("USA_MULTI_TIMEFRAME_TREND_OBSERVER_STATE")
    if not isinstance(observer_state, dict):
        observer_state = {"last_log_bucket": None}
        globals()["USA_MULTI_TIMEFRAME_TREND_OBSERVER_STATE"] = observer_state
    observer_bucket = int(now_kst.timestamp() // 900.0)
    if observer_state.get("last_log_bucket") != observer_bucket:
        try:
            observer_bar_reader = globals().get("_symbol_market_db_get_bars")
            observer_bars_1m = (
                observer_bar_reader(
                    "SOXL", 1, max_bars=1800,
                    now_ts=now_kst.timestamp(), cycle_key=None,
                )
                if callable(observer_bar_reader) else []
            )
            observer_result = evaluate_multi_timeframe_trend(
                observer_bars_1m,
                now_ts=now_kst.timestamp(),
            )
            observer_message = format_multi_timeframe_trend(
                observer_result,
                now_ts=now_kst.timestamp(),
            )
            observer_logger = globals().get("log_event_keepalive")
            if callable(observer_logger):
                observer_logger(
                    "USA_MULTI_TIMEFRAME_TREND_OBSERVER",
                    observer_message,
                    interval_sec=1,
                )
            else:
                file_logger = globals().get("log_to_file")
                if callable(file_logger):
                    file_logger(observer_message)
            observer_state["last_log_bucket"] = observer_bucket
        except Exception as observer_exc:
            observer_error_logger = globals().get("log_event_keepalive")
            if callable(observer_error_logger):
                observer_error_logger(
                    "USA_MULTI_TIMEFRAME_TREND_OBSERVER_ERROR",
                    "⚠️ [30M/15M TREND OBSERVER] 관찰 계산 실패 — 공식 방향·주문 영향 없음 "
                    f"| {type(observer_exc).__name__}: {str(observer_exc)[:140]}",
                    interval_sec=900,
                )
            observer_state["last_log_bucket"] = observer_bucket

    soxl_reference_price = None
    for bar in reversed(common_bars_1m):
        if not isinstance(bar, dict):
            continue
        soxl_reference_price = _safe_float(bar.get("close"), None)
        if soxl_reference_price is not None and soxl_reference_price > 0:
            break
        soxl_reference_price = None
    result["soxl_reference_price"] = soxl_reference_price

    publish_started = time.perf_counter()
    # Flash-crash is retained only as an independent new-entry/position guard;
    # it cannot override the single SOXL pattern direction.
    _market_regime_apply_usa_flash_crash(result, now_kst=now_kst)
    _market_regime_publish_status("USA", result, now_kst=now_kst)
    publish_elapsed = time.perf_counter() - publish_started

    apply_started = time.perf_counter()
    _market_regime_usa_reconcile_position_state(
        now_kst=now_kst, source_key=score_source_key,
    )
    market_date = _market_regime_local_clock("USA", now_kst)[2]
    usa_market_state = _market_regime_market_state("USA", market_date)
    if isinstance(usa_market_state, dict):
        # Retire pre-score strategy latches once while preserving actual holdings,
        # broker orders, verified-exit state, and risk guards. Do not clear the
        # score engine's own two-sample confirmation counter on later ticks.
        usa_market_state.pop("usa_active_entry_context", None)
        usa_market_state["usa_official_direction_source"] = COMMON_PATTERN_ENGINE_ID

        if scoreable_direction and score_timestamp > 0.0:
            try:
                soxl_bar_reader = globals().get("_symbol_market_db_get_bars")
                if not callable(soxl_bar_reader):
                    raise RuntimeError("SOXL KIS completed-bar reader unavailable")
                soxl_bars = soxl_bar_reader(
                    "SOXL", 1, max_bars=1600,
                    now_ts=now_kst.timestamp(), cycle_key=None,
                )
                entry_risk = evaluate_usa_entry_risk(
                    soxl_bars, score_direction, now_ts=now_kst.timestamp(),
                )
            except Exception as risk_exc:
                entry_risk = {
                    "status": "WAIT", "allowed": False,
                    "risk_score": 100,
                    "reasons": [
                        f"SCORE_ENTRY_RISK_ERROR:{type(risk_exc).__name__}"
                    ],
                }
            signal_key = (
                f"{score_source_key}:{score_direction}"
            )
            usa_market_state["usa_active_entry_context"] = {
                "direction": score_direction,
                "signal_key": signal_key,
                "source_key": score_source_key,
                "signal_timestamp": score_timestamp,
                "entry_risk": dict(entry_risk),
            }
            if (
                str(entry_risk.get("status") or "").upper() != "ALLOW"
                or not bool(entry_risk.get("allowed"))
            ):
                risk_logger = globals().get("log_event_keepalive")
                if callable(risk_logger):
                    risk_logger(
                        "USA_PLUGIN_ENTRY_RISK_WAIT",
                        "🛡️ [USA STRATEGY PLUGIN] 방향은 확정됐지만 SOXL 완료 1분봉 진입위험 확인 전 매수 보류 "
                        f"| direction={score_direction} | risk={entry_risk.get('status') or 'WAIT'} "
                        f"| reasons={','.join(str(x) for x in (entry_risk.get('reasons') or [])[:4])}",
                        interval_sec=60,
                    )
        try:
            if session in {"DAY", "PREMARKET", "REGULAR", "AFTER"}:
                _market_regime_apply_direction("USA", result, now_kst=now_kst)
        finally:
            usa_market_state.pop("usa_active_entry_context", None)
            _market_regime_state_save()
    apply_elapsed = time.perf_counter() - apply_started

    input_ages = []
    for input_key in USA_ETF_INPUT_KEYS:
        row = snapshot.get(input_key)
        stamp = _safe_float((row or {}).get("timestamp"), 0.0)
        age_text = (
            f"{max(0.0, now_kst.timestamp() - stamp):.0f}s"
            if stamp > 0.0 else "NO_DATA"
        )
        input_ages.append(f"{input_key}:{age_text}")

    total_elapsed = time.perf_counter() - tick_started
    log_to_file(
        f"⏱️ [USA STRATEGY PLUGIN TIMING] {now_kst:%Y-%m-%d %H:%M:%S} KST "
        f"| fetch={fetch_elapsed:.2f}s"
        f" | score={score_elapsed:.2f}s"
        f" | shadow={shadow_elapsed:.2f}s"
        f" | publish={publish_elapsed:.2f}s"
        f" | order_check={apply_elapsed:.2f}s"
        f" | total={total_elapsed:.2f}s"
        f" | evaluated={bool(result.get('evaluated'))}"
        f" | status={result.get('status') or '-'}"
        f" | direction={result.get('direction') or '-'}"
        f" | ema_diagnostic=3m | timing_3m_bucket={result.get('usa_timing_3m_bucket') or 'DISABLED'}"
        f" | timing_3m_detail={result.get('usa_timing_3m_diagnostic') or 'BOS_ONLY'}"
        f" | inputs={' '.join(input_ages)}"
    )
    return result
def usa_market_regime_thread():
    """Run the single registered strategy plug-in only during valid exchange sessions."""
    log_to_file(
        "🇺🇸 [USA STRATEGY PLUGIN] 실행 예약 시작 "
        "| 분석시간=USA 거래일 DAY/PREMARKET/REGULAR/AFTER 세션만 "
        "| KIS DAY 시작=KST 10:00 (표준시/서머타임) | NY 20:00~21:00 거래소 휴지시간도 KIS DAY 경로로 분석 "
        "| 주말·미국 휴장일 및 KIS DAY 종료 후 분석 중단 "
        "| 공식 방향=trading_strategy.py 단일 모듈 | 미등록 시 WAIT "
        "| AUTO·계좌·주문·청산·손절·위험 게이트는 기존 실행 런타임이 담당 "
        "| AUTO=/auto 단일 스위치 (기본 OFF) "
        "| 주문·청산·잔고·미체결·위험 보호 루프는 별도 유지"
    )
    last_minute_key = ""
    last_window_active = None
    while True:
        try:
            now_kst = _as_kst_datetime()
            window_active = _market_regime_engine_window_active("USA", now_kst)
            if window_active != last_window_active:
                status = "ACTIVE" if window_active else "SUSPENDED"
                log_to_file(
                    f"🇺🇸 [USA STRATEGY PLUGIN] {status} "
                    f"| 거래 세션 기준 | 현재={now_kst:%Y-%m-%d %H:%M:%S} KST"
                )
                last_window_active = window_active
            if not window_active:
                last_minute_key = ""
                time.sleep(5.0)
                continue

            now_ny = now_kst.astimezone(ZoneInfo("America/New_York"))
            minute_key = now_ny.strftime("%Y%m%d%H%M")
            if minute_key != last_minute_key:
                _market_regime_usa_tick(
                    now_kst=now_kst,
                    force_fetch=False,
                    allow_fetch=True,
                )
                last_minute_key = minute_key
            time.sleep(1.0)
        except Exception as exc:
            log_event_keepalive(
                "USA_MARKET_REGIME_THREAD_ERROR",
                f"⚠️ [USA DECISION ENGINE] 평가 오류 — 다음 주기에 재시도: "
                f"{type(exc).__name__}: {exc}",
                interval_sec=60,
            )
            time.sleep(5.0)


def _usa_pattern_detect_v1_30m_slope(symbol, bars, now_value):
    """Detect the direction of SOXL's latest 30m using a 5m-close regression slope."""
    parsed = []
    for item in bars if isinstance(bars, list) else []:
        try:
            stamp = float(item.get("timestamp"))
            close = float(item.get("close"))
            low = float(item.get("low", close))
        except (AttributeError, TypeError, ValueError, OverflowError):
            continue
        if stamp > 0.0 and close > 0.0 and low > 0.0:
            parsed.append({"timestamp": stamp, "close": close, "low": low})
    if len(parsed) < 12:
        return {
            "pattern_id": "USA_30M_SLOPE_V1", "priority": 50,
            "valid": False, "state": "WAIT", "direction": "WAIT",
            "reason": f"완료 5분봉 부족({len(parsed)}/12)",
            "latest_ts": parsed[-1]["timestamp"] if parsed else 0.0,
        }

    window = parsed[-12:]
    latest_age = now_value - (window[-1]["timestamp"] + 300.0)
    if latest_age > 600.0:
        return {
            "pattern_id": "USA_30M_SLOPE_V1", "priority": 50,
            "valid": False, "state": "WAIT", "direction": "WAIT",
            "reason": f"최근 5분봉 지연({latest_age:.0f}초)",
            "latest_ts": window[-1]["timestamp"],
        }
    gaps = [
        window[index]["timestamp"] - window[index - 1]["timestamp"]
        for index in range(1, len(window))
    ]
    if any(gap < 240.0 or gap > 600.0 for gap in gaps):
        return {
            "pattern_id": "USA_30M_SLOPE_V1", "priority": 50,
            "valid": False, "state": "WAIT", "direction": "WAIT",
            "reason": "최근 1시간 구간에 5분봉 공백",
            "latest_ts": window[-1]["timestamp"],
        }

    lowest = min(item["low"] for item in window)
    tolerance = max(1e-9, abs(lowest) * 1e-7)
    low_indexes = [
        index for index, item in enumerate(window)
        if abs(item["low"] - lowest) <= tolerance
    ]
    low_index = low_indexes[0]
    # Seven closes span the midpoint close through the six bars in the latest half.
    closes = [window[5]["close"]] + [item["close"] for item in window[6:]]
    x_values = list(range(len(closes)))
    x_mean = sum(x_values) / len(x_values)
    y_mean = sum(closes) / len(closes)
    denominator = sum((x - x_mean) ** 2 for x in x_values)
    slope_per_bar = (
        sum((x - x_mean) * (y - y_mean) for x, y in zip(x_values, closes))
        / denominator if denominator > 0.0 else 0.0
    )
    slope_pct_30m = slope_per_bar * 6.0 / y_mean * 100.0 if y_mean > 0.0 else 0.0
    total_variance = sum((value - y_mean) ** 2 for value in closes)
    residual_variance = sum(
        (value - (y_mean + slope_per_bar * (x - x_mean))) ** 2
        for x, value in zip(x_values, closes)
    )
    r_squared = (
        max(0.0, min(1.0, 1.0 - residual_variance / total_variance))
        if total_variance > 1e-12 else 0.0
    )
    low_half = "앞 30분" if low_index < 6 else "뒤 30분"
    if slope_pct_30m >= 0.05:
        state, direction = "UP", "BULLISH"
        reason = f"최근 30분 회귀 기울기 상승 ({slope_pct_30m:+.2f}%; R²={r_squared:.2f})"
    elif slope_pct_30m <= -0.05:
        state, direction = "DOWN", "BEARISH"
        reason = f"최근 30분 회귀 기울기 하락 ({slope_pct_30m:+.2f}%; R²={r_squared:.2f})"
    else:
        state, direction = "NEUTRAL", "WAIT"
        reason = f"최근 30분 회귀 기울기가 기준 안쪽 ({slope_pct_30m:+.2f}%; R²={r_squared:.2f})"

    low_time = datetime.fromtimestamp(
        window[low_index]["timestamp"], timezone(timedelta(hours=9))
    ).strftime("%H:%M")
    return {
        "pattern_id": "USA_30M_SLOPE_V1", "priority": 50,
        "valid": True, "symbol": symbol, "state": state,
        "direction": direction, "reason": reason,
        "low": lowest, "low_time": low_time, "low_half": low_half,
        "change_pct": slope_pct_30m, "slope_pct_30m": slope_pct_30m,
        "slope_r_squared": r_squared, "current_price": window[-1]["close"],
        "latest_ts": window[-1]["timestamp"],
    }


def _usa_pattern_detect_v1_rapid(symbol, bars, now_value):
    """Use the existing completed-SOXL 1m/2m/3m rapid-move classifier."""
    if str(symbol or "").upper() != "SOXL":
        return {
            "pattern_id": "USA_RAPID_MOVE_V1", "priority": 100,
            "valid": False, "state": "WAIT", "direction": "WAIT",
            "reason": "급등락 패턴은 SOXL 전용",
        }
    rapid = dict(evaluate_usa_rapid_move(bars, now_ts=now_value) or {})
    if bool(rapid.get("confirmed")):
        direction = str(rapid.get("direction") or "WAIT").upper()
        state = "RAPID_UP" if direction == "BULLISH" else "RAPID_DOWN"
    elif bool(rapid.get("ready")):
        direction, state = "WAIT", "NEUTRAL"
    else:
        direction, state = "WAIT", "WAIT"
    return {
        **rapid,
        "pattern_id": "USA_RAPID_MOVE_V1",
        "priority": 100,
        "valid": bool(rapid.get("ready")),
        "state": state,
        "direction": direction,
        "reason": str(rapid.get("reason") or "급등락 자료 대기"),
    }


def _usa_pattern_detect_v1_short_term(symbol, bars, now_value):
    """Report a separate 15-minute countertrend move without changing the major trend."""
    parsed = []
    for item in bars if isinstance(bars, list) else []:
        try:
            stamp, close = float(item.get("timestamp")), float(item.get("close"))
        except (AttributeError, TypeError, ValueError, OverflowError):
            continue
        if stamp > 0 and close > 0:
            parsed.append({"timestamp": stamp, "close": close})
    if len(parsed) < 10:
        return {"valid": False, "state": "WAIT", "direction": "WAIT", "reason": f"15분 단기 추세 봉 부족({len(parsed)}/10)"}
    latest_stamp = parsed[-1]["timestamp"]
    age = now_value - (latest_stamp + 60.0)
    window = [bar for bar in parsed if bar["timestamp"] >= latest_stamp - 15.0 * 60.0]
    if age > 180.0 or len(window) < 10:
        return {"valid": False, "state": "WAIT", "direction": "WAIT", "latest_ts": latest_stamp, "reason": f"15분 단기 추세 대기(봉 {len(window)}, 지연 {age:.0f}초)"}
    gaps = [window[i]["timestamp"] - window[i - 1]["timestamp"] for i in range(1, len(window))]
    if any(gap > 150.0 or gap < 30.0 for gap in gaps):
        return {"valid": False, "state": "WAIT", "direction": "WAIT", "latest_ts": latest_stamp, "reason": "15분 단기 추세 구간에 분봉 공백"}
    first_close, last_close = window[0]["close"], window[-1]["close"]
    change_pct = (last_close / first_close - 1.0) * 100.0
    x_mean = (len(window) - 1) / 2.0
    y_mean = sum(bar["close"] for bar in window) / len(window)
    denom = sum((i - x_mean) ** 2 for i in range(len(window)))
    slope = sum((i - x_mean) * (bar["close"] - y_mean) for i, bar in enumerate(window)) / denom if denom else 0.0
    slope_pct = slope * (len(window) - 1) / y_mean * 100.0 if y_mean else 0.0
    if change_pct >= 0.25 and slope_pct > 0:
        state, direction, reason = "UP", "BULLISH", f"최근 15분 단기 상승 ({change_pct:+.2f}%)"
    elif change_pct <= -0.25 and slope_pct < 0:
        state, direction, reason = "DOWN", "BEARISH", f"최근 15분 단기 하락 ({change_pct:+.2f}%)"
    else:
        state, direction, reason = "NEUTRAL", "WAIT", f"최근 15분 단기 중립 ({change_pct:+.2f}%)"
    return {
        "pattern_id": "USA_SHORT_TERM_15M_V1", "valid": True,
        "state": state, "direction": direction, "reason": reason,
        "change_pct": change_pct, "slope_pct": slope_pct,
        "latest_ts": latest_stamp, "current_price": last_close,
    }


def _usa_pattern_detect_v1_pivots(symbol, bars, now_value):
    """Confirm local high/low pivots with four left bars and two right bars."""
    parsed = []
    for item in bars if isinstance(bars, list) else []:
        try:
            stamp = float(item.get("timestamp"))
            high = float(item.get("high"))
            low = float(item.get("low"))
            close = float(item.get("close"))
        except (AttributeError, TypeError, ValueError, OverflowError):
            continue
        if stamp > 0 and high > 0 and low > 0 and close > 0:
            parsed.append({"timestamp": stamp, "high": high, "low": low, "close": close})
    if len(parsed) < 8:
        return {"valid": False, "state": "WAIT", "direction": "WAIT", "reason": f"피봇 확정용 1분봉 부족({len(parsed)}/8)"}
    age = now_value - (parsed[-1]["timestamp"] + 60.0)
    if age > 180.0:
        return {"valid": False, "state": "WAIT", "direction": "WAIT", "latest_ts": parsed[-1]["timestamp"], "reason": f"최신 1분봉 지연({age:.0f}초)"}
    latest_stamp = parsed[-1]["timestamp"]
    window = [bar for bar in parsed if bar["timestamp"] >= latest_stamp - 100.0 * 60.0]
    if len(window) < 30:
        return {"valid": False, "state": "WAIT", "direction": "WAIT", "latest_ts": latest_stamp, "reason": f"왼쪽부터 추세를 볼 1분봉 부족({len(window)}/30)"}
    highs, lows = [], []
    left, right = 4, 2
    for index in range(left, len(window) - right):
        candle = window[index]
        neighbors = window[index-left:index] + window[index+1:index+right+1]
        if all(candle["high"] >= other["high"] for other in neighbors):
            highs.append({"index": index, "price": candle["high"], "timestamp": candle["timestamp"]})
        if all(candle["low"] <= other["low"] for other in neighbors):
            lows.append({"index": index, "price": candle["low"], "timestamp": candle["timestamp"]})
    high_pair = highs[-2:] if len(highs) >= 2 else []
    low_pair = lows[-2:] if len(lows) >= 2 else []
    def _pivot_sequence_trend(points):
        if len(points) < 3:
            return None
        # Judge the latest three confirmed swings so an older rally cannot mask a current turn.
        prices = [point["price"] for point in points[-3:]]
        changes = [right_price - left_price for left_price, right_price in zip(prices, prices[1:])]
        rising = sum(change > 0 for change in changes)
        falling = sum(change < 0 for change in changes)
        net_pct = (prices[-1] / prices[0] - 1.0) * 100.0
        required = max(1, int(len(changes) * 0.60 + 0.999))
        if net_pct <= -0.15 and falling >= required:
            return "DOWN"
        if net_pct >= 0.15 and rising >= required:
            return "UP"
        return "FLAT"
    high_trend = _pivot_sequence_trend(highs)
    low_trend = _pivot_sequence_trend(lows)
    window_change_pct = (window[-1]["close"] / window[0]["close"] - 1.0) * 100.0
    window_return_bias = (
        "BULLISH" if window_change_pct >= 0.40
        else "BEARISH" if window_change_pct <= -0.40
        else "WAIT"
    )
    if high_trend == "UP" and low_trend == "UP":
        trend_bias = "BULLISH"
        state, direction = "UP", "BULLISH"
        reason = (
            f"최근 확정 고점·저점 순서 상승 "
            f"(최근 100분 순변화 {window_change_pct:+.2f}%; 중간 하락은 구조 전환 전까지 무시)"
        )
    elif high_trend == "DOWN" and low_trend == "DOWN":
        trend_bias = "BEARISH"
        state, direction = "DOWN", "BEARISH"
        reason = (
            f"최근 확정 고점·저점 순서 하락 "
            f"(최근 100분 순변화 {window_change_pct:+.2f}%; 중간 반등은 구조 전환 전까지 무시)"
        )
    else:
        trend_bias = "WAIT"
        state, direction = "NEUTRAL", "WAIT"
        reason = (
            f"최근 확정 피봇 구조 미합의 "
            f"(고점={high_trend or '대기'}, 저점={low_trend or '대기'}; "
            f"100분 순변화={window_change_pct:+.2f}% 참고={window_return_bias})"
        )
    return {
        "pattern_id": "USA_PIVOT_STRUCTURE_V1", "valid": True,
        "state": state, "direction": direction, "reason": reason,
        "inverse_pivot_highs": high_pair, "regular_pivot_lows": low_pair,
        "inverse_pivot_trend": high_trend, "regular_pivot_trend": low_trend,
        "trend_bias": trend_bias, "window_change_pct": window_change_pct,
        "window_return_bias": window_return_bias,
        "latest_ts": parsed[-1]["timestamp"], "current_price": parsed[-1]["close"],
    }


def _usa_pattern_detect_v1_classic_30m(symbol, bars, now_value):
    """Detect completed-bar reversals/continuations within a short intraday window."""
    parsed = []
    for item in bars if isinstance(bars, list) else []:
        try:
            stamp, high, low, close = (float(item.get(key)) for key in ("timestamp", "high", "low", "close"))
        except (AttributeError, TypeError, ValueError, OverflowError):
            continue
        if stamp > 0 and high > 0 and low > 0 and close > 0:
            parsed.append({"timestamp": stamp, "high": high, "low": low, "close": close})
    if len(parsed) < 18:
        return {"valid": False, "state": "WAIT", "direction": "WAIT", "reason": f"고전패턴 1분봉 부족({len(parsed)}/18)"}
    age = now_value - (parsed[-1]["timestamp"] + 60.0)
    if age > 180.0:
        return {"valid": False, "state": "WAIT", "direction": "WAIT", "latest_ts": parsed[-1]["timestamp"], "reason": f"최신 1분봉 지연({age:.0f}초)"}
    latest_stamp = parsed[-1]["timestamp"]
    window = [bar for bar in parsed if bar["timestamp"] >= latest_stamp - 120.0 * 60.0]
    highs, lows = [], []
    for index in range(4, len(window) - 2):
        bar = window[index]
        left_bars, right_bars = window[index-4:index], window[index+1:index+3]
        if all(bar["high"] >= other["high"] for other in left_bars + right_bars):
            highs.append({"index": index, "price": bar["high"], "timestamp": bar["timestamp"]})
        if all(bar["low"] <= other["low"] for other in left_bars + right_bars):
            lows.append({"index": index, "price": bar["low"], "timestamp": bar["timestamp"]})
    close = window[-1]["close"]
    result = {"valid": True, "state": "NEUTRAL", "direction": "WAIT", "formation": "NONE", "reason": "30분 패턴 돌파 미확인", "latest_ts": window[-1]["timestamp"], "current_price": close}
    # Reversal patterns require a completed close through the intervening neckline.
    if len(highs) >= 2:
        pair = highs[-2:]
        valleys = [v["price"] for v in lows if pair[0]["index"] < v["index"] < pair[1]["index"]]
        similar = abs(pair[1]["price"] - pair[0]["price"]) / max(pair[0]["price"], pair[1]["price"]) <= 0.003
        if similar and valleys and close < min(valleys):
            result.update(state="DOUBLE_TOP", direction="BEARISH", formation="DOUBLE_TOP", reason="쌍봉 넥라인 하향 이탈 확인")
    if len(lows) >= 2:
        pair = lows[-2:]
        peaks = [h["price"] for h in highs if pair[0]["index"] < h["index"] < pair[1]["index"]]
        similar = abs(pair[1]["price"] - pair[0]["price"]) / max(pair[0]["price"], pair[1]["price"]) <= 0.003
        if similar and peaks and close > max(peaks):
            result.update(state="DOUBLE_BOTTOM", direction="BULLISH", formation="DOUBLE_BOTTOM", reason="쌍바닥 넥라인 상향 돌파 확인")
    if len(highs) >= 3:
        trio = highs[-3:]
        trio_vals = [p["price"] for p in trio]
        levels = [v["price"] for v in lows if trio[0]["index"] < v["index"] < trio[-1]["index"]]
        if len(levels) >= 2 and (max(trio_vals)-min(trio_vals))/sum(trio_vals)*3 <= 0.004 and close < min(levels):
            result.update(state="TRIPLE_TOP", direction="BEARISH", formation="TRIPLE_TOP", reason="삼중천장 지지선 하향 이탈 확인")
    if len(lows) >= 3:
        trio = lows[-3:]
        trio_vals = [p["price"] for p in trio]
        levels = [h["price"] for h in highs if trio[0]["index"] < h["index"] < trio[-1]["index"]]
        if len(levels) >= 2 and (max(trio_vals)-min(trio_vals))/sum(trio_vals)*3 <= 0.004 and close > max(levels):
            result.update(state="TRIPLE_BOTTOM", direction="BULLISH", formation="TRIPLE_BOTTOM", reason="삼중바닥 저항선 상향 돌파 확인")

    # Head-and-shoulders uses five alternating, confirmed pivots in a rolling 120-minute window.
    # A neckline close is required before it can affect official direction.
    ordered = [("H", point) for point in highs] + [("L", point) for point in lows]
    ordered.sort(key=lambda item: (item[1]["index"], item[0]))
    pivots = []
    for kind, point in ordered:
        if pivots and point["index"] == pivots[-1][1]["index"]:
            continue
        if pivots and kind == pivots[-1][0]:
            previous = pivots[-1][1]
            more_extreme = point["price"] > previous["price"] if kind == "H" else point["price"] < previous["price"]
            if more_extreme:
                pivots[-1] = (kind, point)
        else:
            pivots.append((kind, point))

    formations = []
    shoulder_tolerance = 0.012
    min_head_extension = 0.0035
    min_neck_depth = 0.0030
    min_leg_seconds = 180.0
    for offset in range(max(0, len(pivots) - 12), max(0, len(pivots) - 4)):
        seq = pivots[offset:offset + 5]
        if len(seq) != 5:
            continue
        kinds = "".join(item[0] for item in seq)
        points = [item[1] for item in seq]
        legs = [points[i + 1]["timestamp"] - points[i]["timestamp"] for i in range(4)]
        if any(gap < min_leg_seconds for gap in legs):
            continue
        if kinds == "HLHLH":
            left_shoulder, neckline_left, head, neckline_right, right_shoulder = [point["price"] for point in points]
            shoulder_delta = abs(right_shoulder - left_shoulder) / max(left_shoulder, right_shoulder)
            head_extension = (head - max(left_shoulder, right_shoulder)) / head
            neck_depth = (head - max(neckline_left, neckline_right)) / head
            if shoulder_delta > shoulder_tolerance or head_extension < min_head_extension or neck_depth < min_neck_depth:
                continue
            denominator = points[3]["index"] - points[1]["index"]
            if denominator <= 0:
                continue
            projected_neckline = neckline_left + (neckline_right - neckline_left) * (len(window) - 1 - points[1]["index"]) / denominator
            if projected_neckline <= 0:
                continue
            formations.append((points[4]["timestamp"], "HEAD_AND_SHOULDERS", projected_neckline, points, shoulder_delta))
        elif kinds == "LHLHL":
            left_shoulder, neckline_left, head, neckline_right, right_shoulder = [point["price"] for point in points]
            shoulder_delta = abs(right_shoulder - left_shoulder) / max(left_shoulder, right_shoulder)
            head_extension = (min(left_shoulder, right_shoulder) - head) / head
            neck_height = (min(neckline_left, neckline_right) - head) / head
            if shoulder_delta > shoulder_tolerance or head_extension < min_head_extension or neck_height < min_neck_depth:
                continue
            denominator = points[3]["index"] - points[1]["index"]
            if denominator <= 0:
                continue
            projected_neckline = neckline_left + (neckline_right - neckline_left) * (len(window) - 1 - points[1]["index"]) / denominator
            if projected_neckline <= 0:
                continue
            formations.append((points[4]["timestamp"], "INVERSE_HEAD_AND_SHOULDERS", projected_neckline, points, shoulder_delta))

    if formations:
        _, formation, neckline, points, shoulder_delta = max(formations, key=lambda item: item[0])
        right_shoulder_time = datetime.fromtimestamp(points[-1]["timestamp"], timezone(timedelta(hours=9))).strftime("%H:%M")
        if formation == "HEAD_AND_SHOULDERS":
            broken = close < neckline * 0.999
            candidate_state = "HEAD_AND_SHOULDERS_CANDIDATE"
            if broken:
                result.update(state="HEAD_AND_SHOULDERS", direction="WAIT", diagnostic_direction="BEARISH", diagnostic_only=True, formation=formation, reason=f"헤드앤숄더 확정: 오른쪽 어깨({right_shoulder_time}) 확인 후 목선 ${neckline:.2f} 종가 하향 이탈")
            else:
                result.update(state=candidate_state, direction="WAIT", diagnostic_direction="BEARISH", diagnostic_only=True, formation=formation, reason=f"헤드앤숄더 후보: 오른쪽 어깨({right_shoulder_time}) 확인; 목선 ${neckline:.2f} 하향 이탈 대기")
        else:
            broken = close > neckline * 1.001
            candidate_state = "INVERSE_HEAD_AND_SHOULDERS_CANDIDATE"
            if broken:
                result.update(state="INVERSE_HEAD_AND_SHOULDERS", direction="WAIT", diagnostic_direction="BULLISH", diagnostic_only=True, formation=formation, reason=f"역헤드앤숄더 확정: 오른쪽 어깨({right_shoulder_time}) 확인 후 목선 ${neckline:.2f} 종가 상향 돌파")
            else:
                result.update(state=candidate_state, direction="WAIT", diagnostic_direction="BULLISH", diagnostic_only=True, formation=formation, reason=f"역헤드앤숄더 후보: 오른쪽 어깨({right_shoulder_time}) 확인; 목선 ${neckline:.2f} 상향 돌파 대기")
        result.update(neckline=neckline, shoulder_tolerance_pct=shoulder_delta * 100.0, formation_pivots=[{"kind": kind, "price": point["price"], "timestamp": point["timestamp"]} for kind, point in zip("HLHLH" if formation == "HEAD_AND_SHOULDERS" else "LHLHL", points)])

    # Triangles use three confirmed pivots per side; direction waits for breakout.
    if result["direction"] == "WAIT" and result["formation"] == "NONE" and len(highs) >= 3 and len(lows) >= 3:
        hs, ls = highs[-3:], lows[-3:]
        high_change = (hs[-1]["price"] / hs[0]["price"] - 1.0) * 100.0
        low_change = (ls[-1]["price"] / ls[0]["price"] - 1.0) * 100.0
        high_flat = abs(high_change) <= 0.20
        low_flat = abs(low_change) <= 0.20
        if high_flat and low_change >= 0.20:
            resistance = sum(p["price"] for p in hs) / 3.0
            result.update(formation="ASCENDING_TRIANGLE", reason="상승삼각형 형성; 저항 돌파 대기")
            if close > resistance * 1.0005:
                result.update(state="ASCENDING_TRIANGLE", direction="BULLISH", reason="상승삼각형 저항 상향 돌파 확인")
        elif low_flat and high_change <= -0.20:
            support = sum(p["price"] for p in ls) / 3.0
            result.update(formation="DESCENDING_TRIANGLE", reason="하락삼각형 형성; 지지 이탈 대기")
            if close < support * 0.9995:
                result.update(state="DESCENDING_TRIANGLE", direction="BEARISH", reason="하락삼각형 지지 하향 이탈 확인")
        elif high_change <= -0.20 and low_change >= 0.20:
            result.update(formation="SYMMETRICAL_TRIANGLE", reason="대칭삼각형 수렴; 방향 돌파 대기")
            if close > hs[-1]["price"] * 1.0005:
                result.update(state="SYMMETRICAL_TRIANGLE_UP", direction="BULLISH", reason="대칭삼각형 상향 돌파 확인")
            elif close < ls[-1]["price"] * 0.9995:
                result.update(state="SYMMETRICAL_TRIANGLE_DOWN", direction="BEARISH", reason="대칭삼각형 하향 이탈 확인")

    # Flag-like continuation: strong pole, tight countertrend pause, then pole-direction breakout.
    if result["direction"] == "WAIT" and result["formation"] == "NONE" and len(window) >= 24:
        pole_start, pause_start = window[-24]["close"], window[-9]["close"]
        pole_pct = (pause_start / pole_start - 1.0) * 100.0 if pole_start > 0 else 0.0
        pause = window[-8:]
        pause_high = max(bar["high"] for bar in pause)
        pause_low = min(bar["low"] for bar in pause)
        pause_drift = (pause[-1]["close"] / pause[0]["close"] - 1.0) * 100.0
        if pole_pct >= 1.0 and abs(pause_drift) <= 0.6:
            result.update(formation="BULL_FLAG", reason="상승깃발 형성; 깃발 고점 돌파 대기")
            if close > pause_high:
                result.update(state="BULL_FLAG", direction="BULLISH", reason="상승깃발 상단 돌파 확인")
        elif pole_pct <= -1.0 and abs(pause_drift) <= 0.6:
            result.update(formation="BEAR_FLAG", reason="하락깃발 형성; 깃발 저점 이탈 대기")
            if close < pause_low:
                result.update(state="BEAR_FLAG", direction="BEARISH", reason="하락깃발 하단 이탈 확인")
    return {"pattern_id": "USA_CLASSIC_30M_V1", **result}


# Pattern modules are registered independently so new detectors can be added
# without rewriting the selection or official-direction code.
USA_PATTERN_DETECTORS_V1 = (
    {"pattern_id": "USA_RAPID_MOVE_V1", "priority": 100, "bar_interval": 1, "detector": _usa_pattern_detect_v1_rapid},
    {"pattern_id": "USA_CLASSIC_30M_V1", "priority": 80, "bar_interval": 1, "detector": _usa_pattern_detect_v1_classic_30m},
    {"pattern_id": "USA_SHORT_TERM_15M_V1", "priority": 40, "bar_interval": 1, "detector": _usa_pattern_detect_v1_short_term},
    {"pattern_id": "USA_PIVOT_STRUCTURE_V1", "priority": 70, "bar_interval": 1, "detector": _usa_pattern_detect_v1_pivots},
    {"pattern_id": "USA_30M_SLOPE_V1", "priority": 50, "bar_interval": 5, "detector": _usa_pattern_detect_v1_30m_slope},
)


def _usa_pattern_detect_v1(symbol, now_ts=None):
    """Run registered pattern modules and select the highest-priority signal."""
    now_value = float(now_ts if now_ts is not None else time.time())
    reader = globals().get("_symbol_market_db_get_bars")
    if not callable(reader):
        return {
            "symbol": symbol, "state": "WAIT", "direction": "WAIT",
            "valid": False, "reason": "KIS 분봉 DB 조회 함수 없음",
            "patterns": [], "selected_pattern": "PATTERN_DETECT_V1",
        }

    bars_by_interval = {}
    patterns = []
    for registration in sorted(
        USA_PATTERN_DETECTORS_V1,
        key=lambda item: int(item.get("priority", 0)),
        reverse=True,
    ):
        interval = int(registration.get("bar_interval", 1))
        if interval not in bars_by_interval:
            try:
                bars_by_interval[interval] = reader(
                    symbol, interval, max_bars=36 if interval == 5 else 180,
                    now_ts=now_value,
                )
            except Exception:
                bars_by_interval[interval] = []
        detector = registration.get("detector")
        try:
            detected = detector(symbol, bars_by_interval[interval], now_value)
        except Exception as exc:
            detected = {
                "valid": False, "state": "WAIT", "direction": "WAIT",
                "reason": f"{type(exc).__name__}: {str(exc)[:100]}",
            }
        pattern = dict(detected or {})
        pattern["pattern_id"] = str(registration.get("pattern_id") or "UNKNOWN_PATTERN")
        pattern["priority"] = int(registration.get("priority", 0))
        patterns.append(pattern)

    # Only confirmed structural patterns own the official direction. Rapid moves
    # and the separate 15m countertrend observer remain visible diagnostics.
    structural_ids = {
        "USA_PIVOT_STRUCTURE_V1",
        "USA_CLASSIC_30M_V1",
        "USA_30M_SLOPE_V1",
    }
    structural_patterns = [
        pattern for pattern in patterns
        if pattern.get("pattern_id") in structural_ids and pattern.get("valid")
    ]
    directional = [
        pattern for pattern in structural_patterns
        if str(pattern.get("direction") or "WAIT").upper() in {"BULLISH", "BEARISH"}
    ]
    selected = max(
        directional or structural_patterns,
        key=lambda item: item.get("priority", 0),
        default=None,
    )
    pivot_basis = next(
        (item for item in patterns if item.get("pattern_id") == "USA_PIVOT_STRUCTURE_V1"),
        {},
    )
    trend_bias = str(pivot_basis.get("trend_bias") or "WAIT").upper()
    if selected and trend_bias in {"BULLISH", "BEARISH"}:
        selected_direction = str(selected.get("direction") or "WAIT").upper()
        if selected_direction in {"BULLISH", "BEARISH"} and selected_direction != trend_bias:
            selected = dict(pivot_basis)
            selected["reason"] = (
                str(selected.get("reason") or "좌측 기준 추세 유지")
                + f" | 반대방향 구조 신호는 {trend_bias} 피봇 추세 안에서 제외"
            )
    if selected is None:
        selected = {
            "pattern_id": "PATTERN_DETECT_V1", "valid": False,
            "state": "WAIT", "direction": "WAIT",
            "reason": "; ".join(
                str(pattern.get("reason") or "")
                for pattern in patterns if pattern.get("reason")
            ) or "패턴 자료 대기",
            "latest_ts": max(
                (_safe_float(pattern.get("latest_ts"), 0.0) or 0.0 for pattern in patterns),
                default=0.0,
            ),
        }
    rapid_event = next(
        (item for item in patterns if item.get("pattern_id") == "USA_RAPID_MOVE_V1"),
        {},
    )
    rapid_direction = str(rapid_event.get("direction") or "WAIT").upper()
    selected_direction = str(selected.get("direction") or "WAIT").upper()
    if (
        bool(rapid_event.get("confirmed"))
        and rapid_direction in {"BULLISH", "BEARISH"}
        and rapid_direction != selected_direction
    ):
        selected = dict(selected)
        selected["reason"] = (
            str(selected.get("reason") or "구조 추세 대기")
            + " | 급등락은 단기 관찰 이벤트로만 표시"
        )
        selected["countertrend_rapid_event"] = dict(rapid_event)

    selected_ts = _safe_float(selected.get("timestamp"), None) or _safe_float(selected.get("latest_ts"), 0.0)
    return {
        **selected,
        "symbol": symbol,
        "patterns": patterns,
        "selected_pattern": str(selected.get("pattern_id") or "PATTERN_DETECT_V1"),
        "latest_ts": selected_ts,
        "rapid_move": next((p for p in patterns if p.get("pattern_id") == "USA_RAPID_MOVE_V1"), {}),
        "slope_pattern": next((p for p in patterns if p.get("pattern_id") == "USA_30M_SLOPE_V1"), {}),
        "pivot_pattern": next((p for p in patterns if p.get("pattern_id") == "USA_PIVOT_STRUCTURE_V1"), {}),
        "short_term_pattern": next((p for p in patterns if p.get("pattern_id") == "USA_SHORT_TERM_15M_V1"), {}),
    }


def _usa_30m_pattern_filter_evaluate(symbol, now_ts=None):
    """Compatibility wrapper; share the pattern detection engine with the observer."""
    return _usa_pattern_detect_v1(symbol, now_ts=now_ts)


def usa_30m_pattern_filter_thread():
    """Diagnostic-only rolling 30m/30m trend observer; no score, order, or sheet calls."""
    labels = {
        "UP": "🟢 상승중", "RAPID_UP": "🟢 🚀 급등", "DOWN": "🔴 하락중",
        "RAPID_DOWN": "🔴 📉 급락", "NEUTRAL": "🟡 중립", "WAIT": "⏳ 대기",
        "DOUBLE_TOP": "🔴 쌍봉 하락", "DOUBLE_BOTTOM": "🟢 쌍바닥 상승",
        "TRIPLE_TOP": "🔴 삼중천장 하락", "TRIPLE_BOTTOM": "🟢 삼중바닥 상승",
        "ASCENDING_TRIANGLE": "🟢 상승삼각형", "DESCENDING_TRIANGLE": "🔴 하락삼각형",
        "SYMMETRICAL_TRIANGLE_UP": "🟢 대칭삼각형 상향 돌파",
        "SYMMETRICAL_TRIANGLE_DOWN": "🔴 대칭삼각형 하향 이탈",
        "BULL_FLAG": "🟢 상승깃발 돌파", "BEAR_FLAG": "🔴 하락깃발 이탈",
        "HEAD_AND_SHOULDERS_CANDIDATE": "🟠 헤드앤숄더 후보(관찰 전용)",
        "HEAD_AND_SHOULDERS": "🟠 헤드앤숄더 목선 이탈(관찰 전용)",
        "INVERSE_HEAD_AND_SHOULDERS_CANDIDATE": "🟠 역헤드앤숄더 후보(관찰 전용)",
        "INVERSE_HEAD_AND_SHOULDERS": "🟠 역헤드앤숄더 목선 돌파(관찰 전용)",
    }
    log_to_file(
        "🔎 [PATTERN DETECTION ENGINE] 감시 예약 시작 | SOXL | 공식 방향 엔진 "
        "| PATTERN_DETECT_V1 | 주말·GAP·휴장일에는 분석 중단"
    )
    last_window_active = None
    last_log_signature = None
    last_telegram_signature = None
    last_telegram_at = 0.0
    while True:
        try:
            now_kst = _as_kst_datetime()
            window_active = _market_regime_engine_window_active("USA", now_kst)
            if window_active != last_window_active:
                label = "ACTIVE" if window_active else "SUSPENDED"
                log_to_file(
                    f"🔎 [PATTERN DETECTION ENGINE] {label} "
                    f"| 거래 세션 기준 | 현재={now_kst:%Y-%m-%d %H:%M:%S} KST"
                )
                last_window_active = window_active
            if not window_active:
                time.sleep(5.0)
                continue
            now_value = now_kst.timestamp()
            results = {
                "SOXL": _usa_30m_pattern_filter_evaluate("SOXL", now_ts=now_value)
            }
            overall = results["SOXL"]["state"]
            lines = [
                f"🔎 [PATTERN DETECTION ENGINE] 종합: {labels.get(overall, overall)}",
                "• 기준: 120분 구간 패턴 탐색 | 확정 피봇 구조 + 헤드앤숄더/역헤드앤숄더 목선 확인 + 급등락",
            ]
            for symbol in ("SOXL",):
                result = results[symbol]
                classic = next((item for item in result.get("patterns", []) if isinstance(item, dict) and item.get("pattern_id") == "USA_CLASSIC_30M_V1"), {})
                is_hs = str(classic.get("formation") or "").upper() in {"HEAD_AND_SHOULDERS", "INVERSE_HEAD_AND_SHOULDERS"}
                if result.get("low") is None:
                    detail = result.get("reason") or "자료 부족"
                else:
                    detail = (
                        f"최근 완료 5분봉 종가 ${result['current_price']:.2f} | "
                        f"1시간 저점 ${result['low']:.2f} "
                        f"({result['low_time']} KST, {result['low_half']}) | "
                        f"중간 종가 대비 {result['change_pct']:+.2f}% | "
                        f"{result['reason']}"
                    )
                lines.append(f"• {symbol}: {labels.get(result['state'], result['state'])} — {detail}")
                if is_hs:
                    hs_direction = "상승형" if str(classic.get("formation") or "").upper() == "INVERSE_HEAD_AND_SHOULDERS" else "하락형"
                    hs_detail = classic.get("reason") or "목선 확인 대기"
                    lines.append(f"  - 고전 패턴 참고({hs_direction}): {hs_detail}")
                rapid_event = result.get("rapid_move") if isinstance(result.get("rapid_move"), dict) else {}
                rapid_direction = str(rapid_event.get("direction") or "WAIT").upper()
                selected_direction = str(result.get("direction") or "WAIT").upper()
                if (
                    bool(rapid_event.get("confirmed"))
                    and rapid_direction in {"BULLISH", "BEARISH"}
                    and rapid_direction != selected_direction
                ):
                    rapid_label = "🟢 🚀 급등" if rapid_direction == "BULLISH" else "🔴 📉 급락"
                    lines.append(
                        f"• 급등락 관찰(공식 방향 미반영): {rapid_label} — "
                        f"{rapid_event.get('reason') or '급변 감지'}"
                    )
            lines.append("• 이 패턴 판정이 USA 공식 방향과 TRADING 워크시트에 동일하게 반영됩니다 | ETF 점수·반대방향 급등락은 참고값")
            message = "\n".join(lines)

            log_signature = (
                overall,
                tuple(
                    (
                        symbol,
                        results[symbol]["state"],
                        results[symbol].get("latest_ts", 0.0),
                        results[symbol].get("low_time", ""),
                    )
                    for symbol in ("SOXL",)
                ),
            )
            if log_signature != last_log_signature:
                log_to_file(message)
                last_log_signature = log_signature

            classic_pattern = next(
                (item for item in results["SOXL"].get("patterns", [])
                 if isinstance(item, dict) and item.get("pattern_id") == "USA_CLASSIC_30M_V1"),
                {},
            )
            hs_pivots = tuple(
                (str(point.get("kind") or ""), int(_safe_float(point.get("timestamp"), 0.0) or 0),
                 round(_safe_float(point.get("price"), 0.0) or 0.0, 3))
                for point in classic_pattern.get("formation_pivots", [])
                if isinstance(point, dict)
            )
            hs_signature = (
                str(classic_pattern.get("formation") or ""),
                str(classic_pattern.get("state") or ""),
                hs_pivots,
            )
            telegram_signature = (
                overall,
                results["SOXL"]["state"],
                hs_signature,
            )
            if telegram_signature != last_telegram_signature or now_value - last_telegram_at >= 1800.0:
                log_to_file(
                    "🔕 [30분 패턴 필터] 별도 텔레그램 전송 생략 "
                    "| PATTERN_DETECT_V1 공식 방향 메시지가 Telegram·TRADING 공통 발행"
                )
                last_telegram_signature = telegram_signature
                last_telegram_at = now_value
            time.sleep(30.0)
        except Exception as exc:
            log_to_file(
                "⚠️ [USA 30M PATTERN FILTER] 관찰 오류: "
                f"{type(exc).__name__}: {exc}"
            )
            time.sleep(30.0)


def install_market_regime_runtime(namespace):
    # Runtime functions are rebound into server.py's namespace. Keep a local
    # fallback for isolated tests and embedded consumers that do not install
    # the server's shared numeric helper.
    calibration_bindings = install_market_regime_calibration_runtime(namespace)
    namespace.setdefault("_safe_float", _safe_float)
    namespace.setdefault("re", re)
    namespace.setdefault(
        "_market_regime_usa_etf_quote_age",
        _market_regime_usa_etf_quote_age,
    )
    namespace.setdefault(
        "_market_regime_usa_strategy_display_fields",
        _market_regime_usa_strategy_display_fields,
    )
    namespace.setdefault("MARKET_DIRECTION_INVERSE_ETF_KEYS", MARKET_DIRECTION_INVERSE_ETF_KEYS)
    namespace.setdefault("MARKET_REGIME_STATE_LOCK", RLock())
    namespace.setdefault("USA_STEADY_TREND_REVERSAL_V1_ID", USA_STEADY_TREND_REVERSAL_V1_ID)
    namespace.setdefault("COMMON_PATTERN_ENGINE_ID", COMMON_PATTERN_ENGINE_ID)
    namespace.setdefault("COMMON_PATTERN_ENGINE_VERSION", COMMON_PATTERN_ENGINE_VERSION)
    namespace.setdefault("COMMON_PATTERN_PROCESS_START_TS", COMMON_PATTERN_PROCESS_START_TS)
    namespace.setdefault("SOXL_DIAGNOSTIC_VERSION", SOXL_DIAGNOSTIC_VERSION)
    namespace.setdefault("evaluate_multi_timeframe_trend", evaluate_multi_timeframe_trend)
    namespace.setdefault("format_multi_timeframe_trend", format_multi_timeframe_trend)
    namespace.setdefault(
        "USA_MULTI_TIMEFRAME_TREND_OBSERVER_STATE",
        {"last_log_bucket": None},
    )
    namespace.setdefault("observe_soxl_diagnostic", observe_soxl_diagnostic)
    namespace.setdefault("evaluate_common_pattern", evaluate_common_pattern)
    namespace.setdefault("usa_direction_change_window_kst", usa_direction_change_window_kst)
    namespace.setdefault("strategy_is_registered", strategy_is_registered)
    namespace.setdefault("USA_STR_PROCESS_START_TS", USA_STR_PROCESS_START_TS)
    namespace.setdefault("USA_STR_PROBABILITY_CACHE", USA_STR_PROBABILITY_CACHE)
    namespace.setdefault("KOR_STR_PROCESS_START_TS", KOR_STR_PROCESS_START_TS)
    namespace.setdefault("KOR_STR_PROBABILITY_CACHE", KOR_STR_PROBABILITY_CACHE)
    namespace.setdefault("MARKET_REGIME_ABCD_ID", MARKET_REGIME_ABCD_ID)
    namespace.setdefault("MARKET_REGIME_ABCD_STATE", {"KOR": {}, "USA": {}})
    namespace.setdefault("MARKET_REGIME_ABCD_LOG_KEYS", {"KOR": "", "USA": ""})
    namespace.setdefault("evaluate_market_regime_abcd", evaluate_market_regime_abcd)
    namespace.setdefault("format_market_regime_abcd", format_market_regime_abcd)
    namespace.setdefault("MARKET_REGIME_ABCD_LOOKBACK_BARS", MARKET_REGIME_ABCD_LOOKBACK_BARS)
    namespace.setdefault("is_market_selected", is_market_selected)
    namespace.setdefault("USA_ETF_DISPLAY_ORDER", USA_ETF_DISPLAY_ORDER)
    namespace.setdefault("USA_TIMING_CORE_KEYS", USA_TIMING_CORE_KEYS)
    namespace.setdefault("USA_TIMING_PRIMARY_KEYS", USA_TIMING_PRIMARY_KEYS)
    namespace.setdefault(
        "USA_TIMING_SUPPORT_MAX_STALE_BUCKETS",
        USA_TIMING_SUPPORT_MAX_STALE_BUCKETS,
    )
    namespace.setdefault("USA_TIMING_MIN_SCORE", USA_TIMING_MIN_SCORE)
    namespace.setdefault("USA_TIMING_CONFIRM_BARS", USA_TIMING_CONFIRM_BARS)
    names = (
        "_market_regime_record_confirmed_direction", "_market_regime_startup_direction_notice", "_market_regime_mode_selected", "_market_regime_engine_window_active", "_market_regime_engine_window_wait_result",
        "_market_regime_usa_vertex_reset_for_process_start",
        "_market_regime_usa_vertex_filter_process_bars",
        "_market_regime_kor_vertex_reset_for_process_start",
        "_market_regime_kor_vertex_filter_process_bars",
        "_market_regime_kor_vertex_detection_snapshot",
        "_market_regime_common_pattern_snapshot",
        "_market_regime_common_pattern_direction_fields",
        "_market_regime_usa_strategy_display_fields",
        "_market_regime_kor_str_observer_snapshot",
        "_market_regime_usa_timing_5m_alignment",
        "_market_regime_usa_timing_5m_bucket",
        "_market_regime_usa_vertex_direction_result",
        "_market_regime_state_default", "_market_regime_state_load",
        "_market_regime_state_save", "_market_regime_market_state",
        "_market_regime_local_clock", "_market_regime_position_direction",
        "_market_regime_exit_request_matches", "_market_regime_cancel_stale_usa_pending_flip",
        "_market_regime_auto_on_mismatch_exit",
        "_market_regime_direction_ticker", "_market_regime_timing_price_line",
        "_market_regime_log_confirmed_timing_sheet",
        "_market_regime_signal_message", "_market_regime_confirmation_progress",
        "_market_regime_direction_action",
        "_market_regime_status_message", "_market_regime_read_last_usa_status_message_from_log",
        "_market_regime_data_source_log_message", "_market_regime_score_diagnostic_log_message",
        "_market_regime_usa_etf_weighted_score",
        "_market_regime_usa_etf_confirmation_snapshot",
        "_market_regime_usa_etf_weighted_score_line",
        "_market_regime_usa_etf_weighted_score_trend_line",
        "_market_regime_usa_etf_price_change_snapshot",
        "_market_regime_etf_universe_log_message", "_market_regime_log_etf_universe_snapshot",
        "_market_regime_notify_fast_usa_timing",
        "_market_regime_notify_direction_change",
        "_market_regime_usa_vertex_seven_bar_state_log",
        "_market_regime_usa_vertex_detection_snapshot",
        "_market_regime_usa_str_probability_snapshot",
        "_market_regime_usa_str_event_diagnostic",
        "_market_regime_usa_steady_trend_reversal_snapshot",
        "_market_regime_usa_rapid_move_snapshot",
        "_market_regime_usa_rapid_move_strategy_signal",
        "_market_regime_usa_rapid_clear_pending_if_accepted",
        "_market_regime_usa_clear_strategy_pending",
        "_market_regime_usa_rapid_direction_result",
        "_market_regime_usa_steady_trend_reversal_direction_result",
        "_market_regime_usa_str_make_trade_signal",
        "_market_regime_usa_str_clear_pending_if_accepted",
        "_market_regime_usa_str_status_message",
        "_market_regime_usa_vertex_detection_basis_line",
        "_market_regime_usa_soxl_reference_quote",
        "_market_regime_usa_soxl_quote_text",
        "_market_regime_notify_usa_vertex_detection",
        "_market_regime_apply_usa_strategy_signal",
        "_market_regime_apply_usa_vertex_detection",
        "_market_regime_usa_vertex_is_direction_reversal",
        "_market_regime_publish_status",
        "_market_regime_try_buy", "_market_regime_usa_transition_action",
        "_market_regime_usa_neutral_confirmation",
        "_market_regime_clear_usa_neutral_score_state",
        "_market_regime_usa_neutral_score_exit_confirmation",
        "_market_regime_initial_entry_confirmation", "_market_regime_strategy_entry_allowed", "_market_regime_apply_direction",
        "_market_regime_kor_result",
        "_market_regime_flash_flip_action",
        "_market_regime_apply_kor_flash_crash",
        "_market_regime_kor_tick",
        "_market_regime_abcd_observe", "_market_regime_abcd_direction_result",
        "_market_regime_usa_flash_crash_snapshot",
        "_market_regime_apply_usa_flash_crash",
        "_market_regime_notify_usa_rapid_move",
        "_market_regime_usa_reconcile_position_state",
        "_market_regime_usa_reconcile_manual_sell",
        "_market_regime_usa_direction_priority",
        "_market_regime_usa_tick", "usa_market_regime_thread",
        "_usa_pattern_detect_v1_30m_slope", "_usa_pattern_detect_v1_rapid",
        "_usa_pattern_detect_v1_short_term", "_usa_pattern_detect_v1_pivots",
        "_usa_pattern_detect_v1_classic_30m",
        "_usa_pattern_detect_v1", "_usa_30m_pattern_filter_evaluate",
        "usa_30m_pattern_filter_thread",
    )
    # Rebound functions resolve globals from server.py, not this module.
    # Export shared helpers and input-key constants into that same namespace.
    return {
        "_safe_float": namespace["_safe_float"],
        "USA_ETF_INPUT_KEYS": USA_ETF_INPUT_KEYS,
        "USA_ETF_DISPLAY_ORDER": USA_ETF_DISPLAY_ORDER,
        "USA_PATTERN_DETECTORS_V1": USA_PATTERN_DETECTORS_V1,
        "KOR_US_CONTEXT_KEYS": KOR_US_CONTEXT_KEYS,
        "KOR_US_CONTEXT_DISPLAY_ORDER": KOR_US_CONTEXT_DISPLAY_ORDER,
        "USA_TIMING_CORE_KEYS": USA_TIMING_CORE_KEYS,
        "USA_TIMING_MIN_SCORE": USA_TIMING_MIN_SCORE,
        "USA_TIMING_CONFIRM_BARS": USA_TIMING_CONFIRM_BARS,
        "USA_VERTEX_SOXL_MAX_BAR_AGE_SEC": USA_VERTEX_SOXL_MAX_BAR_AGE_SEC,
        "USA_VERTEX_PROCESS_START_TS": USA_VERTEX_PROCESS_START_TS,
        "USA_STR_PROCESS_START_TS": USA_STR_PROCESS_START_TS,
        "USA_STEADY_TREND_REVERSAL_V1_ID": USA_STEADY_TREND_REVERSAL_V1_ID,
        "USA_RAPID_MOVE_V1_ID": USA_RAPID_MOVE_V1_ID,
        "KOR_VERTEX_PROCESS_START_TS": KOR_VERTEX_PROCESS_START_TS,
        "KOR_VERTEX_MAX_BAR_AGE_SEC": KOR_VERTEX_MAX_BAR_AGE_SEC,
        "KOR_STR_PROCESS_START_TS": KOR_STR_PROCESS_START_TS,
        "KOR_STR_PROBABILITY_CACHE": KOR_STR_PROBABILITY_CACHE,
        "MARKET_REGIME_ABCD_ID": MARKET_REGIME_ABCD_ID,
        "MARKET_REGIME_ABCD_VERSION": MARKET_REGIME_ABCD_VERSION,
        "MARKET_REGIME_ABCD_LOOKBACK_BARS": MARKET_REGIME_ABCD_LOOKBACK_BARS,
        "MARKET_REGIME_ABCD_STATE": namespace["MARKET_REGIME_ABCD_STATE"],
        "MARKET_REGIME_ABCD_LOG_KEYS": namespace["MARKET_REGIME_ABCD_LOG_KEYS"],
        "evaluate_market_regime_abcd": namespace["evaluate_market_regime_abcd"],
        "format_market_regime_abcd": namespace["format_market_regime_abcd"],
        "USA_VERTEX_DETECTION_STRATEGY_ID": USA_VERTEX_DETECTION_STRATEGY_ID,
        "USA_VERTEX_COORDINATOR_ID": USA_VERTEX_COORDINATOR_ID,
        "default_usa_vertex_coordinator_state": default_usa_vertex_coordinator_state,
        "analyze_usa_vertex_detection": analyze_usa_vertex_detection,
        "analyze_steady_trend_reversal_v1": analyze_steady_trend_reversal_v1,
        "USA_STEADY_TREND_REVERSAL_V1_ID": USA_STEADY_TREND_REVERSAL_V1_ID,
        "evaluate_kor_flash_crash": evaluate_kor_flash_crash,
        "evaluate_usa_rapid_move": evaluate_usa_rapid_move,
        "evaluate_usa_entry_risk": evaluate_usa_entry_risk,
        "CASH_WAIT": CASH_WAIT,
        "HOLD_SOXL": HOLD_SOXL,
        "HOLD_SOXS": HOLD_SOXS,
        "default_usa_position_state": default_usa_position_state,
        "usa_can_enter_after_exit": usa_can_enter_after_exit,
        "usa_prepare_exit": usa_prepare_exit,
        "usa_reconcile_position": usa_reconcile_position,
        "usa_record_entry_pending": usa_record_entry_pending,
        "usa_record_entry_rejected": usa_record_entry_rejected,
        "usa_source_timestamp": usa_source_timestamp,
        "dispatch_trade_event": dispatch_trade_event,
        "format_strategy_snapshot": format_strategy_snapshot,
        "is_strategy_signal": is_strategy_signal,
        "make_strategy_signal": make_strategy_signal,
        "make_trade_event": make_trade_event,
        **calibration_bindings,
        **{
            name: bind_server_function(globals()[name], namespace)
            for name in names
        },
    }