import ast
"""Regression tests for the extracted server runtime modules."""
import unittest
from datetime import datetime
from pathlib import Path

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
        source = (ROOT / "server.py").read_text(encoding="utf-8")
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
        source = (ROOT / "server.py").read_text(encoding="utf-8")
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
        source = (ROOT / "server.py").read_text(encoding="utf-8")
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

        server_source = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("from engine_state_runtime import install_engine_state_runtime", server_source)
        self.assertNotIn("def save_engine_state(", server_source)
        self.assertNotIn("def apply_saved_engine_state(", server_source)

    def test_telegram_module_installs_command_handler(self):
        installed = install_telegram_commands({})
        self.assertEqual(set(installed), {"handle_telegram_command", "resolve_telegram_command_market"})
        self.assertEqual(installed["handle_telegram_command"].__name__, "handle_telegram_command")

    def test_server_starts_both_market_vertex_v3_workers(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertNotIn("from runtime_loop import", source)
        self.assertNotIn('t_kor_decision.start()', source)
        self.assertIn('t_kor_regime.start()', source)
        self.assertIn('t_usa_regime.start()', source)
        self.assertIn('t_decision_exit.start()', source)
        self.assertIn('t_manual_guard.start()', source)


    def test_market_regime_runtime_installs_both_vertex_v3_workers(self):
        namespace = {}
        installed = install_market_regime_runtime(namespace)
        self.assertIn("_market_regime_kor_tick", installed)
        self.assertIn("kor_market_regime_thread", installed)
        self.assertIn("_market_regime_usa_tick", installed)
        self.assertNotIn("USA_ETF_INPUT_KEYS", installed)
        namespace.update(installed)
        self.assertIs(installed["_market_regime_usa_tick"].__globals__, namespace)


    def test_market_regime_runtime_exports_v3_direction_persistence_helper(self):
        namespace = {}
        installed = install_market_regime_runtime(namespace)
        self.assertIn("_market_regime_record_confirmed_direction", installed)
        self.assertIn("_market_regime_kor_tick", installed)
        namespace.update(installed)
        self.assertIs(installed["_market_regime_record_confirmed_direction"].__globals__, namespace)








    def test_market_data_runtime_installs_soxl_data_and_common_kis_adapters(self):
        namespace = {"SERVER_SENTINEL": "shared"}
        installed = install_market_data_runtime(namespace)
        self.assertIn("_refresh_usa_symbol_market_db", installed)
        self.assertIn("_refresh_kor_symbol_market_db", installed)
        self.assertIn("_market_regime_fetch_kor_snapshot", installed)
        self.assertIn("_market_regime_fetch_usa_snapshot", installed)
        self.assertIn("_symbol_market_db_get_bars", installed)
        self.assertNotIn("_fetch_kis_usa_macro_etf_snapshots", installed)
        self.assertNotIn("_fetch_kis_kor_decision_snapshot", installed)
        self.assertTrue(all(fn.__globals__ is namespace for fn in installed.values()))


    def test_usa_current_price_uses_session_specific_exchange_codes(self):
        server_source = (ROOT / "server.py").read_text(encoding="utf-8")
        tree = ast.parse(server_source)
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "fetch_current_price")
        fetch_current_price_source = ast.get_source_segment(server_source, node)
        self.assertIn("def _usa_kis_quote_exchange_code(ticker, session):", server_source)
        self.assertIn("_usa_kis_exchange_routes_for_symbol(ticker, session)", server_source)
        self.assertIn("excd = _usa_kis_quote_exchange_code(ticker_clean, usa_session)", fetch_current_price_source)
        self.assertNotIn('excd = {"NYSE": "NYS", "NASD": "NAS"}', fetch_current_price_source)


    def test_kis_token_is_persisted_securely_and_403_diagnostics_are_detailed(self):
        server_source = (ROOT / "server.py").read_text(encoding="utf-8")
        token_store_source = (ROOT / "kis_token_store.py").read_text(encoding="utf-8")
        self.assertIn("def _restore_kis_access_token_from_disk(", server_source)
        self.assertIn("load_kis_cached_access_token(", server_source)
        self.assertIn("save_kis_cached_access_token(", server_source)
        self.assertIn("describe_kis_http_error(", server_source)
        self.assertIn('"Retry-After"', token_store_source)
        self.assertIn("os.fchmod(fd, 0o600)", token_store_source)
        self.assertIn("os.chmod(directory, 0o700)", token_store_source)
        self.assertIn(".kis_auth/", (ROOT / ".gitignore").read_text(encoding="utf-8"))




    def test_market_workers_use_v3_completed_one_minute_pivots(self):
        source = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("analyze_usa_vertex_detection(", source)
        self.assertIn("analyze_kor_vertex_detection(", source)
        self.assertIn("VERTEX_DETECTION_V3", source)
        self.assertIn("SOXL", source)
        self.assertIn("069500", source)
        self.assertIn("def _market_regime_kor_tick(", source)
        self.assertNotIn("DECISION_ENGINE.evaluate", source)


    def test_position_exit_module_installs_common_v3_exit_handler(self):
        installed = install_position_exit_runtime({})
        self.assertIn("_decision_engine_process_exit", installed)
        self.assertIn("_decision_engine_clear_stale_sell_pending", installed)
        self.assertIn("_decision_engine_exit_reason_for_request", installed)
        self.assertNotIn("_kor_flash_crash_aggressive_limit_price", installed)
        self.assertNotIn("_usa_flash_crash_aggressive_limit_price", installed)
        choose = installed["_decision_engine_exit_reason_for_request"]
        self.assertEqual(choose("USA", "OLD", "VERTEX_DETECTION_V3_REVERSAL"), ("VERTEX_DETECTION_V3_REVERSAL", False))


    def test_order_module_installs_common_broker_execution_functions(self):
        installed = install_order_execution_runtime({})
        self.assertEqual(set(installed), {"execute_buy", "_execute_order_impl", "execute_order"})



if __name__ == "__main__":
    unittest.main()
