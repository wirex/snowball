"""Guardrails for the single-authority Decision Engine architecture."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

RETIRED_MODULES = (
    "accumulation_engine.py",
    "bos_direction_state.py",
    "ema_cross_alert.py",
    "ema_primary_bos_manager.py",
    "smart_money_flow.py",
    "sox_bos_source.py",
    "usa_sox_trend_strategy.py",
    "whipsaw_observation.py",
    "snowball_gainz_context.py",
)

RETIRED_SERVER_FUNCTIONS = (
    "_kor_vwap_submit_entry",
    "_kor_vwap_try_pending_entry",
    "_kor_vwap_submit_exit",
    "_kor_vwap_collect_flow",
    "_kor_vwap_fetch_usdkrw_state",
    "calculate_gainzalgo_python_signal",
    "run_kor_session_vwap_strategy",
    "run_kor_session_vwap_strategy_serialized",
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

    def test_unused_vwap_state_and_gainz_entry_scaffolding_are_absent(self):
        self.assertNotIn("KOR_VWAP_FLOW_POLL_SEC", self.server)
        self.assertNotIn("KOR_VWAP_FX_POLL_SEC", self.server)
        self.assertNotIn("build_completed_5m_context", self.server)
        self.assertIn("def _legacy_kor_position_state_load(", self.server)

    def test_decision_engine_order_and_position_protection_remain(self):
        self.assertIn("DECISION_ENGINE.evaluate_minute(", self.runtime)
        self.assertIn("def execute_order(", self.orders)
        self.assertIn("def execute_buy(", self.orders)
        self.assertIn("def _decision_engine_process_exit(", self.exits)


if __name__ == "__main__":
    unittest.main()
