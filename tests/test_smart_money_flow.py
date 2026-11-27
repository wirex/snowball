import unittest

from smart_money_flow import SmartMoneyFlowDetector, format_flow_watch_header


class TestFlowWatchHeaderLights(unittest.TestCase):
    def test_first_light_is_current_trend_and_second_is_flow_event(self):
        cases = (
            ("BULLISH", "BULLISH", "🟢 🟢 [FLOW WATCH] USA — SOXL"),
            ("BULLISH", "BEARISH", "🟢 🔴 [FLOW WATCH] USA — SOXL"),
            ("BEARISH", "BULLISH", "🔴 🟢 [FLOW WATCH] USA — SOXL"),
            ("BEARISH", "BEARISH", "🔴 🔴 [FLOW WATCH] USA — SOXL"),
        )
        for current, event, expected in cases:
            with self.subTest(current=current, event=event):
                self.assertEqual(
                    format_flow_watch_header(current, event, "SOXL"), expected
                )

    def test_neutral_and_unknown_directions_are_not_miscolored(self):
        self.assertEqual(
            format_flow_watch_header("NEUTRAL", "NEUTRAL", "SOXS"),
            "🟡 🟡 [FLOW WATCH] USA — SOXS",
        )
        self.assertEqual(
            format_flow_watch_header(None, "BULLISH", "SOXL"),
            "⚪ 🟢 [FLOW WATCH] USA — SOXL",
        )


class TestSmartMoneyFlowDetector(unittest.TestCase):
    def test_ignores_non_regular_sessions(self):
        detector = SmartMoneyFlowDetector()
        for session in ("DAY", "PREMARKET", "AFTER", "GAP", "CLOSED"):
            with self.subTest(session=session):
                self.assertIsNone(detector.update("SOXL", 30.0, 1000, 1.0, session))

    def test_regular_session_first_snapshot_initializes_baseline(self):
        detector = SmartMoneyFlowDetector()
        self.assertIsNone(detector.update("SOXL", 30.0, 1000, 1.0, "REGULAR"))
        self.assertIn("SOXL", detector._states)

    def test_first_snapshot_only_initializes_baseline(self):
        detector = SmartMoneyFlowDetector()
        self.assertIsNone(detector.update("SOXL", 30.0, 1000, 1.0, "REGULAR"))
        self.assertIsNone(detector.update("SOXL", 30.01, 1100, 3.0, "REGULAR"))

    def test_stale_snapshot_is_ignored(self):
        detector = SmartMoneyFlowDetector()
        detector.update("SOXL", 30.0, 1000, 1.0, "REGULAR")
        detector.update("SOXL", 30.1, 1050, 3.0, "REGULAR")
        self.assertIsNone(detector.update("SOXL", 30.2, 1100, 2.0, "REGULAR"))

    def test_detects_sustained_bullish_volume_and_price_ticks(self):
        detector = SmartMoneyFlowDetector()
        detector.MIN_WARMUP_SEC = 0
        detector.MIN_WINDOW_VOLUME = 1
        detector.MIN_RELATIVE_VOLUME = 2.0
        cumulative = 1000.0

        detector.update("SOXL", 100.0, cumulative, 0.0, "REGULAR")
        for stamp in range(5, 181, 5):
            cumulative += 10.0
            detector.update("SOXL", 100.0, cumulative, float(stamp), "REGULAR")

        event = None
        price = 100.0
        for stamp in range(182, 216, 2):
            price += 0.01
            cumulative += 25.0
            candidate = detector.update("SOXL", price, cumulative, float(stamp), "REGULAR")
            if candidate:
                event = candidate

        self.assertIsNotNone(event)
        self.assertEqual(event["event_type"], "BUY_PRESSURE")
        self.assertEqual(event["direction"], "BULLISH")
        self.assertEqual(event["session"], "REGULAR")
        self.assertTrue(event["observation_only"])
        self.assertGreaterEqual(event["relative_volume"], 2.0)

    def test_cumulative_volume_rollover_resets_history(self):
        detector = SmartMoneyFlowDetector()
        detector.update("SOXL", 30.0, 100000, 1.0, "REGULAR")
        self.assertIsNone(detector.update("SOXL", 30.1, 500, 3.0, "REGULAR"))
        self.assertIsNone(detector.update("SOXL", 30.2, 600, 5.0, "REGULAR"))


if __name__ == "__main__":
    unittest.main()
