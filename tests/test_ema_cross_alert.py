import unittest

from ema_cross_alert import update_ema_cross_alert_state


class TestEmaCrossAlertState(unittest.TestCase):
    def setUp(self):
        self.state = {}

    def evaluate(
        self, bar_key, ema5, cross_direction="", ema10=100.0, ema20=100.0,
        cross_source=None,
    ):
        if cross_source is None:
            cross_source = "EMA520" if cross_direction else "NONE"
        return update_ema_cross_alert_state(
            self.state,
            bar_key=bar_key,
            cross_direction=cross_direction,
            cross_source=cross_source,
            ema5=ema5,
            ema10=ema10,
            ema20=ema20,
            min_gap_510_pct=0.03,
            min_gap_520_pct=0.05,
            confirm_bars=2,
            candidate_lookback_bars=10,
        )

    def test_no_fresh_cross_means_no_candidate_alert(self):
        first = self.evaluate("202611091800", 100.06)
        second = self.evaluate("202611091801", 100.06)

        self.assertEqual(first["direction"], "NEUTRAL")
        self.assertFalse(first["should_alert"])
        self.assertFalse(second["should_alert"])

    def test_bullish_alert_requires_two_completed_bars_after_cross(self):
        first = self.evaluate("202611091800", 100.06, cross_direction="BULLISH")
        second = self.evaluate("202611091801", 100.06)
        third = self.evaluate("202611091802", 100.06)

        self.assertEqual(first["direction"], "BULLISH")
        self.assertFalse(first["should_alert"])
        self.assertTrue(second["should_alert"])
        self.assertEqual(second["streak_count"], 2)
        self.assertFalse(third["should_alert"])

    def test_both_gap_thresholds_must_be_met(self):
        # EMA5/EMA10 clears 0.03%, but EMA5/EMA20 does not clear 0.05%.
        self.evaluate(
            "202611091800", 100.04, cross_direction="BULLISH",
            ema10=100.0, ema20=100.02,
        )
        second = self.evaluate(
            "202611091801", 100.04, ema10=100.0, ema20=100.02,
        )

        self.assertEqual(second["streak_count"], 0)
        self.assertFalse(second["should_alert"])

    def test_bearish_alert_requires_two_completed_bars_after_cross(self):
        first = self.evaluate("202611091800", 99.94, cross_direction="BEARISH")
        second = self.evaluate("202611091801", 99.94)

        self.assertEqual(first["direction"], "BEARISH")
        self.assertFalse(first["should_alert"])
        self.assertTrue(second["should_alert"])

    def test_failed_bar_resets_consecutive_confirmation(self):
        self.evaluate("202611091800", 100.06, cross_direction="BULLISH")
        neutral = self.evaluate("202611091801", 100.02)
        restart = self.evaluate("202611091802", 100.06)
        confirmed = self.evaluate("202611091803", 100.06)

        self.assertFalse(neutral["should_alert"])
        self.assertFalse(restart["should_alert"])
        self.assertTrue(confirmed["should_alert"])

    def test_duplicate_poll_of_same_completed_bar_is_idempotent(self):
        first = self.evaluate("202611091800", 100.06, cross_direction="BULLISH")
        duplicate = self.evaluate("202611091800", 100.06)
        second = self.evaluate("202611091801", 100.06)

        self.assertFalse(first["should_alert"])
        self.assertFalse(duplicate["should_alert"])
        self.assertEqual(duplicate["streak_count"], 1)
        self.assertTrue(second["should_alert"])

    def test_opposite_cross_starts_a_new_two_bar_candidate(self):
        self.evaluate("202611091800", 100.06, cross_direction="BULLISH")
        self.assertTrue(self.evaluate("202611091801", 100.06)["should_alert"])

        reverse_first = self.evaluate(
            "202611091802", 99.94, cross_direction="BEARISH",
        )
        reverse_second = self.evaluate("202611091803", 99.94)
        self.assertFalse(reverse_first["should_alert"])
        self.assertEqual(reverse_first["streak_count"], 1)
        self.assertTrue(reverse_second["should_alert"])
        self.assertEqual(reverse_second["direction"], "BEARISH")

    def test_secondary_ema510_cross_does_not_rearm_same_bearish_alert(self):
        first = self.evaluate(
            "202611101000", 99.94, cross_direction="BEARISH",
            cross_source="EMA520",
        )
        confirmed = self.evaluate("202611101001", 99.94)
        self.assertFalse(first["should_alert"])
        self.assertTrue(confirmed["should_alert"])

        # A secondary EMA5/EMA10 golden-cross does not replace the active
        # primary EMA5/EMA20 bearish candidate.
        secondary_bullish = self.evaluate(
            "202611101002", 100.06, cross_direction="BULLISH",
            cross_source="EMA510",
        )
        self.assertEqual(secondary_bullish["direction"], "BEARISH")
        self.assertFalse(secondary_bullish["should_alert"])

        # A later EMA5/EMA10 dead-cross is not a second primary dead-cross.
        secondary_bearish = self.evaluate(
            "202611101003", 99.94, cross_direction="BEARISH",
            cross_source="EMA510",
        )
        continued = self.evaluate("202611101004", 99.94)
        self.assertEqual(secondary_bearish["direction"], "BEARISH")
        self.assertFalse(secondary_bearish["should_alert"])
        self.assertFalse(continued["should_alert"])

    def test_candidate_expires_after_lookback(self):
        self.evaluate("202611091800", 100.02, cross_direction="BULLISH")
        for minute in range(1, 12):
            result = self.evaluate(f"2026110918{minute:02d}", 100.02)
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertFalse(result["should_alert"])


if __name__ == "__main__":
    unittest.main()
