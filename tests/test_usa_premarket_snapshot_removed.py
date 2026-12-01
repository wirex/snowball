"""Regression checks for the retired premarket snapshot / Yahoo context collectors."""

from pathlib import Path
import unittest


class TestPremarketSnapshotCollectorsRemoved(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (
            Path(__file__).resolve().parents[1] / "server.py"
        ).read_text(encoding="utf-8")

    def test_premarket_snapshot_collectors_and_history_are_removed(self):
        for marker in (
            "def collect_premarket_snapshot(",
            "collect_premarket_snapshot(",
            "PREMARKET_HISTORY",
            "PREMARKET_LAST_SNAPSHOT_TS",
            "PREMARKET_SNAPSHOT_INTERVAL_SEC",
            "USA_PREMARKET_SNAPSHOT_INTERVAL_SEC",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.source)

    def test_yahoo_intraday_market_context_polling_is_removed(self):
        for marker in (
            "def fetch_yahoo_intraday_window_changes(",
            "def fetch_yahoo_last_change(",
            "def fetch_yahoo_daily_history(",
            "def _fetch_yahoo_ohlcv_intraday(",
            "_fetch_yahoo_ohlcv_intraday(",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.source)


    def test_nasdaq_and_crude_oil_use_etfs_not_futures(self):
        strategy_source = (
            Path(__file__).resolve().parents[1] / "market_regime_strategy.py"
        ).read_text(encoding="utf-8")
        for ticker in ('"QQQ"', '"SOXX"', '"VIXY"', '"USO"', '"IEF"', '"UUP"'):
            with self.subTest(ticker=ticker):
                self.assertIn(ticker, strategy_source)
        for raw_symbol in ("^VIX", "^TNX", "^SOX", "NQ=F", "CL=F", "DX-Y.NYB", "ZN=F"):
            with self.subTest(raw_symbol=raw_symbol):
                self.assertNotIn(raw_symbol, strategy_source)

    def test_premarket_task_remains_notice_only(self):
        start = self.source.index("def check_pre_market_time():")
        end = self.source.index("\ndef ", start + 1)
        task = self.source[start:end]
        self.assertIn("is_trading_day(mode=\"KOR\")", task)
        self.assertIn("is_trading_day(mode=\"USA\")", task)
        self.assertNotIn("Local AI", task)
        self.assertNotIn("collect_premarket_snapshot", task)

    def test_source_version_is_current(self):
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])

if __name__ == "__main__":
    unittest.main()
