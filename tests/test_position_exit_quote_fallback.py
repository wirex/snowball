"""Regression checks for automatic USA Decision Engine exit pricing."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")


class UsaDecisionExitQuoteFallbackTests(unittest.TestCase):
    def test_normal_usa_exit_uses_bid1_then_last_fallback(self):
        start = SOURCE.index('        if mode == "USA":', SOURCE.index("def _decision_engine_process_exit"))
        end = SOURCE.index('        else:\n            execute_order(', start)
        block = SOURCE[start:end]
        self.assertIn('best_bid, _best_ask = fetch_usa_bid_ask(ticker)', block)
        normalized_block = " ".join(block.split())
        self.assertIn('latest_price = float( fetch_current_price(ticker, mode="USA") or 0.0 )', normalized_block)
        self.assertIn('sell_price_source = "LAST_FALLBACK"', block)
        self.assertNotIn('if not bid or float(bid) <= 0:', block)
        self.assertIn('유효한 매도 가격 확인 후 재시도', block)

    def test_flash_crash_exit_keeps_bid1_based_aggressive_price(self):
        self.assertIn('usa_sell_price = float(usa_flash_crash_limit_price)', SOURCE)
        self.assertIn('FLASH_CRASH_BID1_MINUS_TICK', SOURCE)

    def test_failed_exit_logs_broker_status_and_reason(self):
        self.assertIn('[DECISION EXIT ORDER NOT CONFIRMED]', SOURCE)
        self.assertIn('order_reason[:180]', SOURCE)
        self.assertIn('주문상태=', SOURCE)


if __name__ == "__main__":
    unittest.main()
