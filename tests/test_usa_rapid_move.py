import unittest
from unittest.mock import patch

from usa_rapid_move import evaluate_usa_rapid_move
from market_regime_runtime import (
    _market_regime_usa_rapid_move_pending_in_flight,
    _market_regime_usa_rapid_move_priority,
)


def make_bars(closes, *, start_ts=1_800_000_000):
    return [
        {
            "timestamp": start_ts + index * 60,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1000,
        }
        for index, close in enumerate(closes)
    ]


class UsaRapidMoveTests(unittest.TestCase):
    def test_flat_market_is_normal(self):
        result = evaluate_usa_rapid_move(make_bars([100.0] * 10))
        self.assertTrue(result["ready"])
        self.assertEqual(result["category"], "NORMAL")
        self.assertFalse(result["confirmed"])

    def test_one_minute_down_threshold_is_one_percent(self):
        result = evaluate_usa_rapid_move(make_bars([100.0] * 24 + [99.0]))
        self.assertEqual(result["category"], "RAPID_DOWN")
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["horizon_minutes"], 1)
        self.assertEqual(result["threshold_pct"], 1.00)

    def test_one_minute_up_threshold_is_one_percent(self):
        result = evaluate_usa_rapid_move(make_bars([100.0] * 24 + [101.0]))
        self.assertEqual(result["category"], "RAPID_UP")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["horizon_minutes"], 1)
        self.assertEqual(result["threshold_pct"], 1.00)

    def test_two_minute_down_threshold_is_one_point_two_five_percent(self):
        closes = [100.0] * 24 + [100.0, 99.5, 98.75]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "RAPID_DOWN")
        self.assertEqual(result["horizon_minutes"], 2)
        self.assertEqual(result["threshold_pct"], 1.25)
        self.assertAlmostEqual(result["change_2m_pct"], -1.25, places=4)

    def test_two_minute_up_threshold_is_one_point_two_five_percent(self):
        closes = [100.0] * 24 + [100.0, 100.5, 101.25]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "RAPID_UP")
        self.assertEqual(result["horizon_minutes"], 2)
        self.assertEqual(result["threshold_pct"], 1.25)
        self.assertAlmostEqual(result["change_2m_pct"], 1.25, places=4)

    def test_three_minute_down_threshold_is_one_point_five_percent(self):
        closes = [100.0] * 24 + [100.0, 99.5, 99.0, 98.5]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "RAPID_DOWN")
        self.assertEqual(result["horizon_minutes"], 3)
        self.assertEqual(result["threshold_pct"], 1.50)
        self.assertAlmostEqual(result["change_3m_pct"], -1.50, places=4)

    def test_three_minute_up_threshold_is_one_point_five_percent(self):
        closes = [100.0] * 24 + [100.0, 100.5, 101.0, 101.5]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "RAPID_UP")
        self.assertEqual(result["horizon_minutes"], 3)
        self.assertEqual(result["threshold_pct"], 1.50)
        self.assertAlmostEqual(result["change_3m_pct"], 1.50, places=4)

    def test_five_minute_move_alone_does_not_trigger(self):
        closes = [100.0] * 24 + [100.0, 99.8, 99.6, 99.4, 99.2, 98.4]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "NORMAL")
        self.assertFalse(result["confirmed"])
        self.assertIsNone(result["horizon_minutes"])

    def test_missing_or_repeated_minute_blocks_classification(self):
        bars = make_bars([100.0] * 24 + [100.0, 99.7, 99.3, 98.5])
        bars[-2]["timestamp"] += 180
        result = evaluate_usa_rapid_move(bars)
        self.assertFalse(result["ready"])
        self.assertEqual(result["category"], "DATA_WAIT")

    def test_stale_completed_bars_block_classification(self):
        bars = make_bars([100.0] * 24 + [100.0, 99.7, 99.3, 98.5])
        now_ts = bars[-1]["timestamp"] + 241
        result = evaluate_usa_rapid_move(bars, now_ts=now_ts)
        self.assertFalse(result["ready"])
        self.assertEqual(result["category"], "DATA_WAIT")

    def test_simultaneous_opposite_shocks_wait_for_direction(self):
        closes = [100.0] * 24 + [100.0, 98.0, 97.0, 98.1]
        result = evaluate_usa_rapid_move(make_bars(closes))
        self.assertEqual(result["category"], "MIXED")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["confirmed"])

    def test_priority_router_runs_rapid_move_before_str_and_only_runs_str_on_normal(self):
        self.assertEqual(
            _market_regime_usa_rapid_move_priority({
                "ready": True, "category": "RAPID_UP", "direction": "BULLISH",
            }),
            "RAPID_MOVE",
        )
        self.assertEqual(
            _market_regime_usa_rapid_move_priority({
                "ready": True, "category": "RAPID_DOWN", "direction": "BEARISH",
            }),
            "RAPID_MOVE",
        )
        self.assertEqual(
            _market_regime_usa_rapid_move_priority({
                "ready": True, "category": "NORMAL",
            }),
            "STR",
        )
        self.assertEqual(
            _market_regime_usa_rapid_move_priority({
                "ready": True, "category": "MIXED",
            }),
            "MIXED_WAIT",
        )
        self.assertEqual(
            _market_regime_usa_rapid_move_priority({
                "ready": False, "category": "DATA_WAIT",
            }),
            "DATA_WAIT",
        )

    def test_pending_rapid_move_stays_ahead_of_str_on_normal_bars(self):
        self.assertEqual(
            _market_regime_usa_rapid_move_priority(
                {"ready": True, "category": "NORMAL"},
                pending_event={"direction": "BEARISH", "signal_key": "pending"},
            ),
            "RAPID_MOVE_PENDING",
        )

    def test_pending_rapid_event_expires_when_no_broker_transition_started(self):
        pending = {"direction": "BEARISH", "signal_key": "rapid"}
        with patch(
            "market_regime_runtime._decision_engine_trade_state_load",
            return_value={"positions": {}, "pending_orders": {}},
            create=True,
        ), patch(
            "market_regime_runtime._market_regime_position_direction",
            return_value="",
            create=True,
        ):
            self.assertFalse(
                _market_regime_usa_rapid_move_pending_in_flight(pending, {})
            )

    def test_pending_rapid_event_is_preserved_during_broker_transition(self):
        pending = {"direction": "BEARISH", "signal_key": "rapid"}
        cases = (
            {"positions": {}, "pending_orders": {"USA": {"status": "SELL_PENDING"}}},
            {"positions": {"USA": {"exit_requested": True}}, "pending_orders": {}},
        )
        for state in cases:
            with self.subTest(state=state):
                with patch(
                    "market_regime_runtime._decision_engine_trade_state_load",
                    return_value=state,
                    create=True,
                ):
                    self.assertTrue(
                        _market_regime_usa_rapid_move_pending_in_flight(pending, {})
                    )

    def test_pending_rapid_event_is_preserved_when_reconciliation_state_is_unavailable(self):
        pending = {"direction": "BULLISH", "signal_key": "rapid"}
        with patch(
            "market_regime_runtime._decision_engine_trade_state_load",
            return_value={"state_load_error": True},
            create=True,
        ):
            self.assertTrue(
                _market_regime_usa_rapid_move_pending_in_flight(pending, {})
            )

if __name__ == "__main__":
    unittest.main()
