"""Regression tests for the extracted server runtime modules."""
import unittest
from datetime import datetime
from pathlib import Path
from server_runtime_source import load_server_runtime_source

from server_runtime_binding import bind_server_function
from state_persistence_runtime import install_state_persistence_runtime
from engine_state_runtime import install_engine_state_runtime
from market_data_runtime import install_market_data_runtime
from telegram_commands_runtime import install_telegram_commands
from market_regime_runtime import install_market_regime_runtime
from position_exit_runtime import install_position_exit_runtime
from order_execution_runtime import install_order_execution_runtime


ROOT = Path(__file__).resolve().parents[1]


class ServerRuntimeModuleTests(unittest.TestCase):

    def test_boot_and_session_notifications_reach_both_channels(self):
        source = load_server_runtime_source()
        server_version_line = next(
            line for line in source.splitlines() if line.startswith('VERSION = "')
        )
        version = server_version_line.split('"')[1]
        self.assertIn(f'VERSION = "{version}"', source)
        # Only the concise process-start version banner belongs in TRADING.
        # The full startup/session diagnostics stay in file logs and Telegram.
        self.assertIn('log_to_sheet_col(COL_SUMM, _system_start_sheet_row', source)
        self.assertIn('send_telegram_message(_system_start_msg', source)
        self.assertGreaterEqual(source.count("notify_market_session_boundaries()"), 3)
        notice_start = source.index("def notify_market_session_boundaries():")
        notice_end = source.index("def is_usa_open_warmup_active", notice_start)
        notice = source[notice_start:notice_end]
        self.assertIn("log_to_file(message)", notice)
        self.assertNotIn("send_telegram_message(", notice)
        self.assertNotIn("log_to_sheet_col(", notice)
        self.assertIn("channels=FILE", notice)

    def test_sheet_filter_does_not_discard_whitelisted_operational_rows(self):
        source = load_server_runtime_source()
        start = source.index("def log_to_sheet_col(")
        end = source.find("\ndef ", start + 1)
        if end < 0:
            end = len(source)
        sheet_logger = source[start:end]
        self.assertNotIn("if not is_confirmed_fill_row:", sheet_logger)
        self.assertIn("is_trade_signal_row", sheet_logger)
        self.assertIn("is_confirmed_fill_row", sheet_logger)
        self.assertIn("is_order_status_row", sheet_logger)
        self.assertIn("is_order_request_row", sheet_logger)
        self.assertNotIn("MODE|BOOT|SYSTEM|SESSION", sheet_logger)

    def test_log_output_has_exactly_one_trailing_newline(self):
        source = load_server_runtime_source()
        self.assertIn(
            'msg = str(format_direction_labels(msg)).rstrip("\\r\\n")',
            source,
        )
        self.assertIn('target.write(f"{formatted_msg}\\n")', source)
        self.assertIn('print(formatted_msg, flush=True)', source)

    def test_rebound_function_uses_the_original_server_namespace(self):
        source_globals = {"SHARED_VALUE": "module"}
        exec("def read_value():\n    return SHARED_VALUE\n", source_globals)
        server_namespace = {"SHARED_VALUE": "server"}
        rebound = bind_server_function(source_globals["read_value"], server_namespace)

        self.assertIs(rebound.__globals__, server_namespace)
        self.assertEqual(rebound(), "server")

    def test_state_persistence_runtime_installs_shared_helpers(self):
        namespace = {}
        installed = install_state_persistence_runtime(namespace)
        self.assertEqual(
            set(installed),
            {
                "read_json_state_file",
                "write_json_state_file_atomic",
                "set_market_state_bucket",
                "remove_market_state_bucket",
            },
        )
        namespace.update(installed)
        self.assertTrue(
            all(function.__globals__ is namespace for function in installed.values())
        )


    def test_engine_state_runtime_installs_versioned_state_owners(self):
        namespace = {}
        installed = install_engine_state_runtime(namespace)
        self.assertEqual(
            set(installed),
            {"_load_engine_state_document", "save_engine_state", "apply_saved_engine_state"},
        )
        namespace.update(installed)
        for function in installed.values():
            self.assertIs(function.__globals__, namespace)

        server_source = load_server_runtime_source()
        self.assertIn("from engine_state_runtime import install_engine_state_runtime", server_source)
        self.assertNotIn("def save_engine_state(", server_source)
        self.assertNotIn("def apply_saved_engine_state(", server_source)

    def test_telegram_module_installs_command_handler(self):
        installed = install_telegram_commands({})
        self.assertEqual(set(installed), {"handle_telegram_command", "resolve_telegram_command_market"})
        self.assertEqual(installed["handle_telegram_command"].__name__, "handle_telegram_command")

    def test_server_retires_legacy_multi_strategy_data_loop(self):
        source = load_server_runtime_source()
        self.assertNotIn("from runtime_loop import", source)
        self.assertNotIn('t_data = threading.Thread(target=data_thread', source)
        self.assertNotIn("t_data.start()", source)
        self.assertIn("t_kor_decision.start()", source)
        self.assertIn("t_usa_regime.start()", source)
        self.assertIn("t_decision_exit.start()", source)

    def test_market_regime_runtime_installs_both_market_workers(self):
        namespace = {}
        installed = install_market_regime_runtime(namespace)
        self.assertIn("_market_regime_kor_tick", installed)
        self.assertIn("_market_regime_usa_tick", installed)
        self.assertIn("analyze_steady_trend_reversal_v1", installed)
        self.assertEqual(installed["USA_STEADY_TREND_REVERSAL_V1_ID"], "STEADY_TREND_REVERSAL_V1")
        self.assertIn("_market_regime_engine_window_active", installed)
        self.assertIn("_market_regime_engine_window_wait_result", installed)
        self.assertIn("_market_regime_usa_transition_action", installed)
        self.assertIn("_market_regime_usa_neutral_confirmation", installed)
        self.assertIn("_market_regime_apply_direction", installed)
        self.assertIn("usa_market_regime_thread", installed)
        self.assertEqual(
            installed["USA_ETF_INPUT_KEYS"],
            ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"),
        )
        self.assertEqual(
            installed["KOR_US_CONTEXT_KEYS"],
            ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"),
        )
        namespace.update(installed)
        self.assertEqual(
            namespace["USA_ETF_INPUT_KEYS"],
            ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP"),
        )
        self.assertIs(installed["_market_regime_usa_tick"].__globals__, namespace)

    def test_market_regime_runtime_exports_confirmed_direction_helper(self):
        namespace = {}
        installed = install_market_regime_runtime(namespace)
        self.assertIn("_market_regime_record_confirmed_direction", installed)
        namespace.update(installed)
        self.assertIs(
            namespace["_market_regime_record_confirmed_direction"].__globals__,
            namespace,
        )
        self.assertIs(
            installed["_market_regime_record_confirmed_direction"].__globals__,
            namespace,
        )

    def test_kor_strategy_plugin_tick_publishes_the_precomputed_official_direction(self):
        now = datetime(2026, 12, 6, 9, 5, 0)
        result = {"direction": "WAIT", "status": "WAIT", "direction_source": "STRATEGY_PLUGIN_V1"}
        calls = []
        overrides = {
            "_as_kst_datetime": lambda value=None: value or now,
            "_market_regime_mode_selected": lambda _mode: True,
            "_market_regime_engine_window_active": lambda _mode, _now=None: True,
            "_market_regime_kor_result": lambda _now, _market: result,
            "_market_regime_apply_kor_flash_crash": lambda _result, now_kst=None: calls.append("legacy_guard"),
            "_market_regime_publish_status": lambda _mode, _result, now_kst=None: calls.append("publish"),
            "_market_regime_apply_direction": lambda _mode, _result, now_kst=None: calls.append("direction"),
        }
        namespace = dict(overrides)
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        namespace.update(overrides)

        actual = namespace["_market_regime_kor_tick"](now_kst=now, market={})

        self.assertIs(actual, result)
        self.assertEqual(actual["direction_source"], "STRATEGY_PLUGIN_V1")
        self.assertEqual(actual["direction"], "WAIT")
        self.assertEqual(calls, ["publish", "direction"])

    def test_usa_factor_rows_show_raw_market_and_weighted_contribution_compactly(self):
        def safe_float(value, default=None):
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        namespace = {
            "_safe_float": safe_float,
            "_as_kst_datetime": lambda value: value or datetime(2026, 12, 4, 15, 0, 0),
            "get_usa_session": lambda _now: "REGULAR",
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        result = {
            "direction": "BEARISH",
            "status": "READY",
            "score": -10.0,
            "confidence": 75.0,
            "details": {
                "component_scores": {
                    "VIXY": 51.4, "SOXX": -4.2, "QQQ": 14.2,
                    "USO": -3.3, "IEF": 0.1, "UUP": 0.1,
                },
                "factor_weights": {
                    "VIXY": 15.0, "SOXX": 35.0, "QQQ": 25.0,
                    "USO": 5.0, "IEF": 10.0, "UUP": 10.0,
                },
                "effective_factor_weights": {
                    "VIXY": 9.0, "SOXX": 35.0, "QQQ": 25.0,
                    "USO": 5.0, "IEF": 1.6, "UUP": 4.4,
                },
                "factor_rows": {
                    "VIXY": {"raw_signal_score": -51.4},
                    "SOXX": {"raw_signal_score": -4.2},
                    "QQQ": {"raw_signal_score": 14.2},
                    "USO": {"raw_signal_score": 3.3},
                    "IEF": {"raw_signal_score": 0.1},
                    "UUP": {"raw_signal_score": -0.1},
                },
            },
        }
        message = installed["_market_regime_status_message"](
            "USA",
            result,
            now_kst=datetime(2026, 12, 4, 15, 0, 0),
            include_quality_diagnostics=False,
        )
        self.assertIn("VIXY 변동성 ETF: 🟢 -51.4→+51.4 | 15%(합의 9.0%) 반영 +7.71점", message)
        self.assertIn("SOXX 반도체 ETF: 🔴 -4.2→-4.2 | 35% 반영 -1.47점", message)
        self.assertIn("QQQ 나스닥 ETF: 🟢 +14.2→+14.2 | 25% 반영 +3.55점", message)
        self.assertIn("USO 원유 ETF: 🔴 +3.3→-3.3 | 5% 반영 -0.17점", message)
        self.assertIn("IEF 미국채 ETF: 🟢 +0.1→+0.1 | 10%(합의 1.6%) 반영 +0.01점", message)
        self.assertIn("UUP 달러 ETF: 🟢 -0.1→+0.1 | 10%(합의 4.4%) 반영 +0.01점", message)
        self.assertNotIn("원시 추세·모멘텀", message)
        self.assertNotIn("마지막 완료봉 가격 참고", message)

    def test_market_data_runtime_installs_kis_adapters(self):
        namespace = {"SERVER_SENTINEL": "shared"}
        installed = install_market_data_runtime(namespace)
        expected = {
            "_market_data_cached_snapshot", "_symbol_market_db_number", "_symbol_market_db_connection", "_symbol_market_db_get_slow_5m_history", "_symbol_market_db_upsert_trend_context", "_symbol_market_db_get_trend_context", "_symbol_market_db_upsert_snapshot", "_symbol_market_db_upsert_bars", "_symbol_market_db_get_bars", "_symbol_market_db_latest_cycle_key", "_symbol_market_db_get_fetch_state", "_symbol_market_db_should_fetch", "_symbol_market_db_record_fetch", "_symbol_market_db_get_snapshot", "_symbol_market_db_get_snapshots", "_refresh_usa_symbol_market_db", "_fetch_kis_usa_kor_context_history", "_market_regime_read_kor_us_context_snapshot", "_market_regime_fetch_shared_usa_snapshot", "_market_regime_read_usa_symbol_db_snapshot", "_kis_market_regime_pick", "_kis_market_regime_float", "_kis_market_regime_parse_bars", "_kis_market_regime_api_get", "_kis_market_data_request_with_timeout_retry", "_usa_market_regime_history_default", "_usa_market_regime_history_load", "_usa_market_regime_history_save", "_usa_market_regime_history_merge", "_usa_kis_pinc_for_session", "_usa_kis_exchange_routes_for_symbol", "_fetch_kis_kor_previous_close", "_fetch_kis_kor_decision_snapshot", "_fetch_kis_usa_instrument_snapshot", "_fetch_kis_usa_macro_etf_snapshots", "_fetch_kis_usa_simple_snapshot", "_market_regime_fetch_kor_bluechips", "_market_regime_fetch_kor_us_context", "_market_regime_fetch_usa_snapshot", "fetch_usa_kis_minute_dataframe", "fetch_market_dataframe"
        }
        self.assertEqual(set(installed), expected)
        namespace.update(installed)
        for function in installed.values():
            self.assertIs(function.__globals__, namespace)
        self.assertEqual(installed["_kis_market_regime_pick"]({"SYMB": "SOXX"}, ["symb"]), "SOXX")
        self.assertEqual(installed["_kis_market_regime_float"]({"close": "1,234.50"}, ["close"]), 1234.5)

    def test_usa_current_price_uses_session_specific_exchange_codes(self):
        kis_source = (ROOT / "kis_transport_runtime.py").read_text(encoding="utf-8")
        self.assertIn("def _usa_kis_quote_exchange_code(ticker, session):", kis_source)
        helper_start = kis_source.index("def _usa_kis_quote_exchange_code(")
        helper_end = kis_source.index("\ndef fetch_current_price(", helper_start)
        route_helper = kis_source[helper_start:helper_end]
        self.assertIn("_usa_kis_exchange_routes_for_symbol(", route_helper)
        start = kis_source.index("def fetch_current_price(")
        end = kis_source.index("\ndef _second_thursday", start)
        fetch_current_price_source = kis_source[start:end]
        self.assertIn("_usa_kis_quote_exchange_code(ticker_clean, usa_session)", fetch_current_price_source)
        self.assertNotIn('excd = {"NYSE": "NYS", "NASD": "NAS"}', fetch_current_price_source)

    def test_kis_token_is_persisted_securely_and_403_diagnostics_are_detailed(self):
        server_source = load_server_runtime_source()
        token_store_source = (ROOT / "kis_token_store.py").read_text(encoding="utf-8")
        self.assertIn("def _restore_kis_access_token_from_disk(", server_source)
        self.assertIn("load_kis_cached_access_token(", server_source)
        self.assertIn("save_kis_cached_access_token(", server_source)
        self.assertIn("describe_kis_http_error(", server_source)
        self.assertIn('"Retry-After"', token_store_source)
        self.assertIn("os.fchmod(fd, 0o600)", token_store_source)
        self.assertIn("os.chmod(directory, 0o700)", token_store_source)
        self.assertIn(".kis_auth/", (ROOT / ".gitignore").read_text(encoding="utf-8"))

    def test_simple_decision_engine_uses_only_requested_market_inputs(self):
        server_source = load_server_runtime_source()
        runtime_source = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        strategy_source = (ROOT / "market_regime_strategy.py").read_text(encoding="utf-8")
        forecast_source = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
        market_data_source = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        plugin_source = (ROOT / "strategy_plugin.py").read_text(encoding="utf-8")
        trading_strategy_source = (ROOT / "trading_strategy.py").read_text(encoding="utf-8")
        telegram_source = (ROOT / "telegram_notification_runtime.py").read_text(encoding="utf-8")

        server_version_line = next(
            line for line in server_source.splitlines() if line.startswith('VERSION = "')
        )
        version = server_version_line.split('"')[1]
        # Direction versioning follows the active strategy interface, not the retired score engine.
        self.assertIn(f'VERSION = "{version}"', plugin_source)
        self.assertIn(f'VERSION = "{version}"', trading_strategy_source)
        self.assertIn(f'VERSION = "{version}"', telegram_source)
        self.assertIn("def _fetch_kis_kor_decision_snapshot(", market_data_source)
        self.assertIn('"005930"', market_data_source)
        self.assertIn('"000660"', market_data_source)
        self.assertIn("inquire-time-fuopchartprice", market_data_source)
        self.assertIn("ticker, exchanges, now_ts, stock_path", market_data_source)
        self.assertIn('"QQQ":  {"DAY": ("BAQ",), "STANDARD": ("NAS",)}', market_data_source)
        self.assertIn('"SOXX": {"DAY": ("BAQ",), "STANDARD": ("NAS",)}', market_data_source)
        self.assertIn('"IEF":  {"DAY": ("BAQ",), "STANDARD": ("NAS",)}', market_data_source)
        self.assertIn('"VIXY": {"DAY": ("BAA",), "STANDARD": ("AMS", "NAS")}', market_data_source)
        self.assertIn('"USO":  {"DAY": ("BAA",), "STANDARD": ("AMS",)}', market_data_source)
        self.assertIn('"UUP":  {"DAY": ("BAA",), "STANDARD": ("AMS",)}', market_data_source)
        self.assertIn('"IEF": ("NAS", "BAQ")', market_data_source)
        self.assertIn('"UUP": ("AMS", "BAA")', market_data_source)
        self.assertIn('source_exchange=exchange', market_data_source)
        self.assertIn('exchanges = _usa_kis_exchange_routes_for_symbol(ticker, session, now_ts=now_ts)', market_data_source)
        self.assertIn('_usa_kis_quote_exchange_code(ticker_clean, usa_session)', server_source)
        self.assertIn('for ticker in ("VIXY", "USO", "IEF", "UUP"):', market_data_source)
        self.assertNotIn('products=("NQ",)', market_data_source)
        self.assertNotIn("NQ=F", market_data_source)
        self.assertIn('for ticker in ("QQQ", "SOXX"):', market_data_source)
        self.assertIn('openapivts', market_data_source)
        self.assertIn('응답 JSON 파싱 실패', market_data_source)
        self.assertIn('ast.literal_eval(raw_text)', market_data_source)
        self.assertIn('추세 품질 진단', runtime_source)
        self.assertIn('trend_required_bars', runtime_source)

        # KOR market inputs are collected directly from KIS by the active
        # market-data runtime; the old parallel scoring weights are retired.
        self.assertIn('"futures": None', market_data_source)
        self.assertIn('"stocks": {"SAMSUNG": None, "SK_HYNIX": None}', market_data_source)
        self.assertIn('"K200F"', market_data_source)
        self.assertIn('("SAMSUNG", "005930")', market_data_source)
        self.assertIn('("SK_HYNIX", "000660")', market_data_source)
        self.assertIn('def fetch_simple_us_market_snapshot(', strategy_source)
        self.assertIn('from forecast_engine import (', strategy_source)
        self.assertIn('SIMPLE_US_WEIGHTS,', strategy_source)
        self.assertIn('SIMPLE_US_WEIGHTS = {', forecast_source)
        self.assertIn('"SOXX": 40.0', forecast_source)
        self.assertIn('"VIXY": 25.0', forecast_source)
        self.assertIn('"QQQ": 20.0', forecast_source)
        self.assertIn('"USO": 5.0', forecast_source)
        self.assertIn('"IEF": 5.0', forecast_source)
        self.assertIn('"UUP": 5.0', forecast_source)
        self.assertIn('if not source_name.upper().startswith("KIS"):', strategy_source)
        self.assertNotIn('_fetch_intraday_snapshot_with_fallbacks', strategy_source)
        self.assertIn("USA_TREND_MIN_COMPLETED_5M_BARS = 10", forecast_source)
        self.assertIn('USA_ETF_INPUT_KEYS = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")', runtime_source)
        self.assertIn('KOR_US_CONTEXT_KEYS = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")', runtime_source)
        self.assertIn("USA_ADAPTIVE_WEIGHTS_ENABLED = False", server_source)
        self.assertIn("if USA_ADAPTIVE_WEIGHTS_ENABLED:", server_source)
        self.assertIn("Gemini 자동 문의 중단", server_source)
        self.assertIn("if adaptive_enabled:", runtime_source)

        self.assertIn("fetch_simple_us_market_snapshot(", market_data_source)
        self.assertIn("_fetch_kis_kor_decision_snapshot(", market_data_source)
        self.assertIn("_fetch_kis_usa_simple_snapshot", market_data_source)
        # KIS snapshot collection was extracted to market_data_runtime.py.
        for obsolete_key in ('"NQ"', '"OIL"', '"TNX"', '"VIX"'):
            self.assertNotIn(obsolete_key, runtime_source)
        self.assertNotIn("VIX3M", runtime_source)
        self.assertNotIn("vix_emergency", runtime_source)

    def test_market_workers_use_strategy_plugin_for_both_markets(self):
        source = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("evaluate_strategy_plugin as evaluate_common_pattern", source)
        self.assertIn("evaluated = evaluate_common_pattern(", source)
        kor_start = source.index("def _market_regime_kor_result(")
        kor_end = source.index("def _market_regime_flash_flip_action(", kor_start)
        usa_start = source.index("def _market_regime_usa_tick(")
        self.assertIn('_market_regime_common_pattern_snapshot(\n        "KOR"', source[kor_start:kor_end])
        self.assertIn('_market_regime_common_pattern_snapshot(\n        "USA"', source[usa_start:])
        self.assertNotIn("DECISION_ENGINE.evaluate_minute(", source)

    def test_position_exit_module_installs_decision_engine_exit_handler(self):
        installed = install_position_exit_runtime({})
        self.assertEqual(
            set(installed),
            {
                "_decision_engine_process_exit",
                "_decision_engine_clear_stale_sell_pending",
                "_kor_flash_crash_aggressive_limit_price",
                "_usa_flash_crash_aggressive_limit_price",
                "_decision_engine_exit_reason_for_request",
            },
        )
        select_exit_reason = installed["_decision_engine_exit_reason_for_request"]
        self.assertEqual(
            select_exit_reason("KOR", "KOR_FLASH_CRASH:20261204-1102", "MARKET_REGIME_REVERSAL_TO_BEARISH"),
            ("KOR_FLASH_CRASH:20261204-1102", True),
        )
        self.assertEqual(
            select_exit_reason("USA", "USA_FLASH_CRASH:20261204-1102", "USA_DIRECTION_FLIP"),
            ("USA_FLASH_CRASH:20261204-1102", True),
        )
        self.assertEqual(
            installed["_usa_flash_crash_aggressive_limit_price"](40.02),
            40.01,
        )
        self.assertEqual(
            select_exit_reason("KOR", "MARKET_REGIME_NEUTRAL", "MARKET_REGIME_REVERSAL_TO_BEARISH"),
            ("MARKET_REGIME_REVERSAL_TO_BEARISH", False),
        )
        self.assertEqual(
            select_exit_reason("USA", "USA_OLD_EXIT", "USA_NEW_EXIT"),
            ("USA_NEW_EXIT", False),
        )

    def test_order_module_installs_broker_execution_functions(self):
        installed = install_order_execution_runtime({})
        self.assertEqual(
            set(installed),
            {"execute_buy", "execute_decision", "_execute_order_impl", "execute_order"},
        )


if __name__ == "__main__":
    unittest.main()
