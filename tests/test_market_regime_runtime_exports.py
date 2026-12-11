"""Regression tests for market-regime runtime helper exports."""
import unittest

from market_regime_runtime import install_market_regime_runtime
from vertex_detection import (
    aggregate_completed_15m_bars,
    resolve_vertex_timeframe_alignment,
)


class MarketRegimeRuntimeExportTests(unittest.TestCase):
    def test_vertex_timeframe_helpers_are_exported_to_server_namespace(self):
        namespace = {}
        namespace.update(install_market_regime_runtime(namespace))

        self.assertIs(
            namespace["aggregate_completed_15m_bars"],
            aggregate_completed_15m_bars,
        )
        self.assertIs(
            namespace["resolve_vertex_timeframe_alignment"],
            resolve_vertex_timeframe_alignment,
        )

        vertex_evaluator = namespace["_market_regime_usa_vertex_direction_result"]
        self.assertIs(
            vertex_evaluator.__globals__["aggregate_completed_15m_bars"],
            aggregate_completed_15m_bars,
        )
        self.assertIs(
            vertex_evaluator.__globals__["resolve_vertex_timeframe_alignment"],
            resolve_vertex_timeframe_alignment,
        )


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
