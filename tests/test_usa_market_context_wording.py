"""Regression checks for the retired auxiliary USA market-context stack."""

import unittest
from pathlib import Path


SERVER_PATH = Path(__file__).resolve().parents[1] / "server.py"


class TestUsaMarketContextRetired(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER_PATH.read_text(encoding="utf-8")

    def test_external_futures_and_macro_filters_are_removed(self):
        for marker in (
            "NQ=F",
            "ZN=F",
            "CL=F",
            "fetch_k200_futures_quote(",
            "def _evaluate_usa_nq_soxl_entry_risk(",
            "def _evaluate_usa_macro_stall_filter(",
            "usa_macro_mood_monitor_thread",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.source)

    def test_auxiliary_macro_reporting_and_ai_formatters_are_removed(self):
        for marker in (
            "def _format_usa_macro_mood_message(",
            "def _format_usa_macro_metric(",
            "def _format_local_ai_message(",
            "USA MARKET CONTEXT — 참고 정보",
            "PHLX SOX: 참고 정보",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.source)

    def test_bos_choch_owns_final_direction_and_session_ema_is_fallback(self):
        self.assertIn('MAIN_SIGNAL_SOURCE = "SESSION_EMA"', self.source)
        self.assertIn('"BOS_CHOCH_5M_ALGORITHM_ENABLED": True', self.source)
        self.assertIn("allow_structural_direction=_bos_choch_algorithm_enabled", self.source)
        self.assertIn('quant_result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False)', self.source)
        self.assertIn("def _calculate_session_ema_direction(", self.source)
        self.assertIn('("KOR", "REGULAR"): (20, 5)', self.source)
        self.assertIn('("USA", "REGULAR"): (20, 5)', self.source)
        self.assertIn('("USA", "AFTER"): (20, 5)', self.source)
        self.assertIn('("USA", "DAY"): (20, 5)', self.source)
        self.assertIn('("USA", "PREMARKET"): (20, 5)', self.source)
        self.assertIn('VERSION = "11.26.05"', self.source)
        self.assertIn('SESSION_EMA_ENGINE_ENABLED', self.source)
        self.assertIn("def fetch_current_price(", self.source)

    def test_source_version_is_current(self):
        version_line = next(line for line in self.source.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])

if __name__ == "__main__":
    unittest.main()
