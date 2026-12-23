"""Regression tests for the split USA Vertex runtime exports."""
import unittest

from market_regime_runtime import install_market_regime_runtime
from usa_market_time import usa_direction_change_window_kst
from vertex_direction_coordinator import (
    COORDINATOR_ID,
    analyze_usa_vertex_detection_split,
    default_coordinator_state,
)


class MarketRegimeRuntimeExportTests(unittest.TestCase):

    def test_direction_change_window_helper_is_exported_to_rebound_server_namespace(self):
        namespace = {}
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)

        self.assertIs(
            namespace["usa_direction_change_window_kst"],
            usa_direction_change_window_kst,
        )
        snapshot = namespace["_market_regime_common_pattern_snapshot"]
        self.assertIs(snapshot.__globals__, namespace)
        self.assertIs(
            snapshot.__globals__["usa_direction_change_window_kst"],
            usa_direction_change_window_kst,
        )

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
            namespace["default_usa_vertex_coordinator_state"],
            default_coordinator_state,
        )
        self.assertEqual(
            namespace["default_usa_vertex_coordinator_state"]()["next_allowed_direction"],
            "ANY",
        )

    def test_probability_helper_and_cache_are_exported_to_rebound_server_namespace(self):
        namespace = {}
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)

        helper_name = "_market_regime_usa_str_probability_snapshot"
        helper = namespace.get(helper_name)
        self.assertTrue(callable(helper))
        self.assertIs(
            namespace["USA_STR_PROBABILITY_CACHE"],
            __import__("market_regime_runtime").USA_STR_PROBABILITY_CACHE,
        )
        snapshot = namespace["_market_regime_usa_steady_trend_reversal_snapshot"]
        self.assertIs(snapshot.__globals__, namespace)
        self.assertIs(snapshot.__globals__[helper_name], helper)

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
