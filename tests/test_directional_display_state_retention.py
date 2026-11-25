import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
README = ROOT / "README.md"


def _functions(source):
    tree = ast.parse(source)
    return {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _source(source, node):
    return ast.get_source_segment(source, node)


class DirectionalDisplayStateRetentionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.functions = _functions(cls.source)
        cls.readme = README.read_text(encoding="utf-8")

    def test_source_version_matches_current_release(self):
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertEqual(version_line.split('"')[1], "11.25.07")
        self.assertIn("# Version: 11.25.07", self.source.splitlines()[:10])
        self.assertIn("Current production direction engine — 11.25.07", self.readme)

    def test_target_memory_keeps_last_directional_etf_during_neutral(self):
        remember = self.functions["_remember_last_directional_target"]
        update = self.functions["update_trading_status"]
        remember_source = _source(self.source, remember)
        update_source = _source(self.source, update)
        self.assertIn('_LAST_DIRECTIONAL_TARGET_BY_MODE', remember_source)
        self.assertIn('if not target:', remember_source)
        self.assertIn('_remember_last_directional_target(mode, direction)', update_source)
        self.assertIn('remembered_target', update_source)
        self.assertIn('target = directional_target or remembered_target or "-"', update_source)
        self.assertNotIn('TRADING_STATUS.get("ticker")', update_source)

    def test_target_mapping_handles_both_directions_and_neutral_without_overwrite(self):
        names = (
            "_directional_target_ticker",
            "_remember_last_directional_target",
        )
        module = ast.Module(
            body=[self.functions[name] for name in names],
            type_ignores=[],
        )
        namespace = {
            "LIVE_CONFIG": {},
            "USA_LEV": "SOXL",
            "USA_INV": "SOXS",
            "KOR_LEV": "069500",
            "KOR_INV": "114800",
        }
        exec(compile(module, "<directional-target-helpers>", "exec"), namespace)
        remember = namespace["_remember_last_directional_target"]
        self.assertEqual(remember("USA", "BEARISH"), "SOXS")
        self.assertEqual(remember("USA", "NEUTRAL"), "")
        self.assertEqual(
            namespace["LIVE_CONFIG"]["_LAST_DIRECTIONAL_TARGET_BY_MODE"]["USA"],
            "SOXS",
        )
        self.assertEqual(remember("USA", "BULLISH"), "SOXL")
        self.assertEqual(
            namespace["LIVE_CONFIG"]["_LAST_DIRECTIONAL_TARGET_BY_MODE"]["USA"],
            "SOXL",
        )

    def test_previous_session_angle_is_separate_from_current_direction_calculation(self):
        calculate = _source(
            self.source,
            self.functions["_calculate_session_ema_direction"],
        )
        self.assertIn('_SESSION_EMA_LAST_VALID_ANGLE', calculate)
        self.assertIn('"SESSION_EMA_DISPLAY_ANGLE_DEG": display_angle_degrees', calculate)
        self.assertIn('"SESSION_EMA_DISPLAY_ANGLE_SESSION": display_angle_session', calculate)
        self.assertIn('"SESSION_EMA_ANGLE_DISPLAY_CACHED": display_angle_cached', calculate)
        self.assertIn('"SESSION_EMA_ANGLE_CURRENT_READY": data_ready', calculate)
        self.assertIn('_cached_age < ENGINE_SESSION_RESET_INTERVAL_DAYS', calculate)
        self.assertIn('classify_ema20_angle_direction(\n                angle_degrees', calculate)
        self.assertLess(
            calculate.index('classify_ema20_angle_direction(\n                angle_degrees'),
            calculate.index('# Keep the latest completed-session angle for display only'),
        )

    def test_quant_diagnostic_labels_previous_session_angle_as_display_only(self):
        self.assertIn('quant_result.get("SESSION_EMA_DISPLAY_ANGLE_DEG")', self.source)
        self.assertIn('직전 {_quant_angle_session} 세션 마지막 값, 표시 전용', self.source)
        self.assertIn('진행률 {_quant_5m_progress_percent}%', self.source)
        self.assertIn('남은 시간 {_quant_5m_eta_text}', self.source)

    def test_target_and_angle_are_persisted_and_restored(self):
        save = _source(self.source, self.functions["save_engine_state"])
        restore = _source(self.source, self.functions["apply_saved_engine_state"])
        self.assertIn('"LAST_DIRECTIONAL_TARGET": _saved_directional_target', save)
        self.assertIn('"SESSION_EMA_LAST_VALID_ANGLE": _saved_last_valid_angle', save)
        self.assertIn('saved.get("LAST_DIRECTIONAL_TARGET")', restore)
        self.assertIn('saved.get("SESSION_EMA_LAST_VALID_ANGLE")', restore)
        self.assertIn('ENGINE_SESSION_RESET_INTERVAL_DAYS', restore)

    def test_direction_confirmation_memory_is_cleared_by_full_reset(self):
        clear = _source(self.source, self.functions["_clear_directional_display_memory"])
        self.assertIn('_SESSION_EMA_DIRECTION_CONFIRMATION_STATE', clear)
        full_reset = _source(self.source, self.functions["_reset_engine_session_for_mode"])
        self.assertIn('_clear_directional_display_memory(mode)', full_reset)

    def test_only_manual_or_full_engine_reset_clears_display_memory(self):
        full_reset = _source(
            self.source,
            self.functions["_reset_engine_session_for_mode"],
        )
        daily_reset = _source(
            self.source,
            self.functions["reset_daily_variables"],
        )
        self.assertIn('_clear_directional_display_memory(mode)', full_reset)
        self.assertNotIn('_clear_directional_display_memory', daily_reset)
        clear = _source(
            self.source,
            self.functions["_clear_directional_display_memory"],
        )
        self.assertIn('targets.pop(mode, None)', clear)
        self.assertIn('angles.pop(mode, None)', clear)

    def test_readme_documents_neutral_target_and_display_only_angle(self):
        self.assertIn('A NEUTRAL reading keeps the previous target visible', self.readme)
        self.assertIn('display-only', self.readme)
        self.assertIn('`/reset`', self.readme)


if __name__ == "__main__":
    unittest.main()
