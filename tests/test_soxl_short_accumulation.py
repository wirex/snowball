import unittest

from soxl_accumulation_watcher import _sector_confirmation, _sox_index_confirmation


def make_bars(values):
    rows = []
    for index, close in enumerate(values):
        rows.append({
            "date": f"202601{index + 1:02d}",
            "open": close,
            "high": close * 1.005,
            "low": close * 0.995,
            "close": close,
            "volume": 1000,
        })
    return rows


class TestSOXSBearishConfirmation(unittest.TestCase):
    def test_soxx_bearish_target_requires_below_ema_falling_and_negative_three_day(self):
        rows = make_bars([200 - i for i in range(30)])
        result = _sector_confirmation(rows, target_direction="BEARISH")
        self.assertTrue(result["ready"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["direction"], "BEARISH")

    def test_soxx_bullish_target_does_not_accept_bearish_tape(self):
        rows = make_bars([200 - i for i in range(30)])
        result = _sector_confirmation(rows, target_direction="BULLISH")
        self.assertTrue(result["ready"])
        self.assertFalse(result["ok"])

    def test_phlx_sox_bearish_target_is_confirmed_from_falling_index(self):
        rows = make_bars([5000 - i * 20 for i in range(30)])
        result = _sox_index_confirmation(rows, target_direction="BEARISH")
        self.assertTrue(result["ready"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["target_direction"], "BEARISH")


if __name__ == "__main__":
    unittest.main()
