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

from multi_timeframe_trend_observer import (
    evaluate_multi_timeframe_trend,
    format_multi_timeframe_trend,
)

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

# Set once when this runtime module is imported by a new server process.
# Legacy USA VERTEX compatibility only; active USA STR state has its own process watermark.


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
    result["usa_direction_confirmation_count"] = 1 if mode == "USA" and direction_source == COMMON_PATTERN_ENGINE_ID else 0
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

        previous_common_pattern_state = {}
        for common_state_key in (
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
    score = _safe_float(result.get("score"), None)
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
        direction_algorithm in {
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
    result.update(
        _market_regime_common_pattern_direction_fields(
            "KOR", common_evaluation
        )
    )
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



def _market_regime_kor_tick(now_kst=None, market=None):
    """Publish and route the KOR completed-3m BOS official direction."""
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

def _market_regime_usa_clear_strategy_pending(strategy_name, now_kst=None):
    """Clear only one disabled strategy's queued signals; do not alter broker orders."""
    strategy = str(strategy_name or "").upper().strip()
    _local_now, _local_clock, session_date = _market_regime_local_clock("USA", _as_kst_datetime(now_kst))
    state = _market_regime_market_state("USA", session_date)
    if not isinstance(state, dict):
        return False
    if strategy not in {"STR", "AUTO", "USA_STEADY_TREND_REVERSAL_V1"}:
        return False
    # Re-enable starts with a fresh completed-bar bootstrap; never replay
    # structural events accumulated while AUTO was OFF.
    state.pop("usa_str_pending_events", None)
    state.pop("usa_steady_trend_reversal_v1_state", None)
    state["last_usa_str_snapshot_log_key"] = ""
    _market_regime_state_save()
    return True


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


def install_market_regime_runtime(namespace):
    # Runtime functions are rebound into server.py's namespace. Keep a local
    # fallback for isolated tests and embedded consumers that do not install
    # the server's shared numeric helper.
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
        "_market_regime_common_pattern_snapshot",
        "_market_regime_common_pattern_direction_fields",
        "_market_regime_usa_strategy_display_fields",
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
        "_market_regime_usa_clear_strategy_pending",
        "_market_regime_usa_soxl_reference_quote",
        "_market_regime_usa_soxl_quote_text",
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
        "_market_regime_usa_flash_crash_snapshot",
        "_market_regime_apply_usa_flash_crash",
        "_market_regime_notify_usa_rapid_move",
        "_market_regime_usa_reconcile_position_state",
        "_market_regime_usa_reconcile_manual_sell",
        "_market_regime_usa_tick", "usa_market_regime_thread",
    )
    # Rebound functions resolve globals from server.py, not this module.
    # Export shared helpers and input-key constants into that same namespace.
    return {
        "_safe_float": namespace["_safe_float"],
        "USA_ETF_INPUT_KEYS": USA_ETF_INPUT_KEYS,
        "USA_ETF_DISPLAY_ORDER": USA_ETF_DISPLAY_ORDER,
        "KOR_US_CONTEXT_KEYS": KOR_US_CONTEXT_KEYS,
        "KOR_US_CONTEXT_DISPLAY_ORDER": KOR_US_CONTEXT_DISPLAY_ORDER,
        "USA_TIMING_CORE_KEYS": USA_TIMING_CORE_KEYS,
        "USA_TIMING_MIN_SCORE": USA_TIMING_MIN_SCORE,
        "USA_TIMING_CONFIRM_BARS": USA_TIMING_CONFIRM_BARS,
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
        **{
            name: bind_server_function(globals()[name], namespace)
            for name in names
        },
    }