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
    "rapid_move_direction.py",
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
    "_get_usa_daymarket_after_filter_status",
    "_send_usa_daymarket_after_filter_entry_alert",
    "build_usa_after_to_day_backtest",
    "_load_usa_recent_context_bars_from_archive",
    "update_rapid_move_guard",
    "_apply_trade_chop_breaker",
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

    def test_decision_engine_order_and_position_protection_remain(self):
        self.assertIn("DECISION_ENGINE.evaluate_minute(", self.runtime)
        self.assertIn("def execute_order(", self.orders)
        self.assertIn("def execute_buy(", self.orders)
        self.assertIn("def _decision_engine_process_exit(", self.exits)

    def test_orphaned_algorithms_and_duplicate_execution_paths_are_absent(self):
        self.assertNotIn("GAINZALGO", self.server)
        self.assertNotIn("USA_PRICE_BUFFER", self.server)
        self.assertNotIn("USA_VOLUME_STATE", self.server)
        self.assertNotIn("USA_DAYMARKET_AFTER_FILTER", self.server)
        self.assertNotIn("def execute_decision(", self.orders)
        self.assertNotIn("fetch_usa_kis_minute_dataframe", self.runtime)
        self.assertNotIn("def update_rapid_move_guard(", self.server)
        self.assertNotIn("def _apply_trade_chop_breaker(", self.server)
        self.assertNotIn("/daybt", (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8"))
        self.assertIn("def execute_order(", self.orders)
        self.assertIn("def _execute_order_impl(", self.orders)
        self.assertIn("verify_order_fill(", self.orders)
        self.assertIn("wait_until_sold(", self.orders)


if __name__ == "__main__":
    unittest.main()
