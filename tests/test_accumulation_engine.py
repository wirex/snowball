import unittest

from accumulation_engine import AccumulationEngine


class TestAccumulationEngine(unittest.TestCase):
    def _feed_baseline(self, detector, start=0, end=420, step=5):
        cumulative = 1000.0
        price = 50.0
        detector.update("SOXL", price, cumulative, float(start), "REGULAR")
        for stamp in range(start + step, end + 1, step):
            cumulative += 100.0
            detector.update("SOXL", price, cumulative, float(stamp), "REGULAR")
        return cumulative, price

    def test_ignores_unsupported_sessions_and_symbols(self):
        detector = AccumulationEngine()
        self.assertIsNone(detector.update("SOXL", 50, 1000, 10, "GAP"))
        self.assertIsNone(detector.update("AAPL", 200, 1000, 10, "REGULAR"))

    def test_detects_sustained_accumulation_without_a_large_price_rise(self):
        detector = AccumulationEngine()
        cumulative, price = self._feed_baseline(detector)

        event = None
        # Recent 3-minute volume is >2x baseline; upticks dominate while price
        # remains inside a narrow range, resembling absorption/accumulation.
        for stamp in range(425, 626, 5):
            price = 50.0 + ((stamp - 425) // 5) * 0.01
            cumulative += 550.0
            candidate = detector.update(
                "SOXL", price, cumulative, float(stamp), "REGULAR"
            )
            if candidate:
                event = candidate

        self.assertIsNotNone(event)
        self.assertEqual(event["event_type"], "ACCUMULATION_CANDIDATE")
        self.assertEqual(event["direction"], "BULLISH")
        self.assertTrue(event["observation_only"])
        self.assertGreaterEqual(event["relative_volume"], 1.8)
        self.assertLessEqual(abs(event["price_change_pct"]), 0.45)
        self.assertGreaterEqual(event["score"], 70)

    def test_detects_possible_absorption_when_directional_ticks_are_unknown(self):
        detector = AccumulationEngine()
        cumulative = 1000.0
        price = 50.0
        detector.update("SOXL", price, cumulative, 1.0, "REGULAR")
        for stamp in range(6, 421, 5):
            cumulative += 100.0
            detector.update("SOXL", price, cumulative, float(stamp), "REGULAR")

        event = None
        # High volume is absorbed without any observable quote-price change.
        for stamp in range(426, 626, 5):
            cumulative += 550.0
            candidate = detector.update(
                "SOXL", price, cumulative, float(stamp), "REGULAR"
            )
            if candidate:
                event = candidate

        self.assertIsNotNone(event)
        self.assertEqual(event["event_type"], "ABSORPTION_CANDIDATE")
        self.assertEqual(event["direction"], "NEUTRAL")
        self.assertIn("수급 방향 불명", event["label"])

    def test_session_change_restarts_warmup(self):
        detector = AccumulationEngine()
        cumulative, _ = self._feed_baseline(detector)
        self.assertIsNone(
            detector.update("SOXL", 50.01, cumulative + 100, 425.0, "AFTER")
        )
        self.assertEqual(detector._states["SOXL"]["session"], "AFTER")
        self.assertEqual(len(detector._states["SOXL"]["samples"]), 0)

    def test_cumulative_volume_reset_restarts_history(self):
        detector = AccumulationEngine()
        detector.update("SOXL", 50.0, 100000, 10.0, "DAY")
        self.assertIsNone(detector.update("SOXL", 50.0, 100, 15.0, "DAY"))
        self.assertEqual(detector._states["SOXL"]["last_cumulative_volume"], 100.0)
        self.assertEqual(len(detector._states["SOXL"]["samples"]), 0)

    def test_stale_and_too_frequent_snapshots_are_ignored(self):
        detector = AccumulationEngine()
        detector.update("SOXL", 50.0, 1000, 10.0, "DAY")
        self.assertIsNone(detector.update("SOXL", 50.01, 1050, 12.0, "DAY"))
        self.assertIsNone(detector.update("SOXL", 50.01, 1050, 10.0, "DAY"))
        self.assertEqual(detector._states["SOXL"]["last_ts"], 10.0)


if __name__ == "__main__":
    unittest.main()
