"""RAPID opposite-direction confirmation must precede a new ETF entry."""
from datetime import datetime, timezone
from unittest.mock import patch
import unittest
from zoneinfo import ZoneInfo

import market_regime_runtime as runtime


BASE_TS = 1_800_000_240.0


def _kst_at_bar(timestamp):
    return datetime.fromtimestamp(timestamp + 60.0, timezone.utc).astimezone(
        ZoneInfo("Asia/Seoul")
    )


def _rapid(category, direction, timestamp, close, move_pct=None):
    if category == "NORMAL":
        return {
            "ready": True, "confirmed": False, "category": "NORMAL",
            "direction": "WAIT", "timestamp": timestamp,
            "latest_completed_1m_timestamp": timestamp,
            "latest_completed_1m_close": close, "price": close,
            "source_key": str(int(timestamp)), "cycle_key": "2026-12-13", "session": "REGULAR",
            "change_1m_pct": 0.1, "change_2m_pct": 0.2, "change_3m_pct": 0.3,
        }
    return {
        "ready": True, "confirmed": True, "category": category,
        "direction": direction, "timestamp": timestamp,
        "latest_completed_1m_timestamp": timestamp,
        "latest_completed_1m_close": close, "price": close,
        "source_key": str(int(timestamp)), "cycle_key": "2026-12-13", "session": "REGULAR",
        "horizon_minutes": 1, "threshold_pct": 1.0,
        "move_pct": move_pct if move_pct is not None else (-1.1 if direction == "BEARISH" else 1.1),
        "change_1m_pct": -1.1 if direction == "BEARISH" else 1.1,
        "change_2m_pct": -1.2 if direction == "BEARISH" else 1.2,
        "change_3m_pct": -1.4 if direction == "BEARISH" else 1.4,
    }


class RapidReversalConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.state = {
            "usa_rapid_process_start_timestamp": 1234.0,
            "usa_rapid_cycle_key": "2026-12-13",
            "usa_rapid_move_active_direction": "BULLISH",
            "last_trade_direction": "BULLISH",
        }
        self.logs = []
        self.patches = [
            patch.object(runtime, "USA_RAPID_PROCESS_START_TS", 1234.0),
            patch.object(runtime, "USA_RAPID_REVERSAL_CONFIRM_MIN_PCT", 0.10),
            patch.dict(runtime.__dict__, {
                "_as_kst_datetime": lambda value=None: value,
                "_market_regime_local_clock": lambda mode, now: (now, "10:00", "20261213"),
                "_market_regime_market_state": lambda mode, date: self.state,
                "_market_regime_state_save": lambda: True,
                "log_to_file": lambda message: self.logs.append(str(message)),
            }),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def call_signal(self, rapid, allow=True):
        return runtime._market_regime_usa_rapid_move_strategy_signal(
            rapid, now_kst=_kst_at_bar(rapid.get("timestamp", BASE_TS)), allow_trade_signals=allow
        )

    def test_opposite_rapid_starts_sell_only_candidate_and_does_not_queue_buy(self):
        result = self.call_signal(_rapid("RAPID_DOWN", "BEARISH", BASE_TS, 49.0))

        contract = result["trade_signal"]
        self.assertEqual(contract["status"], "READY")
        self.assertEqual(contract["strategy_id"], runtime.USA_RAPID_MOVE_V1_ID)
        self.assertEqual(contract["entry"]["direction"], "")
        self.assertTrue(contract["exit_by_direction"]["BULLISH"]["triggered"])
        self.assertFalse(contract["exit_by_direction"]["BEARISH"]["triggered"])
        self.assertEqual(result["market_direction"], "WAIT")
        self.assertTrue(result["priority_hold"])
        self.assertTrue(result["reversal_candidate_pending"])
        self.assertEqual(self.state["usa_rapid_reversal_candidate"]["direction"], "BEARISH")
        self.assertNotIn("usa_rapid_pending_events", self.state)

    def test_next_completed_close_continuing_down_confirms_bearish_entry(self):
        first = self.call_signal(_rapid("RAPID_DOWN", "BEARISH", BASE_TS, 49.0))
        self.assertEqual(first["trade_signal"]["entry"]["direction"], "")
        second = self.call_signal(_rapid("NORMAL", "WAIT", BASE_TS + 60.0, 48.8))

        self.assertEqual(second["trade_signal"]["status"], "READY")
        self.assertEqual(second["trade_signal"]["entry"]["direction"], "BEARISH")
        self.assertTrue(second["observed_event"]["reversal_confirmed"])
        self.assertNotIn("usa_rapid_reversal_candidate", self.state)
        self.assertEqual(len(self.state["usa_rapid_pending_events"]), 1)
        self.assertEqual(self.state["usa_rapid_pending_events"][0]["direction"], "BEARISH")

    def test_tiny_follow_through_below_minimum_cancels_candidate(self):
        self.call_signal(_rapid("RAPID_DOWN", "BEARISH", BASE_TS, 49.0))
        result = self.call_signal(_rapid("NORMAL", "WAIT", BASE_TS + 60.0, 48.98))

        self.assertEqual(result["trade_signal"]["status"], "WAIT")
        self.assertNotIn("usa_rapid_reversal_candidate", self.state)
        self.assertNotIn("usa_rapid_pending_events", self.state)

    def test_next_completed_close_not_continuing_cancels_candidate_without_entry(self):
        self.call_signal(_rapid("RAPID_DOWN", "BEARISH", BASE_TS, 49.0))
        result = self.call_signal(_rapid("NORMAL", "WAIT", BASE_TS + 60.0, 49.1))

        self.assertEqual(result["trade_signal"]["status"], "WAIT")
        self.assertEqual(result["trade_signal"]["entry"]["direction"], "")
        self.assertNotIn("usa_rapid_reversal_candidate", self.state)
        self.assertNotIn("usa_rapid_pending_events", self.state)
        self.assertTrue(any("REVERSAL CANCELLED" in line for line in self.logs))

    def test_missing_next_minute_cancels_candidate(self):
        self.call_signal(_rapid("RAPID_DOWN", "BEARISH", BASE_TS, 49.0))
        result = self.call_signal(_rapid("NORMAL", "WAIT", BASE_TS + 120.0, 48.0))

        self.assertEqual(result["trade_signal"]["status"], "WAIT")
        self.assertNotIn("usa_rapid_reversal_candidate", self.state)
        self.assertNotIn("usa_rapid_pending_events", self.state)

    def test_auto1_off_candidate_is_never_promoted_after_auto1_turns_on(self):
        first = self.call_signal(_rapid("RAPID_DOWN", "BEARISH", BASE_TS, 49.0), allow=False)
        self.assertTrue(first["observation_only"])
        self.assertFalse(self.state["usa_rapid_reversal_candidate"]["trade_authorized"])

        second = self.call_signal(_rapid("NORMAL", "WAIT", BASE_TS + 60.0, 48.8), allow=True)
        self.assertEqual(second["trade_signal"]["status"], "WAIT")
        self.assertEqual(second["trade_signal"]["entry"]["direction"], "")
        self.assertNotIn("usa_rapid_pending_events", self.state)

    def test_auto1_turning_off_while_candidate_pending_downgrades_it_to_observation(self):
        self.call_signal(_rapid("RAPID_DOWN", "BEARISH", BASE_TS, 49.0), allow=True)
        second = self.call_signal(_rapid("NORMAL", "WAIT", BASE_TS + 60.0, 48.8), allow=False)

        self.assertTrue(second["observation_only"])
        self.assertEqual(second["trade_signal"]["status"], "WAIT")
        self.assertNotIn("usa_rapid_pending_events", self.state)

    def test_initial_rapid_shock_waits_for_follow_through_before_first_buy(self):
        self.state["usa_rapid_move_active_direction"] = ""
        self.state["last_trade_direction"] = "WAIT"
        first = self.call_signal(_rapid("RAPID_UP", "BULLISH", BASE_TS, 51.0))
        self.assertEqual(first["trade_signal"]["status"], "WAIT")
        self.assertEqual(first["trade_signal"]["entry"]["direction"], "")
        self.assertTrue(first["priority_hold"])
        second = self.call_signal(_rapid("NORMAL", "WAIT", BASE_TS + 60.0, 51.2))
        self.assertEqual(second["trade_signal"]["status"], "READY")
        self.assertEqual(second["trade_signal"]["entry"]["direction"], "BULLISH")
        self.assertTrue(second["observed_event"]["reversal_confirmed"])

    def test_initial_direction_does_not_create_a_pending_buy_before_confirmation(self):
        self.state["usa_rapid_move_active_direction"] = ""
        self.state["last_trade_direction"] = "WAIT"
        result = self.call_signal(_rapid("RAPID_UP", "BULLISH", BASE_TS, 51.0))

        self.assertEqual(result["trade_signal"]["status"], "WAIT")
        self.assertEqual(result["trade_signal"]["entry"]["direction"], "")
        self.assertIn("usa_rapid_reversal_candidate", self.state)
        self.assertNotIn("usa_rapid_pending_events", self.state)

    def test_unified_auto_clear_supports_only_str_and_discards_its_pending_events(self):
        self.state["usa_steady_trend_reversal_v1_state"] = {"initialized": True}
        self.state["usa_str_pending_events"] = [{"direction": "BEARISH"}]
        result = runtime._market_regime_usa_clear_strategy_pending("STR", now_kst=_kst_at_bar(BASE_TS))

        self.assertTrue(result)
        self.assertNotIn("usa_steady_trend_reversal_v1_state", self.state)
        self.assertNotIn("usa_str_pending_events", self.state)
        self.assertFalse(
            runtime._market_regime_usa_clear_strategy_pending("AUTO1", now_kst=_kst_at_bar(BASE_TS))
        )


if __name__ == "__main__":
    unittest.main()
