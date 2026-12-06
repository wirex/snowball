import unittest

from kor_flash_crash_guard import evaluate_kor_flash_crash


def make_bars(closes, *, start_ts=1_800_000_000, volume=1000):
    rows = []
    for index, close in enumerate(closes):
        rows.append({
            "timestamp": start_ts + index * 60,
            "open": close,
            "high": close + 0.05,
            "low": close - 0.05,
            "close": close,
            "volume": volume,
        })
    return rows


class KorFlashCrashGuardTests(unittest.TestCase):
    def test_flat_market_does_not_confirm_crash(self):
        result = evaluate_kor_flash_crash(make_bars([100.0] * 30))
        self.assertTrue(result["ready"])
        self.assertFalse(result["warning"])
        self.assertFalse(result["confirmed"])

    def test_fast_lower_low_below_ema_confirms_before_two_sample_direction_flip(self):
        closes = [100.0] * 24 + [99.95, 99.80, 99.55, 99.20, 98.95, 98.70]
        result = evaluate_kor_flash_crash(make_bars(closes))
        self.assertTrue(result["ready"])
        self.assertTrue(result["confirmed"])
        self.assertTrue(result["lower_low"])
        self.assertTrue(result["below_ema5"])
        self.assertLess(result["change_3m_pct"], -0.55)

    def test_extreme_short_horizon_shock_uses_emergency_path(self):
        closes = [100.0] * 25 + [99.8, 99.6, 98.8, 98.5, 98.4]
        result = evaluate_kor_flash_crash(make_bars(closes))
        self.assertTrue(result["confirmed"])
        self.assertTrue(result["emergency"])

    def test_usa_profile_detects_semiconductor_selloff_earlier_than_kor_profile(self):
        closes = [100.0] * 24 + [
            99.95, 99.85, 99.70, 99.55, 99.30, 99.20,
        ]
        bars = make_bars(closes)
        usa = evaluate_kor_flash_crash(bars, profile="USA")
        kor = evaluate_kor_flash_crash(bars, profile="KOR")

        self.assertTrue(usa["ready"])
        self.assertTrue(usa["confirmed"])
        self.assertEqual(usa["profile"], "USA")
        self.assertFalse(kor["confirmed"])

    def test_usa_profile_confirms_upside_shock_for_inverse_etf_exit(self):
        closes = [100.0] * 24 + [
            100.05, 100.15, 100.30, 100.55, 100.80, 100.95,
        ]
        result = evaluate_kor_flash_crash(make_bars(closes), profile="USA")
        self.assertTrue(result["ready"])
        self.assertTrue(result["confirmed_up"])
        self.assertFalse(result["confirmed_down"])
        self.assertEqual(result["direction"], "UP")
        self.assertGreater(result["runup_15m_pct"], 0.0)

    def test_kor_profile_confirms_upside_shock_for_kodex_inverse_exit(self):
        closes = [100.0] * 24 + [
            100.05, 100.15, 100.35, 100.65, 100.95, 101.10,
        ]
        result = evaluate_kor_flash_crash(make_bars(closes), profile="KOR")
        self.assertTrue(result["ready"])
        self.assertTrue(result["confirmed_up"])
        self.assertFalse(result["confirmed_down"])
        self.assertEqual(result["direction"], "UP")

    def test_recent_minute_gap_blocks_fast_crash_confirmation(self):
        bars = make_bars([100.0] * 24 + [99.9, 99.8, 99.5, 99.2, 99.0, 98.7])
        bars[-2]["timestamp"] += 180
        result = evaluate_kor_flash_crash(bars)
        self.assertFalse(result["ready"])
        self.assertFalse(result["confirmed"])

    def test_recovery_requires_three_closes_above_fast_ema_and_positive_momentum(self):
        closes = [100.0] * 22 + [99.8, 99.5, 99.2, 99.0, 99.1, 99.4, 99.8, 100.2]
        result = evaluate_kor_flash_crash(make_bars(closes))
        self.assertTrue(result["ready"])
        self.assertTrue(result["recovered"])


if __name__ == "__main__":
    unittest.main()
