import unittest

from bos_direction_state import (
    apply_bos_final_direction,
    evaluate_bos_structure,
    is_bos_entry_allowed,
)


class TestBosDirectionAuthority(unittest.TestCase):
    def test_ordered_lower_high_then_support_break_confirms_bearish(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=103.8,
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["event"], "BEARISH_BOS")
        self.assertEqual(result["break_level"], 104.0)

    def test_ordered_higher_low_then_resistance_break_confirms_bullish(self):
        result = evaluate_bos_structure(
            pivots_high=[(3, 101.0), (7, 103.0)],
            pivots_low=[(1, 95.0), (5, 97.0)],
            previous_close=100.8,
            latest_close=101.2,
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["event"], "BULLISH_BOS")
        self.assertEqual(result["break_level"], 101.0)

    def test_lower_high_without_intervening_support_does_not_confirm(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(0, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=103.8,
        )
        self.assertEqual(result["direction"], "NEUTRAL")

    def test_higher_low_without_intervening_resistance_does_not_confirm(self):
        result = evaluate_bos_structure(
            pivots_high=[(0, 101.0), (7, 103.0)],
            pivots_low=[(1, 95.0), (5, 97.0)],
            previous_close=100.8,
            latest_close=101.2,
        )
        self.assertEqual(result["direction"], "NEUTRAL")

    def test_break_buffer_requires_close_beyond_buffered_level(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=104.01,
            buffer_pct=0.05,
        )
        self.assertEqual(result["direction"], "NEUTRAL")

    def test_final_direction_comes_from_bos_not_quant_candidate(self):
        result = apply_bos_final_direction({
            "TREND_DIRECTION": "BULLISH",
            "FINAL_SIGNAL_DIRECTION": "BULLISH",
            "SWING_BOS_5M_DIRECTION": "BEARISH",
            "SWING_BOS_5M_STATUS": "CONFIRMED",
        })
        self.assertEqual(result["TREND_DIRECTION"], "BEARISH")
        self.assertEqual(result["FINAL_SIGNAL_DIRECTION"], "BEARISH")
        self.assertEqual(result["EMA520_CANDIDATE_DIRECTION"], "BULLISH")
        self.assertEqual(result["BOS_DIRECTION_AUTHORITY"], "SWING_BOS_5M")

    def test_missing_bos_does_not_fall_back_to_quant_when_enabled(self):
        result = apply_bos_final_direction({
            "TREND_DIRECTION": "BULLISH",
            "SWING_BOS_5M_DIRECTION": "NEUTRAL",
            "SWING_BOS_5M_STATUS": "WAIT",
        })
        self.assertEqual(result["TREND_DIRECTION"], "NEUTRAL")
        self.assertEqual(result["BOS_FINAL_DIRECTION"], "NEUTRAL")

    def test_stale_bos_data_keeps_direction_but_blocks_new_entries(self):
        result = apply_bos_final_direction({
            "TREND_DIRECTION": "BEARISH",
            "EMA520_CANDIDATE_DIRECTION": "BEARISH",
            "SWING_BOS_5M_DIRECTION": "BULLISH",
            "SWING_BOS_5M_STATUS": "DATA_WAIT",
        })
        self.assertEqual(result["TREND_DIRECTION"], "BULLISH")
        self.assertFalse(result["BOS_ENTRY_ALLOWED"])

    def test_rollback_flag_keeps_quant_candidate(self):
        result = apply_bos_final_direction({
            "TREND_DIRECTION": "BULLISH",
            "SWING_BOS_5M_DIRECTION": "BEARISH",
            "SWING_BOS_5M_STATUS": "CONFIRMED",
        }, enabled=False)
        self.assertEqual(result["TREND_DIRECTION"], "BULLISH")
        self.assertEqual(result["BOS_DIRECTION_AUTHORITY"], "EMA520_QUANT_ROLLBACK")

    def test_entry_only_on_matching_confirmed_or_active_bos(self):
        self.assertTrue(is_bos_entry_allowed("CONFIRMED", "BULLISH", "BULLISH"))
        self.assertTrue(is_bos_entry_allowed("ACTIVE", "BEARISH", "BEARISH"))
        self.assertFalse(is_bos_entry_allowed("HOLD", "BULLISH", "BULLISH"))
        self.assertFalse(is_bos_entry_allowed("WATCH", "BULLISH", "BULLISH"))
        self.assertFalse(is_bos_entry_allowed("ACTIVE", "BEARISH", "BULLISH"))


    def test_opposite_break_is_classified_as_choch(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=103.8,
            prior_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["event"], "BEARISH_CHOCH")
        self.assertEqual(result["event_type"], "CHOCH")

    def test_same_direction_break_remains_bos(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=104.2,
            latest_close=103.8,
            prior_direction="BEARISH",
        )
        self.assertEqual(result["event"], "BEARISH_BOS")
        self.assertEqual(result["event_type"], "BOS")

    def test_missed_crossing_bar_can_confirm_opposite_direction_once(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=103.8,
            latest_close=103.7,
            prior_direction="BULLISH",
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["event"], "BEARISH_CHOCH")

    def test_already_active_same_direction_does_not_repeat_event(self):
        result = evaluate_bos_structure(
            pivots_high=[(1, 110.0), (5, 108.0)],
            pivots_low=[(3, 104.0), (7, 102.0)],
            previous_close=103.8,
            latest_close=103.7,
            prior_direction="BEARISH",
        )
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["event"], "NONE")


if __name__ == "__main__":
    unittest.main()
