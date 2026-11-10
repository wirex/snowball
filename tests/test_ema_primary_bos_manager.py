import unittest

from ema_primary_bos_manager import (
    is_ema520_gap_actionable,
    resolve_ema_primary_bos_actions,
    update_ema_whipsaw_state,
)


class TestEmaPrimaryBosActions(unittest.TestCase):
    def test_ema_entry_has_priority_over_same_bar_opposite_choch(self):
        result = resolve_ema_primary_bos_actions("BULLISH", "BEARISH", "CHOCH", True, True)
        self.assertTrue(result["ema_entry"])
        self.assertFalse(result["choch_exit"])
        self.assertFalse(result["bos_add_entry"])

    def test_same_direction_bos_never_adds(self):
        result = resolve_ema_primary_bos_actions("BULLISH", "BULLISH", "BOS", True, False)
        self.assertFalse(result["bos_add_entry"])
        self.assertFalse(result["choch_exit"])

    def test_opposite_completed_choch_exits_without_reverse_entry(self):
        result = resolve_ema_primary_bos_actions("BULLISH", "BEARISH", "CHOCH", True, False)
        self.assertFalse(result["ema_entry"])
        self.assertTrue(result["choch_exit"])
        self.assertFalse(result["bos_add_entry"])

    def test_opposite_bos_does_not_override_ema(self):
        result = resolve_ema_primary_bos_actions("BULLISH", "BEARISH", "BOS", True, False)
        self.assertEqual(result["ema_direction"], "BULLISH")
        self.assertFalse(result["choch_exit"])

    def test_neutral_ema_never_creates_action_from_bos(self):
        result = resolve_ema_primary_bos_actions("NEUTRAL", "BULLISH", "BOS", True, False)
        self.assertFalse(result["ema_entry"])
        self.assertFalse(result["choch_exit"])
        self.assertFalse(result["bos_add_entry"])


class TestEma520GapFilter(unittest.TestCase):
    def test_gap_below_minimum_is_blocked(self):
        self.assertFalse(is_ema520_gap_actionable(0.0029, 0.003))
        self.assertFalse(is_ema520_gap_actionable(-0.0029, 0.003))

    def test_gap_at_or_above_minimum_is_allowed(self):
        self.assertTrue(is_ema520_gap_actionable(0.003, 0.003))
        self.assertTrue(is_ema520_gap_actionable(-0.004, 0.003))

    def test_invalid_gap_is_blocked(self):
        self.assertFalse(is_ema520_gap_actionable("bad", 0.003))


class TestEmaWhipsawGuard(unittest.TestCase):
    def test_return_to_original_direction_within_ten_minutes_is_allowed(self):
        state = update_ema_whipsaw_state({}, "20261110", "BULLISH", "BEARISH", True, "202611100900", 10)
        state = update_ema_whipsaw_state(state, "20261110", "BEARISH", "BULLISH", True, "202611100907", 10)
        self.assertTrue(state["quick_recovery_seen"])
        self.assertFalse(state["shutdown"])
        self.assertEqual(state["recovery_elapsed_minutes"], 7)

    def test_next_flip_after_quick_recovery_shuts_down_for_session(self):
        state = update_ema_whipsaw_state({}, "20261110", "BULLISH", "BEARISH", True, "202611100900", 10)
        state = update_ema_whipsaw_state(state, "20261110", "BEARISH", "BULLISH", True, "202611100907", 10)
        state = update_ema_whipsaw_state(state, "20261110", "BULLISH", "BEARISH", True, "202611101030", 10)
        self.assertTrue(state["shutdown"])
        self.assertEqual(state["shutdown_bar_key"], "202611101030")

    def test_return_after_ten_minutes_starts_a_new_flip_window(self):
        state = update_ema_whipsaw_state({}, "20261110", "BULLISH", "BEARISH", True, "202611100900", 10)
        state = update_ema_whipsaw_state(state, "20261110", "BEARISH", "BULLISH", True, "202611100911", 10)
        self.assertFalse(state["quick_recovery_seen"])
        self.assertFalse(state["shutdown"])
        self.assertEqual(state["first_flip_from"], "BEARISH")

    def test_session_rollover_clears_guard(self):
        state = {"session_date": "20261110", "quick_recovery_seen": True, "shutdown": True}
        reset = update_ema_whipsaw_state(state, "20261111", "BEARISH", "BULLISH", False, "202611110900", 10)
        self.assertFalse(reset["quick_recovery_seen"])
        self.assertFalse(reset["shutdown"])

    def test_duplicate_bar_is_not_counted_twice(self):
        state = update_ema_whipsaw_state({}, "20261110", "BULLISH", "BEARISH", True, "202611100900", 10)
        replay = update_ema_whipsaw_state(state, "20261110", "BEARISH", "BULLISH", True, "202611100900", 10)
        self.assertFalse(replay["quick_recovery_seen"])
        self.assertFalse(replay["shutdown"])


if __name__ == "__main__":
    unittest.main()
