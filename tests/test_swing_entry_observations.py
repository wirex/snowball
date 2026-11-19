import unittest
from datetime import datetime, timedelta

from ema_primary_bos_manager import evaluate_swing_entry_observation


def _make_bars(count=24):
    start = datetime(2026, 11, 19, 9, 0)
    rows = []
    for index in range(count):
        stamp = start + timedelta(minutes=5 * index)
        rows.append({
            "bar_key": stamp.strftime("%Y%m%d%H%M"),
            "open": 100.0,
            "high": 100.5,
            "low": 99.5,
            "close": 100.0,
            "volume": 100.0,
        })
    return rows


def _add_bullish_fvg(rows, index):
    rows[index].update({
        "open": 99.95, "high": 100.0, "low": 99.9, "close": 99.98,
    })
    rows[index + 1].update({
        "open": 100.0, "high": 101.2, "low": 99.95, "close": 101.0,
    })
    rows[index + 2].update({
        "open": 101.0, "high": 101.5, "low": 100.4, "close": 101.2,
    })


def _add_bearish_fvg(rows, index):
    rows[index].update({
        "open": 100.2, "high": 100.6, "low": 99.8, "close": 100.1,
    })
    rows[index + 1].update({
        "open": 100.0, "high": 100.2, "low": 98.8, "close": 99.0,
    })
    rows[index + 2].update({
        "open": 99.0, "high": 99.4, "low": 98.5, "close": 98.8,
    })


class TestSwingEntryObservations(unittest.TestCase):
    def test_bullish_fvg_is_reported_as_waiting_for_retest(self):
        bars = _make_bars(23)
        _add_bullish_fvg(bars, 20)

        result = evaluate_swing_entry_observation(
            bars, "BULLISH", break_level=101.0, current_close=101.2
        )

        self.assertEqual(result["fvg_type"], "BULLISH_FVG")
        self.assertEqual(result["fvg_status"], "WAIT_RETEST")
        self.assertAlmostEqual(result["fvg_lower"], 100.0)
        self.assertAlmostEqual(result["fvg_upper"], 100.4)
        self.assertTrue(result["observation_only"])
        self.assertNotIn("entry_allowed", result)

    def test_bullish_fvg_retest_is_observed_but_not_used_as_an_entry(self):
        bars = _make_bars(24)
        _add_bullish_fvg(bars, 20)
        bars[23].update({
            "open": 100.8, "high": 101.0, "low": 100.2, "close": 100.7,
        })

        result = evaluate_swing_entry_observation(bars, "BULLISH")

        self.assertEqual(result["fvg_status"], "RETESTED_HOLD")
        self.assertEqual(result["fvg_touch_bar_key"], bars[23]["bar_key"])
        self.assertTrue(result["observation_only"])

    def test_current_close_inside_fvg_is_reported_as_in_zone(self):
        bars = _make_bars(24)
        _add_bullish_fvg(bars, 20)
        bars[23].update({
            "open": 100.3, "high": 100.5, "low": 100.1, "close": 100.2,
        })

        result = evaluate_swing_entry_observation(bars, "BULLISH")

        self.assertEqual(result["fvg_status"], "IN_ZONE")

    def test_invalidated_bullish_fvg_is_not_reported_as_active(self):
        bars = _make_bars(24)
        _add_bullish_fvg(bars, 20)
        bars[23].update({
            "open": 100.1, "high": 100.2, "low": 99.7, "close": 99.8,
        })

        result = evaluate_swing_entry_observation(bars, "BULLISH")

        self.assertEqual(result["fvg_status"], "NO_ACTIVE_FVG")
        self.assertEqual(result["fvg_type"], "NONE")

    def test_bearish_fvg_is_detected_in_bearish_context(self):
        bars = _make_bars(23)
        _add_bearish_fvg(bars, 20)

        result = evaluate_swing_entry_observation(bars, "BEARISH")

        self.assertEqual(result["fvg_type"], "BEARISH_FVG")
        self.assertEqual(result["fvg_status"], "WAIT_RETEST")
        self.assertLess(result["fvg_lower"], result["fvg_upper"])

    def test_relative_volume_and_bullish_liquidity_sweep_are_observed(self):
        bars = _make_bars(21)
        bars[-1].update({
            "open": 100.0, "high": 100.2, "low": 99.0, "close": 100.1,
            "volume": 200.0,
        })

        result = evaluate_swing_entry_observation(
            bars, "BULLISH", break_level=99.9, current_close=100.1
        )

        self.assertAlmostEqual(result["relative_volume"], 2.0)
        self.assertEqual(result["volume_status"], "SURGE")
        self.assertEqual(result["volume_sample_bars"], 20)
        self.assertEqual(result["liquidity_sweep"], "BULLISH_SWEEP")
        self.assertAlmostEqual(result["sweep_level"], 99.5)
        self.assertIsNotNone(result["atr14_pct"])
        self.assertIsNotNone(result["bos_distance_atr"])

    def test_non_contiguous_history_does_not_create_volume_sweep_or_atr_metrics(self):
        bars = _make_bars(21)
        for item in bars[16:]:
            stamp = datetime.strptime(item["bar_key"], "%Y%m%d%H%M") + timedelta(minutes=10)
            item["bar_key"] = stamp.strftime("%Y%m%d%H%M")

        result = evaluate_swing_entry_observation(bars, "BULLISH")

        self.assertEqual(result["volume_status"], "INSUFFICIENT")
        self.assertEqual(result["liquidity_sweep"], "INSUFFICIENT")
        self.assertIsNone(result["atr14"])
        self.assertIsNone(result["relative_volume"])

    def test_neutral_direction_does_not_infer_a_fvg_side(self):
        bars = _make_bars(23)
        _add_bullish_fvg(bars, 20)

        result = evaluate_swing_entry_observation(bars, "NEUTRAL")

        self.assertEqual(result["fvg_type"], "NONE")
        self.assertEqual(result["fvg_status"], "NO_ACTIVE_FVG")
        self.assertTrue(result["observation_only"])


if __name__ == "__main__":
    unittest.main()
