import unittest

from bos_direction_state import evaluate_bos_break_quality


def _bars(current_volume=1300.0, current_close=100.02):
    rows = []
    for _ in range(12):
        rows.append({
            "high": 100.02, "low": 99.98,
            "close": 100.00, "volume": 1000.0,
        })
    rows.append({
        "high": max(100.02, current_close),
        "low": 100.00, "close": current_close, "volume": current_volume,
    })
    return rows


class TestBOSBreakQuality(unittest.TestCase):
    def test_normal_break_requires_hold_confirmation(self):
        result = evaluate_bos_break_quality(_bars(1300.0, 100.02), "BULLISH", 100.0)
        self.assertTrue(result["qualified"])
        self.assertFalse(result["immediate"])
        self.assertTrue(result["hold_required"])
        self.assertEqual(result["status"], "QUALIFIED_PENDING_HOLD")

    def test_strong_break_can_confirm_immediately(self):
        result = evaluate_bos_break_quality(_bars(2500.0, 100.40), "BULLISH", 100.0)
        self.assertTrue(result["qualified"])
        self.assertTrue(result["immediate"])
        self.assertEqual(result["status"], "STRONG_IMMEDIATE")

    def test_low_relative_volume_rejects_candidate(self):
        result = evaluate_bos_break_quality(_bars(1000.0, 100.02), "BULLISH", 100.0)
        self.assertFalse(result["qualified"])
        self.assertEqual(result["status"], "REJECTED")
        self.assertIn("거래량 부족", result["reason"])

    def test_missing_volume_requires_stronger_break_and_hold(self):
        rows = _bars(None, 100.005)
        result = evaluate_bos_break_quality(rows, "BULLISH", 100.0)
        self.assertFalse(result["qualified"])
        rows[-1]["close"] = 100.02
        rows[-1]["high"] = 100.02
        result = evaluate_bos_break_quality(rows, "BULLISH", 100.0)
        self.assertTrue(result["qualified"])
        self.assertFalse(result["immediate"])
        self.assertFalse(result["volume_available"])
        self.assertTrue(result["hold_required"])


if __name__ == "__main__":
    unittest.main()
