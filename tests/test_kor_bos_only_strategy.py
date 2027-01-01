"""KOR completed 3m BOS-only strategy regression tests."""
from datetime import datetime, timedelta, timezone
import unittest

from trading_strategy import (
    KOR_STRATEGY_ID,
    _kor_scheduled_cycle,
    evaluate_strategy,
)

KST = timezone(timedelta(hours=9))


def _kst_ts(hour, minute):
    return datetime(2027, 1, 4, hour, minute, tzinfo=KST).timestamp()


def _bars(direction="BULLISH", *, start_hour=9, start_minute=0):
    """Build 12 contiguous completed 3m buckets from valid 1m OHLC rows."""
    start = datetime(2027, 1, 4, start_hour, start_minute, tzinfo=KST)
    rows = []
    for bucket in range(12):
        for minute in range(3):
            stamp = (start + timedelta(minutes=bucket * 3 + minute)).timestamp()
            candle = {
                "timestamp": stamp,
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.0,
                "volume": 100.0,
            }
            if bucket == 11 and minute == 2:
                if direction == "BULLISH":
                    candle.update({"high": 103.0, "low": 100.0, "close": 102.0})
                elif direction == "BEARISH":
                    candle.update({"high": 100.0, "low": 97.0, "close": 98.0})
            rows.append(candle)
    now = (start + timedelta(minutes=39)).timestamp()
    return rows, now


