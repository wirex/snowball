import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from usa_sox_trend_strategy import (
    DEFAULT_CONFIG,
    _aggregate_completed_bars,
    _sox_direction,
    evaluate_usa_sox_trend_pullback,
)


class TestSoxDirection(unittest.TestCase):
    def test_uses_latest_official_daily_sox_when_intraday_is_stale(self):
        direction, reason, details = _sox_direction(
            {
                "fresh": False,
                "age_minutes": 240.0,
                "daily_fresh": True,
                "daily_age_hours": 5.0,
                "daily_raw_direction": 1,
                "daily_change_pct": 0.82,
                "daily_trade_date": "2026-11-06",
            },
            DEFAULT_CONFIG,
        )
        self.assertEqual(direction, "BULLISH")
        self.assertEqual(details["source"], "SOX_LAST_OFFICIAL_DAILY_CLOSE")
        self.assertIn("공식", reason)

    def test_intraday_sox_takes_priority_when_fresh(self):
        direction, _, details = _sox_direction(
            {
                "fresh": True,
                "age_minutes": 3.0,
                "change_5m": -0.14,
                "change_15m": -0.31,
                "daily_fresh": True,
                "daily_age_hours": 2.0,
                "daily_raw_direction": 1,
                "daily_change_pct": 1.2,
            },
            DEFAULT_CONFIG,
        )
        self.assertEqual(direction, "BEARISH")
        self.assertEqual(details["source"], "SOX_INTRADAY_5_15M")

    def test_neutral_or_stale_sox_does_not_create_direction(self):
        direction, _, _ = _sox_direction(
            {
                "fresh": False,
                "daily_fresh": True,
                "daily_age_hours": 8.0,
                "daily_raw_direction": 0,
                "daily_change_pct": 0.1,
            },
            DEFAULT_CONFIG,
        )
        self.assertEqual(direction, "NEUTRAL")

        direction, _, _ = _sox_direction(
            {"fresh": False, "daily_fresh": False},
            DEFAULT_CONFIG,
        )
        self.assertEqual(direction, "NEUTRAL")


class TestCompletedBarAggregation(unittest.TestCase):
    def test_only_five_complete_contiguous_minutes_make_a_five_minute_bar(self):
        stamps = pd.date_range("2026-11-06 10:00", periods=9, freq="min")
        frame = pd.DataFrame({
            "_ts": stamps,
            "open": [100.0] * 9,
            "high": [101.0] * 9,
            "low": [99.0] * 9,
            "close": [100.0] * 9,
            "volume": [10.0] * 9,
            "session": ["DAY"] * 9,
            "session_date": ["2026-11-06"] * 9,
        })
        bars = _aggregate_completed_bars(frame, 5)
        self.assertEqual(len(bars), 1)
        self.assertEqual(int(bars.iloc[0]["count"]), 5)
        self.assertEqual(pd.Timestamp(bars.iloc[0]["_bucket"]), pd.Timestamp("2026-11-06 10:00"))


class TestStrategyGates(unittest.TestCase):
    def test_bos_direction_must_match_sox_direction(self):
        stamps = pd.date_range("2026-11-06 10:00", periods=60, freq="min")
        frame = pd.DataFrame({
            "minute_key": stamps.strftime("%Y%m%d%H%M"),
            "stck_oprc": [100.0] * len(stamps),
            "stck_hgpr": [100.1] * len(stamps),
            "stck_lwpr": [99.9] * len(stamps),
            "stck_prpr": [100.0] * len(stamps),
            "volume": [10.0] * len(stamps),
            "session": ["DAY"] * len(stamps),
            "session_date": ["2026-11-06"] * len(stamps),
        })
        sox = {
            "fresh": False,
            "daily_fresh": True,
            "daily_age_hours": 2.0,
            "daily_raw_direction": 1,
            "daily_change_pct": 0.8,
            "daily_trade_date": "2026-11-06",
        }
        result = evaluate_usa_sox_trend_pullback(
            frame,
            sox,
            "CONFIRMED",
            "BEARISH",
            now=datetime(2026, 11, 6, 11, 1, tzinfo=ZoneInfo("America/New_York")),
        )
        self.assertIsNone(result["event"])
        self.assertEqual(result["sox_direction"], "BULLISH")
        self.assertIn("BOS", result["reason"])
        self.assertEqual(result["status"], "WAIT")


if __name__ == "__main__":
    unittest.main()
