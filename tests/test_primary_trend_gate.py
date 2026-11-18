import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
README = ROOT / "README.md"


class PrimaryTrendGateIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)
        cls.functions = {
            node.name: ast.get_source_segment(cls.source, node)
            for node in cls.tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

    def test_actual_source_version_is_11_18_13(self):
        self.assertIn('VERSION = "11.18.13"', self.source)
        self.assertIn("# Version: 11.18.13", self.source.splitlines()[:10])

    def test_primary_trend_uses_240_completed_minute_bars(self):
        self.assertIn('"PRIMARY_TREND_LOOKBACK_BARS": 240', self.source)
        self.assertIn('"PRIMARY_TREND_MIN_SLOPE_PCT": 0.30', self.source)
        self.assertIn('"PRIMARY_TREND_BREAK_CONFIRM_BARS": 3', self.source)
        calculate = self.functions["_calculate_ema520_cross_1m"]
        self.assertIn("update_primary_trend_state(", calculate)
        self.assertIn("list(closes.iloc[-(_primary_lookback + 1):])", calculate)
        self.assertIn("list(ema20.iloc[-(_primary_lookback + 1):])", calculate)

    def test_short_countertrend_ema_is_not_the_selected_direction(self):
        calculate = self.functions["_calculate_ema520_cross_1m"]
        self.assertIn('_raw_ema_direction = _dir(direction)', calculate)
        self.assertIn('direction = _primary_direction', calculate)
        self.assertIn('"EMA520_RAW_DIRECTION":_raw_ema_direction', calculate)
        self.assertIn('"EMA520_CANDIDATE_DIRECTION":direction', calculate)
        self.assertIn('"EMA520_ACTIONABLE_DIRECTION_CHANGED":_actionable_direction_changed', calculate)

    def test_order_path_uses_actionable_direction_but_whipsaw_uses_raw_ema(self):
        self.assertIn(
            'quant_result.get("EMA520_ACTIONABLE_DIRECTION_CHANGED", quant_result.get("EMA520_DIRECTION_CHANGED", False))',
            self.source,
        )
        self.assertIn(
            'direction=quant_result.get("EMA520_RAW_DIRECTION", _ema_primary_direction)',
            self.source,
        )
        self.assertIn(
            'direction_changed=bool(quant_result.get("EMA520_DIRECTION_CHANGED", False))',
            self.source,
        )

    def test_primary_trend_state_is_saved_restored_and_market_scoped(self):
        save = self.functions["save_engine_state"]
        restore = self.functions["apply_saved_engine_state"]
        reset = self.functions["_reset_engine_session_for_mode"]
        self.assertIn('"PRIMARY_TREND_STATE": dict(', save)
        self.assertIn('saved.get("PRIMARY_TREND_STATE")', restore)
        self.assertIn('_primary_trend_states.pop(mode, None)', reset)
        self.assertIn('_primary_trend_map[mode] = dict(_saved_primary_trend)', restore)

    def test_previous_30_minute_raw_ema_hold_is_disabled(self):
        self.assertIn('"EMA520_MIN_DIRECTION_HOLD_MINUTES": 0', self.source)

    def test_readme_matches_current_version_and_policy(self):
        readme = README.read_text(encoding="utf-8")
        self.assertIn("Current source version is **11.18.13**", readme)
        self.assertIn("240-bar primary trend", readme)
        self.assertIn("same-side re-entry", readme)


if __name__ == "__main__":
    unittest.main()
