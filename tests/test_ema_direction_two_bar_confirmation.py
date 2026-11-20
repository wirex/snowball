import unittest

from ema_primary_bos_manager import update_ema_direction_confirmation


class EmaDirectionTwoBarConfirmationTests(unittest.TestCase):
    def test_first_directional_candidate_waits_then_confirms_on_next_bar(self):
        state = {
            "direction": "NEUTRAL",
            "last_confirmed_direction": "NEUTRAL",
            "pending_direction": "",
            "pending_count": 0,
            "last_bar_key": "",
        }
        first = update_ema_direction_confirmation(state, "BULLISH", "202611210930", 2)
        self.assertEqual(first["direction"], "NEUTRAL")
        self.assertEqual(first["pending_direction"], "BULLISH")
        self.assertEqual(first["pending_count"], 1)
        second = update_ema_direction_confirmation(first["state"], "BULLISH", "202611210931", 2)
        self.assertEqual(second["direction"], "BULLISH")
        self.assertEqual(second["pending_count"], 0)
        self.assertTrue(second["changed"])

    def test_opposite_direction_keeps_current_direction_until_second_bar(self):
        state = {
            "direction": "BULLISH",
            "last_confirmed_direction": "BULLISH",
            "pending_direction": "",
            "pending_count": 0,
            "last_bar_key": "202611210930",
        }
        first = update_ema_direction_confirmation(state, "BEARISH", "202611210931", 2)
        self.assertEqual(first["direction"], "BULLISH")
        self.assertEqual(first["pending_direction"], "BEARISH")
        self.assertEqual(first["pending_count"], 1)
        second = update_ema_direction_confirmation(first["state"], "BEARISH", "202611210932", 2)
        self.assertEqual(second["direction"], "BEARISH")
        self.assertEqual(second["last_confirmed_direction"], "BEARISH")
        self.assertTrue(second["changed"])

    def test_same_completed_bar_cannot_count_twice(self):
        state = {
            "direction": "NEUTRAL",
            "last_confirmed_direction": "NEUTRAL",
            "pending_direction": "BEARISH",
            "pending_count": 1,
            "last_bar_key": "202611210930",
        }
        repeated = update_ema_direction_confirmation(state, "BEARISH", "202611210930", 2)
        self.assertFalse(repeated["processed"])
        self.assertEqual(repeated["direction"], "NEUTRAL")
        self.assertEqual(repeated["pending_count"], 1)

    def test_neutral_clears_pending_candidate_immediately(self):
        state = {
            "direction": "BULLISH",
            "last_confirmed_direction": "BULLISH",
            "pending_direction": "BEARISH",
            "pending_count": 1,
            "last_bar_key": "202611210930",
        }
        neutral = update_ema_direction_confirmation(state, "NEUTRAL", "202611210931", 2)
        self.assertEqual(neutral["direction"], "NEUTRAL")
        self.assertEqual(neutral["pending_direction"], "NEUTRAL")
        self.assertEqual(neutral["pending_count"], 0)

    def test_opposite_candidate_restarts_count_at_one(self):
        state = {
            "direction": "BULLISH",
            "last_confirmed_direction": "BULLISH",
            "pending_direction": "BEARISH",
            "pending_count": 1,
            "last_bar_key": "202611210930",
        }
        restarted = update_ema_direction_confirmation(state, "BULLISH", "202611210931", 2)
        self.assertEqual(restarted["direction"], "BULLISH")
        self.assertEqual(restarted["pending_count"], 0)
        self.assertEqual(restarted["pending_direction"], "NEUTRAL")


if __name__ == "__main__":
    unittest.main()
