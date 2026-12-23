"""Unit tests for the USA box observer and EMA/ETF official signal path."""
import unittest

from trading_strategy import (
    BOX_PRIMARY_LOOKBACK_BARS,
    BOX_PRIMARY_TIMEFRAME_MINUTES,
    BOX_SHADOW_LOOKBACK_BARS,
    TREND_MIN_SIGNAL_BARS,
    TREND_SLOW_EMA_PERIOD,
    VERSION,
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



def _short_rising_ema_bars(count=8):
    """Short warmup series with a final completed candle above its prior range."""
    start = 1_800_000_000.0
    bars = []
    for index in range(max(0, count - 1)):
        close = 100.0 + index * 0.30
        bars.append(_bar(start + index * 300.0, close))
    last_close = bars[-1]["close"] if bars else 100.0
    bars.append(_bar(start + (count - 1) * 300.0, last_close + 0.50))
    return bars, start + count * 300.0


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

    def test_ema_and_etf_filters_determine_official_direction_independent_of_box(self):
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
        self.assertIn("박스 엔진 제외·관찰 전용", result["reason"])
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

    def test_inside_box_does_not_block_ema_etf_signal(self):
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
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])
        self.assertTrue(result["diagnostics"]["box_primary_is_observation_only"])
        self.assertFalse(result["diagnostics"]["box_primary_signal_gate_enabled"])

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
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])

    def test_box_data_gap_is_observation_only_and_does_not_block_signal(self):
        bars, now_ts = _short_rising_ema_bars(23)
        for index in range(14, len(bars)):
            bars[index]["timestamp"] += 1200.0
        now_ts += 1200.0
        result = evaluate_strategy(
            "USA", [], bars,
            {
                "now_ts": now_ts,
                "usa_etf_confirmation": _bullish_etf_confirmation(),
                "state": {},
            },
        )
        self.assertFalse(result["diagnostics"]["box_primary"]["ready"])
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])
        self.assertFalse(result["diagnostics"]["box_primary_signal_gate_enabled"])


    def test_box_uses_available_completed_bars_when_less_than_requested(self):
        start = 1_800_000_000.0
        bars = [
            _bar(start + index * 300.0, 100.0, high=101.0, low=99.0)
            for index in range(4)
        ]
        bars.append(_bar(start + 4 * 300.0, 101.5, high=102.0, low=101.2))

        result = _box_breakout_snapshot(
            bars,
            timeframe_minutes=5,
            lookback_bars=10,
            now_ts=start + 5 * 300.0,
            label="5분봉",
            max_bar_age_seconds=900.0,
        )

        self.assertTrue(result["ready"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["requested_lookback_bars"], 10)
        self.assertEqual(result["lookback_bars"], 4)
        self.assertEqual(result["box_high"], 101.0)
        self.assertEqual(result["box_low"], 99.0)
        self.assertIn("4/10개", result["reason"])

    def test_box_requires_two_prior_bars_and_one_completed_breakout_bar(self):
        start = 1_800_000_000.0
        two_rows = [
            _bar(start, 100.0, high=101.0, low=99.0),
            _bar(start + 300.0, 102.0, high=103.0, low=101.0),
        ]
        not_enough = _box_breakout_snapshot(
            two_rows,
            timeframe_minutes=5,
            lookback_bars=10,
            now_ts=start + 600.0,
            label="5분봉",
            max_bar_age_seconds=900.0,
        )
        self.assertFalse(not_enough["ready"])
        self.assertEqual(not_enough["lookback_bars"], 1)

        three_rows = two_rows + [
            _bar(start + 600.0, 103.5, high=104.0, low=103.2)
        ]
        minimal = _box_breakout_snapshot(
            three_rows,
            timeframe_minutes=5,
            lookback_bars=10,
            now_ts=start + 900.0,
            label="5분봉",
            max_bar_age_seconds=900.0,
        )
        self.assertTrue(minimal["ready"])
        self.assertEqual(minimal["lookback_bars"], 2)
        self.assertEqual(minimal["direction"], "BULLISH")

    def test_partial_ema26_warmup_can_confirm_from_23_available_bars(self):
        bars, now_ts = _short_rising_ema_bars(23)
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

        self.assertEqual(TREND_MIN_SIGNAL_BARS, 4)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["completed_5m_bars"], 23)
        self.assertEqual(
            result["diagnostics"]["trend_ema_warmup_status"], "PARTIAL"
        )
        self.assertEqual(
            result["diagnostics"]["trend_ema_warmup_required"],
            TREND_SLOW_EMA_PERIOD,
        )
        self.assertEqual(result["diagnostics"]["box_primary"]["lookback_bars"], 10)
        self.assertIn("23/26개", result["reason"])

    def test_short_sample_uses_partial_ema_and_available_box_range(self):
        bars, now_ts = _short_rising_ema_bars(8)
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

        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["diagnostics"]["completed_5m_bars"], 8)
        self.assertEqual(result["diagnostics"]["trend_ema_warmup_status"], "PARTIAL")
        self.assertEqual(result["diagnostics"]["box_primary"]["lookback_bars"], 7)
        self.assertEqual(result["diagnostics"]["box_primary"]["requested_lookback_bars"], 10)

    def test_release_version_is_date_based(self):
        self.assertEqual(VERSION, "12.23.12")

    def test_box_window_defaults_are_fixed_to_5m10_primary_and_1m20_shadow(self):
        self.assertEqual(BOX_PRIMARY_TIMEFRAME_MINUTES, 5)
        self.assertEqual(BOX_PRIMARY_LOOKBACK_BARS, 10)
        self.assertEqual(BOX_SHADOW_LOOKBACK_BARS, 20)


if __name__ == "__main__":
    unittest.main()
