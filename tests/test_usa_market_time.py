import unittest

from datetime import datetime
from zoneinfo import ZoneInfo

from usa_market_time import (
    format_usa_kis_bar_time,
    usa_kis_bar_timezone,
    usa_after_market_end_times_ny,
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

if __name__ == "__main__":
    unittest.main()
