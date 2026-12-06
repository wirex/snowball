import unittest

from position_exit_runtime import (
    _kor_flash_crash_aggressive_limit_price,
    _usa_flash_crash_aggressive_limit_price,
)


class KorFlashCrashExitPriceTests(unittest.TestCase):
    def test_kodex_200_price_uses_one_etf_tick_below_best_bid(self):
        self.assertEqual(_kor_flash_crash_aggressive_limit_price(82330), 82325)

    def test_etf_tick_below_2000_won_is_still_five_won_for_etfs(self):
        self.assertEqual(_kor_flash_crash_aggressive_limit_price(1999), 1994)

    def test_etf_tick_at_2000_won_is_five_won(self):
        self.assertEqual(_kor_flash_crash_aggressive_limit_price(2000), 1995)

    def test_invalid_quote_never_creates_a_limit_price(self):
        for value in (None, 0, -5, "bad", float("inf"), float("nan")):
            with self.subTest(value=value):
                self.assertIsNone(_kor_flash_crash_aggressive_limit_price(value))


class UsaFlashCrashExitPriceTests(unittest.TestCase):
    def test_soxl_sell_is_one_cent_below_live_best_bid(self):
        self.assertEqual(_usa_flash_crash_aggressive_limit_price(40.02), 40.01)

    def test_sub_one_dollar_price_fails_closed_on_two_decimal_kis_order_route(self):
        self.assertIsNone(_usa_flash_crash_aggressive_limit_price(0.5234))

    def test_invalid_usa_quote_never_creates_a_limit_price(self):
        for value in (None, 0, -1, "bad", float("inf"), float("nan")):
            with self.subTest(value=value):
                self.assertIsNone(_usa_flash_crash_aggressive_limit_price(value))


if __name__ == "__main__":
    unittest.main()
