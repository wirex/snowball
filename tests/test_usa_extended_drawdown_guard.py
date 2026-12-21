"""Tests for multi-minute USA drawdown detection and risk-off BUY suppression."""
import unittest
from unittest.mock import patch

import market_regime_runtime as runtime
from usa_rapid_move import evaluate_usa_rapid_move


class UsaExtendedDrawdownTests(unittest.TestCase):
    def bars(self, closes, start=1_800_000_000):
        return [{"timestamp": start + i * 60, "close": value} for i, value in enumerate(closes)]

    def test_five_minute_drawdown_is_detected_even_when_one_to_three_minute_thresholds_miss(self):
        # Smooth decline: each short window stays below its rapid threshold.
        closes = [45.00, 44.95, 44.90, 44.85, 44.80, 44.40]
        result = evaluate_usa_rapid_move(self.bars(closes), now_ts=1_800_000_360)
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["horizon_minutes"], 5)
        self.assertLessEqual(result["move_pct"], -1.20)

    def test_ten_minute_drawdown_is_detected(self):
        closes = [45.00 - i * 0.075 for i in range(11)]
        result = evaluate_usa_rapid_move(self.bars(closes), now_ts=1_800_000_660)
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["horizon_minutes"], 10)
        self.assertLessEqual(result["move_pct"], -1.50)

    def test_old_gap_does_not_disable_fresh_one_minute_rapid_detection(self):
        closes = [100.0] * 7 + [100.0, 100.0, 100.0, 98.9]
        bars = self.bars(closes)
        bars[0]["timestamp"] -= 180
        result = evaluate_usa_rapid_move(bars, now_ts=bars[-1]["timestamp"] + 60)
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["horizon_minutes"], 1)

    def test_stale_or_gapped_completed_bars_do_not_trigger_extended_drawdown(self):
        bars = self.bars([45.0 - i * 0.1 for i in range(11)])
        bars[-1]["timestamp"] += 180
        result = evaluate_usa_rapid_move(bars, now_ts=1_800_000_900)
        self.assertFalse(result["confirmed"])
        self.assertEqual(result["direction"], "WAIT")

    def test_15m_and_30m_bearish_together_trigger_risk_off_wait(self):
        patterns = {
            "USA_RAPID_MOVE_V1": {"valid": True, "confirmed": False, "direction": "WAIT"},
            "USA_CLASSIC_30M_V1": {"valid": True, "direction": "WAIT"},
            "USA_PIVOT_STRUCTURE_V1": {"valid": True, "direction": "WAIT", "trend_bias": "WAIT"},
            "USA_30M_SLOPE_V1": {"valid": True, "direction": "BEARISH"},
            "USA_SHORT_TERM_15M_V1": {"valid": True, "direction": "BEARISH"},
        }
        registrations = tuple(
            {"pattern_id": key, "priority": 100-i, "bar_interval": 1,
             "detector": (lambda symbol, bars, now, value=value: dict(value))}
            for i, (key, value) in enumerate(patterns.items())
        )
        with patch.object(runtime, "USA_PATTERN_DETECTORS_V1", registrations), \
             patch.object(runtime, "_symbol_market_db_get_bars", return_value=[{"timestamp": 1_800_000_000, "close": 45.0}], create=True):
            result = runtime._usa_pattern_detect_v1("SOXL", now_ts=1_800_000_060)
        self.assertTrue(result["risk_off"])
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["state"], "RISK_OFF_WAIT")
        self.assertIn("신규 SOXL BUY 차단", result["reason"])

    def test_rapid_down_still_has_priority_over_risk_off_guard(self):
        patterns = {
            "USA_RAPID_MOVE_V1": {"valid": True, "confirmed": True, "direction": "BEARISH", "reason": "5분 급락"},
            "USA_CLASSIC_30M_V1": {"valid": True, "direction": "WAIT"},
            "USA_PIVOT_STRUCTURE_V1": {"valid": True, "direction": "WAIT", "trend_bias": "WAIT"},
            "USA_30M_SLOPE_V1": {"valid": True, "direction": "BEARISH"},
            "USA_SHORT_TERM_15M_V1": {"valid": True, "direction": "BEARISH"},
        }
        registrations = tuple(
            {"pattern_id": key, "priority": 100-i, "bar_interval": 1,
             "detector": (lambda symbol, bars, now, value=value: dict(value))}
            for i, (key, value) in enumerate(patterns.items())
        )
        with patch.object(runtime, "USA_PATTERN_DETECTORS_V1", registrations), \
             patch.object(runtime, "_symbol_market_db_get_bars", return_value=[{"timestamp": 1_800_000_000, "close": 45.0}], create=True):
            result = runtime._usa_pattern_detect_v1("SOXL", now_ts=1_800_000_060)
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["rapid_override"])


if __name__ == "__main__":
    unittest.main()
