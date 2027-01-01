"""Public runtime contract tests for the shared KOR/USA BOS engine."""
import unittest

from market_regime_runtime import install_market_regime_runtime
from strategy_plugin import ENGINE_ID, STRATEGY_MODULE, strategy_is_registered
from trading_strategy import KOR_STRATEGY_ID, STRATEGY_ID
from usa_market_time import usa_direction_change_window_kst


class MarketRegimeRuntimeExportTests(unittest.TestCase):
    def test_registered_strategy_is_the_completed_three_minute_bos_module(self):
        self.assertEqual(ENGINE_ID, "STRATEGY_PLUGIN_V1")
        self.assertEqual(STRATEGY_MODULE, "trading_strategy")
        self.assertEqual(STRATEGY_ID, "USA_BOS_3M_ONLY_V1")
        self.assertEqual(KOR_STRATEGY_ID, "KOR_BOS_3M_ONLY_V1")
        self.assertTrue(strategy_is_registered())

    def test_shared_runtime_installs_both_bos_market_workers(self):
        namespace = {}
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)

        for name in (
            "_market_regime_kor_tick",
            "_market_regime_usa_tick",
            "_market_regime_common_pattern_snapshot",
            "_market_regime_common_pattern_direction_fields",
            "_market_regime_apply_direction",
            "_market_regime_strategy_entry_allowed",
            "_market_regime_usa_reconcile_position_state",
            "_market_regime_usa_flash_crash_snapshot",
            "_market_regime_usa_transition_action",
            "_market_regime_startup_direction_notice",
        ):
            with self.subTest(name=name):
                self.assertTrue(callable(namespace.get(name)))

    def test_strategy_functions_are_rebound_to_the_shared_server_namespace(self):
        namespace = {}
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)

        snapshot = namespace["_market_regime_common_pattern_snapshot"]
        self.assertIs(snapshot.__globals__, namespace)
        self.assertIs(
            namespace["usa_direction_change_window_kst"],
            usa_direction_change_window_kst,
        )

    def test_legacy_strategy_families_are_not_exported(self):
        namespace = {}
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)

        for name in (
            "analyze_usa_vertex_detection",
            "default_usa_vertex_coordinator_state",
            "analyze_steady_trend_reversal_v1",
            "evaluate_market_regime_abcd",
            "format_market_regime_abcd",
            "_market_regime_usa_vertex_detection_snapshot",
            "_market_regime_kor_vertex_detection_snapshot",
            "_market_regime_apply_usa_strategy_signal",
            "_market_regime_apply_usa_vertex_detection",
            "usa_30m_pattern_filter_thread",
        ):
            with self.subTest(name=name):
                self.assertNotIn(name, namespace)


if __name__ == "__main__":
    unittest.main()
