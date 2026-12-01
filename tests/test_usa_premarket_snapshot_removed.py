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


    def test_nq_and_crude_oil_are_active_usa_macro_inputs(self):
        strategy_source = (
            Path(__file__).resolve().parents[1] / "market_regime_strategy.py"
        ).read_text(encoding="utf-8")
        self.assertIn('"NQ": "NQ=F"', strategy_source)
        self.assertIn('"WTI": "CL=F"', strategy_source)
        self.assertIn('"SOXX"', strategy_source)
        self.assertNotIn("ZN=F", strategy_source)

    def test_session_notices_are_owned_by_the_shared_boundary_notifier(self):
        start = self.source.index("def notify_market_session_boundaries():")
        end = self.source.index("def is_usa_open_warmup_active(", start)
        notifier = self.source[start:end]
        self.assertIn('("TELEGRAM", "SHEET")', notifier)
        self.assertIn("send_telegram_message(", notifier)
        self.assertIn("log_to_sheet_col(", notifier)
        self.assertNotIn("def check_pre_market_time():", self.source)
        self.assertNotIn("collect_premarket_snapshot", self.source)

    def test_source_version_is_current(self):
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])

if __name__ == "__main__":
    unittest.main()
