"""Centralized USA order-blackout timetable tests (analysis remains 24/7)."""
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from usa_market_time import (
    USA_AUTO_TRADE_BLACKOUT_WINDOWS,
    usa_auto_trade_blackout_reason,
)

KST = ZoneInfo("Asia/Seoul")
NY = ZoneInfo("America/New_York")


class USAAutoTradeBlackoutWindowTests(unittest.TestCase):
    def kst(self, year, month, day, hour, minute=0):
        return datetime(year, month, day, hour, minute, tzinfo=KST)

    def ny(self, year, month, day, hour, minute=0):
        return datetime(year, month, day, hour, minute, tzinfo=NY)

    def test_one_central_table_defines_all_three_order_blackouts(self):
        self.assertEqual(len(USA_AUTO_TRADE_BLACKOUT_WINDOWS), 3)
        self.assertEqual(
            [(w["timezone"], w["start"].strftime("%H:%M"), w["end"].strftime("%H:%M"))
             for w in USA_AUTO_TRADE_BLACKOUT_WINDOWS],
            [
                ("KST", "07:00", "10:00"),
                ("KST", "11:20", "12:20"),
                ("NEW_YORK", "08:30", "10:30"),
            ],
        )

    def test_kis_after_to_day_gap_is_blocked_but_boundaries_are_exclusive(self):
        self.assertEqual(usa_auto_trade_blackout_reason(self.kst(2026, 11, 25, 6, 59)), "")
        self.assertIn("KIS", usa_auto_trade_blackout_reason(self.kst(2026, 11, 25, 7, 0)))
        self.assertIn("KIS", usa_auto_trade_blackout_reason(self.kst(2026, 11, 25, 9, 59)))
        self.assertEqual(usa_auto_trade_blackout_reason(self.kst(2026, 11, 25, 10, 0)), "")

    def test_kst_midday_pause_is_blocked_only_from_1120_until_1220(self):
        self.assertEqual(usa_auto_trade_blackout_reason(self.kst(2026, 11, 25, 11, 19)), "")
        self.assertIn("midday", usa_auto_trade_blackout_reason(self.kst(2026, 11, 25, 11, 20)).lower())
        self.assertIn("midday", usa_auto_trade_blackout_reason(self.kst(2026, 11, 25, 12, 19)).lower())
        self.assertEqual(usa_auto_trade_blackout_reason(self.kst(2026, 11, 25, 12, 20)), "")

    def test_ny_open_blackout_is_one_hour_before_and_one_hour_after_in_dst(self):
        self.assertEqual(usa_auto_trade_blackout_reason(self.ny(2026, 7, 15, 8, 29)), "")
        self.assertIn("New York", usa_auto_trade_blackout_reason(self.ny(2026, 7, 15, 8, 30)))
        self.assertIn("New York", usa_auto_trade_blackout_reason(self.ny(2026, 7, 15, 10, 29)))
        self.assertEqual(usa_auto_trade_blackout_reason(self.ny(2026, 7, 15, 10, 30)), "")

    def test_ny_open_blackout_is_one_hour_before_and_one_hour_after_in_standard_time(self):
        self.assertEqual(usa_auto_trade_blackout_reason(self.ny(2026, 11, 12, 8, 29)), "")
        self.assertIn("New York", usa_auto_trade_blackout_reason(self.ny(2026, 11, 12, 8, 30)))
        self.assertIn("New York", usa_auto_trade_blackout_reason(self.ny(2026, 11, 12, 10, 29)))
        self.assertEqual(usa_auto_trade_blackout_reason(self.ny(2026, 11, 12, 10, 30)), "")

    def test_same_instant_is_consistent_when_supplied_as_kst_or_new_york(self):
        instants = (
            self.ny(2026, 7, 15, 9, 0),
            self.ny(2026, 11, 12, 9, 0),
        )
        for value in instants:
            with self.subTest(value=value):
                self.assertEqual(
                    usa_auto_trade_blackout_reason(value),
                    usa_auto_trade_blackout_reason(value.astimezone(KST)),
                )


if __name__ == "__main__":
    unittest.main()
