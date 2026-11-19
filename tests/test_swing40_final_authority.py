import unittest

from ema_primary_bos_manager import (
    build_ema_telegram_evidence,
    update_20bar_swing_structure_state,
    update_40bar_swing_structure_state,
)


def swing_series(direction, cycles=8):
    highs, lows = [], []
    sign = 1.0 if direction == "BULLISH" else -1.0
    for cycle in range(cycles):
        offset = cycle * 1.5 * sign
        highs.extend([100 + offset, 102 + offset, 106 + offset, 103 + offset, 101 + offset])
        lows.extend([96 + offset, 95 + offset, 97 + offset, 100 + offset, 98 + offset])
    return highs, lows


class Swing40FinalAuthorityTests(unittest.TestCase):
    def test_40_completed_bars_are_required_for_final_direction(self):
        highs, lows = swing_series("BULLISH")
        result = update_40bar_swing_structure_state({}, highs[:39], lows[:39], bar_key="warmup")
        self.assertFalse(result["ready"])
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["lookback_bars"], 40)

    def test_40_bar_structure_selects_bullish_and_uses_independent_state_keys(self):
        highs, lows = swing_series("BULLISH")
        result = update_40bar_swing_structure_state({}, highs, lows, bar_key="bullish-0")
        self.assertTrue(result["ready"])
        self.assertTrue(result["structure_ready"])
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["high_relation"], "HH")
        self.assertEqual(result["low_relation"], "HL")
        self.assertIn("swing40_direction", result["state"])
        self.assertNotIn("swing20_direction", result["state"])

    def test_20_bar_warning_cannot_skip_40_bar_two_completed_bar_reversal(self):
        highs, lows = swing_series("BEARISH")
        early = update_20bar_swing_structure_state(
            {}, highs, lows, bar_key="bear-early", lookback_bars=20, pivot_width=1, confirm_bars=1
        )
        self.assertEqual(early["structure_direction"], "BEARISH")
        saved = {"direction": "BULLISH", "swing40_direction": "BULLISH", "swing40_initialized": True}
        first = update_40bar_swing_structure_state(saved, highs, lows, bar_key="bear-bar-1")
        self.assertEqual(first["direction"], "BULLISH")
        self.assertEqual(first["candidate_direction"], "BEARISH")
        self.assertEqual(first["candidate_count"], 1)
        self.assertFalse(first["switched"])
        second = update_40bar_swing_structure_state(first["state"], highs, lows, bar_key="bear-bar-2")
        self.assertEqual(second["direction"], "BEARISH")
        self.assertTrue(second["switched"])

    def test_telegram_separates_20_bar_warning_from_40_bar_final_direction(self):
        lines = build_ema_telegram_evidence(
            {
                "SWING40_FINAL_AUTHORITY": True,
                "SWING40_HIGH_RELATION": "HH",
                "SWING40_LOW_RELATION": "HL",
                "SWING20_EARLY_STRUCTURE_DIRECTION": "BEARISH",
                "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "SWING40_STRUCTURE_40",
                "SWING_BOS_5M_STATUS": "WAIT",
            }, "BULLISH", status_only=False
        )
        message = "\n".join(lines)
        self.assertIn("최근 40개 완료 1분봉", message)
        self.assertIn("20봉 단기 구조는 하락", message)
        self.assertIn("40봉 최종 방향은 상승 유지", message)
        self.assertIn("주문 방향 변경 없음", message)


if __name__ == "__main__":
    unittest.main()
