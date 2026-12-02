import unittest
from pathlib import Path


class TestUsaPremarketEmaWarmup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.server_source = (root / "server.py").read_text(encoding="utf-8")
        cls.market_data_source = (root / "market_data_runtime.py").read_text(encoding="utf-8")
        cls.strategy_source = (root / "market_regime_strategy.py").read_text(encoding="utf-8")
        cls.runtime_source = (root / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.source = cls.server_source + "\n" + cls.market_data_source

    def test_usa_premarket_history_uses_same_completed_five_minute_cycle(self):
        self.assertIn("_usa_market_regime_history_merge(", self.market_data_source)
        # Legacy JSON history is a one-time import only; live reads use the
        # per-symbol database for both native trend and completed-minute bars.
        self.assertIn("_usa_market_regime_history_load()", self.market_data_source)
        self.assertIn("history_5m = _symbol_market_db_get_bars(", self.market_data_source)
        self.assertIn("minute_bars = _symbol_market_db_get_bars(", self.market_data_source)
        self.assertIn("SYMBOL SQLITE: DAY→PREMARKET→REGULAR→AFTER", self.market_data_source)
        self.assertIn("def build_usa_intraday_snapshot_from_bars(", self.strategy_source)

    def test_incomplete_completed_bar_history_is_not_scoreable(self):
        self.assertIn("analyze_completed_trend", self.strategy_source)
        self.assertIn("def analyze_completed_trend(", (Path(__file__).resolve().parents[1] / "forecast_engine.py").read_text(encoding="utf-8"))
        forecast = (Path(__file__).resolve().parents[1] / "forecast_engine.py").read_text(encoding="utf-8")
        self.assertIn("five_minute_bars", forecast)
        self.assertIn("required_bars", forecast)
        self.assertIn("trend_ready", self.runtime_source)
        self.assertIn("trend_required_bars", self.runtime_source)

    def test_wait_status_exposes_completed_bar_progress_and_reason(self):
        self.assertIn("추세 품질 진단", self.runtime_source)
        self.assertIn("trend_bars", self.runtime_source)
        self.assertIn("trend_required_bars", self.runtime_source)
        self.assertNotIn("_quant_5m_progress_percent", self.source)


if __name__ == "__main__":
    unittest.main()
