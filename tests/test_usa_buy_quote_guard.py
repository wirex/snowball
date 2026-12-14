import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORDER = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
TRANSPORT = (ROOT / "kis_transport_runtime.py").read_text(encoding="utf-8")

def _function(source, name):
    start = source.index(f"def {name}(")
    end = source.find("\ndef ", start + 1)
    return source[start:] if end < 0 else source[start:end]

class USABuyQuoteGuardTests(unittest.TestCase):
    def test_manual_and_automatic_usa_buys_require_two_sided_quote(self):
        buy = _function(ORDER, "execute_buy")
        self.assertIn("if not (bid > 0 and ask > bid):", buy)
        self.assertIn("if is_manual:", buy)
        self.assertIn("order_price = ask", buy)

    def test_missing_or_failed_usa_quote_never_falls_back_to_last_trade(self):
        buy = _function(ORDER, "execute_buy")
        self.assertIn("이전 현재가/매도 가격으로 대체하지 않고 주문 중단", buy)
        self.assertIn("stale last fallback 금지 — 주문 중단", buy)
        self.assertIn("if mode == \"USA\":\n                log_to_file(", buy)


    def test_kis_asking_price_uses_regular_listing_code_and_correct_tr_id(self):
        quote = _function(TRANSPORT, "fetch_usa_bid_ask")
        self.assertIn('build_headers("HHDFS76200100")', quote)
        self.assertIn('"AMEX": "AMS"', quote)
        self.assertNotIn('"BAA"', quote)

    def test_kis_best_bid_ask_are_parsed_from_output2(self):
        quote = _function(TRANSPORT, "fetch_usa_bid_ask")
        self.assertIn('res.get("output2")', quote)
        self.assertIn('levels.get("pbid1")', quote)
        self.assertIn('levels.get("pask1")', quote)
        self.assertNotIn('o.get("bidp1")', quote)

    def test_manual_usa_order_price_is_explicitly_logged_as_ask1(self):
        buy = _function(ORDER, "execute_buy")
        self.assertIn("order=ASK1:{order_price:.2f}", buy)
        self.assertIn("last={price:.2f} bid1={bid:.2f} ask1={ask:.2f}", buy)

if __name__ == "__main__":
    unittest.main()

[executed on device: Minion-2.local (d1dbae32-33e0-4961-956a-171b60460776)]
