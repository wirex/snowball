import unittest

from usa_market_time import format_usa_kis_bar_time, usa_kis_bar_timezone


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

if __name__ == "__main__":
    unittest.main()
