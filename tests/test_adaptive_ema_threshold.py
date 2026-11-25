import unittest

from ema_primary_bos_manager import (
    calculate_adaptive_ema_angle_threshold,
    calculate_atr_percentage_context,
)


class TestAdaptiveEMAThreshold(unittest.TestCase):
    def _bars(self, final_range=0.2, count=90):
        rows = []
        for index in range(count):
            width = final_range if index == count - 1 else 0.2
            rows.append({
                "high": 100.0 + width / 2,
                "low": 100.0 - width / 2,
                "close": 100.0,
            })
        return rows

    def test_baseline_volatility_uses_base_threshold(self):
        context = calculate_atr_percentage_context(self._bars(), period=14, baseline_bars=60)
        threshold = calculate_adaptive_ema_angle_threshold(
            context["atr_pct"], context["baseline_atr_pct"]
        )
        self.assertAlmostEqual(threshold, 2.5, places=2)

    def test_volatility_spike_raises_threshold(self):
        context = calculate_atr_percentage_context(
            self._bars(final_range=4.0), period=14, baseline_bars=60
        )
        threshold = calculate_adaptive_ema_angle_threshold(
            context["atr_pct"], context["baseline_atr_pct"]
        )
        self.assertGreater(threshold, 2.5)
        self.assertLessEqual(threshold, 4.5)

    def test_missing_atr_context_uses_base_threshold(self):
        self.assertEqual(calculate_adaptive_ema_angle_threshold(None, None), 2.5)

    def test_fixed_mode_uses_base_threshold(self):
        self.assertEqual(
            calculate_adaptive_ema_angle_threshold(0.8, 0.2, adaptive_enabled=False),
            2.5,
        )


if __name__ == "__main__":
    unittest.main()
