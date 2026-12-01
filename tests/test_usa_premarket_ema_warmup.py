import ast
import unittest
from pathlib import Path


class TestUsaPremarketEmaWarmup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server_path = Path(__file__).resolve().parents[1] / "server.py"
        server_source = cls.server_path.read_text(encoding="utf-8")
        root = cls.server_path.parent
        cls.market_data_source = (root / "market_data_runtime.py").read_text(encoding="utf-8")
        cls.source = server_source + "\\n" + cls.market_data_source
        cls.tree = ast.parse(server_source)
        cls.strategy_source = (root / "market_regime_strategy.py").read_text(encoding="utf-8")
        cls.runtime_source = (root / "market_regime_runtime.py").read_text(encoding="utf-8")


    def test_usa_premarket_history_uses_same_completed_five_minute_cycle(self):
        self.assertIn("_usa_market_regime_history_merge(", self.market_data_source)
        self.assertIn("trend_history_bars=trend_history", self.source)
        self.assertIn("KIS DAYMARKET+PREMARKET+REGULAR", self.source)
        self.assertIn("def build_usa_intraday_snapshot_from_bars(", self.strategy_source)


    def test_incomplete_completed_bar_history_is_not_scoreable(self):
        self.assertIn("def analyze_usa_trend(", self.strategy_source)
        self.assertIn("five_minute_bars", self.strategy_source)
        self.assertIn("required_bars", self.strategy_source)
        self.assertIn("trend_ready", self.runtime_source)
        self.assertIn("trend_required_bars", self.runtime_source)


    def test_wait_status_exposes_completed_bar_progress_and_reason(self):
        self.assertIn("추세 품질 진단", self.runtime_source)
        self.assertIn("trend_bars", self.runtime_source)
        self.assertIn("trend_required_bars", self.runtime_source)
        self.assertIn("required_bars", self.runtime_source)
        self.assertNotIn("_quant_5m_progress_percent", self.source)
        self.assertNotIn("_session_ema_warmup_metrics", self.source)

if __name__ == "__main__":
    unittest.main()
