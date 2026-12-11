"""USA runtime wiring and wording for Vertex Detection V3."""
import unittest
from pathlib import Path

from market_regime_runtime import install_market_regime_runtime
from vertex_detection import STRATEGY_ID_V3


ROOT = Path(__file__).resolve().parents[1]


class UsaVertexDetectionV3RuntimeTests(unittest.TestCase):
    def test_v3_is_the_active_strategy_and_runtime_functions_are_installed(self):
        self.assertEqual(STRATEGY_ID_V3, "VERTEX_DETECTION_V3")
        installed = install_market_regime_runtime({})
        for name in (
            "_market_regime_usa_vertex_detection_snapshot",
            "_market_regime_usa_vertex_direction_result",
            "_market_regime_notify_usa_vertex_detection",
            "_market_regime_apply_usa_vertex_detection",
            "_market_regime_usa_vertex_detection_basis_line",
        ):
            self.assertTrue(callable(installed.get(name)), name)

    def test_completed_1m_snapshot_uses_only_the_7_bar_4_left_3_right_rule(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_vertex_detection_snapshot(")
        end = runtime.index("\ndef _market_regime_usa_soxl_reference_quote(", start)
        snapshot = runtime[start:end]
        self.assertIn('"SOXL", 1, max_bars=1600', snapshot)
        self.assertIn("len(bars_1m) < 7", snapshot)
        self.assertIn("pivot_high_history=pivot_high_history", snapshot)
        self.assertIn('"1M_4L_3R"', snapshot)
        self.assertIn('f"SOXL:1m:{int(stamp_1m)}"', snapshot)
        self.assertNotIn("bars_15m", snapshot)
        self.assertNotIn("aggregate_completed_15m_bars", snapshot)
        self.assertNotIn("resolve_vertex_timeframe_alignment", snapshot)
        self.assertNotIn("pivot_low_history", snapshot)

    def test_v3_uses_standard_pivot_high_and_five_down_closes_without_pivot_lows(self):
        source = (ROOT / "vertex_detection.py").read_text(encoding="utf-8")
        start = source.index("def analyze_vertex_detection_v3(")
        end = source.index("\\ndef analyze_usa_vertex_detection_v3(", start)
        v3 = source[start:end]
        self.assertIn("V3_LEFT_SIDE_BARS = 4", source)
        self.assertIn("V3_RIGHT_SIDE_BARS = 3", source)
        self.assertIn("V3_STANDARD_PIVOT_LEFT_BARS = 3", source)
        self.assertIn("V3_STANDARD_PIVOT_RIGHT_BARS = 3", source)
        self.assertIn("V3_BEARISH_CONFIRM_DOWN_BARS = 5", source)
        self.assertIn("confirmed_inverse_pivot_highs(", v3)
        self.assertIn("confirmed_standard_pivot_highs_v3(", v3)
        self.assertIn("count_consecutive_down_closes_after_pivot(", v3)
        self.assertNotIn('latest_close < float(prior_high["price"])', v3)
        self.assertNotIn("confirmed_pivot_lows(", v3)
        self.assertNotIn("pivot_low_history", v3)
        self.assertNotIn("ATR", v3)

    def test_bearish_runtime_status_uses_standard_pivot_and_five_falling_closes(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("좌측 4개(후보 포함) + 우측 3개", runtime)
        self.assertIn("정피봇 고점 이후 완료 1분봉 종가 5개 연속 하락", runtime)
        self.assertNotIn("이전 역피봇 기준선 아래 완료 1분봉 종가=BEARISH", runtime)
        self.assertNotIn("정피봇 미사용", runtime)
        self.assertNotIn("완료 15분봉", runtime)
        self.assertNotIn("HH+HL=BULLISH", runtime)
        self.assertNotIn("LH+LL=BEARISH", runtime)

    def test_rapid_move_is_evaluated_before_vertex_v3_and_returns_as_override(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_vertex_detection_snapshot(")
        end = runtime.index("\\ndef _market_regime_usa_soxl_reference_quote(", start)
        snapshot = runtime[start:end]
        rapid_pos = snapshot.index("rapid_move = evaluate_usa_rapid_move(bars_1m")
        override_pos = snapshot.index("_market_regime_usa_rapid_move_strategy_signal(")
        vertex_pos = snapshot.index("direction_signal = analyze_usa_vertex_detection(")
        self.assertLess(rapid_pos, override_pos)
        self.assertLess(override_pos, vertex_pos)
        self.assertIn("if isinstance(rapid_signal, dict):\\n        return rapid_signal", snapshot)

    def test_direction_change_remains_gated_by_confirmed_vertex_reversal(self):
        installed = install_market_regime_runtime({})
        is_reversal = installed["_market_regime_usa_vertex_is_direction_reversal"]
        self.assertFalse(is_reversal({"new_vertex": False, "direction_changed": True}))
        self.assertFalse(is_reversal({"new_vertex": True, "direction_changed": False}))
        self.assertTrue(is_reversal({"new_vertex": True, "direction_changed": True}))

        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        adapter_start = runtime.index("def _market_regime_apply_usa_vertex_detection(")
        adapter_end = runtime.index("\ndef _market_regime_usa_tick(", adapter_start)
        adapter = runtime[adapter_start:adapter_end]
        self.assertIn("_market_regime_usa_vertex_is_direction_reversal(vertex)", adapter)
        self.assertIn("_decision_engine_reconcile_pending(\"USA\", fast_state)", adapter)
        self.assertIn("pending_orders", adapter)
        self.assertIn("persist_vertex_baseline()", adapter)

    def test_v3_snapshot_persists_single_timeframe_pivots_only(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_vertex_detection_snapshot(")
        end = runtime.index("\ndef _market_regime_usa_soxl_reference_quote(", start)
        snapshot = runtime[start:end]
        self.assertIn('"pivot_highs": accumulated_highs', snapshot)
        self.assertIn('"timeframe": "1M_4L_3R"', snapshot)
        self.assertNotIn("pivot_highs_1m", snapshot)
        self.assertNotIn("pivot_lows_1m", snapshot)
        self.assertNotIn("accumulated_lows", snapshot)


if __name__ == "__main__":
    unittest.main()
