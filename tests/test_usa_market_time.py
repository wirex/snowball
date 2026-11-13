import unittest

from datetime import datetime
from zoneinfo import ZoneInfo

from usa_market_time import (
    format_usa_kis_bar_time,
    usa_kis_bar_timezone,
    usa_after_market_end_times_ny,
    usa_ny_clock_to_kst,
    usa_kst_window_for_ny_clock,
    is_usa_after_market_close_window,
)


class TestUsaMarketTime(unittest.TestCase):
    def test_kis_bar_clock_is_new_york_in_every_usa_session(self):
        for session in ("DAY", "PREMARKET", "REGULAR", "AFTER"):
            with self.subTest(session=session):
                self.assertEqual(
                    usa_kis_bar_timezone(session),
                    "America/New_York",
                )

    def test_standard_time_day_bar_key_is_displayed_in_kst_and_new_york(self):
        self.assertEqual(
            format_usa_kis_bar_time("202611100247", interval_minutes=1),
            "NY 2026-11-10 02:47 / KST 2026-11-10 16:47",
        )

    def test_completed_five_minute_bar_shows_its_full_span_in_both_zones(self):
        self.assertEqual(
            format_usa_kis_bar_time("202611100240", interval_minutes=5),
            "NY 2026-11-10 02:40~02:44 / KST 2026-11-10 16:40~16:44",
        )


    def test_standard_time_day_close_maps_to_1800_kst(self):
        self.assertEqual(
            format_usa_kis_bar_time("202611100400", interval_minutes=1),
            "NY 2026-11-10 04:00 / KST 2026-11-10 18:00",
        )


    def test_after_market_basic_close_is_0700_kst_during_dst(self):
        now_ny = datetime(2026, 7, 15, 16, 30, tzinfo=ZoneInfo("America/New_York"))
        after_end, gap_end = usa_after_market_end_times_ny(now_ny)
        close_kst = datetime(2026, 7, 15, 18, 0, tzinfo=ZoneInfo("America/New_York")).astimezone(
            ZoneInfo("Asia/Seoul")
        )
        self.assertEqual(after_end, "1800")
        self.assertEqual(gap_end, "2100")
        self.assertEqual(close_kst.strftime("%H:%M"), "07:00")

    def test_after_market_basic_close_is_0700_kst_during_standard_time(self):
        now_ny = datetime(2026, 11, 12, 16, 30, tzinfo=ZoneInfo("America/New_York"))
        after_end, gap_end = usa_after_market_end_times_ny(now_ny)
        close_kst = datetime(2026, 11, 12, 17, 0, tzinfo=ZoneInfo("America/New_York")).astimezone(
            ZoneInfo("Asia/Seoul")
        )
        self.assertEqual(after_end, "1700")
        self.assertEqual(gap_end, "2000")
        self.assertEqual(close_kst.strftime("%H:%M"), "07:00")


    def test_regular_session_boundaries_are_compared_in_kst_after_midnight(self):
        now_ny = datetime(2026, 11, 12, 10, 30, tzinfo=ZoneInfo("America/New_York"))
        now_kst = now_ny.astimezone(ZoneInfo("Asia/Seoul"))
        self.assertEqual(now_kst.strftime("%Y-%m-%d %H:%M"), "2026-11-13 00:30")
        self.assertTrue(usa_kst_window_for_ny_clock(now_ny, "0930", "1600"))

    def test_regular_open_kst_boundary_respects_dst(self):
        summer_ny = datetime(2026, 7, 15, 9, 30, tzinfo=ZoneInfo("America/New_York"))
        winter_ny = datetime(2026, 11, 12, 9, 30, tzinfo=ZoneInfo("America/New_York"))
        self.assertEqual(usa_ny_clock_to_kst(summer_ny, "0930").strftime("%H:%M"), "22:30")
        self.assertEqual(usa_ny_clock_to_kst(winter_ny, "0930").strftime("%H:%M"), "23:30")

    def test_after_close_guard_is_kst_based_in_dst_and_standard_time(self):
        cases = (
            (datetime(2026, 7, 15, 17, 55, tzinfo=ZoneInfo("America/New_York")), True),
            (datetime(2026, 7, 15, 17, 49, tzinfo=ZoneInfo("America/New_York")), False),
            (datetime(2026, 7, 15, 18, 0, tzinfo=ZoneInfo("America/New_York")), False),
            (datetime(2026, 11, 12, 16, 55, tzinfo=ZoneInfo("America/New_York")), True),
            (datetime(2026, 11, 12, 16, 49, tzinfo=ZoneInfo("America/New_York")), False),
            (datetime(2026, 11, 12, 17, 0, tzinfo=ZoneInfo("America/New_York")), False),
        )
        for now_ny, expected in cases:
            with self.subTest(now_ny=now_ny):
                self.assertEqual(is_usa_after_market_close_window(now_ny), expected)

if __name__ == "__main__":
    unittest.main()
