"""Regression coverage for the USA structural whipsaw filter."""
import unittest
from unittest.mock import patch

import market_regime_runtime as runtime


class UsaWhipsawFilterTests(unittest.TestCase):
    def evaluate(self, classic, pivot, slope=None, rapid=None, short=None):
        patterns = {
            "USA_RAPID_MOVE_V1": rapid or {"valid": True, "confirmed": False, "direction": "WAIT", "reason": "no rapid"},
            "USA_CLASSIC_30M_V1": classic,
            "USA_PIVOT_STRUCTURE_V1": pivot,
            "USA_30M_SLOPE_V1": slope or {"valid": True, "direction": "WAIT", "reason": "flat"},
            "USA_SHORT_TERM_15M_V1": short or {"valid": True, "direction": "WAIT", "reason": "15m reference"},
        }
        registrations = tuple(
            {"pattern_id": key, "priority": priority, "bar_interval": 1,
             "detector": (lambda symbol, bars, now, value=value: dict(value))}
            for key, priority, value in [
                ("USA_RAPID_MOVE_V1", 100, patterns["USA_RAPID_MOVE_V1"]),
                ("USA_CLASSIC_30M_V1", 80, patterns["USA_CLASSIC_30M_V1"]),
                ("USA_PIVOT_STRUCTURE_V1", 70, patterns["USA_PIVOT_STRUCTURE_V1"]),
                ("USA_30M_SLOPE_V1", 50, patterns["USA_30M_SLOPE_V1"]),
                ("USA_SHORT_TERM_15M_V1", 40, patterns["USA_SHORT_TERM_15M_V1"]),
            ]
        )
        with patch.object(runtime, "USA_PATTERN_DETECTORS_V1", registrations), \
             patch.object(runtime, "_symbol_market_db_get_bars", return_value=[{"timestamp": 1000, "close": 45.0}], create=True):
            return runtime._usa_pattern_detect_v1("SOXL", now_ts=1060)

    def test_weak_slope_bearish_cannot_flip_without_pivot_and_classic_confirmation(self):
        result = self.evaluate(
            {"valid": True, "direction": "BULLISH", "reason": "neckline break"},
            {"valid": True, "direction": "WAIT", "trend_bias": "WAIT", "reason": "pivot mixed"},
            {"valid": True, "direction": "BEARISH", "reason": "weak slope R2 0.16"},
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["selected_pattern"], "PATTERN_DETECT_V1")
        self.assertIn("30분 회귀 기울기", result["reason"])

    def test_bearish_classic_pattern_requires_bearish_pivot_structure(self):
        result = self.evaluate(
            {"valid": True, "direction": "BEARISH", "reason": "support break"},
            {"valid": True, "direction": "WAIT", "trend_bias": "BULLISH", "reason": "higher lows"},
            {"valid": True, "direction": "BEARISH", "reason": "slope down"},
        )
        self.assertEqual(result["direction"], "WAIT")

    def test_bearish_requires_classic_breakout_and_lh_ll_pivot_agreement(self):
        result = self.evaluate(
            {"valid": True, "direction": "BEARISH", "reason": "completed support break"},
            {"valid": True, "direction": "BEARISH", "trend_bias": "BEARISH", "reason": "LH LL"},
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["selected_pattern"], "USA_CLASSIC_30M_V1")

    def test_bullish_reversal_also_requires_pivot_and_classic_agreement(self):
        result = self.evaluate(
            {"valid": True, "direction": "BULLISH", "reason": "neckline break"},
            {"valid": True, "direction": "BULLISH", "trend_bias": "BULLISH", "reason": "HH HL"},
        )
        self.assertEqual(result["direction"], "BULLISH")


    def test_simultaneous_15m_and_30m_bearish_suppresses_buy_without_falsely_declaring_bearish(self):
        result = self.evaluate(
            {"valid": True, "direction": "WAIT", "reason": "no breakout"},
            {"valid": True, "direction": "WAIT", "trend_bias": "WAIT", "reason": "no pivot"},
            {"valid": True, "direction": "BEARISH", "reason": "30m down"},
            short={"valid": True, "direction": "BEARISH", "reason": "15m down"},
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertTrue(result["risk_off"])
        self.assertEqual(result["state"], "RISK_OFF_WAIT")
        self.assertIn("신규 SOXL BUY 차단", result["reason"])

    def test_confirmed_rapid_move_is_the_immediate_exception(self):
        result = self.evaluate(
            {"valid": True, "direction": "BULLISH", "reason": "classic bullish"},
            {"valid": True, "direction": "BULLISH", "trend_bias": "BULLISH", "reason": "HH HL"},
            rapid={"valid": True, "confirmed": True, "direction": "BEARISH", "reason": "rapid drop", "rapid_override": True},
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["selected_pattern"], "USA_RAPID_MOVE_V1")
        self.assertTrue(result["rapid_override"])


if __name__ == "__main__":
    unittest.main()
