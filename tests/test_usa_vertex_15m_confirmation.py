"""Regression tests for the split SOXL 1m Vertex runtime architecture."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class VertexSplitRuntimeTests(unittest.TestCase):
    def test_three_independent_components_are_the_live_runtime_route(self):
        runtime_source = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime_source.index("def _market_regime_usa_vertex_detection_snapshot(")
        end = runtime_source.index("\ndef _market_regime_usa_soxl_reference_quote(", start)
        snapshot = runtime_source[start:end]
        self.assertIn("analyze_usa_vertex_detection(", snapshot)
        self.assertIn("bullish_state=bullish_engine_state", snapshot)
        self.assertIn("bearish_state=bearish_engine_state", snapshot)
        self.assertIn("coordinator_state=coordinator_state", snapshot)
        self.assertIn("rapid_move=rapid_move", snapshot)
        self.assertNotIn("_market_regime_usa_rapid_move_strategy_signal(", snapshot)

        bullish = (ROOT / "vertex_bullish_engine.py").read_text(encoding="utf-8")
        bearish = (ROOT / "vertex_bearish_engine.py").read_text(encoding="utf-8")
        coordinator = (ROOT / "vertex_direction_coordinator.py").read_text(encoding="utf-8")
        self.assertIn("from vertex_detection import confirmed_inverse_pivot_highs", bullish)
        self.assertNotIn("confirmed_pivot_lows", bullish)
        self.assertIn("from vertex_detection import confirmed_pivot_lows", bearish)
        self.assertNotIn("confirmed_inverse_pivot_highs", bearish)
        self.assertIn("analyze_bullish_engine", coordinator)
        self.assertIn("analyze_bearish_engine", coordinator)
        self.assertIn("next_allowed_direction", coordinator)
        self.assertIn("default_coordinator_state", coordinator)

    def test_stale_feed_is_data_wait_and_never_publishes_old_direction_as_current(self):
        source = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = source.index('    def _wait(reason, source_key=""')
        end = source.index("\n    if state_unavailable:", start)
        wait = source[start:end]
        self.assertIn('"market_direction": "WAIT"', wait)
        self.assertIn('"last_confirmed_direction": previous_direction or "WAIT"', wait)
        self.assertIn('"data_status": "DATA_WAIT"', wait)
        self.assertIn('status="WAIT"', wait)
        self.assertIn('"soxl_completed_1m_age_sec"', wait)

    def test_split_engine_architecture_is_reported_and_feed_clock_diagnostics_remain(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("independent BULLISH inverse-high engine", source)
        self.assertIn("independent BEARISH standard-low engine", source)
        self.assertIn("alternation coordinator", source)
        market_data = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        self.assertIn('"latest_source_timezone"', market_data)
        self.assertIn('"latest_raw_local_clock"', market_data)
        self.assertIn('"latest_raw_kst_clock"', market_data)


if __name__ == "__main__":
    unittest.main()
