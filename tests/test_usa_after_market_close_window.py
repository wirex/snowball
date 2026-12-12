import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from usa_market_time import (
    is_usa_after_market_close_window,
    usa_after_market_close_window_label,
)


class UsaAfterMarketCloseWindowTests(unittest.TestCase):
    def setUp(self):
        self.ny = ZoneInfo("America/New_York")

    def test_standard_time_closes_at_1000_kst(self):
        before = datetime(2026, 11, 13, 19, 49, tzinfo=self.ny)
        start = datetime(2026, 11, 13, 19, 50, tzinfo=self.ny)
        final_minute = datetime(2026, 11, 13, 19, 59, tzinfo=self.ny)
        end = datetime(2026, 11, 13, 20, 0, tzinfo=self.ny)

        self.assertFalse(is_usa_after_market_close_window(before))
        self.assertTrue(is_usa_after_market_close_window(start))
        self.assertTrue(is_usa_after_market_close_window(final_minute))
        self.assertFalse(is_usa_after_market_close_window(end))
        self.assertEqual(usa_after_market_close_window_label(start), "KST 09:50~10:00")

    def test_daylight_time_closes_at_0900_kst(self):
        before = datetime(2026, 7, 15, 19, 49, tzinfo=self.ny)
        start = datetime(2026, 7, 15, 19, 50, tzinfo=self.ny)
        final_minute = datetime(2026, 7, 15, 19, 59, tzinfo=self.ny)
        end = datetime(2026, 7, 15, 20, 0, tzinfo=self.ny)

        self.assertFalse(is_usa_after_market_close_window(before))
        self.assertTrue(is_usa_after_market_close_window(start))
        self.assertTrue(is_usa_after_market_close_window(final_minute))
        self.assertFalse(is_usa_after_market_close_window(end))
        self.assertEqual(usa_after_market_close_window_label(start), "KST 08:50~09:00")


if __name__ == "__main__":
    unittest.main()
