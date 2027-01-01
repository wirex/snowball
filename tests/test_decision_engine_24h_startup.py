"""Regression tests for scheduled KOR/USA BOS runtime windows and startup notices."""
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from server_runtime_source import load_server_runtime_source
import unittest

from market_regime_runtime import install_market_regime_runtime
from market_data_runtime import install_market_data_runtime
from trading_time_policy import get_trade_allowed_windows

ROOT = Path(__file__).resolve().parents[1]
SERVER = load_server_runtime_source()
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
FORECAST = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
EXIT = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")
TRADES = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
SCORES = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
STRATEGY = (ROOT / "market_regime_strategy.py").read_text(encoding="utf-8")
PLUGIN = (ROOT / "strategy_plugin.py").read_text(encoding="utf-8")
TELEGRAM = (ROOT / "telegram_notification_runtime.py").read_text(encoding="utf-8")
MARKET_DATA = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")


def _install_market_regime_runtime(namespace):
    """Install runtime functions while preserving explicit test dependency overrides."""
    overrides = dict(namespace)
    installed = install_market_regime_runtime(namespace)
    namespace.update(installed)
    namespace.update(overrides)
    return installed


class DecisionEngineScheduleAndStartupTests(unittest.TestCase):
    def test_all_runtime_versions_are_aligned(self):
        server_version_line = next(
            line for line in SERVER.splitlines() if line.startswith("# Version:")
        )
        version = server_version_line.split(":", 1)[1].strip()
        version_parts = version.split(".")
        self.assertEqual(len(version_parts), 3)
        self.assertTrue(all(part.isdigit() for part in version_parts))
        self.assertIn(f'VERSION = "{version}"', PLUGIN)
        self.assertIn(f'VERSION = "{version}"', TELEGRAM)
        self.assertIn(f"# Version: {version}", SERVER.splitlines()[:10])


    def test_kis_only_market_data_runtime_does_not_install_retired_provider_loader(self):
        namespace = {
            "CONFIG": {
                "DATABENTO_API_KEY": "retired-db-config",
                "ALPACA_API_KEY": "retired-alpaca-config",
                "ALPACA_API_SECRET": "retired-alpaca-secret",
            },
            "LIVE_CONFIG": {},
            "os": __import__("os"),
        }
        installed = install_market_data_runtime(namespace)

        # The active Decision Engine uses KIS ETF snapshots only. External
        # provider credential loading/fallback was deliberately retired.
        self.assertNotIn("_market_regime_provider_keys", installed)
        self.assertIn("_fetch_kis_usa_simple_snapshot", installed)
        self.assertIn("_fetch_kis_usa_instrument_snapshot", installed)
        self.assertTrue(callable(installed["_fetch_kis_usa_simple_snapshot"]))

    def test_market_analysis_windows_follow_exchange_sessions_and_calendar(self):
        from zoneinfo import ZoneInfo
        from usa_market_time import usa_session_from_kst

        kst = ZoneInfo("Asia/Seoul")
        ny = ZoneInfo("America/New_York")
        kor_holidays = {"2026-12-25"}
        usa_holidays = {"2026-12-25"}

        def calendar_open(mode, now_kst=None):
            if mode == "KOR":
                date_key = now_kst.strftime("%Y-%m-%d")
                return (now_kst.weekday() < 5 and date_key not in kor_holidays, "test calendar")
            exchange_date = now_kst.astimezone(ny).date()
            return (exchange_date.weekday() < 5 and exchange_date.isoformat() not in usa_holidays, "test calendar")

        namespace = {
            "_as_kst_datetime": lambda value=None: value,
            "dtime": dtime,
            "is_trading_day": calendar_open,
            "get_usa_session": usa_session_from_kst,
        }
        installed = _install_market_regime_runtime(namespace)
        is_active = installed["_market_regime_engine_window_active"]

        def at(year, month, day, hour, minute=0):
            return datetime(year, month, day, hour, minute, tzinfo=kst)

        # KOR: valid weekday, 08:00 inclusive through 15:30 exclusive.
        self.assertTrue(is_active("KOR", at(2026, 12, 21, 8, 0)))
        self.assertTrue(is_active("KOR", at(2026, 12, 21, 15, 29)))
        self.assertFalse(is_active("KOR", at(2026, 12, 21, 7, 59)))
        self.assertFalse(is_active("KOR", at(2026, 12, 21, 15, 30)))
        self.assertFalse(is_active("KOR", at(2026, 12, 19, 9, 0)))
        self.assertFalse(is_active("KOR", at(2026, 12, 25, 9, 0)))

        # Friday NY AFTER remains eligible on Saturday KST until 09:59 ST.
        self.assertTrue(is_active("USA", at(2026, 12, 19, 9, 59)))
        self.assertFalse(is_active("USA", at(2026, 12, 19, 10, 0)))  # NY 20:00 GAP
        self.assertFalse(is_active("USA", at(2026, 12, 19, 11, 0)))  # GAP continues
        self.assertFalse(is_active("USA", at(2026, 12, 20, 22, 30)))  # Sunday closed
        self.assertFalse(is_active("USA", at(2026, 12, 25, 23, 30)))  # US holiday
        self.assertFalse(is_active("WAIT", at(2026, 12, 21, 12, 0)))

        # During daylight time, Friday AFTER ends at 09:00 KST.
        self.assertTrue(is_active("USA", at(2026, 7, 18, 8, 59)))
        self.assertFalse(is_active("USA", at(2026, 7, 18, 9, 0)))


    def test_kor_scoring_receives_usa_session_and_session_changes_advance_bar_key(self):
        start = REGIME.index("def _market_regime_kor_result(")
        end = REGIME.index("def _market_regime_kor_tick(", start)
        kor_result = REGIME[start:end]

        self.assertIn('"usa_session": get_usa_session(now_kst)', kor_result)
        self.assertIn("session_key = (", kor_result)
        self.assertIn("snapshot['usa_session']", kor_result)
        self.assertIn("completed_bar_key = f\"{session_key}:{data_bar_key}\"", kor_result)

    def test_kor_worker_and_direct_engine_ticks_are_session_gated(self):
        worker_start = SERVER.index("def kor_decision_engine_thread():")
        worker_end = SERVER.index("DECISION_EXIT_POLL_LOCK =", worker_start)
        worker = SERVER[worker_start:worker_end]
        strategy_start = SERVER.index("def run_kor_decision_engine_tick(")
        strategy_end = SERVER.index("def run_kor_decision_engine_tick_serialized(", strategy_start)
        strategy = SERVER[strategy_start:strategy_end]
        tick_start = REGIME.index("def _market_regime_kor_tick(")
        tick_end = REGIME.index("def _market_regime_usa_tick(", tick_start)
        tick = REGIME[tick_start:tick_end]

        self.assertIn('"_market_regime_engine_window_active"', REGIME)
        self.assertIn('window_active = _market_regime_engine_window_active("KOR", now_kst)', worker)
        self.assertIn("분석시간=한국 거래일 08:00~15:30 KST", worker)
        self.assertIn('if not window_active or not _market_regime_mode_selected("KOR"):', worker)
        self.assertIn('_market_regime_engine_window_active("KOR", now)', strategy)
        self.assertIn('_market_regime_engine_window_active("KOR", now_kst)', tick)
        self.assertIn('if not _market_regime_mode_selected("KOR"):', strategy)
        self.assertIn('if not _market_regime_mode_selected("KOR"):', tick)
        self.assertIn('if not window_active or not _market_regime_mode_selected("KOR"):', worker)
        self.assertIn("_market_regime_engine_window_wait_result", strategy)
        self.assertIn("_market_regime_engine_window_wait_result", tick)
        self.assertIn("run_kor_decision_engine_tick_serialized(", worker)

    def test_startup_direction_notice_is_armed_before_market_workers_start(self):
        main_start = SERVER.index('if __name__ == "__main__":')
        startup = SERVER[main_start:]
        self.assertIn('LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] =', startup)
        self.assertIn('LIVE_CONFIG["_STARTUP_DIRECTION_WAIT_NOTICE_SENT"] = set()', startup)
        wait_notice_call = startup.index("_market_regime_startup_direction_notice(")
        wait_notice_at = startup.index("_startup_mode, None", wait_notice_call)
        self.assertGreater(wait_notice_at, startup.index("t_kor_decision.start()"))
        self.assertGreater(wait_notice_at, startup.index("t_usa_regime.start()"))
        self.assertLess(
            startup.index('LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] ='),
            startup.index("t_kor_decision.start()"),
        )
        self.assertLess(
            startup.index('LIVE_CONFIG["_STARTUP_DIRECTION_NOTICE_PENDING"] ='),
            startup.index("t_usa_regime.start()"),
        )
        self.assertIn("_market_regime_startup_direction_notice(mode, result", REGIME)
        self.assertIn(
            'mode for mode in ("KOR", "USA")',
            startup,
        )
        # Both selected markets must receive their saved-state snapshot.
        # USA's restored SOXL Vertex direction notice is independent of new signals
        # and never submits an order.
        self.assertIn('if _market_regime_mode_selected(mode)', startup)
        self.assertNotIn(
            'if mode == "KOR" and _market_regime_mode_selected(mode)',
            startup,
        )
        self.assertIn("_market_regime_mode_selected(mode)", startup)
        self.assertNotIn("_daily_risk_start_mode\n        or LIVE_CONFIG.get(\"CURRENT_MODE\")", startup)

        # The existing selection helper determines which markets are armed.
        routing = install_market_regime_runtime({
            "LIVE_CONFIG": {
                "SHEET_CURRENT_MODE": "AUTO",
                "RAW_CURRENT_MODE": "AUTO",
                "CURRENT_MODE": "USA",
                "DUAL_MARKET_MONITOR_ENABLED": True,
            },
            "CURRENT_MODE": "USA",
        })
        is_selected = routing["_market_regime_mode_selected"]
        armed = {mode for mode in ("KOR", "USA") if is_selected(mode)}
        self.assertEqual(armed, {"KOR", "USA"})

        # Explicit single-market selection remains single-market.
        routing = install_market_regime_runtime({
            "LIVE_CONFIG": {
                "SHEET_CURRENT_MODE": "USA",
                "RAW_CURRENT_MODE": "USA",
                "CURRENT_MODE": "USA",
                "DUAL_MARKET_MONITOR_ENABLED": True,
            },
            "CURRENT_MODE": "USA",
        })
        is_selected = routing["_market_regime_mode_selected"]
        armed = {mode for mode in ("KOR", "USA") if is_selected(mode)}
        self.assertEqual(armed, {"USA"})

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_startup_direction_notice_never_writes_to_trading_sheet(self):
        sent_messages = []
        now_kst = datetime(2026, 12, 9, 14, 40, tzinfo=timezone(timedelta(hours=9)))
        pending = {"USA"}
        namespace = {
            "LIVE_CONFIG": {"_STARTUP_DIRECTION_NOTICE_PENDING": pending},
            "_as_kst_datetime": lambda value=None: value or now_kst,
            "_market_regime_mode_selected": lambda _mode: True,
            "get_usa_session": lambda _now=None: "DAY",
            "send_telegram_message": lambda message, **_kwargs: sent_messages.append(message) or True,
            "log_to_file": lambda _message: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        notice = _install_market_regime_runtime(namespace)["_market_regime_startup_direction_notice"]
        self.assertTrue(notice("USA", None, now_kst=now_kst))
        self.assertEqual(pending, set())
        self.assertEqual(len(sent_messages), 1)
        self.assertIn("MARKET_REGIME_DETECTOR_V1", sent_messages[0])
        self.assertIn("WAIT", sent_messages[0])
        self.assertNotIn("현재 방향: BULLISH", sent_messages[0])
        self.assertNotIn("현재 방향: BEARISH", sent_messages[0])

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_startup_wait_notice_consumes_pending_and_never_replays_as_late_startup(self):
        sent_messages = []
        now_kst = datetime(2026, 12, 9, 14, 40, tzinfo=timezone(timedelta(hours=9)))
        pending = {"USA"}
        namespace = {
            "LIVE_CONFIG": {"_STARTUP_DIRECTION_NOTICE_PENDING": pending},
            "_as_kst_datetime": lambda value=None: value or now_kst,
            "_market_regime_mode_selected": lambda _mode: True,
            "get_usa_session": lambda _now=None: "DAY",
            "send_telegram_message": lambda message, **_kwargs: sent_messages.append(message) or True,
            "log_to_file": lambda _message: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        notice = _install_market_regime_runtime(namespace)["_market_regime_startup_direction_notice"]
        self.assertTrue(notice("USA", None, now_kst=now_kst))
        self.assertEqual(pending, set())
        self.assertEqual(len(sent_messages), 1)
        self.assertIn("재시작 후 ABCD 방향 재계산 대기", sent_messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", sent_messages[0])
        fresh_direction = {"direction": "BULLISH", "final_trade_signal": "BULLISH"}
        self.assertFalse(notice("USA", fresh_direction, now_kst=now_kst))
        self.assertEqual(len(sent_messages), 1)

    def test_startup_wait_delivery_failure_keeps_pending_for_retry(self):
        send_results = iter((False, True))
        sent_messages = []
        now_kst = datetime(
            2026, 12, 9, 14, 40, tzinfo=timezone(timedelta(hours=9))
        )
        pending = {"USA"}

        namespace = {
            "LIVE_CONFIG": {"_STARTUP_DIRECTION_NOTICE_PENDING": pending},
            "_as_kst_datetime": lambda value=None: value or now_kst,
            "_market_regime_mode_selected": lambda _mode: True,
            "_market_regime_state_load": lambda: {
                "markets": {"KOR": {}, "USA": {}},
                "state_load_error": False,
            },
            "_safe_float": lambda value, default=None: (
                float(value) if value is not None else default
            ),
            "get_usa_session": lambda _now=None: "DAY",
            "send_telegram_message": lambda message, **_kwargs: (
                sent_messages.append(message) or next(send_results)
            ),
            "log_to_sheet_col": lambda *_args, **kwargs: (
                kwargs.get("on_complete", lambda *_a, **_k: None)(True) or True
            ),
            "COL_SUMM": 14,
            "log_to_file": lambda _message: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        notice = _install_market_regime_runtime(namespace)[
            "_market_regime_startup_direction_notice"
        ]

        self.assertFalse(notice("USA", None, now_kst=now_kst))
        self.assertEqual(pending, {"USA"})
        self.assertTrue(notice("USA", None, now_kst=now_kst))
        self.assertEqual(pending, set())
        self.assertEqual(len(sent_messages), 2)

    def test_explicit_sheet_market_selection_gates_the_unselected_engine(self):
        namespace = {
            "LIVE_CONFIG": {
                "SHEET_CURRENT_MODE": "USA",
                "RAW_CURRENT_MODE": "USA",
                "CURRENT_MODE": "USA",
                "DUAL_MARKET_MONITOR_ENABLED": True,
            },
            "CURRENT_MODE": "USA",
        }
        selected = _install_market_regime_runtime(namespace)["_market_regime_mode_selected"]
        self.assertFalse(selected("KOR"))
        self.assertTrue(selected("USA"))

        # AUTO deliberately restores dual monitoring; an explicit /mode wins over it.
        namespace["LIVE_CONFIG"]["SHEET_CURRENT_MODE"] = "AUTO"
        namespace["LIVE_CONFIG"]["RAW_CURRENT_MODE"] = "AUTO"
        self.assertTrue(selected("KOR"))
        self.assertTrue(selected("USA"))
        namespace["LIVE_CONFIG"]["MANUAL_MODE_OVERRIDE"] = "KOR"
        self.assertTrue(selected("KOR"))
        self.assertFalse(selected("USA"))

    def test_kor_worker_uses_decision_engine_names_not_vwap_strategy_names(self):
        self.assertIn("def kor_decision_engine_thread():", SERVER)
        self.assertIn("def run_kor_decision_engine_tick(", SERVER)
        self.assertIn("def run_kor_decision_engine_tick_serialized(", SERVER)
        self.assertNotIn("def kor_session_vwap_thread():", SERVER)
        self.assertNotIn("def run_kor_session_vwap_strategy(", SERVER)
        # Keep the existing on-disk path to preserve safe legacy-position migration.
        self.assertIn("KOR_DECISION_CONTEXT_STATE_PATH", SERVER)
        self.assertNotIn("KOR_VWAP_STATE_PATH", SERVER)
        self.assertIn('kor_vwap_strategy_state.json', SERVER)

    def test_usa_worker_and_direct_tick_are_limited_to_valid_exchange_sessions(self):
        start = REGIME.index("def usa_market_regime_thread():")
        end = REGIME.index("def install_market_regime_runtime(", start)
        worker = REGIME[start:end]
        tick_start = REGIME.index("def _market_regime_usa_tick(")
        tick_end = REGIME.index("def usa_market_regime_thread(", tick_start)
        tick = REGIME[tick_start:tick_end]
        self.assertIn('_market_regime_engine_window_active("USA", now_kst)', worker)
        self.assertIn("USA 거래일 DAY/PREMARKET/REGULAR/AFTER 세션만", worker)
        self.assertIn("if not window_active:", worker)
        self.assertIn("time.sleep(5.0)", worker)
        self.assertIn('session in {"DAY", "PREMARKET", "REGULAR", "AFTER"}', tick)
        self.assertIn('_market_regime_apply_direction("USA", result', tick)
        self.assertIn('_market_regime_engine_window_active("USA", now_kst)', tick)

    @unittest.skip("Retired USA minute-score path; PIVOT_BREAKOUT_V1 has dedicated 3-minute strategy tests.")
    def test_usa_evaluates_each_completed_minute_with_native_five_minute_trend(self):
        worker_start = REGIME.index("def usa_market_regime_thread():")
        worker_end = REGIME.index("def install_market_regime_runtime(", worker_start)
        worker = REGIME[worker_start:worker_end]
        tick_start = REGIME.index("def _market_regime_usa_tick(")
        tick_end = REGIME.index("def usa_market_regime_thread(", tick_start)
        tick = REGIME[tick_start:tick_end]

        # The worker evaluates once per New York minute and passes fresh KIS
        # minute timestamps into the common Decision Engine.
        self.assertIn('minute_key = now_ny.strftime("%Y%m%d%H%M")', worker)
        self.assertIn("if minute_key != last_minute_key:", worker)
        self.assertIn("_market_regime_usa_tick(", worker)
        self.assertIn("str(int(stamp) // 60)", tick)
        self.assertIn('DECISION_ENGINE.evaluate_minute(', tick)
        self.assertIn('"USA", completed_bar_key, snapshot=snapshot', tick)
        self.assertNotIn('snapshot["off_session"]', tick)
        self.assertNotIn("USA_LIVE_ETF_FRESHNESS_SEC", SCORES)
        self.assertNotIn("_usa_support_freshness_profile", SCORES)
        self.assertNotIn("freshness_fallbacks", SCORES)
        self.assertNotIn("route_freshness_limit", MARKET_DATA)
        self.assertNotIn('else "STALE" if route_age', MARKET_DATA)
        self.assertNotIn("trend_age_sec <= 72.0 * 3600.0", MARKET_DATA)

        # Each instrument fetch uses persistent per-symbol DB state and
        # calculates both momentum and native trend from rows read back from SQLite.
        instrument_start = MARKET_DATA.index("def _fetch_kis_usa_instrument_snapshot(")
        instrument_end = MARKET_DATA.index("def _fetch_kis_usa_macro_etf_snapshots(", instrument_start)
        instrument = MARKET_DATA[instrument_start:instrument_end]
        self.assertIn("for interval_minutes in (5, 1):", instrument)
        self.assertIn('"NMIN": str(interval_minutes)', instrument)
        self.assertIn("_symbol_market_db_should_fetch(", instrument)
        self.assertIn("_symbol_market_db_record_fetch(", instrument)
        self.assertIn("_symbol_market_db_upsert_bars(", instrument)
        self.assertIn("_symbol_market_db_get_bars(", instrument)
        self.assertNotIn("_USA_KIS_5M_TREND_CACHE", instrument)
        self.assertNotIn("_USA_KIS_1M_BAR_CACHE", instrument)
        self.assertIn("bar_interval_minutes=1", instrument)
        self.assertIn("bar_interval_minutes=5", instrument)
        self.assertIn('"change_1m_pct": change_1m', STRATEGY)
        self.assertIn("def _factor_signal(", SCORES)
        self.assertIn("trend_share * trend_signal + momentum_share * momentum", SCORES)
        self.assertIn("trend_weight=trend_weight", SCORES)
        self.assertIn("momentum_weight=momentum_weight", SCORES)
        self.assertIn("time.perf_counter()", tick)
        self.assertIn("[USA DECISION ENGINE TIMING]", tick)
        self.assertIn("fetch={fetch_elapsed:.2f}s", tick)
        self.assertIn("order_check={apply_elapsed:.2f}s", tick)

    def test_order_router_has_an_independent_engine_window_guard(self):
        self.assertIn("_market_regime_engine_window_active(mode, now_kst)", REGIME)
        self.assertIn("if not _market_regime_engine_window_active(mode, now_kst):", REGIME)
        self.assertIn('_kor_trade_window = get_trade_allowed_windows(LIVE_CONFIG)["KOR"]', REGIME)
        self.assertIn('if mode == "KOR" and local_clock < entry_start:', REGIME)
        self.assertNotIn("if local_clock < entry_start:", REGIME)
        self.assertIn('if not is_regular_auto_trade_session(mode, "BUY", now_kst):', REGIME + SERVER)
        self.assertIn('if not is_regular_auto_trade_session(mode, "SELL", now_kst):', EXIT)
        self.assertIn("if is_observation_mode():", SERVER)

    def test_kor_and_usa_have_no_legacy_fixed_clock_or_date_exit_triggers(self):
        poll_start = SERVER.index("def _decision_engine_poll_positions(")
        poll_end = SERVER.index("def decision_engine_exit_monitor_thread(", poll_start)
        poller = SERVER[poll_start:poll_end]
        self.assertNotIn("EOD_15_15", poller)
        self.assertNotIn("OVERNIGHT_SAFETY_EXIT", poller)
        self.assertIn('saved_reason.startswith(("EOD_", "OVERNIGHT_"))', poller)
        self.assertIn("strategy or risk exits", poller)

        exit_start = EXIT.index("def _decision_engine_process_exit(")
        exit_end = EXIT.index("def install_position_exit_runtime(", exit_start)
        exit_manager = EXIT[exit_start:exit_end]
        self.assertNotIn("entry_session_date", exit_manager)
        self.assertNotIn("EOD_15_15", exit_manager)
        self.assertNotIn("OVERNIGHT_SAFETY_EXIT", exit_manager)
        self.assertIn('saved_reason.startswith(("EOD_", "OVERNIGHT_"))', exit_manager)

        # The old check_market_time router and virtual-observation portfolio were unreachable.
        self.assertNotIn("def check_market_time():", SERVER)
        self.assertNotIn("def record_usa_observation_virtual_signal(", SERVER)
        self.assertNotIn("def format_kor_observation_virtual_daily_summary(", SERVER)
        self.assertNotIn("def format_usa_observation_virtual_daily_summary(", SERVER)
        self.assertIn("def _market_close_liquidation_tick(", SERVER)
        self.assertIn("get_market_close_window(mode, now_kst, LIVE_CONFIG)", SERVER)
        self.assertIn("KOR 워크시트 CLOSE+10분 청산", SERVER)
        self.assertIn("미국 KIS DAY 종료", SERVER)
        self.assertIn("보유 포지션 유지", SERVER)
        self.assertNotIn("USA_AFTER_CLOSE_2", SERVER)
        self.assertNotIn("_USA_AFTER_LIQUIDATION_DONE_DATE", SERVER)
        close_start = SERVER.index("def _market_close_liquidation_tick(")
        close_end = SERVER.index("\ndef decision_engine_exit_monitor_thread(", close_start)
        close_runner = SERVER[close_start:close_end]
        self.assertIn('if mode == "USA":\n        return False', close_runner)
        self.assertIn("get_market_close_window(mode, now_kst, LIVE_CONFIG)", close_runner)
        self.assertNotIn('_market_close_liquidation_tick("USA", now_kst)', SERVER)

        self.assertNotIn("def close_all_positions_at_market_close(", SERVER)
        self.assertNotIn("def _close_manual_positions_at_market_close(", SERVER)

    def test_kor_session_context_rollover_preserves_a_tracked_holding(self):
        start = SERVER.index("def kor_decision_context_reset_for_session(")
        end = SERVER.index("def analyze_kor_usdkrw_trend(", start)
        reset = SERVER[start:end]
        self.assertIn('old_position = current.get("position")', reset)
        self.assertIn('next_state["position"] = dict(old_position)', reset)
        self.assertIn('next_state["overnight_position"] = True', reset)


    def test_first_entry_requires_two_distinct_same_direction_samples(self):
        installed = install_market_regime_runtime({})
        confirm = installed["_market_regime_initial_entry_confirmation"]
        state = {}
        self.assertFalse(confirm(state, "BULLISH", 2))
        self.assertEqual(state["candidate_count"], 1)
        self.assertTrue(confirm(state, "BULLISH", 2))
        self.assertEqual(state["candidate_count"], 2)

        # A direction change restarts confirmation at sample one.
        self.assertFalse(confirm(state, "BEARISH", 2))
        self.assertEqual(state["candidate_count"], 1)
        self.assertTrue(confirm(state, "BEARISH", 2))
        self.assertFalse(confirm(state, "NEUTRAL", 2))
        self.assertEqual(state["candidate_count"], 0)

        apply_start = REGIME.index("def _market_regime_apply_direction(")
        apply_end = REGIME.index("def _market_regime_kor_result(", apply_start)
        apply_direction = REGIME[apply_start:apply_end]
        self.assertIn("_market_regime_initial_entry_confirmation(", apply_direction)
        self.assertIn("MARKET_REGIME_INITIAL_CONFIRM_", apply_direction)

    def test_usa_neutral_exit_uses_direction_aware_score_deterioration(self):
        installed = install_market_regime_runtime({})
        confirm = installed["_market_regime_usa_neutral_score_exit_confirmation"]

        bullish = {}
        # The trading algorithm must continue counting NEUTRAL -> NEUTRAL
        # on distinct completed bars, even though Telegram stays silent.
        self.assertFalse(confirm(bullish, "BULLISH", 5.0))
        self.assertEqual(bullish["candidate_count"], 1)
        self.assertFalse(confirm(bullish, "BULLISH", 8.0))  # NEUTRAL -> NEUTRAL; rebound keeps holding
        self.assertEqual(bullish["candidate_count"], 2)
        self.assertEqual(bullish["neutral_reference_score"], 8.0)
        self.assertFalse(confirm(bullish, "BULLISH", 8.0))  # same state/score; keep holding
        self.assertEqual(bullish["candidate_count"], 3)
        self.assertTrue(confirm(bullish, "BULLISH", 7.0))   # same state, score deteriorates: exit
        self.assertEqual(bullish["candidate_count"], 4)
        self.assertTrue(confirm(bullish, "BULLISH", 6.0))   # sticky until exit completes

        bearish = {}
        self.assertFalse(confirm(bearish, "BEARISH", -5.0))
        self.assertFalse(confirm(bearish, "BEARISH", -8.0))  # more bearish: keep holding
        self.assertEqual(bearish["neutral_reference_score"], -8.0)
        self.assertFalse(confirm(bearish, "BEARISH", -8.0))  # unchanged: keep holding
        self.assertTrue(confirm(bearish, "BEARISH", -7.0))   # rising score: exit
        self.assertTrue(confirm(bearish, "BEARISH", -6.0))   # sticky until exit completes

        # Missing/non-finite scores reset the comparison instead of causing an exit.
        self.assertFalse(confirm(bearish, "BEARISH", None))
        self.assertIsNone(bearish["neutral_reference_score"])
        self.assertFalse(bearish["neutral_score_exit_triggered"])

        # Recovery to the held direction clears the rolling neutral comparison.
        clear = installed["_market_regime_clear_usa_neutral_score_state"]
        clear(bullish)
        self.assertIsNone(bullish["neutral_reference_score"])
        self.assertFalse(bullish["neutral_score_exit_triggered"])

        apply_start = REGIME.index("def _market_regime_apply_direction(")
        apply_end = REGIME.index("def _market_regime_kor_result(", apply_start)
        apply_direction = REGIME[apply_start:apply_end]
        self.assertIn("_market_regime_usa_neutral_score_exit_confirmation(", apply_direction)
        self.assertIn("MARKET_REGIME_NEUTRAL_SCORE_DETERIORATION", apply_direction)
        self.assertIn("if not isinstance(position, dict):", apply_direction)
        self.assertIn("_market_regime_clear_usa_neutral_score_state(market_state)", apply_direction)

    def test_position_exit_monitor_remains_independent_of_scoring_windows(self):
        start = SERVER.index("def decision_engine_exit_monitor_thread():")
        end = SERVER.index("def ", start + 10)
        worker = SERVER[start:end]
        self.assertIn('_decision_engine_poll_positions("KOR", now_kst)', worker)
        self.assertIn('_decision_engine_poll_positions("USA", now_kst)', worker)
        self.assertIn("while True:", worker)

    def test_weekend_market_window_gate_does_not_disable_exit_monitor_or_telegram(self):
        worker_start = SERVER.index("def decision_engine_exit_monitor_thread():")
        worker_end = SERVER.index("def ", worker_start + 10)
        exit_worker = SERVER[worker_start:worker_end]
        main_start = SERVER.index('if __name__ == "__main__":')
        startup = SERVER[main_start:]
        self.assertIn('t_tele = threading.Thread(target=telegram_command_thread', startup)
        self.assertIn('t_decision_exit = threading.Thread(target=decision_engine_exit_monitor_thread', startup)
        self.assertIn('t_tele.start()', startup)
        self.assertIn('t_decision_exit.start()', startup)
        self.assertNotIn("_market_regime_engine_window_active", exit_worker)

    def test_startup_session_notices_are_file_only_not_trading_sheet(self):
        self.assertGreaterEqual(SERVER.count("notify_market_session_boundaries()"), 3)
        notice_start = SERVER.index("def notify_market_session_boundaries():")
        notice_end = SERVER.index("def is_usa_open_warmup_active(", notice_start)
        notice = SERVER[notice_start:notice_end]
        self.assertNotIn("send_telegram_message(", notice)
        self.assertIn("log_to_file(message)", notice)
        self.assertNotIn("log_to_sheet_col(", notice)
        self.assertNotIn('("SHEET",)', notice)
        self.assertIn("channels=FILE", notice)
        self.assertIn("notify_market_session_boundaries()", SERVER[SERVER.index("_system_start_msg ="):])
        self.assertIn("USA DAY/PRE/REG/AFTER 지원 세션에서 BUY/SELL 허용; 시간 기반 매도전용·강제청산 없음", SERVER)
        self.assertIn("ST는 KST 10:00~익일 10:00 연속 세션; DST는 09:00~10:00 KIS/NYSE GAP 제외", SERVER)
        self.assertIn("서버·Telegram·보유포지션 보호/청산 감시는 계속 유지", SERVER)

    def test_telegram_allows_confirmed_market_timing_regardless_of_session(self):
        telegram_runtime = (ROOT / "telegram_notification_runtime.py").read_text(encoding="utf-8")
        start = telegram_runtime.index("def send_telegram_message(")
        end = telegram_runtime.index("def ", start + 10)
        send = telegram_runtime[start:end]
        self.assertIn("_telegram_market_timing", send)
        self.assertIn("or _telegram_market_timing", send)
        self.assertIn("not _telegram_market_timing", send)
        self.assertNotIn("or _telegram_session_boundary", send)
        self.assertIn("or _telegram_decision_status", send)
        self.assertIn("and not _telegram_decision_status", send)

    def test_session_notice_uses_dynamic_worksheet_order_windows(self):
        notice_start = SERVER.index("def notify_market_session_boundaries():")
        notice_end = SERVER.index("def is_usa_open_warmup_active", notice_start)
        notice = SERVER[notice_start:notice_end]
        self.assertIn("get_trade_allowed_windows(LIVE_CONFIG)", notice)
        self.assertIn("is_trade_time_allowed(", notice)
        self.assertIn("order_window_lines", notice)
        self.assertIn("주문 허용 시간(SETTING)", notice)
        self.assertIn("현재 시각의 주문 시간창", notice)
        self.assertIn("*order_window_lines", notice)
        self.assertIn("start_lines.extend(order_window_lines)", notice)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_market_timing_notifier_suppresses_neutral_score_changes(self):
        start = REGIME.index("def _market_regime_notify_direction_change(")
        end = REGIME.index("def _market_regime_startup_direction_notice(", start)
        notifier = REGIME[start:end]
        self.assertIn('action = "BUY" if direction == "BULLISH" else "SELL"', notifier)
        self.assertIn('if direction == "NEUTRAL" and not neutral_ready:', notifier)
        self.assertIn('"telegram_neutral_count": 0', notifier)
        self.assertIn('"telegram_neutral_score": None', notifier)
        self.assertIn('"telegram_neutral_candidate_action": ""', notifier)
        self.assertIn('"telegram_neutral_candidate_deltas": []', notifier)
        self.assertIn("return False", notifier)
        self.assertNotIn("abs(delta)", notifier)
        self.assertNotIn("is_regular_auto_trade_session", notifier)
        self.assertNotIn("is_trade_time_allowed", notifier)
        self.assertNotIn("get_usa_session", notifier)

    def test_auto_and_manual_fills_are_always_marked_as_execution_alerts(self):
        send_start = SERVER.index("def send_telegram_message(")
        send_end = SERVER.index("def ", send_start + 10)
        send_fn = SERVER[send_start:send_end]
        self.assertIn("execution_fill=False", send_fn)
        self.assertIn("bool(execution_fill)", send_fn)
        self.assertIn('side_kor=("🟢▶️ [수동] 매수"', TRADES)
        self.assertIn('else ("🟢▶️ 매수"', TRADES)
        self.assertIn("send_telegram_message(fill_msg, execution_fill=True)", TRADES)
        self.assertIn("• 매수 체결시각:", TRADES)
        self.assertIn("• 매도 체결시각:", TRADES)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_detailed_usa_status_logs_distinct_bars_without_score_telegram(self):
        publish_start = REGIME.index("def _market_regime_publish_status(")
        publish_end = REGIME.index("def _market_regime_try_buy(", publish_start)
        publisher = REGIME[publish_start:publish_end]
        self.assertIn("usa_abcd_status_key", publisher)
        self.assertIn("include_quality_diagnostics=True", publisher)
        self.assertIn("DIAGNOSTICS ONLY", publisher)
        self.assertIn("log_to_file(message)", publisher)
        self.assertNotIn("send_telegram_message(", publisher)
        tick_start = REGIME.index("def _market_regime_usa_tick(")
        tick_end = REGIME.index("def usa_market_regime_thread(", tick_start)
        tick = REGIME[tick_start:tick_end]
        self.assertIn("_market_regime_abcd_direction_result(result)", tick)

    def test_kor_daily_rollover_preserves_recent_seven_day_flow_and_fx_inputs(self):
        start = SERVER.index("def kor_decision_context_reset_for_session(")
        end = SERVER.index("def analyze_kor_usdkrw_trend(", start)
        rollover = SERVER[start:end]
        self.assertIn("cutoff_ts = time.time() - 7.0 * 86400.0", rollover)
        self.assertIn('next_state["flow_history"]', rollover)
        self.assertIn('next_state["fx_points"]', rollover)
        self.assertIn('next_state["flow_last_poll_ts"]', rollover)
        self.assertIn('next_state["fx_last_poll_ts"]', rollover)

    def test_market_status_uses_bos_algorithm_not_score_first_decision_engine(self):
        self.assertIn('"KOR_BOS_3M_ONLY_V1" if mode == "KOR"', REGIME)
        self.assertIn('"USA_BOS_3M_ONLY_V1"', REGIME)
        self.assertIn('f"{direction_light} [{mode}] [DIRECTION] [{algorithm}] 공식 방향:', REGIME)
        self.assertIn('BOS 단독 공식 방향=', REGIME)
        self.assertNotIn('[DECISION ENGINE] 총점', REGIME)


if __name__ == "__main__":
    unittest.main()

