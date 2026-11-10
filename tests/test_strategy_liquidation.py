import unittest

from strategy_liquidation import strategy_sell_retry_prices


class StrategySellRetryPriceTests(unittest.TestCase):
    def test_usa_uses_current_bid_then_one_cent_lower(self):
        self.assertEqual(
            strategy_sell_retry_prices("USA", 31.127, 31.20),
            (31.12, 31.11),
        )

    def test_kor_etf_uses_five_won_tick(self):
        self.assertEqual(
            strategy_sell_retry_prices("KOR", 42_123, 42_130),
            (42_120.0, 42_115.0),
        )

    def test_last_price_is_fallback_when_bid_unavailable(self):
        self.assertEqual(
            strategy_sell_retry_prices("USA", 0, 25.369),
            (25.36, 25.35),
        )

    def test_missing_quote_returns_no_retry_prices(self):
        self.assertEqual(strategy_sell_retry_prices("USA", 0, None), ())

    def test_invalid_market_returns_no_retry_prices(self):
        self.assertEqual(strategy_sell_retry_prices("WAIT", 10, 10), ())


if __name__ == "__main__":
    unittest.main()
