"""Tests for the shared pattern engine's SHADOW-only signal contract."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from common_pattern_engine import (
    ENGINE_ID,
    PROFILES,
    VERSION,
    _rapid_move,
    evaluate_common_pattern,
)


def make_bars(count=120, start=1_800_000_000, change_pct=0.04, initial=100.0):
    bars = []
    price = initial
    for index in range(count):
        open_price = price
        price = price * (1.0 + change_pct / 100.0)
        bars.append({
            "timestamp": float(start + index * 60),
            "open": open_price,
            "high": max(open_price, price) * 1.0004,
            "low": min(open_price, price) * 0.9996,
            "close": price,
            "volume": 1000.0 + index,
        })
    return bars


class CommonPatternEngineTests(unittest.TestCase):
    def test_version_profiles_and_engine_identity(self):
        self.assertEqual(VERSION, "12.19.04")
        self.assertEqual(ENGINE_ID, "COMMON_PATTERN_ENGINE_V1")
        self.assertEqual(
            PROFILES["KOR"]["rapid_thresholds"],
            ((1, 0.46), (2, 0.63), (3, 0.80)),
        )
        self.assertEqual(PROFILES["KOR"]["rapid_followthrough_pct"], 0.10)
        self.assertEqual(PROFILES["KOR"]["rapid_min_gap_sec"], 180.0)
        self.assertEqual(PROFILES["USA"]["rapid_thresholds"], ((1, 1.00), (2, 1.25), (3, 1.50)))
        self.assertNotEqual(
            PROFILES["KOR"]["pivot_reversal_pct"],
            PROFILES["USA"]["pivot_reversal_pct"],
        )
        self.assertNotEqual(
            PROFILES["KOR"]["pivot_change_pct"],
            PROFILES["USA"]["pivot_change_pct"],
        )

    def test_rising_structure_creates_bullish_official_direction(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 10, 31, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60))
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=now, kor_entry_start_minutes=630,
        )
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["event"])
        self.assertNotEqual(result["selected_pattern"], "RAPID_MOVE")
        self.assertFalse(result["shadow_only"])
        self.assertFalse(result["broker_order_submitted"])

    def test_rapid_move_has_priority_over_kor_structure(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 10, 31, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60))
        previous = bars[-1]["close"]
        stamp = bars[-1]["timestamp"] + 60.0
        bars.append({
            "timestamp": stamp,
            "open": previous,
            "high": previous * 1.0002,
            "low": previous * 0.985,
            "close": previous * 0.988,
            "volume": 10000.0,
        })
        impulse_close = bars[-1]["close"]
        bars.append({
            "timestamp": stamp + 60.0,
            "open": impulse_close,
            "high": impulse_close * 1.0002,
            "low": impulse_close * 0.998,
            "close": impulse_close * 0.9985,
            "volume": 10000.0,
        })
        prior_state = {
            "last_accepted_direction": "BULLISH",
            "last_signal_timestamp": stamp - 600.0,
        }
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=stamp + 120.0, state=prior_state,
            kor_entry_start_minutes=630,
        )
        self.assertEqual(result["selected_pattern"], "RAPID_MOVE")
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["event"])

    def test_usa_countertrend_rapid_move_does_not_override_structure(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 10, 31, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60), change_pct=-0.05)
        stamp = bars[-1]["timestamp"] + 60.0
        previous = bars[-1]["close"]
        bars.append({
            "timestamp": stamp,
            "open": previous,
            "high": previous * 1.012,
            "low": previous * 0.999,
            "close": previous * 1.011,
            "volume": 12000.0,
        })
        result = evaluate_common_pattern(
            "USA", bars, now_ts=stamp + 60.0,
            state={"last_accepted_direction": "BEARISH", "last_signal_timestamp": stamp - 600.0},
        )
        self.assertEqual(result["rapid_move"]["direction"], "BULLISH")
        self.assertEqual(result["selected_pattern"], "TREND_10M")
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["event"])

    def test_rapid_move_can_decide_before_structural_warmup(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 10, 31, tzinfo=kst).timestamp()
        bars = make_bars(count=5, start=int(now - 5 * 60), change_pct=0.0)
        previous = bars[-3]["close"]
        bars[-2].update({
            "open": previous,
            "high": previous * 1.0002,
            "low": previous * 0.984,
            "close": previous * 0.985,
        })
        impulse_close = bars[-2]["close"]
        bars[-1].update({
            "open": impulse_close,
            "high": impulse_close * 1.0002,
            "low": impulse_close * 0.998,
            "close": impulse_close * 0.9985,
        })
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=bars[-1]["timestamp"] + 60.0,
            kor_entry_start_minutes=630,
        )
        self.assertEqual(result["bar_count"], 5)
        self.assertEqual(result["selected_pattern"], "RAPID_MOVE")
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["event"])
        self.assertFalse(result["broker_order_submitted"])

    def test_kor_rapid_requires_next_completed_bar_followthrough(self):
        start = 1_800_000_000.0
        prices = [100.0, 100.0, 100.0, 99.50, 99.38]
        bars = [
            {
                "timestamp": start + index * 60.0,
                "open": price, "high": price * 1.0002,
                "low": price * 0.9998, "close": price,
                "volume": 1000.0,
            }
            for index, price in enumerate(prices)
        ]
        confirmed = _rapid_move(
            bars, bars[-1]["timestamp"] + 60.0, PROFILES["KOR"]
        )
        self.assertTrue(confirmed["confirmed"])
        self.assertEqual(confirmed["direction"], "BEARISH")
        self.assertAlmostEqual(confirmed["followthrough_pct"], -0.12, places=2)
        self.assertEqual(confirmed["impulse_bar_timestamp"], bars[-2]["timestamp"])
        self.assertEqual(
            confirmed["confirmation_bar_timestamp"], bars[-1]["timestamp"]
        )

        bars[-1]["close"] = 99.45
        bars[-1]["high"] = 99.46
        bars[-1]["low"] = 99.44
        pending = _rapid_move(
            bars, bars[-1]["timestamp"] + 60.0, PROFILES["KOR"]
        )
        self.assertFalse(pending["confirmed"])
        self.assertEqual(pending["direction"], "WAIT")
        self.assertIn("후속 확인", pending["reason"])

    def test_coordinator_holds_same_direction_and_requires_alternation(self):
        bars = make_bars()
        first = evaluate_common_pattern(
            "USA", bars, now_ts=bars[-1]["timestamp"] + 60.0
        )
        self.assertEqual(first["direction"], "BULLISH")
        self.assertTrue(first["event"])

        more = make_bars(
            count=1,
            start=int(bars[-1]["timestamp"] + 60.0),
            initial=bars[-1]["close"],
            change_pct=0.04,
        )
        continued = evaluate_common_pattern(
            "USA",
            bars + more,
            now_ts=more[-1]["timestamp"] + 60.0,
            state=first["state"],
        )
        self.assertEqual(continued["candidate_direction"], "BULLISH")
        self.assertEqual(continued["direction"], "BULLISH")
        self.assertFalse(continued["event"])
        self.assertEqual(continued["coordinator_status"], "SAME_10M_BAR_HOLD")


    def test_kor_same_direction_rebalances_at_second_scheduled_slot(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 11, 30, tzinfo=kst).timestamp()
        bars = make_bars(
            count=120, start=int(now - 120 * 60), change_pct=0.04,
        )
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=now,
            state={
                "last_accepted_direction": "BULLISH",
                "last_signal_timestamp": now - 3600,
                "direction_change_window_key": "20261217",
                "direction_change_slots_used": [1],
            },
            session_date="20261217",
        )
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertTrue(result["trade_cycle_event"])
        self.assertEqual(result["trade_cycle_kind"], "NORMAL_SLOT")
        self.assertEqual(result["trade_cycle_slot"], 2)
        self.assertEqual(result["coordinator_status"], "SCHEDULED_TRADE_CYCLE")
        self.assertEqual(result["direction_change_slots_used"], [1, 2])

    def test_kor_opening_slot_respects_configured_order_start(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 10, 20, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60), change_pct=0.04)
        before_open = evaluate_common_pattern(
            "KOR", bars, now_ts=now, kor_entry_start_minutes=630,
        )
        self.assertFalse(before_open["trade_cycle_event"])
        self.assertIsNone(before_open["direction_change_slot"])

        now = datetime(2026, 12, 17, 10, 30, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60), change_pct=0.04)
        at_open = evaluate_common_pattern(
            "KOR", bars, now_ts=now, kor_entry_start_minutes=630,
        )
        self.assertTrue(at_open["trade_cycle_event"])
        self.assertEqual(at_open["trade_cycle_slot"], 1)

    def test_kor_final_trade_slot_respects_configured_close_exclusive(self):
        kst = timezone(timedelta(hours=9))
        state = {
            "last_accepted_direction": "BULLISH",
            "last_signal_timestamp": 0.0,
            "direction_change_window_key": "20261217",
            "direction_change_slots_used": [1, 2],
        }
        before_close = datetime(2026, 12, 17, 15, 19, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(before_close - 120 * 60))
        allowed = evaluate_common_pattern(
            "KOR", bars, now_ts=before_close, state=state,
            session_date="20261217", kor_entry_start_minutes=630,
            kor_entry_end_minutes=920,
        )
        self.assertEqual(allowed["direction_change_slot"], 3)
        self.assertTrue(allowed["trade_cycle_event"])

        at_close = datetime(2026, 12, 17, 15, 20, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(at_close - 120 * 60))
        blocked = evaluate_common_pattern(
            "KOR", bars, now_ts=at_close, state=state,
            session_date="20261217", kor_entry_start_minutes=630,
            kor_entry_end_minutes=920,
        )
        self.assertIsNone(blocked["direction_change_slot"])
        self.assertFalse(blocked["trade_cycle_event"])

    def test_kor_confirmed_rapid_reversal_uses_one_extra_cycle(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 12, 0, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60), change_pct=0.04)
        previous = bars[-1]["close"]
        stamp = bars[-1]["timestamp"] + 60.0
        bars.append({
            "timestamp": stamp,
            "open": previous,
            "high": previous * 1.0002,
            "low": previous * 0.985,
            "close": previous * 0.988,
            "volume": 10000.0,
        })
        impulse_close = bars[-1]["close"]
        bars.append({
            "timestamp": stamp + 60.0,
            "open": impulse_close,
            "high": impulse_close * 1.0002,
            "low": impulse_close * 0.998,
            "close": impulse_close * 0.9985,
            "volume": 10000.0,
        })
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=stamp + 120.0,
            state={
                "last_accepted_direction": "BULLISH",
                "last_signal_timestamp": now - 3600,
                "direction_change_window_key": "20261217",
                "direction_change_slots_used": [1],
                "exception_flip_used": False,
            },
            session_date="20261217",
            regular_session=True,
            kor_entry_start_minutes=630,
        )
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["trade_cycle_event"])
        self.assertEqual(result["trade_cycle_kind"], "RAPID_EXTRA")
        self.assertTrue(result["exception_flip_used"])
        self.assertEqual(result["direction_change_slots_used"], [1])


    def test_kor_same_direction_rapid_move_is_independent_extra_cycle(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 12, 0, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60), change_pct=0.04)
        previous = bars[-1]["close"]
        stamp = bars[-1]["timestamp"] + 60.0
        bars.append({
            "timestamp": stamp,
            "open": previous,
            "high": previous * 1.016,
            "low": previous * 0.999,
            "close": previous * 1.015,
            "volume": 10000.0,
        })
        impulse_close = bars[-1]["close"]
        bars.append({
            "timestamp": stamp + 60.0,
            "open": impulse_close,
            "high": impulse_close * 1.002,
            "low": impulse_close * 0.999,
            "close": impulse_close * 1.0012,
            "volume": 10000.0,
        })
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=stamp + 120.0,
            state={
                "last_accepted_direction": "BULLISH",
                "last_signal_timestamp": now - 3600,
                "direction_change_window_key": "20261217",
                "direction_change_slots_used": [1],
                "exception_flip_used": False,
            },
            session_date="20261217",
            regular_session=True,
            kor_entry_start_minutes=630,
        )
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["trade_cycle_event"])
        self.assertEqual(result["trade_cycle_kind"], "RAPID_EXTRA")
        self.assertTrue(result["exception_flip_used"])
        self.assertEqual(result["direction_change_slots_used"], [1])


    def test_kor_rapid_extra_cycle_waits_for_180_second_gap(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 12, 0, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60), change_pct=0.04)
        previous = bars[-1]["close"]
        impulse_ts = bars[-1]["timestamp"] + 60.0
        bars.append({
            "timestamp": impulse_ts,
            "open": previous,
            "high": previous * 1.016,
            "low": previous * 0.999,
            "close": previous * 1.015,
            "volume": 10000.0,
        })
        impulse_close = bars[-1]["close"]
        confirm_ts = impulse_ts + 60.0
        bars.append({
            "timestamp": confirm_ts,
            "open": impulse_close,
            "high": impulse_close * 1.002,
            "low": impulse_close * 0.999,
            "close": impulse_close * 1.0012,
            "volume": 10000.0,
        })
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=confirm_ts + 60.0,
            state={
                "last_accepted_direction": "BULLISH",
                "last_signal_timestamp": confirm_ts - 120.0,
                "direction_change_window_key": "20261217",
                "direction_change_slots_used": [1, 2],
                "exception_flip_used": False,
            },
            session_date="20261217", regular_session=True,
            kor_entry_start_minutes=630, kor_entry_end_minutes=920,
        )
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertFalse(result["trade_cycle_event"])
        self.assertFalse(result["event"])
        self.assertEqual(result["coordinator_status"], "SAME_DIRECTION_HOLD")

    def test_kor_rapid_extra_cycle_is_blocked_outside_configured_order_window(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 10, 0, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60), change_pct=0.04)
        previous = bars[-1]["close"]
        impulse_ts = bars[-1]["timestamp"] + 60.0
        bars.append({
            "timestamp": impulse_ts,
            "open": previous,
            "high": previous * 1.0002,
            "low": previous * 0.985,
            "close": previous * 0.988,
            "volume": 10000.0,
        })
        impulse_close = bars[-1]["close"]
        confirm_ts = impulse_ts + 60.0
        bars.append({
            "timestamp": confirm_ts,
            "open": impulse_close,
            "high": impulse_close * 1.0002,
            "low": impulse_close * 0.998,
            "close": impulse_close * 0.9985,
            "volume": 10000.0,
        })
        result = evaluate_common_pattern(
            "KOR", bars, now_ts=confirm_ts + 60.0,
            state={
                "last_accepted_direction": "BULLISH",
                "last_signal_timestamp": now - 3600.0,
                "direction_change_window_key": "20261217",
                "direction_change_slots_used": [],
                "exception_flip_used": False,
            },
            session_date="20261217", regular_session=True,
            kor_entry_start_minutes=630, kor_entry_end_minutes=920,
        )
        self.assertEqual(result["candidate_direction"], "BEARISH")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertTrue(result["event"])
        self.assertFalse(result["trade_cycle_event"])
        self.assertEqual(
            result["coordinator_status"],
            "DIRECTION_REVERSAL_CONFIRMED_NO_TRADE_SLOT",
        )

    def test_kor_classic_and_30m_trend_can_overrule_opposing_pivot(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 10, 31, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60))
        with (
            patch("common_pattern_engine._rapid_move", return_value={
                "pattern_id": "RAPID_MOVE", "valid": True,
                "confirmed": False, "direction": "WAIT", "reason": "none",
            }),
            patch("common_pattern_engine._classic_pattern", return_value={
                "pattern_id": "CLASSIC_PATTERN", "priority": 80,
                "valid": True, "direction": "BULLISH",
                "reason": "쌍바닥 넥라인 종가 상향 돌파",
            }),
            patch("common_pattern_engine._pivot_structure", return_value={
                "pattern_id": "PIVOT_STRUCTURE", "priority": 70,
                "valid": True, "direction": "BEARISH", "trend_bias": "BEARISH",
                "reason": "100분 피봇 하락",
            }),
            patch("common_pattern_engine._trend_30m", return_value={
                "pattern_id": "TREND_30M", "priority": 50,
                "valid": True, "direction": "BULLISH", "slope_30m_pct": 0.12,
                "reason": "30분 추세 상승",
            }),
            patch("common_pattern_engine._countertrend_15m", return_value={
                "pattern_id": "COUNTERTREND_15M", "priority": 40,
                "valid": True, "direction": "BULLISH",
                "reason": "15분 단기 반등",
            }),
        ):
            result = evaluate_common_pattern("KOR", bars, now_ts=now)
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["selected_pattern"], "KOR_STRUCTURAL_CONSENSUS")
        self.assertEqual(result["patterns"][-1]["score"], 4)
        self.assertTrue(result["event"])

    def test_kor_conflicting_30m_and_pivot_without_classic_breakout_returns_wait(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 17, 10, 31, tzinfo=kst).timestamp()
        bars = make_bars(count=120, start=int(now - 120 * 60))
        with (
            patch("common_pattern_engine._rapid_move", return_value={
                "pattern_id": "RAPID_MOVE", "valid": True,
                "confirmed": False, "direction": "WAIT", "reason": "none",
            }),
            patch("common_pattern_engine._classic_pattern", return_value={
                "pattern_id": "CLASSIC_PATTERN", "priority": 80,
                "valid": True, "direction": "WAIT", "reason": "no breakout",
            }),
            patch("common_pattern_engine._pivot_structure", return_value={
                "pattern_id": "PIVOT_STRUCTURE", "priority": 70,
                "valid": True, "direction": "BEARISH", "trend_bias": "BEARISH",
                "reason": "100분 피봇 하락",
            }),
            patch("common_pattern_engine._trend_30m", return_value={
                "pattern_id": "TREND_30M", "priority": 50,
                "valid": True, "direction": "BULLISH", "slope_30m_pct": 0.12,
                "reason": "30분 추세 상승",
            }),
            patch("common_pattern_engine._countertrend_15m", return_value={
                "pattern_id": "COUNTERTREND_15M", "priority": 40,
                "valid": True, "direction": "BULLISH",
                "reason": "15분 단기 반등",
            }),
        ):
            result = evaluate_common_pattern("KOR", bars, now_ts=now)
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["selected_pattern"], "NO_TRADE")
        self.assertEqual(result["patterns"][-1]["score"], 1)
        self.assertFalse(result["event"])


    def test_kor_off_slot_reversal_updates_official_direction_but_waits_for_trade_slot(self):
        kst = timezone(timedelta(hours=9))

        def evaluate_at(now, state):
            bars = make_bars(count=120, start=int(now - 120 * 60))
            with (
                patch("common_pattern_engine._rapid_move", return_value={
                    "pattern_id": "RAPID_MOVE", "valid": True,
                    "confirmed": False, "direction": "WAIT", "reason": "none",
                }),
                patch("common_pattern_engine._classic_pattern", return_value={
                    "pattern_id": "CLASSIC_PATTERN", "priority": 80,
                    "valid": True, "direction": "BEARISH", "reason": "confirmed bearish pattern",
                }),
                patch("common_pattern_engine._pivot_structure", return_value={
                    "pattern_id": "PIVOT_STRUCTURE", "priority": 70,
                    "valid": True, "direction": "BEARISH", "trend_bias": "BEARISH",
                    "reason": "pivot bearish",
                }),
                patch("common_pattern_engine._trend_30m", return_value={
                    "pattern_id": "TREND_30M", "priority": 50,
                    "valid": True, "direction": "BEARISH", "reason": "trend bearish",
                }),
                patch("common_pattern_engine._countertrend_15m", return_value={
                    "pattern_id": "COUNTERTREND_15M", "priority": 40,
                    "valid": True, "direction": "BEARISH", "reason": "short bearish",
                }),
            ):
                return evaluate_common_pattern(
                    "KOR", bars, now_ts=now, state=state,
                    session_date="20261217", kor_entry_start_minutes=630,
                )

        now1 = datetime(2026, 12, 17, 10, 44, tzinfo=kst).timestamp()
        state = {
            "last_accepted_direction": "BULLISH",
            "last_signal_timestamp": now1 - 600,
            "last_candidate_key": "KOR:PREVIOUS:BULLISH:1",
            "direction_change_window_key": "20261217",
            "direction_change_slots_used": [1],
        }
        first = evaluate_at(now1, state)
        self.assertEqual(first["direction"], "BULLISH")
        self.assertEqual(first["candidate_direction"], "BEARISH")
        self.assertEqual(first["coordinator_status"], "DIRECTION_REVERSAL_CONFIRMATION_WAIT")
        self.assertEqual(first["pending_confirmation_count"], 1)
        self.assertFalse(first["trade_cycle_event"])

        now2 = datetime(2026, 12, 17, 10, 45, tzinfo=kst).timestamp()
        second = evaluate_at(now2, first["state"])
        self.assertEqual(second["direction"], "BEARISH")
        self.assertTrue(second["event"])
        self.assertEqual(second["coordinator_status"], "DIRECTION_REVERSAL_CONFIRMED_NO_TRADE_SLOT")
        self.assertFalse(second["trade_cycle_event"])
        self.assertEqual(second["direction_change_slots_used"], [1])

        now3 = datetime(2026, 12, 17, 11, 30, tzinfo=kst).timestamp()
        third = evaluate_at(now3, second["state"])
        self.assertEqual(third["direction"], "BEARISH")
        self.assertTrue(third["trade_cycle_event"])
        self.assertEqual(third["trade_cycle_kind"], "NORMAL_SLOT")
        self.assertEqual(third["trade_cycle_slot"], 2)
        self.assertEqual(third["direction_change_slots_used"], [1, 2])

    def test_stale_completed_bars_fail_closed_without_erasing_direction(self):
        bars = make_bars()
        state = {
            "last_accepted_direction": "BEARISH",
            "last_signal_timestamp": bars[-1]["timestamp"],
        }
        result = evaluate_common_pattern(
            "KOR", bars,
            now_ts=bars[-1]["timestamp"] + 60.0 + 181.0,
            state=state,
        )
        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertFalse(result["broker_order_submitted"])

    def test_unsupported_market_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_common_pattern("CRYPTO", make_bars())


if __name__ == "__main__":
    unittest.main()
