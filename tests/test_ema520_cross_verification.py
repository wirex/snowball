import unittest

from ema_primary_bos_manager import update_ema520_cross_verification


class TestEMA520CrossVerification(unittest.TestCase):
    def setUp(self):
        self.state = {}

    def update(self, key, *, cross="", close=100.0, slope=0.02):
        return update_ema520_cross_verification(
            self.state,
            bar_key=key,
            new_bar=True,
            raw_cross_direction=cross,
            close_price=close,
            ema5_slope_pct=slope,
        )

    def test_bullish_cross_confirms_after_three_rising_completed_bars(self):
        started = self.update("202611191000", cross="BULLISH", close=100.00)
        self.assertEqual(started["status"], "WAITING")
        self.assertEqual(started["age_bars"], 0)

        self.update("202611191001", close=100.05, slope=0.02)
        self.update("202611191002", close=100.09, slope=0.02)
        confirmed = self.update("202611191003", close=100.13, slope=0.02)

        self.assertEqual(confirmed["event"], "CONFIRMED")
        self.assertEqual(confirmed["confirmed_direction"], "BULLISH")
        self.assertEqual(confirmed["price_trend"], "UP")

    def test_bearish_cross_is_symmetric(self):
        self.update("202611191000", cross="BEARISH", close=100.00, slope=-0.02)
        self.update("202611191001", close=99.95, slope=-0.02)
        self.update("202611191002", close=99.90, slope=-0.02)
        confirmed = self.update("202611191003", close=99.84, slope=-0.02)

        self.assertEqual(confirmed["event"], "CONFIRMED")
        self.assertEqual(confirmed["confirmed_direction"], "BEARISH")
        self.assertEqual(confirmed["price_trend"], "DOWN")

    def test_golden_cross_is_rejected_when_price_keeps_falling(self):
        self.update("202611191000", cross="BULLISH", close=100.00, slope=-0.02)
        self.update("202611191001", close=99.95, slope=-0.02)
        self.update("202611191002", close=99.90, slope=-0.02)
        rejected = self.update("202611191003", close=99.84, slope=-0.02)

        self.assertEqual(rejected["event"], "REJECTED_COUNTERTREND")
        self.assertEqual(rejected["status"], "REJECTED_COUNTERTREND")
        self.assertEqual(rejected["price_trend"], "DOWN")

    def test_mixed_first_three_bars_can_confirm_if_trend_turns_by_bar_five(self):
        self.update("202611191000", cross="BULLISH", close=100.00)
        self.update("202611191001", close=99.99, slope=-0.01)
        self.update("202611191002", close=100.01, slope=0.01)
        waiting = self.update("202611191003", close=100.00, slope=0.01)
        self.assertEqual(waiting["status"], "WAITING")

        self.update("202611191004", close=100.05, slope=0.02)
        confirmed = self.update("202611191005", close=100.10, slope=0.02)
        self.assertEqual(confirmed["event"], "CONFIRMED")
        self.assertEqual(confirmed["age_bars"], 5)

    def test_ambiguous_cross_expires_without_confirmation_after_five_bars(self):
        self.update("202611191000", cross="BULLISH", close=100.00, slope=0.0)
        for minute in range(1, 5):
            result = self.update(f"2026111910{minute:02d}", close=100.00, slope=0.0)
        self.assertEqual(result["event"], "UNCONFIRMED")
        self.assertEqual(result["status"], "UNCONFIRMED")

    def test_opposite_cross_replaces_pending_candidate(self):
        self.update("202611191000", cross="BULLISH", close=100.00)
        replaced = self.update(
            "202611191001", cross="BEARISH", close=99.95, slope=-0.02
        )
        self.assertEqual(replaced["event"], "RESTARTED")
        self.assertEqual(replaced["replaced_direction"], "BULLISH")
        self.assertEqual(replaced["candidate_direction"], "BEARISH")
        self.assertEqual(replaced["age_bars"], 0)

    def test_duplicate_completed_bar_does_not_increment_count(self):
        first = self.update("202611191000", cross="BULLISH", close=100.00)
        duplicate = update_ema520_cross_verification(
            self.state,
            bar_key="202611191000",
            new_bar=True,
            raw_cross_direction="",
            close_price=100.10,
            ema5_slope_pct=0.02,
        )
        self.assertEqual(first["age_bars"], 0)
        self.assertEqual(duplicate["age_bars"], 0)
        self.assertEqual(duplicate["status"], "WAITING")


if __name__ == "__main__":
    unittest.main()
