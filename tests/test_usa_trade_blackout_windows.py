"""Boundary tests for the only KOR/USA allowed-hours table."""
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from trading_time_policy import TRADE_ALLOWED_WINDOWS, is_trade_time_allowed

KST = ZoneInfo("Asia/Seoul")


class TradeAllowedWindowTests(unittest.TestCase):
    def kst(self, day, hour, minute=0):
        return datetime(2026, 12, day, hour, minute, tzinfo=KST)

    def test_table_values(self):
        self.assertEqual(set(TRADE_ALLOWED_WINDOWS), {"KOR", "USA"})
        self.assertEqual(TRADE_ALLOWED_WINDOWS["KOR"]["start"].strftime("%H:%M"), "10:30")
        self.assertEqual(TRADE_ALLOWED_WINDOWS["KOR"]["end"].strftime("%H:%M"), "15:20")
        self.assertEqual(TRADE_ALLOWED_WINDOWS["USA"]["start"].strftime("%H:%M"), "12:00")
        self.assertEqual(TRADE_ALLOWED_WINDOWS["USA"]["end"].strftime("%H:%M"), "05:50")

    def test_kor_boundary_semantics(self):
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 10, 29)))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 10, 30)))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 15, 19)))
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 15, 20)))

    def test_usa_window_crosses_midnight(self):
        self.assertFalse(is_trade_time_allowed("USA", self.kst(3, 11, 59)))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 12)))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 23, 59)))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 0)))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 5, 49)))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 5, 50)))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 11, 59)))

    def test_aware_datetime_is_converted_to_kst(self):
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 12).astimezone(timezone.utc)))

    def test_unknown_market_fails_closed(self):
        self.assertFalse(is_trade_time_allowed("WAIT", self.kst(3, 13)))


if __name__ == "__main__":
    unittest.main()
