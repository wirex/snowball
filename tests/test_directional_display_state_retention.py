import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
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
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.functions = _functions(cls.source)
        cls.engine_state_source = ENGINE_STATE_RUNTIME.read_text(encoding="utf-8")
        cls.engine_state_functions = _functions(cls.engine_state_source)
        cls.readme = README.read_text(encoding="utf-8")
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")

    def test_source_version_matches_current_release(self):
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])
        self.assertIn(f"Current production architecture — {version}", self.readme)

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

    def test_decision_engine_replaces_retired_session_ema_direction_calculator(self):
        self.assertNotIn("def _calculate_session_ema_direction(", self.source)
        self.assertIn("DECISION_ENGINE.evaluate_minute(", self.runtime)
        self.assertIn("def _market_regime_notify_direction_change(", self.runtime)

    def test_completed_five_minute_quality_is_visible_in_diagnostics(self):
        self.assertIn("추세 품질 진단", self.runtime)
        self.assertIn("trend_bars", self.runtime)
        self.assertIn("trend_required_bars", self.runtime)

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
