"""Boundary tests for the only KOR/USA allowed-hours table."""
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from trading_time_policy import (TRADE_ALLOWED_WINDOWS, get_market_close_window, is_trade_time_allowed, get_trade_allowed_windows, parse_trade_time_value)

KST = ZoneInfo("Asia/Seoul")


class TradeAllowedWindowTests(unittest.TestCase):
    def kst(self, day, hour, minute=0):
        return datetime(2026, 12, day, hour, minute, tzinfo=KST)

    def test_table_values(self):
        self.assertEqual(set(TRADE_ALLOWED_WINDOWS), {"KOR", "USA"})
        self.assertEqual(TRADE_ALLOWED_WINDOWS["KOR"]["start"].strftime("%H:%M"), "10:30")
        self.assertEqual(TRADE_ALLOWED_WINDOWS["KOR"]["end"].strftime("%H:%M"), "15:20")
        self.assertEqual(TRADE_ALLOWED_WINDOWS["USA"]["start"].strftime("%H:%M"), "10:00")
        self.assertEqual(TRADE_ALLOWED_WINDOWS["USA"]["end"].strftime("%H:%M"), "05:50")

    def test_kor_boundary_semantics(self):
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 10, 29)))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 10, 30)))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 15, 19)))
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 15, 20)))

    def test_close_time_switches_to_sell_only_for_ten_minutes(self):
        # KOR: worksheet CLOSE=15:20, so BUY stops at 15:20 and SELL ends at 15:30.
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 15, 19), side="BUY"))
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 15, 20), side="BUY"))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 15, 20), side="SELL"))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 15, 29), side="SELL"))
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 15, 30), side="SELL"))

        # USA: worksheet CLOSE=05:50, so only SELL is allowed until 06:00.
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 5, 49), side="BUY"))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 5, 50), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 5, 50), side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 5, 59), side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 6, 0), side="SELL"))

    def test_market_close_window_is_close_through_close_plus_ten_minutes(self):
        kor_start = get_market_close_window("KOR", self.kst(3, 15, 20))
        self.assertIsNotNone(kor_start)
        self.assertEqual(kor_start["deadline"].strftime("%H:%M"), "15:30")
        self.assertIsNotNone(get_market_close_window("KOR", self.kst(3, 15, 29)))
        self.assertIsNone(get_market_close_window("KOR", self.kst(3, 15, 30)))

        usa_start = get_market_close_window("USA", self.kst(4, 5, 50))
        self.assertIsNotNone(usa_start)
        self.assertEqual(usa_start["deadline"].strftime("%H:%M"), "06:00")
        self.assertIsNotNone(get_market_close_window("USA", self.kst(4, 5, 59)))
        self.assertIsNone(get_market_close_window("USA", self.kst(4, 6, 0)))

        usa_after_close_2 = get_market_close_window("USA", self.kst(4, 9, 50))
        self.assertIsNotNone(usa_after_close_2)
        self.assertEqual(usa_after_close_2["window_id"], "USA_AFTER_CLOSE_2")
        self.assertEqual(usa_after_close_2["deadline"].strftime("%H:%M"), "10:00")
        self.assertIsNotNone(get_market_close_window("USA", self.kst(4, 9, 59)))
        self.assertIsNone(get_market_close_window("USA", self.kst(4, 10, 0)))

        usa_after_close_2_dst = get_market_close_window(
            "USA", datetime(2026, 7, 15, 8, 50, tzinfo=KST)
        )
        self.assertIsNotNone(usa_after_close_2_dst)
        self.assertEqual(usa_after_close_2_dst["deadline"].strftime("%H:%M"), "09:00")

    def test_custom_overnight_window_sell_cutoff_wraps_midnight(self):
        settings = {
            "REGULAR_TRADING_HOURS_OPEN_USA": "1700",
            "REGULAR_TRADING_HOURS_CLOSE_USA": "2355",
        }
        self.assertFalse(is_trade_time_allowed("USA", self.kst(3, 23, 56), settings, side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 23, 56), settings, side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 0, 4), settings, side="SELL"))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 0, 5), settings, side="SELL"))

    def test_usa_23h_window_and_two_sell_only_liquidations(self):
        # Winter: AFTER is tradable from 06:00 to 09:50, then the second
        # sell-only liquidation ends at 10:00 KST, when the separate KIS DAY route begins.
        # KIS DAY opens at 10:00 KST in standard time; do not keep the old 11:00 dead hour.
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 10, 0), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 10, 59), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 11, 0), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 23, 59), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 5, 49), side="BUY"))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 5, 50), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 5, 50), side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 5, 59), side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 6, 0), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 9, 49), side="BUY"))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 9, 50), side="BUY"))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 9, 50)))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 9, 50), side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 9, 59), side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 10, 0), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 10, 0), side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 10, 59), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 11, 0), side="BUY"))

    def test_usa_day_and_after_order_windows_shift_with_dst(self):
        july = lambda hour, minute=0: datetime(2026, 7, 15, hour, minute, tzinfo=KST)
        self.assertFalse(is_trade_time_allowed("USA", july(9, 59), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", july(10, 0), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", july(5, 49), side="BUY"))
        self.assertFalse(is_trade_time_allowed("USA", july(5, 50), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", july(5, 50), side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", july(6, 0), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", july(8, 49), side="BUY"))
        self.assertFalse(is_trade_time_allowed("USA", july(8, 50), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", july(8, 50), side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", july(8, 59), side="SELL"))
        self.assertFalse(is_trade_time_allowed("USA", july(9, 0), side="BUY"))
        self.assertFalse(is_trade_time_allowed("USA", july(9, 0), side="SELL"))

    def test_google_sheet_hhmm_settings_override_the_default_table(self):
        settings = {
            "REGULAR_TRADING_HOURS_OPEN_KOR": "1030",
            "REGULAR_TRADING_HOURS_CLOSE_KOR": "1520",
            "REGULAR_TRADING_HOURS_OPEN_USA": "2400",
            "REGULAR_TRADING_HOURS_CLOSE_USA": "550.00",
        }
        windows = get_trade_allowed_windows(settings)
        self.assertEqual(windows["KOR"]["start"].strftime("%H:%M"), "10:30")
        self.assertEqual(windows["KOR"]["end"].strftime("%H:%M"), "15:20")
        self.assertEqual(windows["USA"]["start"].strftime("%H:%M"), "00:00")
        self.assertEqual(windows["USA"]["end"].strftime("%H:%M"), "05:50")
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 0), settings))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(4, 5, 49), settings))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 5, 50), settings))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(4, 23, 59), settings))

        # DST shifts a 00:00 KST winter anchor back to 23:00 without date underflow.
        dst_before_open = datetime(2026, 7, 8, 22, 59, tzinfo=KST)
        dst_open = datetime(2026, 7, 8, 23, 0, tzinfo=KST)
        self.assertFalse(is_trade_time_allowed("USA", dst_before_open, settings))
        self.assertTrue(is_trade_time_allowed("USA", dst_open, settings))

    def test_2400_and_decimal_formatted_sheet_values_are_normalized(self):
        self.assertEqual(parse_trade_time_value("2400").strftime("%H:%M"), "00:00")
        self.assertEqual(parse_trade_time_value("550.00").strftime("%H:%M"), "05:50")
        self.assertIsNone(parse_trade_time_value("2561"))
        self.assertIsNone(parse_trade_time_value("24:01"))

    def test_aware_datetime_is_converted_to_kst(self):
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 0, 30).astimezone(timezone.utc)))

    def test_unknown_market_fails_closed(self):
        self.assertFalse(is_trade_time_allowed("WAIT", self.kst(3, 13)))


if __name__ == "__main__":
    unittest.main()
