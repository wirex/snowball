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
        self.assertIn("minimum_bars = 7", snapshot)
        self.assertIn("bullish_state=bullish_engine_state", snapshot)
        self.assertIn("bearish_state=bearish_engine_state", snapshot)
        self.assertIn('"1M_4L_3R"', snapshot)
        self.assertIn('f"SOXL:1m:{int(stamp_1m)}"', snapshot)
        self.assertIn("_market_regime_usa_vertex_seven_bar_state_log(bars_1m)", snapshot)
        self.assertLess(snapshot.index("_market_regime_usa_vertex_seven_bar_state_log(bars_1m)"), snapshot.index("evaluate_usa_rapid_move(bars_1m"))
        self.assertNotIn("bars_15m", snapshot)
        self.assertNotIn("aggregate_completed_15m_bars", snapshot)
        self.assertNotIn("resolve_vertex_timeframe_alignment", snapshot)

    def test_v3_uses_inverse_high_and_standard_low_with_minimum_change(self):
        source = (ROOT / "vertex_detection.py").read_text(encoding="utf-8")
        start = source.index("def analyze_vertex_detection_v3(")
        end = source.index("\ndef analyze_usa_vertex_detection_v3(", start)
        v3 = source[start:end]
        self.assertIn("V3_LEFT_SIDE_BARS = 4", source)
        self.assertIn("V3_RIGHT_SIDE_BARS = 3", source)
        self.assertIn("V3_MIN_DIRECTION_CHANGE_PCT = 0.30", source)
        self.assertIn("confirmed_inverse_pivot_highs(", v3)
        self.assertIn("confirmed_pivot_lows(", v3)
        self.assertIn("minimum_direction_change_pct", v3)
        self.assertNotIn("V3_BEARISH_CONFIRMATION_BARS", source)
        self.assertNotIn("_consecutive_declining_close_streak", source)
        self.assertNotIn("ATR", v3)

    def test_v3_runtime_status_explains_both_pivot_rules_and_threshold(self):
        bullish = (ROOT / "vertex_bullish_engine.py").read_text(encoding="utf-8")
        bearish = (ROOT / "vertex_bearish_engine.py").read_text(encoding="utf-8")
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("MIN_PIVOT_REVERSAL_PCT = 0.30", bullish)
        self.assertIn("left_bars=3, right_bars=3", bullish)
        self.assertIn("HIGHER_INVERSE_PIVOT", bullish)
        self.assertIn("MIN_DIRECTION_CHANGE_PCT = 0.30", bearish)
        self.assertIn("confirmed_pivot_lows", bearish)
        self.assertIn("LOWER_STANDARD_PIVOT_LOW", bearish)
        self.assertIn("새 역피봇 고점 상승 확인", runtime)
        self.assertIn("정피봇 저점 두 개 비교에서 최신 저점 하락", runtime)
        self.assertNotIn("완료 15분봉", runtime)
        self.assertNotIn("HH+HL=BULLISH", runtime)
        self.assertNotIn("LH+LL=BEARISH", runtime)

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

    def test_reversal_audit_records_sell_before_new_direction_buy(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("# Audit confirmed strategy actions before any KIS balance")
        end = runtime.index("is_new_vertex = bool(vertex.get(\"new_vertex\"))", start)
        audit = runtime[start:end]
        self.assertLess(audit.index('action="SELL"'), audit.index('action="BUY"'))

    def test_v3_snapshot_persists_single_timeframe_pivots_only(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_vertex_detection_snapshot(")
        end = runtime.index("\ndef _market_regime_usa_soxl_reference_quote(", start)
        snapshot = runtime[start:end]
        self.assertIn('"pivot_highs": accumulated_highs', snapshot)
        self.assertIn('"pivot_lows": accumulated_lows', snapshot)
        self.assertIn('"timeframe": "1M_4L_3R"', snapshot)
        self.assertNotIn("pivot_highs_1m", snapshot)
        self.assertNotIn("pivot_lows_1m", snapshot)


if __name__ == "__main__":
    unittest.main()
