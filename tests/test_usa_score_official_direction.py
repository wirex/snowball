"""Regression tests for the single-strategy plug-in direction authority."""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from strategy_plugin import (
    ENGINE_ID,
    VERSION,
    _reset_strategy_plugin_for_tests,
    evaluate_strategy_plugin,
    strategy_is_registered,
)

ROOT = Path(__file__).resolve().parents[1]


class StrategyPluginAuthorityTests(unittest.TestCase):
    def tearDown(self):
        _reset_strategy_plugin_for_tests()

    def test_runtime_release_and_single_direction_authority(self):
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        version_line = next(
            line for line in server.splitlines()
            if line.startswith("# Version:")
        )
        current_version = version_line.split(":", 1)[1].strip()
        self.assertEqual(VERSION, current_version)
        self.assertEqual(ENGINE_ID, "STRATEGY_PLUGIN_V1")
        self.assertIn(f'VERSION = "{current_version}"', server)
        self.assertIn(f"# Version: {current_version}", server)
        self.assertIn("from strategy_plugin import", runtime)
        self.assertIn("evaluate_strategy_plugin as evaluate_common_pattern", runtime)

        kor_start = runtime.index("def _market_regime_kor_result(")
        kor_end = runtime.index("def _market_regime_flash_flip_action(", kor_start)
        kor_result = runtime[kor_start:kor_end]
        usa_start = runtime.index("def _market_regime_usa_tick(")
        usa_end = runtime.index("\ndef usa_market_regime_thread(", usa_start)
        usa_tick = runtime[usa_start:usa_end]

        self.assertIn('_market_regime_common_pattern_snapshot(\n        "KOR"', kor_result)
        self.assertIn('_market_regime_common_pattern_snapshot(\n        "USA"', usa_tick)
        self.assertNotIn("DECISION_ENGINE.evaluate_minute(", kor_result)
        self.assertNotIn("DECISION_ENGINE.evaluate_minute(", usa_tick)
        self.assertNotIn('pattern_evaluator("SOXL"', usa_tick)
        self.assertNotIn("_usa_pattern_detect_v1(", usa_tick)
        self.assertNotIn("evaluate_market_regime_abcd(", usa_tick)
        self.assertIn('_market_regime_apply_direction("USA", result', usa_tick)
        self.assertIn("evaluate_usa_entry_risk(", usa_tick)

    def test_missing_strategy_fails_closed_to_wait(self):
        bars = [{"timestamp": 1_800_000_000.0, "close": 100.0}]
        with patch.dict(sys.modules, {"trading_strategy": None}):
            _reset_strategy_plugin_for_tests()
            result = evaluate_strategy_plugin("USA", bars)
        self.assertFalse(strategy_is_registered())
        self.assertEqual(result["engine_id"], ENGINE_ID)
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertFalse(result["event"])
        self.assertFalse(result["entry_allowed"])
        self.assertFalse(result["orders_allowed"])
        self.assertFalse(result["broker_order_submitted"])
        self.assertEqual(result["reason"], "NO_STRATEGY_REGISTERED")

    def test_registered_strategy_result_is_normalized_and_entry_permission_is_explicit(self):
        module = types.ModuleType("trading_strategy")
        module.VERSION = "12.22.99"
        module.evaluate_strategy = lambda market, bars_1m, bars_5m, context: {
            "status": "READY",
            "direction": "BULLISH",
            "candidate_direction": "BULLISH",
            "signal_event": True,
            "entry_allowed": True,
            "reason": "test confirmed entry",
            "selected_pattern": "TEST_PATTERN",
            "state": {"last_bar": bars_1m[-1]["timestamp"]},
        }
        bars = [{"timestamp": 1_800_000_000.0, "close": 100.0}]
        with patch.dict(sys.modules, {"trading_strategy": module}):
            _reset_strategy_plugin_for_tests()
            result = evaluate_strategy_plugin("USA", bars)
        self.assertTrue(strategy_is_registered())
        self.assertEqual(result["version"], "12.22.99")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["event"])
        self.assertTrue(result["entry_allowed"])
        self.assertFalse(result["orders_allowed"])
        self.assertFalse(result["broker_order_submitted"])

    def test_direction_event_without_entry_permission_cannot_authorize_entry(self):
        module = types.ModuleType("trading_strategy")
        module.evaluate_strategy = lambda *_args: {
            "status": "READY",
            "direction": "BEARISH",
            "signal_event": True,
            "entry_allowed": False,
            "reason": "direction changed; entry not qualified",
        }
        bars = [{"timestamp": 1_800_000_000.0, "close": 100.0}]
        with patch.dict(sys.modules, {"trading_strategy": module}):
            _reset_strategy_plugin_for_tests()
            result = evaluate_strategy_plugin("USA", bars)
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["event"])
        self.assertFalse(result["entry_allowed"])

    def test_invalid_plugin_output_and_exceptions_fail_closed(self):
        invalid = types.ModuleType("trading_strategy")
        invalid.evaluate_strategy = lambda *_args: {
            "status": "READY", "direction": "UP", "signal_event": True,
            "entry_allowed": True,
        }
        bars = [{"timestamp": 1_800_000_000.0, "close": 100.0}]
        with patch.dict(sys.modules, {"trading_strategy": invalid}):
            _reset_strategy_plugin_for_tests()
            result = evaluate_strategy_plugin("KOR", bars)
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["status"], "ERROR")
        self.assertFalse(result["entry_allowed"])

        broken = types.ModuleType("trading_strategy")
        def fail(*_args):
            raise RuntimeError("failure")
        broken.evaluate_strategy = fail
        with patch.dict(sys.modules, {"trading_strategy": broken}):
            _reset_strategy_plugin_for_tests()
            result = evaluate_strategy_plugin("KOR", bars)
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["status"], "ERROR")
        self.assertFalse(result["entry_allowed"])


if __name__ == "__main__":
    unittest.main()
