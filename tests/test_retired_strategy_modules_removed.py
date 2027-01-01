"""Guardrails for the single-authority Decision Engine architecture."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

RETIRED_MODULES = (
    # Detached scorers/strategies removed after production direction became BOS-only.
    "common_pattern_engine.py",
    "decision_engine.py",
    "kor_str_engine.py",
    "kor_str_probability_engine.py",
    "str_probability_engine.py",
    "accumulation_engine.py",
    "bos_direction_state.py",
    "ema_cross_alert.py",
    "ema_primary_bos_manager.py",
    "smart_money_flow.py",
    "sox_bos_source.py",
    "usa_sox_trend_strategy.py",
    "swing_structure_trade.py",
    "whipsaw_observation.py",
)

RETIRED_SERVER_FUNCTIONS = (
    "_kor_vwap_submit_entry",
    "_kor_vwap_try_pending_entry",
    "_kor_vwap_submit_exit",
    "_force_ema_whipsaw_auto_off_and_liquidate",
    "_evaluate_usa_resistance_breakout_1m",
    "_detect_usa_deep_reversal",
    "_detect_kor_deep_reversal",
    "_capture_kor_preopen_gap_snapshot",
    "_fetch_usa_dailyprice_rows",
    "_fetch_phlx_sox_daily_rows",
)


class RetiredStrategyPruningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.orders = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
        cls.exits = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")

    def test_unreferenced_legacy_strategy_modules_are_removed(self):
        for path in RETIRED_MODULES:
            with self.subTest(path=path):
                self.assertFalse((ROOT / path).exists())

    def test_retired_strategy_helpers_are_absent_from_server(self):
        for name in RETIRED_SERVER_FUNCTIONS:
            with self.subTest(name=name):
                self.assertNotIn(f"def {name}(", self.server)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_vertex_v3_is_the_shared_official_usa_soxl_and_kor_engine(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        strategy = (ROOT / "steady_trend_reversal_v1.py").read_text(encoding="utf-8")
        tick_start = runtime.index("def _market_regime_usa_tick(")
        tick_end = runtime.index("\ndef usa_market_regime_thread(", tick_start)
        usa_tick = runtime[tick_start:tick_end]
        self.assertIn('ENGINE_ID = "STEADY_TREND_REVERSAL_V1"', strategy)
        self.assertIn("analyze_steady_trend_reversal_v1(", runtime)
        self.assertIn("_market_regime_usa_vertex_detection_snapshot(", usa_tick)
        self.assertNotIn("_market_regime_usa_steady_trend_reversal_snapshot(", usa_tick)
        self.assertNotIn("_market_regime_abcd_direction_result(result)", usa_tick)
        self.assertIn("def _market_regime_apply_usa_strategy_signal(", runtime)
        self.assertIn('"direction_source": "VERTEX_DETECTION_V3"', runtime)
        self.assertNotIn('AUTO2_ENABLED', runtime)

        kor_start = runtime.index("def _market_regime_kor_result(")
        kor_end = runtime.index("\ndef _market_regime_flash_flip_action(", kor_start)
        kor_result = runtime[kor_start:kor_end]
        self.assertIn("_market_regime_kor_vertex_detection_snapshot(", kor_result)
        self.assertIn('result["direction_source"] = "VERTEX_DETECTION_V3"', kor_result)
        self.assertIn('STRATEGY_ID_V3 = "VERTEX_DETECTION_V3"', (ROOT / "vertex_detection.py").read_text(encoding="utf-8"))
        self.assertNotIn("VERTEX_DETECTION_V1", runtime)
        self.assertNotIn("VERTEX_DETECTION_V2", runtime)

    def test_legacy_direction_algorithms_are_disconnected_and_execution_protection_remains(self):
        kor_start = self.runtime.index("def _market_regime_kor_result(")
        kor_end = self.runtime.index("def _market_regime_flash_flip_action(", kor_start)
        kor_result = self.runtime[kor_start:kor_end]
        usa_start = self.runtime.index("def _market_regime_usa_tick(")
        usa_end = self.runtime.index("\ndef usa_market_regime_thread(", usa_start)
        usa_tick = self.runtime[usa_start:usa_end]
        self.assertIn("from strategy_plugin import", self.runtime)
        self.assertNotIn("DECISION_ENGINE.evaluate_minute(", kor_result)
        self.assertNotIn("DECISION_ENGINE.evaluate_minute(", usa_tick)
        self.assertNotIn('pattern_evaluator("SOXL"', usa_tick)
        self.assertNotIn("_usa_pattern_detect_v1(", usa_tick)
        self.assertIn("if _strategy_entry_gate():", self.runtime)
        self.assertEqual(
            self.runtime.count("if _strategy_entry_gate():")
            + self.runtime.count(
                "if _strategy_entry_gate(\n        confirmed_initial_usa=confirmed_initial_usa_entry\n    ):"
            ),
            3,
        )
        self.assertIn("confirmed_pending_kor_cycle", self.runtime)
        self.assertIn("def execute_order(", self.orders)
        self.assertIn("def execute_buy(", self.orders)
        self.assertIn("def _decision_engine_process_exit(", self.exits)


if __name__ == "__main__":
    unittest.main()
