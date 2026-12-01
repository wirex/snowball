import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class KOSPI200FuturesDecisionInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.market_data = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        cls.strategy = (ROOT / "market_regime_strategy.py").read_text(encoding="utf-8")
        cls.forecast = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")

    def test_kospi200_future_is_a_live_kor_decision_factor(self):
        self.assertIn("def _fetch_kis_kor_decision_snapshot(", self.market_data)
        self.assertIn("inquire-time-fuopchartprice", self.market_data)
        self.assertIn('"K200F": 40.0', self.forecast)

    def test_samsung_and_hynix_remain_explicit_kor_inputs(self):
        self.assertIn('"005930"', self.market_data)
        self.assertIn('"000660"', self.market_data)
        self.assertIn('"SAMSUNG": 20.0', self.forecast)
        self.assertIn('"SK_HYNIX": 20.0', self.forecast)

    def test_retired_futures_etf_divergence_alert_remains_removed(self):
        self.assertNotIn("def monitor_kor_futures_etf_divergence(", self.server)
        self.assertNotIn("KOR_DIVERGENCE", self.server)

    def test_version_matches_the_source_declaration(self):
        version_line = next(line for line in self.server.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", self.server.splitlines()[:10])


if __name__ == "__main__":
    unittest.main()
