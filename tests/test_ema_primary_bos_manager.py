import unittest

from ema_primary_bos_manager import resolve_ema_primary_bos_actions


class TestEmaPrimaryBosActions(unittest.TestCase):
    def test_ema_direction_change_has_priority_over_opposite_bos(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BEARISH", "CHOCH", True, True
        )
        self.assertEqual(result["ema_direction"], "BULLISH")
        self.assertTrue(result["ema_entry"])
        self.assertFalse(result["bos_add_entry"])
        self.assertFalse(result["choch_exit"])

    def test_same_direction_fresh_bos_requests_add_entry(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BULLISH", "BOS", True, False
        )
        self.assertFalse(result["ema_entry"])
        self.assertTrue(result["bos_add_entry"])
        self.assertFalse(result["choch_exit"])

    def test_opposite_fresh_choch_requests_exit_only(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BEARISH", "CHOCH", True, False
        )
        self.assertFalse(result["ema_entry"])
        self.assertFalse(result["bos_add_entry"])
        self.assertTrue(result["choch_exit"])

    def test_same_direction_choch_does_not_add_or_exit(self):
        result = resolve_ema_primary_bos_actions(
            "BEARISH", "BEARISH", "CHOCH", True, False
        )
        self.assertFalse(result["bos_add_entry"])
        self.assertFalse(result["choch_exit"])

    def test_opposite_bos_cannot_override_ema_or_trigger_exit(self):
        result = resolve_ema_primary_bos_actions(
            "BULLISH", "BEARISH", "BOS", True, False
        )
        self.assertEqual(result["ema_direction"], "BULLISH")
        self.assertFalse(result["bos_add_entry"])
        self.assertFalse(result["choch_exit"])

    def test_neutral_ema_never_creates_bos_action(self):
        result = resolve_ema_primary_bos_actions(
            "NEUTRAL", "BULLISH", "BOS", True, False
        )
        self.assertEqual(result["ema_direction"], "NEUTRAL")
        self.assertFalse(result["ema_entry"])
        self.assertFalse(result["bos_add_entry"])
        self.assertFalse(result["choch_exit"])


if __name__ == "__main__":
    unittest.main()
