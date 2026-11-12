"""Regression checks for removal of the unused USA premarket snapshot collector."""

from pathlib import Path
import unittest


class TestUsaPremarketSnapshotRemoved(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (
            Path(__file__).resolve().parents[1] / "server.py"
        ).read_text(encoding="utf-8")

    def test_snapshot_collector_is_kor_only(self):
        start = self.source.index("def collect_premarket_snapshot(market):")
        end = self.source.index("\ndef _premarket_window_changes(", start)
        collector = self.source[start:end]
        self.assertIn('if market != "KOR":', collector)
        self.assertNotIn('"NQ=F"', collector)
        self.assertNotIn('"SOXX", "SOXX"', collector)
        self.assertNotIn("SOXX_TOP10_COMPONENTS", collector)
        self.assertIn("fetch_k200_futures_quote()", collector)
        self.assertIn('PREMARKET_HISTORY.setdefault("KOR", [])', collector)

    def test_usa_snapshot_scheduler_and_settings_are_removed(self):
        self.assertNotIn('collect_premarket_snapshot("USA")', self.source)
        self.assertNotIn("USA_PREMARKET_SNAPSHOT_INTERVAL_SEC", self.source)
        self.assertNotIn("USA_PREMARKET_OBSERVE_MINUTES", self.source)
        self.assertNotIn("USA_PREMARKET_HISTORY_MAX", self.source)
        self.assertNotIn('PREMARKET_HISTORY["USA"]', self.source)
        self.assertNotIn('PREMARKET_LAST_SNAPSHOT_TS["USA"]', self.source)

    def test_live_usa_entry_risk_filters_are_preserved(self):
        self.assertIn("def _evaluate_usa_nq_soxl_entry_risk(", self.source)
        self.assertIn("def _evaluate_usa_macro_stall_filter(", self.source)
        self.assertIn("def _get_semiconductor_reversal_context(", self.source)
        self.assertIn("fetch_yahoo_intraday_window_changes(\"SOXX\"", self.source)
        self.assertIn("fetch_yahoo_intraday_window_changes(\"ZN=F\"", self.source)
        self.assertIn("fetch_yahoo_intraday_window_changes(\"CL=F\"", self.source)

    def test_kor_premarket_snapshot_schedule_is_preserved(self):
        self.assertIn('collect_premarket_snapshot("KOR")', self.source)
        self.assertIn('"PREMARKET_SNAPSHOT_INTERVAL_SEC": 300', self.source)


if __name__ == "__main__":
    unittest.main()
