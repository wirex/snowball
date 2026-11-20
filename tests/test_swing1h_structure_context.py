import unittest
from datetime import datetime, timedelta

from ema_primary_bos_manager import (
    build_ema_telegram_evidence,
    evaluate_one_hour_structure_context,
)


def _make_5m_bars(hourly_ranges, *, missing_slots=None):
    missing_slots = set(missing_slots or ())
    rows = []
    start = datetime(2026, 11, 19, 9, 0)
    for hour_index, (high, low) in enumerate(hourly_ranges):
        hour_start = start + timedelta(hours=hour_index)
        for minute in range(0, 60, 5):
            if (hour_index, minute) in missing_slots:
                continue
            stamp = hour_start + timedelta(minutes=minute)
            rows.append({
                "bar_key": stamp.strftime("%Y%m%d%H%M"),
                "open": (high + low) / 2,
                "high": high,
                "low": low,
                "close": (high + low) / 2,
            })
    return rows


class TestOneHourStructureContext(unittest.TestCase):
    def test_three_consecutive_higher_high_higher_low_hours_are_bullish(self):
        bars = _make_5m_bars([
            (110, 100),
            (112, 102),
            (114, 104),
            (116, 106),
            (118, 108),
        ])
        result = evaluate_one_hour_structure_context(bars)
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["status"], "CONFIRMED")
        self.assertEqual(result["sequence"], "HH/HL 3연속")
        self.assertEqual(result["bars_used"], 4)
        self.assertEqual(result["last_bar_key"], "202611191300")

    def test_three_consecutive_lower_high_lower_low_hours_are_bearish(self):
        bars = _make_5m_bars([
            (120, 110),
            (118, 108),
            (116, 106),
            (114, 104),
        ])
        result = evaluate_one_hour_structure_context(bars)
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["status"], "CONFIRMED")
        self.assertEqual(result["sequence"], "LH/LL 3연속")

    def test_mixed_hourly_structure_is_neutral(self):
        bars = _make_5m_bars([
            (110, 100),
            (112, 102),
            (114, 101),
            (113, 99),
        ])
        result = evaluate_one_hour_structure_context(bars)
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["status"], "MIXED")

    def test_incomplete_hour_is_not_used(self):
        bars = _make_5m_bars(
            [(110, 100), (112, 102), (114, 104), (116, 106)],
            missing_slots={(3, 55)},
        )
        result = evaluate_one_hour_structure_context(bars)
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["status"], "INSUFFICIENT")
        self.assertEqual(result["completed_hour_bars"], 3)

    def test_hourly_context_requires_contiguous_hours(self):
        bars = _make_5m_bars([(110, 100), (112, 102), (114, 104)])
        extra = _make_5m_bars([(116, 106)])
        for item in extra:
            stamp = datetime.strptime(item["bar_key"], "%Y%m%d%H%M") + timedelta(hours=4)
            item["bar_key"] = stamp.strftime("%Y%m%d%H%M")
        result = evaluate_one_hour_structure_context(bars + extra)
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["status"], "INSUFFICIENT")
        self.assertEqual(result["completed_hour_bars"], 1)


    def test_old_hourly_context_is_rejected_after_a_multi_hour_data_gap(self):
        bars = _make_5m_bars([
            (110, 100),
            (112, 102),
            (114, 104),
            (116, 106),
        ])
        # Only a partial 14:00 hour is available after the missing 13:00 hour.
        resumed = _make_5m_bars(
            [(118, 108)],
            missing_slots={(0, 30), (0, 35), (0, 40), (0, 45), (0, 50), (0, 55)},
        )
        for item in resumed:
            # Resume at 14:00 after the last complete 12:00 hour; 13:00 is missing.
            stamp = datetime.strptime(item["bar_key"], "%Y%m%d%H%M") + timedelta(hours=5)
            item["bar_key"] = stamp.strftime("%Y%m%d%H%M")
        result = evaluate_one_hour_structure_context(bars + resumed)
        self.assertEqual(result["direction"], "NEUTRAL")
        self.assertEqual(result["status"], "INSUFFICIENT")
        self.assertEqual(result["completed_hour_bars"], 0)

    def test_bos_alert_shows_hourly_countertrend_as_context_not_a_veto(self):
        result = {
            "FINAL_DIRECTION_EVENT_APPLIED_SOURCE": "SWING30_STRUCTURE_30",
            "SWING30_BOS_EVENT": "BULLISH_BOS",
            "SWING30_BOS_SETUP_PIVOT_TYPE": "HIGHER_LOW",
            "SWING30_BOS_SETUP_PIVOT_PRICE": 101.0,
            "SWING30_BOS_PRIOR_PIVOT_PRICE": 100.0,
            "SWING30_BOS_BREAK_LEVEL": 105.0,
            "SWING30_BOS_PREVIOUS_CLOSE": 104.0,
            "SWING30_BOS_CURRENT_CLOSE": 105.1,
            "SWING30_BAR_INTERVAL_MINUTES": 5,
            "SWING30_PIVOT_WIDTH": 2,
            "SWING30_TOLERANCE_PCT": 0.10,
            "SWING30_BOS_BUFFER_PCT": 0.03,
            "SWING1H_CONTEXT_DIRECTION": "BEARISH",
            "SWING1H_CONTEXT_STATUS": "CONFIRMED",
            "SWING1H_CONTEXT_SEQUENCE": "LH/LL 3연속",
            "SWING1H_CONTEXT_COMPLETED_BARS": 5,
            "PRIMARY_TREND_DIRECTION": "BULLISH",
            "EMA20_TREND_DIRECTION": "BULLISH",
        }
        message = "\n".join(build_ema_telegram_evidence(result, "BULLISH"))
        self.assertIn("1시간봉=하락", message)
        self.assertIn("5분 BOS와 반대 방향(역추세 주의)", message)
        self.assertIn("BOS 확정·방향·주문을 차단하거나 변경하지 않음", message)


if __name__ == "__main__":
    unittest.main()
