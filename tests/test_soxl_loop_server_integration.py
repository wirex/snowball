import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestSOXLLoopServerIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.watcher = (ROOT / "soxl_accumulation_watcher.py").read_text(encoding="utf-8")

    def test_loop_uses_total_account_equity_and_not_cash_only(self):
        start = self.server.index("def _soxl_loop_total_equity_krw")
        end = self.server.index("\ndef ", start + 5)
        block = self.server[start:end]
        self.assertIn('account_balance(mode="KOR"', block)
        self.assertIn('account_balance(mode="USA"', block)
        self.assertIn("total_krw = ", block)
        self.assertIn("total_eval", block)

    def test_vertical_setting_loop_is_loaded(self):
        start = self.server.index("def sync_loop_sheet_settings")
        end = self.server.index("\ndef ", start + 5)
        block = self.server[start:end]
        self.assertIn('doc.worksheet("SETTING_LOOP")', block)
        self.assertIn("key_col, value_col", block)
        self.assertIn("SOXL_LOOP_MAX_ALLOC_PCT", block)

    def test_live_loop_is_off_by_default_and_owns_usa_strategy_tickers(self):
        self.assertIn('"SOXL_LOOP_ENABLED": False', self.server)
        self.assertIn('"SOXL_LOOP_PAPER_MODE": True', self.server)
        self.assertIn("SOXL_LOOP_OWNS_USA_ORDERS", self.server)
        self.assertIn("soxl_loop_trading_thread", self.server)

    def test_both_daily_watchers_are_directional(self):
        self.assertIn('target_direction="BULLISH"', self.server)
        self.assertIn('target_direction="BEARISH"', self.server)
        self.assertIn('ticker = "SOXL" if direction == "BULLISH" else "SOXS"', self.watcher)


if __name__ == "__main__":
    unittest.main()
