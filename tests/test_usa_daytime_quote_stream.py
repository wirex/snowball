import unittest

from kis_transport_runtime import parse_usa_daytime_ws_quote


class USADaytimeQuoteStreamTests(unittest.TestCase):
    def _payload(self, ticker="SOXL", bid="41.20", ask="41.25", exchange="RBAA"):
        values = [exchange + ticker, ticker, "2", "20261223", "100001", "20261223", "100001",
                  "1000", "1200", "0", "0", bid, ask, "100", "120", "0", "0"]
        return "0|HDFSASP0|001|" + "^".join(values)

    def test_parses_valid_amex_daytime_bid_ask(self):
        quote = parse_usa_daytime_ws_quote(self._payload())
        self.assertEqual(quote, {"ticker": "SOXL", "bid": 41.20, "ask": 41.25, "exchange": "BAA"})

    def test_parses_soxs_and_rejects_inverted_or_empty_books(self):
        self.assertEqual(parse_usa_daytime_ws_quote(self._payload("SOXS", "8.10", "8.11"))["ticker"], "SOXS")
        self.assertIsNone(parse_usa_daytime_ws_quote(self._payload("SOXL", "41.25", "41.20")))
        self.assertIsNone(parse_usa_daytime_ws_quote(self._payload("SOXL", "0", "0")))

    def test_rejects_regular_exchange_and_wrong_tr_id(self):
        self.assertIsNone(parse_usa_daytime_ws_quote(self._payload(exchange="RNAS")))
        self.assertIsNone(parse_usa_daytime_ws_quote(self._payload().replace("HDFSASP0", "HDFSCNT0", 1)))
        self.assertIsNone(parse_usa_daytime_ws_quote("garbled"))


if __name__ == "__main__":
    unittest.main()