class KorBosOnlyStrategyTests(unittest.TestCase):
    def test_kor_uses_completed_3m_bos_for_bullish_direction(self):
        bars, now = _bars("BULLISH")
        result = evaluate_strategy(
            "KOR", bars, [], {"now_ts": now, "regular_session": True,
                              "session_date": "20270104"}
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["selected_pattern"], KOR_STRATEGY_ID)
        self.assertEqual(result["symbol"], "069500")
        self.assertEqual(result["diagnostics"]["official_direction_confirmation"], "BOS_ONLY")
        self.assertEqual(result["diagnostics"]["bos_confirmation_direction"], "BULLISH")
        self.assertFalse(result["diagnostics"]["ema_can_block_official_direction"])
        self.assertFalse(result["diagnostics"]["ema_can_override_official_direction"])
        self.assertFalse(result["diagnostics"]["etf_can_block_official_direction"])
        self.assertFalse(result["diagnostics"]["etf_can_override_official_direction"])
        self.assertTrue(result["entry_allowed"])

    def test_kor_uses_completed_3m_bos_for_bearish_direction(self):
        bars, now = _bars("BEARISH")
        result = evaluate_strategy(
            "KOR", bars, [], {"now_ts": now, "regular_session": True,
                              "session_date": "20270104"}
        )
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["diagnostics"]["bos_confirmation_direction"], "BEARISH")
        self.assertEqual(result["symbol"], "069500")

    def test_opposite_ema_and_etf_diagnostics_do_not_block_bos(self):
        bars, now = _bars("BULLISH")
        result = evaluate_strategy(
            "KOR", bars, [],
            {
                "now_ts": now,
                "regular_session": True,
                "session_date": "20270104",
                "kor_etf_confirmation": {
                    "status": "READY", "direction": "BEARISH",
                    "score_direction": "BEARISH", "score": -30.0,
                    "confidence": 95.0, "change_direction": "BEARISH",
                    "delta": -4.0,
                },
            },
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["diagnostics"]["etf_confirmation_direction"], "BEARISH")
        self.assertTrue(result["diagnostics"]["etf_confirmation_bypassed"])

    def test_no_completed_bos_means_wait(self):
        bars, now = _bars("NONE")
        result = evaluate_strategy(
            "KOR", bars, [], {"now_ts": now, "regular_session": True,
                              "session_date": "20270104"}
        )
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["status"], "WAIT")
        self.assertFalse(result["entry_allowed"])

    def test_three_normal_slots_are_independent_and_daily_limited(self):
        state = {}
        common = {
            "latest_3m_timestamp": _kst_ts(9, 12),
            "session_date": "20270104", "regular_session": True,
            "opening_minute": 9 * 60, "closing_minute": 15 * 60 + 20,
        }
        first = _kor_scheduled_cycle(
            state, "BULLISH", now_ts=_kst_ts(9, 15), **common
        )
        self.assertTrue(first["trade_cycle_event"])
        self.assertEqual(first["trade_cycle_slot"], 1)
        self.assertEqual(first["trade_cycle_kind"], "NORMAL_SLOT")

        repeated = _kor_scheduled_cycle(
            first["state"], "BULLISH", now_ts=_kst_ts(9, 16),
            **{**common, "latest_3m_timestamp": _kst_ts(9, 15)},
        )
        self.assertFalse(repeated["trade_cycle_event"])

        second = _kor_scheduled_cycle(
            repeated["state"], "BULLISH", now_ts=_kst_ts(11, 31),
            **{**common, "latest_3m_timestamp": _kst_ts(11, 27)},
        )
        self.assertTrue(second["trade_cycle_event"])
        self.assertEqual(second["trade_cycle_slot"], 2)

        third = _kor_scheduled_cycle(
            second["state"], "BULLISH", now_ts=_kst_ts(14, 31),
            **{**common, "latest_3m_timestamp": _kst_ts(14, 27)},
        )
        self.assertTrue(third["trade_cycle_event"])
        self.assertEqual(third["trade_cycle_slot"], 3)
        self.assertEqual(third["daily_direction_change_count"], 3)

    def test_confirmed_rapid_extra_must_match_bos_direction(self):
        state = {
            "last_accepted_direction": "BULLISH",
            "last_signal_pattern": KOR_STRATEGY_ID,
            "direction_change_window_key": "20270104",
            "direction_change_slots_used": [1, 2, 3],
            "direction_change_count": 3,
        }
        common = {
            "direction": "BULLISH", "latest_3m_timestamp": 4000.0,
            "session_date": "20270104", "regular_session": True,
            "opening_minute": 9 * 60, "closing_minute": 15 * 60 + 20,
        }
        opposite = _kor_scheduled_cycle(
            state, "BULLISH", now_ts=_kst_ts(11, 32),
            rapid_raw={
                "entry_confirmed": True, "direction": "BEARISH",
                "event": {"direction": "BEARISH", "signal_key": "rapid-opposite"},
            },
            **common,
        )
        self.assertFalse(opposite["trade_cycle_event"])

        aligned = _kor_scheduled_cycle(
            state, "BULLISH", now_ts=_kst_ts(11, 32),
            rapid_raw={
                "entry_confirmed": True, "direction": "BULLISH",
                "event": {"direction": "BULLISH", "signal_key": "rapid-aligned"},
            },
            **common,
        )
        self.assertTrue(aligned["trade_cycle_event"])
        self.assertEqual(aligned["trade_cycle_kind"], "RAPID_EXTRA")
        self.assertTrue(aligned["state"]["exception_flip_used"])

    def test_rapid_extra_is_limited_to_one_per_day(self):
        state = {
            "last_accepted_direction": "BULLISH",
            "last_signal_pattern": KOR_STRATEGY_ID,
            "direction_change_window_key": "20270104",
            "direction_change_slots_used": [1, 2, 3],
            "exception_flip_used": True,
        }
        result = _kor_scheduled_cycle(
            state, "BULLISH", latest_3m_timestamp=_kst_ts(11, 30),
            now_ts=_kst_ts(11, 32), session_date="20270104",
            regular_session=True, opening_minute=9 * 60,
            closing_minute=15 * 60 + 20,
            rapid_raw={
                "entry_confirmed": True, "direction": "BULLISH",
                "event": {"direction": "BULLISH", "signal_key": "rapid-second"},
            },
        )
        self.assertFalse(result["trade_cycle_event"])


if __name__ == "__main__":
    unittest.main()
