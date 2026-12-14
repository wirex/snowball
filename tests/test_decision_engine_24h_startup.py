"""Regression tests for scheduled KOR/USA Decision Engine windows and startup notices."""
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
DECISION = (ROOT / "decision_engine.py").read_text(encoding="utf-8")
FORECAST = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
EXIT = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")
TRADES = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
SCORES = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
STRATEGY = (ROOT / "market_regime_strategy.py").read_text(encoding="utf-8")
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
            line for line in SERVER.splitlines() if line.startswith('VERSION = "')
        )
        version = server_version_line.split('"')[1]
        version_parts = version.split(".")
        self.assertEqual(len(version_parts), 3)
        self.assertTrue(all(part.isdigit() for part in version_parts))
        self.assertIn(f'VERSION = "{version}"', DECISION)
        self.assertIn(f'VERSION = "{version}"', FORECAST)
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

    def test_kor_and_usa_analysis_are_active_24_hours(self):
        namespace = {
            "_as_kst_datetime": lambda value=None: value,
            "dtime": dtime,
        }
        installed = _install_market_regime_runtime(namespace)
        is_active = installed["_market_regime_engine_window_active"]
        kst = timezone(timedelta(hours=9))

        def at(hour, minute=0, second=0):
            return datetime(2026, 11, 30, hour, minute, second, tzinfo=kst)

        # Analysis is continuously active for both markets; this is not an order schedule.
        for mode in ("KOR", "USA"):
            for hour in range(24):
                self.assertTrue(is_active(mode, at(hour)), f"{mode} {hour:02d}:00")
            self.assertTrue(is_active(mode, at(0, 0)))
            self.assertTrue(is_active(mode, at(7, 59, 59)))
            self.assertTrue(is_active(mode, at(16, 0)))
            self.assertTrue(is_active(mode, at(23, 59, 59)))
        self.assertFalse(is_active("WAIT", at(12, 0)))


    def test_kor_scoring_receives_usa_session_and_session_changes_advance_bar_key(self):
        start = REGIME.index("def _market_regime_kor_result(")
        end = REGIME.index("def _market_regime_kor_tick(", start)
        kor_result = REGIME[start:end]

        self.assertIn('"usa_session": get_usa_session(now_kst)', kor_result)
        self.assertIn("session_key = (", kor_result)
        self.assertIn("snapshot['usa_session']", kor_result)
        self.assertIn("completed_bar_key = f\"{session_key}:{data_bar_key}\"", kor_result)

    def test_kor_worker_and_direct_engine_ticks_run_24h_without_order_schedule(self):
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
        self.assertNotIn("window_active", worker)
        self.assertIn("분석시간=24시간", worker)
        self.assertNotIn("08:00~16:00", worker)
        self.assertIn('_market_regime_engine_window_active("KOR", now)', strategy)
        self.assertIn('_market_regime_engine_window_active("KOR", now_kst)', tick)
        self.assertIn('if not _market_regime_mode_selected("KOR"):', strategy)
        self.assertIn('if not _market_regime_mode_selected("KOR"):', tick)
        self.assertIn('if not _market_regime_mode_selected("KOR"):', worker)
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
        self.assertLess(wait_notice_at, startup.index("t_kor_decision.start()"))
        self.assertLess(wait_notice_at, startup.index("t_usa_regime.start()"))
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

    def test_startup_direction_notice_never_writes_to_trading_sheet(self):
        sent_messages = []
        sheet_rows = []
        now_kst = datetime(
            2026, 12, 10, 0, 25, tzinfo=timezone(timedelta(hours=9))
        )
        pending = {"USA"}
        namespace = {
            "LIVE_CONFIG": {"_STARTUP_DIRECTION_NOTICE_PENDING": pending},
            "_as_kst_datetime": lambda value=None: value or now_kst,
            "_market_regime_mode_selected": lambda _mode: True,
            "_safe_float": lambda value, default=None: (
                float(value) if value is not None else default
            ),
            "get_usa_session": lambda _now=None: "REGULAR",
            "send_telegram_message": lambda message, **_kwargs: (
                sent_messages.append(message) or True
            ),
            "log_to_all": lambda column, message, trend_direction=None: (
                sheet_rows.append((column, message, trend_direction)) or True
            ),
            "log_to_file": lambda _message: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
            "COL_SUMM": 14,
        }
        notice = _install_market_regime_runtime(namespace)[
            "_market_regime_startup_direction_notice"
        ]
        result = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BEARISH",
            "direction_source": "STEADY_TREND_REVERSAL_V1",
            "composite_reference": {"score": 16.13, "confidence": 62.0},
            "usa_strategy_signal": {
                "observed_direction": "BEARISH",
                "entry_direction": "",
                "reason": "STR V1.1 confirmed bearish direction",
                "session": "REGULAR",
                "soxl_completed_1m_count": 120,
                "soxl_completed_1m_age_sec": 6.0,
                "source_key": "SOXL:1m:1800000000",
            },
        }

        self.assertTrue(notice("USA", result, now_kst=now_kst))
        self.assertEqual(pending, set())
        self.assertEqual(len(sent_messages), 1)
        self.assertIn("[STARTUP DIRECTION] 현재 방향 확인", sent_messages[0])
        self.assertIn("BEARISH", sent_messages[0])
        self.assertIn("공식 기준: STR V1.1", sent_messages[0])
        # A status-only restart notice is never a trade event, even when READY.
        self.assertEqual(sheet_rows, [])

        # A consumed startup latch cannot replay or create a worksheet row.
        self.assertFalse(notice("USA", result, now_kst=now_kst))
        self.assertEqual(len(sent_messages), 1)
        self.assertEqual(sheet_rows, [])

    def test_startup_wait_notice_consumes_pending_and_never_replays_as_late_startup(self):
        sent_messages = []
        now_kst = datetime(
            2026, 12, 9, 14, 40, tzinfo=timezone(timedelta(hours=9))
        )
        pending = {"USA"}

        def safe_float(value, default=None):
            try:
                return float(value)
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "LIVE_CONFIG": {"_STARTUP_DIRECTION_NOTICE_PENDING": pending},
            "_as_kst_datetime": lambda value=None: value or now_kst,
            "_market_regime_mode_selected": lambda _mode: True,
            "_market_regime_state_load": lambda: {
                "markets": {"KOR": {}, "USA": {}},
                "state_load_error": False,
            },
            "_safe_float": safe_float,
            "get_usa_session": lambda _now=None: "DAY",
            "send_telegram_message": lambda message, **_kwargs: (
                sent_messages.append(message) or True
            ),
            "log_to_file": lambda _message: None,
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        notice = _install_market_regime_runtime(namespace)[
            "_market_regime_startup_direction_notice"
        ]

        # With no persisted direction, the immediate WAIT notice completes
        # this process's one-shot startup notification.
        self.assertTrue(notice("USA", None, now_kst=now_kst))
        self.assertEqual(pending, set())
        self.assertEqual(len(sent_messages), 1)
        self.assertIn("[STARTUP DIRECTION]", sent_messages[0])
        self.assertIn("재시작 후 방향 확인 대기", sent_messages[0])

        # A later fresh SOXL Vertex direction is not a delayed startup notice.
        ready_bearish = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BEARISH",
            "direction_source": "VERTEX_DETECTION_V3",
            "composite_reference": {"score": -9.43, "confidence": 77.0},
        }
        self.assertFalse(notice("USA", ready_bearish, now_kst=now_kst))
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

    def test_usa_worker_and_direct_tick_run_24h_and_route_supported_sessions(self):
        start = REGIME.index("def usa_market_regime_thread():")
        end = REGIME.index("def install_market_regime_runtime(", start)
        worker = REGIME[start:end]
        tick_start = REGIME.index("def _market_regime_usa_tick(")
        tick_end = REGIME.index("def usa_market_regime_thread(", tick_start)
        tick = REGIME[tick_start:tick_end]

        self.assertIn('_market_regime_engine_window_active("USA", now_kst)', worker)
        self.assertNotIn("if not window_active:", worker)
        self.assertIn("분석시간=24시간", worker)
        self.assertIn("24시간 (00:00~24:00 KST", REGIME)
        self.assertIn('session in {"DAY", "PREMARKET", "REGULAR", "AFTER"}', tick)
        self.assertIn('_market_regime_apply_usa_strategy_signal(', tick)
        self.assertIn('_market_regime_engine_window_active("USA", now_kst)', tick)
        self.assertIn('if not _market_regime_mode_selected("USA"):', tick)
        self.assertIn("_market_regime_fetch_usa_snapshot(", tick)
        self.assertNotIn("18:00~익일 17:00 KST", REGIME)
        self.assertNotIn("17:00~18:00 중지", REGIME)
        self.assertNotIn("17:00~18:00 KST", REGIME)
        self.assertIn('return str(mode or "").upper().strip() in ("KOR", "USA")', REGIME)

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

    def test_kor_status_message_includes_foreign_flow_and_fx(self):
        def safe_float(value, default=None):
            try:
                return float(value)
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "_safe_float": safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "dtime": dtime,
            "KOR_HOLIDAYS": set(),
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY"),
            "USA_ETF_DISPLAY_ORDER": ("VIXY", "SOXX", "QQQ"),
        }
        builder = _install_market_regime_runtime(namespace)["_market_regime_status_message"]
        result = {
            "direction": "NEUTRAL",
            "status": "DATA_WAIT",
            "score": None,
            "confidence": 0.0,
            "reason": "KOSPI200 선물 유효 완료봉 없음",
            "details": {
                "component_scores": {
                    "K200F": None,
                    "SAMSUNG": 20.0,
                    "SK_HYNIX": -30.0,
                    "US_MARKET": 15.0,
                    "FOREIGN_FLOW": 24.5,
                    "USDKRW": -31.5,
                },
                "factor_weights": {
                    "K200F": 35.0,
                    "SAMSUNG": 15.0,
                    "SK_HYNIX": 15.0,
                    "US_MARKET": 20.0,
                    "FOREIGN_FLOW": 5.0,
                    "USDKRW": 10.0,
                },
                "factor_rows": {
                    "K200F": {"reason": "오래된 분봉"},
                    "FOREIGN_FLOW": {"reason": "외국인 선물·현물 수급"},
                    "USDKRW": {"reason": "원/달러 추세"},
                },
                "us_market_scores": {},
                "us_market_weights": {},
                "us_market_rows": {},
                "us_market_effective_weights": {},
                "missing": ["K200F (오래된 분봉)"],
            },
        }
        now = datetime(2026, 12, 5, 14, 5, tzinfo=timezone(timedelta(hours=9)))

        message = builder(
            "KOR", result, now, include_quality_diagnostics=False
        )

        for label in (
            "KOSPI200 선물", "삼성전자", "SK하이닉스", "미국시장 종합",
            "외국인 선물·현물 수급", "원/달러 환율",
        ):
            self.assertIn(label, message)
        self.assertIn("N/A (오래된 분봉)", message)
        self.assertIn("5% 반영 +1.23점", message)
        self.assertIn("10% 반영 -3.15점", message)

    def test_decision_engine_status_shows_change_from_previous_regular_close(self):
        def safe_float(value, default=None):
            try:
                return float(value)
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "_safe_float": safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "REGULAR",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY"),
            "dtime": dtime,
            "KOR_HOLIDAYS": set(),
        }
        builder = _install_market_regime_runtime(namespace)["_market_regime_status_message"]
        now_kst = datetime(
            2026, 12, 3, 1, 0, tzinfo=timezone(timedelta(hours=9))
        )
        result = {
            "direction": "BEARISH",
            "status": "PARTIAL",
            "score": -24.0,
            "confidence": 70.0,
            "reason": "test",
            "details": {
                "component_scores": {"QQQ": -47.8},
                "factor_weights": {"QQQ": 30.0},
                "factor_rows": {
                    "QQQ": {
                        "last_value": 658.33,
                        "previous_close": 666.50,
                        "previous_close_cycle_key": "2026-12-02",
                        "source": "KIS OpenAPI",
                        "symbol": "QQQ",
                    }
                },
            },
        }

        message = builder("USA", result, now_kst, include_quality_diagnostics=False)
        self.assertIn(
            "$658.33 (-1.23%, -$8.17 vs 12/02 $666.50)",
            message,
        )

        result["details"]["factor_rows"]["QQQ"]["previous_close"] = None
        unavailable_message = builder(
            "USA", result, now_kst, include_quality_diagnostics=False
        )
        self.assertIn("$658.33", unavailable_message)
        self.assertNotIn("전일 종가 비교 불가", unavailable_message)
        self.assertNotIn("12/02", unavailable_message)

    def test_kor_decision_engine_status_shows_domestic_price_changes(self):
        def safe_float(value, default=None):
            try:
                return float(value)
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "_safe_float": safe_float,
            "_as_kst_datetime": lambda value=None: value,
            "get_usa_session": lambda _value: "CLOSED",
            "USA_ETF_INPUT_KEYS": ("QQQ", "SOXX", "VIXY"),
            "dtime": dtime,
            "KOR_HOLIDAYS": set(),
        }
        builder = _install_market_regime_runtime(namespace)["_market_regime_status_message"]
        now_kst = datetime(
            2026, 12, 8, 11, 0, tzinfo=timezone(timedelta(hours=9))
        )
        factor_rows = {
            "K200F": {
                "last_value": 845.10, "previous_close": 842.40,
                "previous_close_cycle_key": "2026-12-07",
            },
            "SAMSUNG": {
                "last_value": 102000.0, "previous_close": 100760.0,
                "previous_close_cycle_key": "2026-12-07",
            },
            "SK_HYNIX": {
                "last_value": 180000.0, "previous_close": 175000.0,
                "previous_close_cycle_key": "2026-12-07",
            },
            "USDKRW": {
                "last_value": 1434.25, "previous_close": 1435.45,
            },
        }
        result = {
            "direction": "BEARISH",
            "status": "PARTIAL",
            "score": -24.0,
            "confidence": 70.0,
            "reason": "test",
            "details": {
                "component_scores": {
                    "K200F": -40.3, "SAMSUNG": -54.5, "SK_HYNIX": -41.0,
                    "US_MARKET": 9.7, "FOREIGN_FLOW": 49.5, "USDKRW": -42.5,
                },
                "factor_weights": {
                    "K200F": 35.0, "SAMSUNG": 15.0, "SK_HYNIX": 15.0,
                    "US_MARKET": 20.0, "FOREIGN_FLOW": 5.0, "USDKRW": 10.0,
                },
                "effective_factor_weights": {
                    "K200F": 35.0, "SAMSUNG": 15.0, "SK_HYNIX": 15.0,
                    "US_MARKET": 16.0, "FOREIGN_FLOW": 5.0, "USDKRW": 10.0,
                },
                "factor_rows": factor_rows,
            },
        }

        message = builder("KOR", result, now_kst, include_quality_diagnostics=False)
        self.assertIn(
            "845.10pt (+0.32%, +2.70pt vs 12/07 842.40pt)", message
        )
        self.assertIn(
            "₩102,000 (+1.23%, +₩1,240 vs 12/07 ₩100,760)", message
        )
        self.assertIn(
            "₩180,000 (+2.86%, +₩5,000 vs 12/07 ₩175,000)", message
        )
        self.assertIn(
            "₩1,434.25 (-0.08%, -₩1.20 vs 전일 ₩1,435.45)", message
        )

        # Price fields are informational: removing prior closes removes only
        # the delta display, not the current-price display or factor score.
        for row in factor_rows.values():
            row["previous_close"] = None
        unavailable = builder("KOR", result, now_kst, include_quality_diagnostics=False)
        self.assertIn("845.10pt", unavailable)
        self.assertNotIn("vs 12/07", unavailable)
        self.assertNotIn("전일 ₩1,435.45", unavailable)

    def test_decision_engine_status_title_starts_with_direction_light(self):
        start = REGIME.index("def _market_regime_status_message(")
        end = REGIME.index("def _market_regime_notify_direction_change(", start)
        builder = REGIME[start:end]
        self.assertIn('"BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡"', builder)
        self.assertIn(
            'f"{direction_light} [{mode}] [DIRECTION] [DECISION ENGINE]',
            builder,
        )

    def test_market_timing_uses_direction_and_second_neutral_total_score(self):
        messages = []
        state = {"state_load_error": False, "notifications": {"KOR": {}, "USA": {}}}

        def safe_float(value, default=0.0):
            try:
                return float(value)
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "__builtins__": __builtins__,
            "_safe_float": safe_float,
            "KOR_LEV": "069500",
            "KOR_INV": "114800",
            "USA_LEV": "SOXL",
            "USA_INV": "SOXS",
            "LIVE_CONFIG": {
                "REGULAR_TRADING_HOURS_OPEN_KOR": "1030",
                "REGULAR_TRADING_HOURS_CLOSE_KOR": "1520",
            },
            "get_trade_allowed_windows": get_trade_allowed_windows,
            "_as_kst_datetime": lambda value=None: value,
            "_market_regime_state_load": lambda: state,
            "_market_regime_state_save": lambda: True,
            "send_telegram_message": lambda message, **_kwargs: (messages.append(message) or True),
            "log_event_keepalive": lambda *_args, **_kwargs: None,
            "log_to_file": lambda *_args, **_kwargs: None,
        }
        notify = _install_market_regime_runtime(namespace)["_market_regime_notify_direction_change"]
        now = datetime(2026, 12, 3, 2, 0, tzinfo=timezone(timedelta(hours=9)))

        def sample(
            direction, key, score, *, status="READY", confidence=100.0,
            evaluated=True, usa_bucket=None,
        ):
            result = {
                "status": status, "confidence": confidence, "direction": direction,
                "evaluated": evaluated, "duplicate_bar": not evaluated,
                "bar_key": key, "score": score,
            }
            if usa_bucket is not None:
                result["usa_timing_5m_bucket"] = usa_bucket
            return result

        # BULLISH requires two distinct completed bars and maps to BUY.
        self.assertFalse(notify("KOR", sample("BULLISH", "kor-bull-1", 22.0), now))
        self.assertTrue(notify("KOR", sample("BULLISH", "kor-bull-2", 24.0), now))
        self.assertIn("[매매 타이밍] 매수 타이밍 확정", messages[0])
        self.assertIn("시장 판단: BULLISH | 알림 동작: BUY", messages[0])

        # BEARISH also requires two distinct completed bars and maps to SELL.
        self.assertFalse(notify("KOR", sample("BEARISH", "kor-bear-1", -22.0), now))
        self.assertTrue(notify("KOR", sample("BEARISH", "kor-bear-2", -24.0), now))
        self.assertIn("[매매 타이밍] 매도 타이밍 확정", messages[1])
        self.assertIn("시장 판단: BEARISH | 알림 동작: SELL", messages[1])

        # NEUTRAL score changes never create BUY/SELL timing alerts.
        # They also clear a pending directional confirmation sequence.
        confidence = 80.0
        self.assertFalse(notify(
            "USA", sample("BULLISH", "usa-bull-pending", 8.0, usa_bucket=100), now
        ))
        self.assertFalse(notify(
            "USA", sample("NEUTRAL", "usa-neutral-1", -8.0, status="PARTIAL", confidence=confidence, usa_bucket=101), now
        ))
        self.assertFalse(notify(
            "USA", sample("NEUTRAL", "usa-neutral-2", -3.0, status="PARTIAL", confidence=confidence, usa_bucket=102), now
        ))
        self.assertFalse(notify(
            "USA", sample("NEUTRAL", "usa-neutral-3", 2.0, status="PARTIAL", confidence=confidence, usa_bucket=103), now
        ))
        self.assertFalse(notify(
            "USA", sample("NEUTRAL", "usa-neutral-4", -3.0, status="PARTIAL", confidence=confidence, usa_bucket=104), now
        ))
        self.assertFalse(notify(
            "USA", sample("NEUTRAL", "usa-neutral-5", -8.0, status="PARTIAL", confidence=confidence, usa_bucket=105), now
        ))
        self.assertEqual(len(messages), 2)

        # The first BULLISH sample after NEUTRAL must start a fresh 2-bar run.
        self.assertFalse(notify("USA", sample("BULLISH", "usa-bull-1", 16.0, usa_bucket=106), now))
        self.assertTrue(notify("USA", sample("BULLISH", "usa-bull-2", 18.0, usa_bucket=107), now))
        self.assertIn("시장 판단: BULLISH | 알림 동작: BUY", messages[2])
        self.assertEqual(len(messages), 3)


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
        self.assertIn("CLOSE+10", SERVER)  # KOR and USA use the shared close-window supervisor.
        self.assertIn('session["usa_trade_date"] = usa_trade_date', SERVER)
        self.assertIn('str(session.get("window_id") or "") == "USA_AFTER_CLOSE_2"', SERVER)
        self.assertIn('str(_usa_close_state.get("window_id") or "") == "USA_AFTER_CLOSE_2"', SERVER)
        self.assertIn('_usa_after_end_hm = "0900" if bool(now_ny.dst()) else "1000"', SERVER)
        self.assertIn("AFTER 청산전용2 전량 청산 확인 후 일일 변수 초기화", SERVER)
        self.assertIn('after_liquidation_done_date == now_ny.strftime("%Y%m%d")', SERVER)
        close_start = SERVER.index("def _market_close_liquidation_tick(")
        close_end = SERVER.index("\ndef decision_engine_exit_monitor_thread(", close_start)
        close_runner = SERVER[close_start:close_end]
        self.assertIn("get_market_close_window(mode, now_kst, LIVE_CONFIG)", close_runner)
        self.assertNotIn("USA holdings may carry overnight", close_runner)
        self.assertIn('_market_close_liquidation_tick("USA", now_kst)', SERVER)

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
        self.assertIn("분석시간=24시간 (00:00~24:00 KST)", SERVER)

    def test_telegram_allows_confirmed_market_timing_regardless_of_session(self):
        start = SERVER.index("def send_telegram_message(")
        end = SERVER.index("def ", start + 10)
        send = SERVER[start:end]
        self.assertIn("_telegram_market_timing", send)
        self.assertIn("or _telegram_market_timing", send)
        self.assertIn("not _telegram_market_timing", send)
        self.assertNotIn("or _telegram_session_boundary", send)
        self.assertNotIn("or _telegram_decision_status", send)

    def test_status_output_is_score_first_and_contains_factor_breakdown(self):
        self.assertIn("[{mode}] [DIRECTION] [DECISION ENGINE] 총점", REGIME)
        self.assertIn("항목별 평가 점수", REGIME)
        self.assertIn("QQQ 나스닥 ETF", REGIME)
        self.assertIn("SOXX 반도체 ETF", REGIME)
        self.assertIn("VIXY 변동성 ETF", REGIME)
        self.assertIn("USO 원유 ETF", REGIME)
        self.assertIn("IEF 미국채 ETF", REGIME)
        self.assertIn("UUP 달러 ETF", REGIME)
        self.assertIn("include_quality_diagnostics=True", REGIME)
        self.assertIn('if mode == "USA" and include_quality_diagnostics:', REGIME)
        self.assertIn("log_to_file(message)", REGIME)
        self.assertNotIn("STALE_CONTEXT×80%", REGIME)
        self.assertNotIn("STALE_CONTEXT×50%", REGIME)
        self.assertNotIn("STALE_CONTEXT×25%", REGIME)
        self.assertIn("effective_factor_weights", REGIME)
        self.assertIn('row.get("previous_close")', REGIME)
        self.assertIn(
            "price_change_pct = price_change / previous_close * 100.0",
            REGIME,
        )
        self.assertIn(
            "완료봉 추세 60% + 확인된 1m/5m/15m 모멘텀 40%",
            REGIME,
        )
        self.assertNotIn(
            "완료봉 추세 70% + 확인된 1m/5m/15m 모멘텀 최대 30%",
            REGIME,
        )
        self.assertIn("추세 품질 진단:", REGIME)
        self.assertNotIn("데이터 신선도", REGIME)
        self.assertIn("KOSPI200 선물", REGIME)
        # KIS requests are parameterized by interval and written to symbol DBs.
        self.assertIn("for interval_minutes in (5, 1):", MARKET_DATA)
        self.assertIn('"NMIN": str(interval_minutes)', MARKET_DATA)
        self.assertIn("symbol_market_db", SERVER)
        self.assertIn('source="KIS OpenAPI per-symbol SQLite"', MARKET_DATA)
        self.assertIn("미수신 입력", REGIME)
        self.assertIn('"component_scores":', SCORES)
        self.assertIn('"factor_rows":', SCORES)
        self.assertIn('source.startswith("KIS")', SCORES)
        kor_score_start = SCORES.index("def score_kor_decision(")
        usa_score_start = SCORES.index("def score_usa_decision(", kor_score_start)
        public_score_start = SCORES.index("def score_market_forecast(", usa_score_start)
        kor_score = SCORES[kor_score_start:usa_score_start]
        usa_score = SCORES[usa_score_start:public_score_start]
        # Both scorers may bind the generated key to a local variable before
        # passing it to READY/PARTIAL results; do not require one whitespace style.
        self.assertRegex(kor_score, r"data_key\s*=\s*_data_key\s*\(")
        self.assertRegex(usa_score, r"data_key\s*=\s*_data_key\s*\(")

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

    def test_status_publisher_invokes_filtered_market_timing_notifier(self):
        start = REGIME.index("def _market_regime_publish_status(")
        end = REGIME.index("def _market_regime_try_buy(", start)
        publisher = REGIME[start:end]
        self.assertIn("_market_regime_notify_direction_change(", publisher)
        self.assertNotIn("send_telegram_message(", publisher)
        self.assertIn("log_to_file(message)", publisher)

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

    def test_detailed_usa_status_logs_distinct_bars_without_score_telegram(self):
        file_rows = []
        telegram_statuses = []
        persisted = {
            "state_load_error": False,
            "markets": {"KOR": {}, "USA": {}},
            "notifications": {"USA": {}},
        }
        namespace = {
            "_as_kst_datetime": lambda value=None: value,
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
            "get_usa_session": lambda _now=None: "REGULAR",
            "_market_regime_notify_direction_change": lambda mode, result, **_kwargs: (
                telegram_statuses.append(f"{mode}:{result.get('bar_key')}:{result.get('status')}") or True
            ),
            "_market_regime_status_message": lambda mode, result, now_kst=None: (
                f"{mode}:{result.get('bar_key')}"
            ),
            "log_to_file": lambda message: file_rows.append(message),
            "_market_regime_startup_direction_notice": lambda *args, **kwargs: False,
            "COL_SUMM": 14,
        }
        publish = _install_market_regime_runtime(namespace)["_market_regime_publish_status"]
        start = datetime(2026, 12, 3, 9, 0, tzinfo=timezone(timedelta(hours=9)))

        self.assertTrue(publish(
            "USA",
            {"evaluated": True, "bar_key": "bar-1", "direction": "NEUTRAL",
             "direction_source": "STEADY_TREND_REVERSAL_V1",
             "usa_strategy_signal": {"source_key": "bar-1", "session": "REGULAR"}},
            start,
        ))
        # Distinct evaluated bars are written to the runtime file.
        # USA score-only status never sends a Telegram direction notification.
        # Duplicate snapshots never create duplicate file rows or timing notifications.
        self.assertTrue(publish(
            "USA",
            {"evaluated": True, "bar_key": "bar-2", "direction": "NEUTRAL",
             "direction_source": "STEADY_TREND_REVERSAL_V1",
             "usa_strategy_signal": {"source_key": "bar-2", "session": "REGULAR"}},
            start + timedelta(seconds=10),
        ))
        self.assertFalse(publish(
            "USA",
            {"evaluated": False, "duplicate_bar": True, "bar_key": "bar-2",
             "direction": "NEUTRAL"},
            start + timedelta(seconds=20),
        ))
        self.assertEqual(file_rows, ["USA:bar-1", "USA:bar-2"])
        # USA composite-score status is diagnostic only. Confirmed
        # SOXL Vertex trade signals own USA Telegram trade notifications.
        self.assertEqual(telegram_statuses, [])
        publish_source_start = REGIME.index("def _market_regime_publish_status(")
        publish_source_end = REGIME.index("def _market_regime_try_buy(", publish_source_start)
        publish_source = REGIME[publish_source_start:publish_source_end]
        self.assertNotIn("300.0", publish_source)
        self.assertNotIn("_DECISION_ENGINE_STATUS_SHEET_TS", publish_source)

    def test_kor_daily_rollover_preserves_recent_seven_day_flow_and_fx_inputs(self):
        start = SERVER.index("def kor_decision_context_reset_for_session(")
        end = SERVER.index("def analyze_kor_usdkrw_trend(", start)
        rollover = SERVER[start:end]
        self.assertIn("cutoff_ts = time.time() - 7.0 * 86400.0", rollover)
        self.assertIn('next_state["flow_history"]', rollover)
        self.assertIn('next_state["fx_points"]', rollover)
        self.assertIn('next_state["flow_last_poll_ts"]', rollover)
        self.assertIn('next_state["fx_last_poll_ts"]', rollover)


if __name__ == "__main__":
    unittest.main()
