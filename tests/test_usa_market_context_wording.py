"""USA runtime wording and wiring for Vertex Detection V1."""
import unittest
from pathlib import Path

from market_regime_runtime import install_market_regime_runtime
from vertex_detection import STRATEGY_ID


ROOT = Path(__file__).resolve().parents[1]


class UsaVertexDetectionRuntimeTests(unittest.TestCase):
    def test_strategy_id_and_usa_vertex_functions_are_installed(self):
        self.assertEqual(STRATEGY_ID, "VERTEX_DETECTION_V1")
        installed = install_market_regime_runtime({})
        for name in (
            "_market_regime_usa_vertex_detection_snapshot",
            "_market_regime_usa_vertex_direction_result",
            "_market_regime_notify_usa_vertex_detection",
            "_market_regime_apply_usa_vertex_detection",
            "_market_regime_usa_vertex_detection_basis_line",
        ):
            self.assertTrue(callable(installed.get(name)), name)

    def test_vertex_algorithm_uses_soxx_completed_bars_and_excludes_other_inputs(self):
        source = (ROOT / "vertex_detection.py").read_text(encoding="utf-8")
        self.assertIn("confirmed_inverse_pivot_highs", source)
        self.assertIn("VERTEX_DETECTION_V1", source)
        self.assertIn("latest_price > previous_price", source)
        self.assertIn("latest_price < previous_price", source)
        self.assertNotIn("VIXY", source)
        self.assertNotIn("latest_pivot_low", source)
        self.assertNotIn("BOS", source)

    def test_runtime_has_no_retired_soxx_structure_algorithm_or_vixy_strategy_fetch(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("from vertex_detection import", runtime)
        self.assertIn("_market_regime_usa_vertex_detection_snapshot", runtime)
        self.assertIn("_market_regime_apply_usa_vertex_detection", runtime)
        self.assertNotIn("swing_structure_trade", runtime)
        self.assertNotIn("SOXX_STRUCTURE_EDGE_V1", runtime)
        snapshot_start = runtime.index("def _market_regime_usa_vertex_detection_snapshot(")
        snapshot_end = runtime.index("\ndef ", snapshot_start + 1)
        snapshot = runtime[snapshot_start:snapshot_end]
        self.assertIn('"SOXX", 1, max_bars=600', snapshot)
        self.assertNotIn('"VIXY"', snapshot)

    def test_usa_status_describes_inverse_pivot_high_comparison(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("[VERTEX DETECTION] 최종 방향", runtime)
        self.assertIn("새 역피봇 고점 > 직전 고점 = BULLISH", runtime)
        self.assertIn("새 역피봇 고점 < 직전 고점 = BEARISH", runtime)
        self.assertIn("다음 역피봇 고점이 낮아질 때까지 유지", runtime)
        self.assertIn("추가 매수 없음", runtime)


if __name__ == "__main__":
    unittest.main()
