"""Regression tests for the split USA Vertex runtime exports."""
import unittest
from pathlib import Path

from market_regime_runtime import install_market_regime_runtime
from vertex_direction_coordinator import (
    COORDINATOR_ID,
    analyze_kor_vertex_detection_split,
    analyze_usa_vertex_detection_split,
    default_coordinator_state,
)


class MarketRegimeRuntimeExportTests(unittest.TestCase):
    def test_split_vertex_coordinator_helpers_are_exported_to_server_namespace(self):
        namespace = {}
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)

        self.assertEqual(namespace["USA_VERTEX_COORDINATOR_ID"], COORDINATOR_ID)
        self.assertIs(
            namespace["analyze_usa_vertex_detection"],
            analyze_usa_vertex_detection_split,
        )
        self.assertIs(
            namespace["analyze_kor_vertex_detection"],
            analyze_kor_vertex_detection_split,
        )
        self.assertIs(
            namespace["_market_regime_kor_tick"].__globals__,
            namespace,
        )
        self.assertIs(
            namespace["kor_market_regime_thread"].__globals__,
            namespace,
        )
        self.assertIs(
            namespace["default_usa_vertex_coordinator_state"],
            default_coordinator_state,
        )
        self.assertEqual(
            namespace["default_usa_vertex_coordinator_state"]()["next_allowed_direction"],
            "ANY",
        )

    def test_both_markets_have_an_active_vertex_v3_engine_window(self):
        namespace = {}
        namespace.update(install_market_regime_runtime(namespace))
        self.assertTrue(namespace["_market_regime_engine_window_active"]("KOR"))
        self.assertTrue(namespace["_market_regime_engine_window_active"]("USA"))
        self.assertFalse(namespace["_market_regime_engine_window_active"]("OTHER"))

    def test_kor_auto_off_returns_before_broker_reconciliation(self):
        source = Path(__file__).resolve().parents[1].joinpath("market_regime_runtime.py").read_text(encoding="utf-8")
        start = source.index("def _market_regime_apply_kor_vertex_detection(")
        end = source.index("def _market_regime_kor_tick(", start)
        adapter = source[start:end]
        status_guard = adapter.index('if str(trade_signal.get("status") or "").upper() != "READY":')
        auto_guard = adapter.index("if is_observation_mode():")
        account_read = adapter.index("_decision_engine_trade_state_load()")
        self.assertLess(status_guard, auto_guard)
        self.assertLess(auto_guard, account_read)

    def test_seven_bar_state_logger_is_exported_to_shared_server_namespace(self):
        namespace = {}
        namespace.update(install_market_regime_runtime(namespace))

        helper_name = "_market_regime_usa_vertex_seven_bar_state_log"
        helper = namespace.get(helper_name)
        self.assertTrue(callable(helper))

        snapshot = namespace["_market_regime_usa_vertex_detection_snapshot"]
        self.assertIs(snapshot.__globals__, namespace)
        self.assertIs(snapshot.__globals__[helper_name], helper)


if __name__ == "__main__":
    unittest.main()
