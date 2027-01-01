"""Guardrails for the single BOS strategy and preserved execution protections."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

RETIRED_MODULES = (
    "common_pattern_engine.py",
    "decision_engine.py",
    "kor_str_engine.py",
    "kor_str_probability_engine.py",
    "kor_entry_loss_prevention.py",
    "str_probability_engine.py",
    "adaptive_weight_runtime.py",
    "market_regime_abcd.py",
    "market_regime_calibration_runtime.py",
    "market_regime_sheet_runtime.py",
    "steady_trend_reversal_v1.py",
    "trade_signal_contract.py",
    "vertex_bearish_engine.py",
    "vertex_bullish_engine.py",
    "vertex_detection.py",
    "vertex_direction_coordinator.py",
)

RETIRED_TESTS = (
    "test_common_pattern_engine.py",
    "test_decision_engine.py",
    "test_kor_str_engine.py",
    "test_kor_str_probability_engine.py",
    "test_str_probability_engine.py",
    "test_adaptive_weight_runtime.py",
    "test_market_regime_abcd.py",
    "test_market_regime_calibration_runtime.py",
    "test_market_regime_sheet_runtime.py",
    "test_steady_trend_reversal_v1.py",
    "test_trade_signal_contract.py",
    "test_usa_rapid_move_vertex_override.py",
    "test_usa_timing_5m_confirmation.py",
    "test_usa_vertex_15m_confirmation.py",
    "test_usa_vertex_notices.py",
    "test_vertex_detection_v3.py",
    "test_vertex_direction_split.py",
    "test_usa_rapid_move_reversal_confirmation.py",
    "test_trading_strategy_box_breakout.py",
    "test_trading_strategy_trend_only.py",
    "test_usa_rapid_first_official_direction.py",
    "test_telegram_vertex_allowlist.py",
    "test_usa_final_trade_signal.py",
    "test_decision_engine_confirmation_progress.py",
)

RETIRED_RUNTIME_FUNCTIONS = (
    "_market_regime_usa_steady_trend_reversal_snapshot",
    "_market_regime_usa_vertex_detection_snapshot",
    "_market_regime_kor_vertex_detection_snapshot",
    "_market_regime_abcd_observe",
    "_market_regime_abcd_direction_result",
    "_market_regime_apply_usa_strategy_signal",
    "_market_regime_apply_usa_vertex_detection",
    "usa_30m_pattern_filter_thread",
    "_market_regime_usa_neutral_confirmation",
    "_market_regime_clear_usa_neutral_score_state",
    "_market_regime_usa_neutral_score_exit_confirmation",
)


class RetiredStrategyPruningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.strategy = (ROOT / "trading_strategy.py").read_text(encoding="utf-8")
        cls.orders = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
        cls.exits = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")
        cls.account = (ROOT / "account_runtime.py").read_text(encoding="utf-8")

    def test_legacy_strategy_source_and_test_files_are_removed(self):
        for path in (*RETIRED_MODULES, *(f"tests/{name}" for name in RETIRED_TESTS)):
            with self.subTest(path=path):
                self.assertFalse((ROOT / path).exists())

    def test_retired_direction_functions_are_not_in_the_live_market_runtime(self):
        for name in RETIRED_RUNTIME_FUNCTIONS:
            with self.subTest(name=name):
                self.assertNotIn(f"def {name}(", self.runtime)

    def test_both_markets_use_the_single_registered_bos_strategy(self):
        self.assertIn('STRATEGY_MODULE = "trading_strategy"', (ROOT / "strategy_plugin.py").read_text(encoding="utf-8"))
        self.assertIn("KOR_BOS_3M_ONLY_V1", self.strategy)
        self.assertIn("USA_BOS_3M_ONLY_V1", self.strategy)
        self.assertIn('official_direction_confirmation": "BOS_ONLY"', self.strategy)
        self.assertIn("evaluate_common_pattern(", self.runtime)
        self.assertIn("_market_regime_common_pattern_snapshot(", self.runtime)
        self.assertIn("target=kor_decision_engine_thread", self.server)
        self.assertIn("target=usa_market_regime_thread", self.server)

    def test_shared_order_account_and_risk_protections_remain(self):
        self.assertIn("def execute_order(", self.orders)
        self.assertIn("def execute_buy(", self.orders)
        self.assertIn("def _decision_engine_process_exit(", self.exits)
        self.assertIn("def _decision_engine_clear_retired_usa_vertex_exit(", self.exits)
        self.assertIn("def account_balance(", self.account)
        self.assertIn("def install_account_runtime(", self.account)
        self.assertIn("AUTO OFF", self.server)
        self.assertIn("stop_loss_thread", self.server)
        self.assertIn("decision_engine_exit_monitor_thread", self.server)


if __name__ == "__main__":
    unittest.main()
