import unittest

from smart_money_flow import SmartMoneyFlowDetector


class TestSmartMoneyFlowDetector(unittest.TestCase):
    def test_ignores_non_day_sessions(self):
        detector = SmartMoneyFlowDetector()
        self.assertIsNone(detector.update("SOXL", 30.0, 1000, 1.0, "REGULAR"))

    def test_first_snapshot_only_initializes_baseline(self):
        detector = SmartMoneyFlowDetector()
        self.assertIsNone(detector.update("SOXL", 30.0, 1000, 1.0, "DAY"))
        self.assertIsNone(detector.update("SOXL", 30.01, 1100, 3.0, "DAY"))

    def test_stale_snapshot_is_ignored(self):
        detector = SmartMoneyFlowDetector()
        detector.update("SOXL", 30.0, 1000, 1.0, "DAY")
        detector.update("SOXL", 30.1, 1050, 3.0, "DAY")
        self.assertIsNone(detector.update("SOXL", 30.2, 1100, 2.0, "DAY"))

    def test_cumulative_volume_rollover_resets_history(self):
        detector = SmartMoneyFlowDetector()
        detector.update("SOXL", 30.0, 100000, 1.0, "DAY")
        self.assertIsNone(detector.update("SOXL", 30.1, 500, 3.0, "DAY"))
        self.assertIsNone(detector.update("SOXL", 30.2, 600, 5.0, "DAY"))


if __name__ == "__main__":
    unittest.main()
