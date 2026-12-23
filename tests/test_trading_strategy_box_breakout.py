"""Unit tests for the USA 5m/10-bar box breakout entry gate."""
import unittest

from trading_strategy import (
    BOX_PRIMARY_LOOKBACK_BARS,
    BOX_PRIMARY_TIMEFRAME_MINUTES,
    BOX_SHADOW_LOOKBACK_BARS,
    _box_breakout_snapshot,
    _completed_1m_bars,
    evaluate_strategy,
)


def _bar(timestamp, close, high=None, low=None):
    return {
        "timestamp": float(timestamp),
        "open": float(close),
        "high": float(high if high is not None else close + 0.05),
        "low": float(low if low is not None else close - 0.05),
        "close": float(close),
        "volume": 100.0,
    }


def _rising_ema_bars(candidate_close):
    bars = []
    start = 1_800_000_000.0
    for index in range(30):
        close = 90.0 + index * 0.30
        bars.append(_bar(start + index * 300.0, close))
    for index in range(10):
        close = 98.70 + index * 0.15
        bars.append(_bar(start + (30 + index) * 300.0, close))
    bars.append(_bar(start + 40 * 300.0, candidate_close))
    return bars, start + 41 * 300.0


def _bullish_etf_confirmation():
    return {
        "status": "READY",
        "score": 22.0,
        "delta": 1.25,
        "score_direction": "BULLISH",
        "change_direction": "BULLISH",
        "direction": "BULLISH",
        "recent_deltas": [0.70, 0.85, 1.25],
    }


def _one_minute_breakout(now_ts):
    start = now_ts - 21 * 60.0
    rows = [_bar(start + index * 60.0, 100.0) for index in range(20)]
    rows.append(_bar(start + 20 * 60.0, 100.5, high=100.6, low=100.4))
    return rows


class USABOXBreakoutTests(unittest.TestCase):
    def test_primary_box_is_previous_10_completed_five_minute_bars(self):
        start = 1_800_000_000.0
        bars = [_bar(start + index * 300.0, 100.0, high=101.0, low=99.0) for index in range(10)]
        bars.append(_bar(start + 10 * 300.0, 101.5, high=102.0, low=101.2))

        result = _box_breakout_snapshot(
            bars,
            timeframe_minutes=5,
            lookback_bars=10,
            now_ts=start + 11 * 300.0,
            label="5분봉",
            max_bar_age_seconds=900.0,
        )

        self.assertTrue(result["ready"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["state"], "BREAKOUT_UP")
        self.assertEqual(result["box_high"], 101.0)
        self.assertEqual(result["box_low"], 99.0)
        self.assertEqual(result["candidate_timestamp"], start + 10 * 300.0)

    def test_lower_close_breaks_down_but_wick_alone_does_not(self):
        start = 1_800_000_000.0
        bars = [_bar(start + index * 300.0, 100.0, high=101.0, low=99.0) for index in range(10)]
        bars.append(_bar(start + 10 * 300.0, 99.5, high=101.5, low=98.5))
        wick_only = _box_breakout_snapshot(
            bars,
            timeframe_minutes=5,
            lookback_bars=10,
            now_ts=start + 11 * 300.0,
            label="5분봉",
            max_bar_age_seconds=900.0,
        )
        self.assertEqual(wick_only["direction"], "WAIT")
        self.assertEqual(wick_only["state"], "IN_BOX")

        bars[-1] = _bar(start + 10 * 300.0, 98.5, high=99.0, low=98.0)
        lower_break = _box_breakout_snapshot(
            bars,
            timeframe_minutes=5,
            lookback_bars=10,
            now_ts=start + 11 * 300.0,
            label="5분봉",
            max_bar_age_seconds=900.0,
        )
        self.assertEqual(lower_break["direction"], "BEARISH")
        self.assertEqual(lower_break["state"], "BREAKOUT_DOWN")

    def test_primary_box_rejects_large_data_gaps(self):
        start = 1_800_000_000.0
        bars = [_bar(start + index * 300.0, 100.0) for index in range(10)]
        bars.append(_bar(start + 12 * 300.0, 102.0))
        result = _box_breakout_snapshot(
            bars,
            timeframe_minutes=5,
            lookback_bars=10,
            now_ts=start + 13 * 300.0,
            label="5분봉",
            max_bar_age_seconds=900.0,
        )
        self.assertFalse(result["ready"])
        self.assertEqual(result["state"], "DATA_WAIT")
        self.assertIn("공백", result["reason"])

    def test_ema_and_etf_filters_must_pass_before_box_breakout_becomes_official(self):
        bars, now_ts = _rising_ema_bars(100.40)
        result = evaluate_strategy(
            "USA",
            [],
            bars,
            {
                "now_ts": now_ts,
                "usa_etf_confirmation": _bullish_etf_confirmation(),
                "state": {},
            },
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])
        self.assertIn("상단 종가 돌파", result["reason"])
        self.assertEqual(result["diagnostics"]["box_primary"]["lookback_bars"], 10)

        opposite_etf = _bullish_etf_confirmation()
        opposite_etf.update({
            "score": -22.0,
            "score_direction": "BEARISH",
            "change_direction": "BEARISH",
            "direction": "BEARISH",
            "recent_deltas": [-0.70, -0.85, -1.25],
            "delta": -1.25,
        })
        rejected = evaluate_strategy(
            "USA",
            [],
            bars,
            {
                "now_ts": now_ts,
                "usa_etf_confirmation": opposite_etf,
                "state": {},
            },
        )
        self.assertEqual(rejected["direction"], "WAIT")
        self.assertFalse(rejected["entry_allowed"])

    def test_inside_box_waits_even_when_ema_and_etf_pass(self):
        bars, now_ts = _rising_ema_bars(100.06)
        result = evaluate_strategy(
            "USA",
            [],
            bars,
            {
                "now_ts": now_ts,
                "usa_etf_confirmation": _bullish_etf_confirmation(),
                "state": {},
            },
        )
        self.assertEqual(result["diagnostics"]["trend_ema_direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["ema_etf_filter_direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["box_primary"]["state"], "IN_BOX")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_one_minute_20_box_is_observation_only(self):
        bars, now_ts = _rising_ema_bars(100.06)
        one_minute = _one_minute_breakout(now_ts)
        result = evaluate_strategy(
            "USA",
            one_minute,
            bars,
            {
                "now_ts": now_ts,
                "usa_etf_confirmation": _bullish_etf_confirmation(),
                "state": {},
            },
        )
        self.assertEqual(result["diagnostics"]["box_shadow_1m20"]["direction"], "BULLISH")
        self.assertTrue(result["diagnostics"]["box_shadow_is_observation_only"])
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_box_window_defaults_are_fixed_to_5m10_primary_and_1m20_shadow(self):
        self.assertEqual(BOX_PRIMARY_TIMEFRAME_MINUTES, 5)
        self.assertEqual(BOX_PRIMARY_LOOKBACK_BARS, 10)
        self.assertEqual(BOX_SHADOW_LOOKBACK_BARS, 20)


if __name__ == "__main__":
    unittest.main()
