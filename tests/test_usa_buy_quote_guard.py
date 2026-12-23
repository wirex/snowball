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
    def test_early_daytime_auto_orders_require_valid_two_sided_quote(self):
        order = _function(ORDER, "_execute_order_impl")
        self.assertIn("is_usa_daytime_handoff_kst", order)
        self.assertIn("USA_DAYTIME_TWO_SIDED_QUOTE_UNAVAILABLE", order)
        self.assertIn("_valid_two_sided_book = bool(bid > 0 and ask > bid)", order)
        self.assertIn("not _valid_two_sided_book", order)
        self.assertIn("not is_manual", order)

    def test_early_daytime_bidask_uses_fresh_usa_hdfsasp0_stream_only(self):
        quote = _function(TRANSPORT, "fetch_usa_bid_ask")
        self.assertIn("is_usa_daytime_handoff_kst", quote)
        self.assertIn("return get_usa_daytime_bid_ask(ticker)", quote)
        self.assertLess(quote.index("return get_usa_daytime_bid_ask(ticker)"), quote.index("inquire-asking-price"))

    def test_daytime_quote_stream_subscribes_to_amex_and_has_freshness_guard(self):
        source = TRANSPORT
        self.assertIn('"tr_id": "HDFSASP0"', source)
        self.assertIn('"tr_key": f"RBAA{symbol}"', source)
        self.assertIn("max_age_sec=12.0", source)
        self.assertIn("websocket-client", source)

    def test_daytime_worker_helpers_are_exported_to_shared_server_namespace(self):
        installer = _function(TRANSPORT, "install_kis_transport_runtime")
        self.assertIn('"_usa_daytime_quote_stream_active"', installer)
        self.assertIn('"_usa_daytime_quote_stream_loop"', installer)
        self.assertIn('"start_usa_daytime_quote_stream"', installer)


if __name__ == "__main__":
    unittest.main()
