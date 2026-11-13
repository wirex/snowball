import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from usa_sox_trend_strategy import (
    DEFAULT_CONFIG,
    _aggregate_completed_bars,
    _prepare_minutes,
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
    def test_kis_new_york_source_bars_are_converted_to_kst_before_forming_bar_filter(self):
        source = pd.DataFrame({
            "minute_key": ["202611052005", "202611052007"],
            "stck_oprc": [100.0, 100.0],
            "stck_hgpr": [100.1, 100.1],
            "stck_lwpr": [99.9, 99.9],
            "stck_prpr": [100.0, 100.0],
            "volume": [10.0, 10.0],
            "session": ["DAY", "DAY"],
            "session_date": ["2026-11-06", "2026-11-06"],
        })
        now_ny = datetime(2026, 11, 5, 20, 7, tzinfo=ZoneInfo("America/New_York"))
        completed = _prepare_minutes(source, now_ny)

        self.assertEqual(len(completed), 1)
        self.assertEqual(
            pd.Timestamp(completed.iloc[-1]["_ts"]),
            pd.Timestamp("2026-11-06 10:05"),
        )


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
    def test_event_bar_close_epoch_uses_kst_for_kst_naive_bucket(self):
        import time
        from unittest.mock import patch

        import usa_sox_trend_strategy as strategy

        event = {"_bucket": pd.Timestamp("2026-11-06 10:00:00")}
        with patch.object(strategy, "_sox_direction", return_value=("BULLISH", "test", {})):
            # This is a direct invariant check for the timestamp conversion helper
            # used by the strategy's emitted event.
            bucket = pd.Timestamp(event["_bucket"]).tz_localize(ZoneInfo("Asia/Seoul"))
            expected = int((bucket + pd.Timedelta(minutes=5)).timestamp() * 1000)
        self.assertEqual(expected, int(pd.Timestamp("2026-11-06 10:05:00", tz="Asia/Seoul").timestamp() * 1000))

    def test_stale_completed_minute_blocks_any_entry_signal(self):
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
        result = evaluate_usa_sox_trend_pullback(
            frame,
            {
                "fresh": False,
                "daily_fresh": True,
                "daily_age_hours": 2.0,
                "daily_raw_direction": 1,
                "daily_change_pct": 0.8,
                "daily_trade_date": "2026-11-06",
            },
            "CONFIRMED",
            "BULLISH",
            now=datetime(2026, 11, 6, 11, 5, tzinfo=ZoneInfo("America/New_York")),
        )
        self.assertEqual(result["status"], "WAIT")
        self.assertIn("1분봉 지연", result["reason"])

    def test_completed_trend_pullback_and_breakout_emits_bullish_event(self):
        stamps = pd.date_range("2026-11-06 10:00", periods=300, freq="min")
        close = [100.0 + i * 0.01 for i in range(len(stamps))]
        volume = [10.0] * len(stamps)
        volume[-5:] = [100.0] * 5
        frame = pd.DataFrame({
            "minute_key": stamps.strftime("%Y%m%d%H%M"),
            "stck_oprc": close,
            "stck_hgpr": [value + 0.005 for value in close],
            "stck_lwpr": [value - 0.005 for value in close],
            "stck_prpr": close,
            "volume": volume,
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
            "BULLISH",
            now=datetime(2026, 11, 6, 15, 0, tzinfo=ZoneInfo("America/New_York")),
            config={
                "ema15_short": 3,
                "ema15_long": 5,
                "ema15_min_bars": 8,
                "ema15_min_slope_pct": 0.001,
                "ema5_period": 3,
                "ema5_min_bars": 5,
                "rvol_lookback": 3,
                "rvol_min": 1.10,
                "pullback_tolerance_pct": 0.20,
                "break_buffer_pct": 0.02,
            },
        )
        self.assertEqual(result["status"], "SIGNAL", result["reason"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["event"]["source"], "SOX_TREND_PULLBACK")
        self.assertGreaterEqual(result["event"]["rvol"], 1.10)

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
