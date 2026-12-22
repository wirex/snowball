import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ExternalMacroInputsAndRetiredWorkersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.market_data = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        cls.strategy = (ROOT / "market_regime_strategy.py").read_text(encoding="utf-8")
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.order = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")

    def test_source_version_is_date_based_and_aligned(self):
        version_line = next(line for line in self.server.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", self.server.splitlines()[:10])

    def test_usa_macro_uses_etfs_only_and_retires_index_and_futures_inputs(self):
        for ticker in ('"QQQ"', '"SOXX"', '"VIXY"', '"USO"', '"IEF"', '"UUP"'):
            with self.subTest(ticker=ticker):
                self.assertIn(ticker, self.strategy + self.market_data)
        for raw_symbol in ("^VIX", "^TNX", "^SOX", "NQ=F", "CL=F", "DX-Y.NYB"):
            with self.subTest(raw_symbol=raw_symbol):
                self.assertNotIn(raw_symbol, self.strategy)
                self.assertNotIn(raw_symbol, self.market_data)
        self.assertNotIn("inquire-time-futurechartprice", self.market_data)
        self.assertNotIn("kis_usa_futures", self.server + self.runtime)

    def test_retired_auxiliary_trade_filters_and_ai_workers_are_absent(self):
        for marker in (
            "def _evaluate_usa_nq_soxl_entry_risk(",
            "def _evaluate_usa_macro_stall_filter(",
            "usa_macro_mood_monitor_thread",
            "def run_local_ai_brain(",
            "google.generativeai",
            "generativelanguage",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.server)

    def test_direction_engine_and_broker_order_bridge_are_separate(self):
        self.assertIn("evaluate_strategy_plugin as evaluate_common_pattern", self.runtime)
        self.assertIn("evaluated = evaluate_common_pattern(", self.runtime)
        self.assertNotIn("DECISION_ENGINE.evaluate_minute(", self.runtime)
        self.assertIn("def execute_order(", self.order)
        self.assertIn("def execute_buy(", self.order)


if __name__ == "__main__":
    unittest.main()
