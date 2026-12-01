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
    "_force_ema_whipsaw_auto_off_and_liquidate",
    "_evaluate_usa_resistance_breakout_1m",
    "_detect_usa_deep_reversal",
    "_detect_kor_deep_reversal",
    "_capture_kor_preopen_gap_snapshot",
    "_fetch_usa_dailyprice_rows",
    "_fetch_phlx_sox_daily_rows",
    "calculate_gainzalgo_python_signal",
    "run_kor_session_vwap_strategy",
    "run_kor_session_vwap_strategy_serialized",
    "kor_session_vwap_thread",
    "execute_decision",
    "build_usa_after_to_day_backtest",
    "check_pre_market_time",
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

    def test_gainz_engine_and_context_state_are_absent(self):
        self.assertFalse((ROOT / "snowball_gainz_context.py").exists())
        self.assertFalse((ROOT / "tests" / "test_gainz_session_context.py").exists())
        for marker in (
            "calculate_gainzalgo_python_signal",
            "_GAINZALGO_LOCAL_STATE",
            "snowball_gainz_context",
            "GAINZ_CONTEXT",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.server)
                self.assertNotIn(marker, (ROOT / "market_data_runtime.py").read_text(encoding="utf-8"))
        self.assertNotIn("GainzAlgo", (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8"))

    def test_decision_engine_order_and_position_protection_remain(self):
        self.assertIn("DECISION_ENGINE.evaluate_minute(", self.runtime)
        self.assertIn("def execute_order(", self.orders)
        self.assertIn("def execute_buy(", self.orders)
        self.assertIn("def _decision_engine_process_exit(", self.exits)
        self.assertNotIn("def execute_decision(", self.orders)
        self.assertIn("def kor_market_regime_thread(", self.server)
        self.assertIn("def _load_legacy_kor_vwap_state(", self.server)
        self.assertNotIn("def calculate_gainzalgo_python_signal(", self.server)


if __name__ == "__main__":
    unittest.main()
