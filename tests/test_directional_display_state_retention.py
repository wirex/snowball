import ast
import re
import unittest
from pathlib import Path
from server_runtime_source import load_server_runtime_source


ROOT = Path(__file__).resolve().parents[1]
SERVER_SOURCE = load_server_runtime_source()
README = ROOT / "README.md"
ENGINE_STATE_RUNTIME = ROOT / "engine_state_runtime.py"


def _functions(source):
    tree = ast.parse(source)
    return {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


class DirectionalDisplayStateRetentionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER_SOURCE
        cls.functions = _functions(cls.source)
        cls.engine_state_source = ENGINE_STATE_RUNTIME.read_text(encoding="utf-8")
        cls.engine_state_functions = _functions(cls.engine_state_source)
        cls.readme = README.read_text(encoding="utf-8")
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.telegram_notification_source = (ROOT / "telegram_notification_runtime.py").read_text(encoding="utf-8")

    def test_source_version_matches_current_release(self):
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])
        self.assertIn(f"Current production architecture — {version}", self.readme)

    def test_direction_rows_use_the_official_market_specific_algorithm_label(self):
        outer = self.functions["log_to_sheet_col"]
        helper = next(
            node for node in ast.walk(outer)
            if isinstance(node, ast.FunctionDef)
            and node.name == "_sheet_direction_algorithm_for_message"
        )
        module = ast.Module(body=[helper], type_ignores=[])
        namespace = {
            "re": re,
            "LIVE_CONFIG": {"RESOLVED_ENGINE": "SESSION_EMA"},
            "_sheet_event_market_code": "USA",
            "is_market_timing_row": False,
            "is_choch_observation_row": False,
            "is_ai_api_error_row": False,
            "is_quant_fallback_row": False,
            "is_telegram_trade_command_row": False,
            "is_order_request_row": False,
            "is_buy_attempt_row": False,
            "is_confirmed_fill_row": False,
            "is_order_status_row": False,
            "is_buy_signal_row": False,
            "is_trade_signal_row": False,
            "is_direction_row": True,
            "is_start_direction_row": False,
            "is_final_direction_row": False,
        }
        exec(compile(module, "<sheet-direction-label>", "exec"), namespace)
        usa_message = (
            "[USA] [DIRECTION] [STRATEGY_PLUGIN_V1] BEARISH\\n"
            "• 총점: -14.20/100 | 현재 상태: BEARISH"
        )
        self.assertEqual(
            namespace["_sheet_direction_algorithm_for_message"](usa_message),
            "STRATEGY_PLUGIN_V1",
        )
        namespace["_sheet_event_market_code"] = "KOR"
        kor_message = (
            "[KOR] [DIRECTION] [STRATEGY_PLUGIN_V1] BEARISH\\n"
            "• 현재 방향: BEARISH"
        )
        self.assertEqual(
            namespace["_sheet_direction_algorithm_for_message"](kor_message),
            "STRATEGY_PLUGIN_V1",
        )

    def test_direction_rows_use_the_official_market_engine_even_without_engine_text(self):
        outer = self.functions["log_to_sheet_col"]
        helper = next(
            node for node in ast.walk(outer)
            if isinstance(node, ast.FunctionDef)
            and node.name == "_sheet_direction_algorithm_for_message"
        )
        module = ast.Module(body=[helper], type_ignores=[])
        namespace = {
            "re": re,
            "_sheet_event_market_code": "USA",
            "is_choch_observation_row": False,
            "is_ai_api_error_row": False,
            "is_quant_fallback_row": False,
            "is_telegram_trade_command_row": False,
            "is_order_request_row": False,
            "is_buy_attempt_row": False,
            "is_confirmed_fill_row": False,
            "is_order_status_row": False,
            "is_buy_signal_row": False,
            "is_trade_signal_row": False,
            "is_direction_row": False,
            "is_start_direction_row": False,
            "is_final_direction_row": False,
            "is_market_timing_row": True,
        }
        exec(compile(module, "<sheet-timing-direction-label>", "exec"), namespace)
        message = "🟡 [USA] [DIRECTION] [STRATEGY_PLUGIN_V1] WAIT | 전략 플러그인 대기"
        self.assertEqual(
            namespace["_sheet_direction_algorithm_for_message"](message),
            "STRATEGY_PLUGIN_V1",
        )

    def test_sheet_direction_decision_maps_bullish_bearish_and_wait(self):
        tree = ast.parse(self.telegram_notification_source)
        helper = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_sheet_direction_decision_value"
        )
        module = ast.Module(body=[helper], type_ignores=[])
        namespace = {}
        exec(compile(module, "<sheet-direction-decision>", "exec"), namespace)
        decide = namespace["_sheet_direction_decision_value"]
        self.assertEqual(decide("BULLISH", True), "BUY")
        self.assertEqual(decide("BEARISH", True), "SELL")
        self.assertEqual(decide("WAIT", True), "WAIT")
        self.assertEqual(decide("NEUTRAL", True), "WAIT")
        self.assertEqual(decide("BULLISH", False), "")

    def test_trade_sheet_rows_use_the_strategy_id_from_the_common_event(self):
        outer = self.functions["log_to_sheet_col"]
        helper = next(
            node for node in ast.walk(outer)
            if isinstance(node, ast.FunctionDef)
            and node.name == "_sheet_direction_algorithm_for_message"
        )
        module = ast.Module(body=[helper], type_ignores=[])
        namespace = {
            "re": re,
            "LIVE_CONFIG": {"RESOLVED_ENGINE": "DECISION_ENGINE"},
            "is_choch_observation_row": False,
            "is_ai_api_error_row": False,
            "is_quant_fallback_row": False,
            "is_telegram_trade_command_row": False,
            "is_order_request_row": False,
            "is_buy_attempt_row": False,
            "is_confirmed_fill_row": False,
            "is_order_status_row": False,
            "is_buy_signal_row": False,
            "is_trade_signal_row": True,
            "is_direction_row": False,
            "is_start_direction_row": False,
            "is_final_direction_row": False,
            "is_market_timing_row": False,
        }
        exec(compile(module, "<sheet-strategy-label>", "exec"), namespace)
        message = "\n".join((
            "🟢 [USA] [매매] BUY SOXL",
            "• 알고리즘: VERTEX_DETECTION_V3",
            "• 매수 방향: BULLISH",
        ))
        label = namespace["_sheet_direction_algorithm_for_message"](message)
        self.assertEqual(label, "VERTEX_DETECTION_V3")

        # Broker lifecycle rows keep ORDER_EXECUTION even if text also carries
        # a strategy-style trade heading.
        namespace["is_order_request_row"] = True
        self.assertEqual(
            namespace["_sheet_direction_algorithm_for_message"](message),
            "ORDER_EXECUTION",
        )

    def test_resolved_engine_display_uses_strategy_plugin_for_both_markets(self):
        helper = self.functions["sync_resolved_engine_display"]
        module = ast.Module(body=[helper], type_ignores=[])
        for mode in ("KOR", "USA"):
            namespace = {"LIVE_CONFIG": {"CURRENT_MODE": mode}, "CURRENT_MODE": mode}
            exec(compile(module, "<resolved-engine-display>", "exec"), namespace)
            self.assertEqual(namespace["sync_resolved_engine_display"](), "STRATEGY_PLUGIN_V1")
            self.assertEqual(namespace["LIVE_CONFIG"]["RESOLVED_ENGINE"], "STRATEGY_PLUGIN_V1")
            self.assertEqual(namespace["LIVE_CONFIG"]["CURRENT_RESOLVED_MARKET_TYPE"], "STRATEGY_PLUGIN_V1")


    def test_target_memory_keeps_last_etf_during_neutral(self):
        remember = self.functions["_remember_last_directional_target"]
        update = self.functions["update_trading_status"]
        remember_source = ast.get_source_segment(self.source, remember)
        update_source = ast.get_source_segment(self.source, update)
        self.assertIn("_LAST_DIRECTIONAL_TARGET_BY_MODE", remember_source)
        self.assertIn("if not target:", remember_source)
        self.assertIn("_remember_last_directional_target(mode, direction)", update_source)
        self.assertIn("remembered_target", update_source)
        self.assertIn('target = "WAIT" if direction_wait else', update_source)

    def test_target_mapping_handles_both_directions_and_neutral_without_overwrite(self):
        names = ("_directional_target_ticker", "_remember_last_directional_target")
        module = ast.Module(body=[self.functions[name] for name in names], type_ignores=[])
        namespace = {"LIVE_CONFIG": {}, "USA_LEV": "SOXL", "USA_INV": "SOXS", "KOR_LEV": "069500", "KOR_INV": "114800"}
        exec(compile(module, "<directional-target-helpers>", "exec"), namespace)
        remember = namespace["_remember_last_directional_target"]
        self.assertEqual(remember("USA", "BEARISH"), "SOXS")
        self.assertEqual(remember("USA", "NEUTRAL"), "")
        self.assertEqual(namespace["LIVE_CONFIG"]["_LAST_DIRECTIONAL_TARGET_BY_MODE"]["USA"], "SOXS")
        self.assertEqual(remember("USA", "BULLISH"), "SOXL")

    def test_strategy_plugin_replaces_retired_session_ema_direction_calculator(self):
        self.assertNotIn("def _calculate_session_ema_direction(", self.source)
        self.assertIn("evaluate_strategy_plugin as evaluate_common_pattern", self.runtime)
        self.assertIn("evaluated = evaluate_common_pattern(", self.runtime)
        self.assertNotIn("def _market_regime_notify_direction_change(", self.runtime)
        self.assertIn("def _market_regime_publish_status(", self.runtime)

    def test_completed_three_minute_bos_progress_is_visible_in_diagnostics(self):
        strategy = (ROOT / "trading_strategy.py").read_text(encoding="utf-8")
        self.assertIn("BOS_LOOKBACK_BARS = 10", strategy)
        self.assertIn("BOS_MAX_AGE_BARS = 10", strategy)
        self.assertIn("latest_3m_timestamp", strategy)
        self.assertIn("completed_3m_bars", self.runtime)
        self.assertIn("BOS =", self.runtime)

    def test_last_target_is_saved_and_restored(self):
        save_source = ast.get_source_segment(self.engine_state_source, self.engine_state_functions["save_engine_state"])
        restore_source = ast.get_source_segment(self.engine_state_source, self.engine_state_functions["apply_saved_engine_state"])
        self.assertIn('"LAST_DIRECTIONAL_TARGET": _saved_directional_target', save_source)
        self.assertIn('saved.get("LAST_DIRECTIONAL_TARGET")', restore_source)

    def test_direction_memory_is_cleared_by_explicit_full_reset(self):
        reset_source = ast.get_source_segment(self.source, self.functions["_reset_engine_session_for_mode"])
        self.assertIn("_clear_directional_display_memory(mode)", reset_source)


if __name__ == "__main__":
    unittest.main()

