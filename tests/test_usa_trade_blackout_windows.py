"""Boundary tests for KOR close policy and session-wide USA BUY/SELL access."""
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from trading_time_policy import (
    TRADE_ALLOWED_WINDOWS,
    get_market_close_window,
    get_trade_allowed_windows,
    is_trade_time_allowed,
    parse_trade_time_value,
)

KST = ZoneInfo("Asia/Seoul")


class TradeAllowedWindowTests(unittest.TestCase):
    def kst(self, day, hour, minute=0):
        return datetime(2026, 12, day, hour, minute, tzinfo=KST)

    def test_table_values(self):
        self.assertEqual(set(TRADE_ALLOWED_WINDOWS), {"KOR", "USA"})
        self.assertEqual(TRADE_ALLOWED_WINDOWS["KOR"]["start"].strftime("%H:%M"), "10:30")
        self.assertEqual(TRADE_ALLOWED_WINDOWS["KOR"]["end"].strftime("%H:%M"), "15:20")
        self.assertEqual(TRADE_ALLOWED_WINDOWS["USA"]["start"].strftime("%H:%M"), "10:00")
        # USA CLOSE is intentionally ignored; there is no time-of-day cutoff.
        self.assertEqual(TRADE_ALLOWED_WINDOWS["USA"]["end"], TRADE_ALLOWED_WINDOWS["USA"]["start"])
        self.assertIn("BUY/SELL", TRADE_ALLOWED_WINDOWS["USA"]["label"])
        self.assertIn("강제청산 없음", TRADE_ALLOWED_WINDOWS["USA"]["liquidation_label"])

    def test_kor_boundary_semantics_are_unchanged(self):
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 10, 29), side="BUY"))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 10, 30), side="BUY"))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 15, 19), side="BUY"))
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 15, 20), side="BUY"))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 15, 20), side="SELL"))
        self.assertTrue(is_trade_time_allowed("KOR", self.kst(3, 15, 29), side="SELL"))
        self.assertFalse(is_trade_time_allowed("KOR", self.kst(3, 15, 30), side="SELL"))

    def test_kor_market_close_window_remains(self):
        close_start = get_market_close_window("KOR", self.kst(3, 15, 20))
        self.assertIsNotNone(close_start)
        self.assertEqual(close_start["deadline"].strftime("%H:%M"), "15:30")
        self.assertIsNotNone(get_market_close_window("KOR", self.kst(3, 15, 29)))
        self.assertIsNone(get_market_close_window("KOR", self.kst(3, 15, 30)))

    def test_usa_has_no_time_based_close_or_sell_only_windows(self):
        # Former 05:50~06:00 regular-close liquidation interval.
        # Former 09:50~10:00 standard-time AFTER close-only interval.
        # Both now allow BUY and SELL because they are still supported KIS sessions.
        for hour, minute in (
            (5, 49), (5, 50), (5, 59), (6, 0),
            (9, 49), (9, 50), (9, 59), (10, 0),
        ):
            with self.subTest(hour=hour, minute=minute, side="BUY"):
                self.assertTrue(is_trade_time_allowed("USA", self.kst(3, hour, minute), side="BUY"))
            with self.subTest(hour=hour, minute=minute, side="SELL"):
                self.assertTrue(is_trade_time_allowed("USA", self.kst(3, hour, minute), side="SELL"))
            self.assertIsNone(get_market_close_window("USA", self.kst(3, hour, minute)))

    def test_usa_daytime_session_starts_at_10_kst_after_supported_after_session(self):
        # 09:59 KST is still NY 19:59 / AFTER in standard time and stays tradable.
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 9, 59), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 9, 59), side="SELL"))
        # At 10:00 KST the KIS DAY route takes over; both sides remain available.
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 10, 0), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 10, 0), side="SELL"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 10, 59), side="BUY"))

    def test_usa_dst_last_regular_and_after_minutes_allow_both_sides(self):
        # DST RTH closes 05:00 KST; AFTER ends 09:00 KST.
        # The last ten minutes of both sessions are not sell-only.
        july = lambda hour, minute=0: datetime(2026, 7, 15, hour, minute, tzinfo=KST)
        for hour, minute in ((4, 50), (4, 59), (5, 0), (8, 50), (8, 59)):
            with self.subTest(hour=hour, minute=minute):
                self.assertTrue(is_trade_time_allowed("USA", july(hour, minute), side="BUY"))
                self.assertTrue(is_trade_time_allowed("USA", july(hour, minute), side="SELL"))

        # NY 20:00~21:00 DST maintenance maps to KST 09:00~10:00.
        # The broker/session gap remains unavailable for both sides.
        self.assertFalse(is_trade_time_allowed("USA", july(9, 0), side="BUY"))
        self.assertFalse(is_trade_time_allowed("USA", july(9, 0), side="SELL"))
        self.assertFalse(is_trade_time_allowed("USA", july(9, 59), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", july(10, 0), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", july(10, 0), side="SELL"))

    def test_usa_sheet_close_value_is_ignored(self):
        settings = {
            "REGULAR_TRADING_HOURS_OPEN_USA": "1000",
            "REGULAR_TRADING_HOURS_CLOSE_USA": "550.00",
        }
        windows = get_trade_allowed_windows(settings)
        self.assertEqual(windows["USA"]["start"].strftime("%H:%M"), "10:00")
        self.assertEqual(windows["USA"]["end"].strftime("%H:%M"), "10:00")
        for hour, minute in ((5, 50), (5, 59), (9, 50), (9, 59), (10, 0)):
            self.assertTrue(is_trade_time_allowed("USA", self.kst(3, hour, minute), settings, side="BUY"))
            self.assertTrue(is_trade_time_allowed("USA", self.kst(3, hour, minute), settings, side="SELL"))

    def test_2400_and_decimal_formatted_sheet_values_are_normalized(self):
        self.assertEqual(parse_trade_time_value("2400").strftime("%H:%M"), "00:00")
        self.assertEqual(parse_trade_time_value("550.00").strftime("%H:%M"), "05:50")
        self.assertIsNone(parse_trade_time_value("2561"))
        self.assertIsNone(parse_trade_time_value("24:01"))

    def test_aware_datetime_is_converted_to_kst(self):
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 0, 30).astimezone(timezone.utc), side="BUY"))
        self.assertTrue(is_trade_time_allowed("USA", self.kst(3, 0, 30).astimezone(timezone.utc), side="SELL"))

    def test_unknown_market_or_side_fails_closed(self):
        self.assertFalse(is_trade_time_allowed("WAIT", self.kst(3, 13), side="BUY"))
        self.assertFalse(is_trade_time_allowed("USA", self.kst(3, 13), side="HOLD"))


if __name__ == "__main__":
    unittest.main()
