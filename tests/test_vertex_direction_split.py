"""Tests for independent BULLISH/BEARISH Vertex engines and their coordinator."""
import unittest
from unittest.mock import patch

import vertex_bullish_engine as bullish_engine
import vertex_bearish_engine as bearish_engine
from vertex_direction_coordinator import (
    coordinate_direction_signals,
    default_coordinator_state,
)


def pivot(timestamp, price, index=0):
    return {"timestamp": float(timestamp), "price": float(price), "index": index}


def event(direction, key, timestamp):
    return {
        "direction": direction,
        "signal_key": key,
        "timestamp": float(timestamp),
        "reason": key,
        "event_type": "CONFIRMED_PIVOT",
    }


class IndependentVertexEngineTests(unittest.TestCase):
    def test_bullish_engine_emits_only_bullish_from_higher_inverse_pivot_high(self):
        previous = pivot(100, 100.0)
        latest = pivot(200, 100.4, 1)
        state = {
            "last_inverse_pivot_high": previous,
            "previous_inverse_pivot_high": pivot(50, 99.0),
            "inverse_pivot_history": [pivot(50, 99.0), previous],
        }
        with patch.object(
            bullish_engine, "confirmed_inverse_pivot_highs",
            return_value=[latest],
        ):
            result = bullish_engine.analyze_bullish_engine(
                [{"timestamp": 200, "high": 101, "low": 99, "close": 100}],
                state=state,
            )
        self.assertEqual(result["event"]["direction"], "BULLISH")
        self.assertEqual(result["event"]["trigger_type"], "HIGHER_INVERSE_PIVOT")
        self.assertEqual(result["engine_id"], "VERTEX_BULLISH_ENGINE_V1")
        self.assertNotIn("BEARISH", result["event"]["direction"])

    def test_bearish_engine_emits_only_bearish_from_lower_standard_pivot_low(self):
        previous = pivot(100, 100.0)
        latest = pivot(200, 99.5, 1)
        state = {
            "last_standard_pivot_low": previous,
            "previous_standard_pivot_low": pivot(50, 101.0),
            "standard_pivot_low_history": [pivot(50, 101.0), previous],
        }
        with patch.object(
            bearish_engine, "confirmed_pivot_lows",
            return_value=[latest],
        ):
            result = bearish_engine.analyze_bearish_engine(
                [{"timestamp": 200, "high": 101, "low": 99, "close": 100}],
                state=state,
            )
        self.assertEqual(result["event"]["direction"], "BEARISH")
        self.assertEqual(result["event"]["trigger_type"], "LOWER_STANDARD_PIVOT_LOW")
        self.assertEqual(result["engine_id"], "VERTEX_BEARISH_ENGINE_V1")
        self.assertNotIn("BULLISH", result["event"]["direction"])

    def test_disabling_bearish_engine_freezes_its_state_and_suppresses_its_event(self):
        previous = pivot(100, 100.0)
        latest = pivot(200, 99.5, 1)
        state = {
            "last_standard_pivot_low": previous,
            "standard_pivot_low_history": [previous],
        }
        with patch.object(
            bearish_engine, "confirmed_pivot_lows",
            return_value=[latest],
        ) as detector:
            result = bearish_engine.analyze_bearish_engine(
                [{"timestamp": 200, "high": 101, "low": 99, "close": 100}],
                state=state,
                enabled=False,
            )
        self.assertIsNone(result["event"])
        self.assertFalse(result["enabled"])
        self.assertFalse(result["active"])
        detector.assert_not_called()
        self.assertEqual(
            result["state"]["last_standard_pivot_low"]["price"], 100.0
        )

    def test_disabling_bullish_engine_freezes_its_state_and_suppresses_its_event(self):
        previous = pivot(100, 100.0)
        latest = pivot(200, 100.5, 1)
        state = {
            "last_inverse_pivot_high": previous,
            "inverse_pivot_history": [previous],
        }
        with patch.object(
            bullish_engine, "confirmed_inverse_pivot_highs",
            return_value=[latest],
        ) as detector:
            result = bullish_engine.analyze_bullish_engine(
                [{"timestamp": 200, "high": 101, "low": 99, "close": 100}],
                state=state,
                enabled=False,
            )
        self.assertIsNone(result["event"])
        self.assertFalse(result["enabled"])
        self.assertFalse(result["active"])
        detector.assert_not_called()
        self.assertEqual(
            result["state"]["last_inverse_pivot_high"]["price"], 100.0
        )

    def test_coordinator_turn_activates_only_the_expected_side_engine(self):
        import vertex_direction_coordinator as coordinator_module

        def result(engine_id, direction, enabled, event_value=None):
            history = []
            return {
                "engine_id": engine_id,
                "direction": direction,
                "enabled": enabled,
                "active": enabled,
                "event": event_value,
                "state": {},
                "pivot_history": history,
                "previous_pivot": None,
                "latest_pivot": None,
                "observed_pivot_count": 0,
                "reason": "test",
            }

        bullish_event = event("BULLISH", "bull-start", 100)
        with patch.object(
            coordinator_module, "analyze_bullish_engine",
            side_effect=lambda *args, **kwargs: result(
                "VERTEX_BULLISH_ENGINE_V1", "BULLISH",
                kwargs["enabled"], bullish_event if kwargs["enabled"] else None,
            ),
        ) as bullish, patch.object(
            coordinator_module, "analyze_bearish_engine",
            side_effect=lambda *args, **kwargs: result(
                "VERTEX_BEARISH_ENGINE_V1", "BEARISH",
                kwargs["enabled"], None,
            ),
        ) as bearish:
            first = coordinator_module.analyze_usa_vertex_detection_split(
                [], soxl_price=100.0, source_key="100",
                coordinator_state=default_coordinator_state(),
                min_pivot_reversal_pct=0.65,
            )
            second = coordinator_module.analyze_usa_vertex_detection_split(
                [], soxl_price=100.0, source_key="160",
                coordinator_state=first["coordinator"]["state"],
            )

        self.assertEqual(first["entry_direction"], "BULLISH")
        self.assertEqual(first["coordinator"]["state"]["next_allowed_direction"], "BEARISH")
        self.assertEqual(bullish.call_args_list[0].kwargs["enabled"], True)
        self.assertEqual(bearish.call_args_list[0].kwargs["enabled"], True)
        self.assertEqual(bullish.call_args_list[1].kwargs["enabled"], False)
        self.assertEqual(bearish.call_args_list[1].kwargs["enabled"], True)
        self.assertEqual(bullish.call_args_list[0].kwargs["min_pivot_reversal_pct"], 0.65)
        self.assertFalse(second["bullish_engine"]["active"])
        self.assertTrue(second["bearish_engine"]["active"])

    def test_coordinator_starts_with_first_confirmed_side_then_strictly_alternates(self):
        state = default_coordinator_state()
        first = coordinate_direction_signals(
            event("BULLISH", "bull-1", 100),
            None,
            state=state,
        )
        self.assertEqual(first["event"]["direction"], "BULLISH")
        self.assertEqual(first["state"]["next_allowed_direction"], "BEARISH")

        # A second bullish event is blocked even when the bullish engine fires.
        blocked = coordinate_direction_signals(
            event("BULLISH", "bull-2", 200),
            None,
            state=first["state"],
        )
        self.assertIsNone(blocked["event"])
        self.assertEqual(blocked["direction"], "BULLISH")
        self.assertEqual(blocked["status"], "ALTERNATION_WAIT")
        self.assertEqual(blocked["suppressed_directions"], ["BULLISH"])

        bearish = coordinate_direction_signals(
            None,
            event("BEARISH", "bear-1", 300),
            state=blocked["state"],
        )
        self.assertEqual(bearish["event"]["direction"], "BEARISH")
        self.assertEqual(bearish["state"]["next_allowed_direction"], "BULLISH")

        # On initial bootstrap, same-timestamp signals from both sides are
        # ambiguous and are held rather than arbitrarily selecting one.
        conflict = coordinate_direction_signals(
            event("BULLISH", "bull-conflict", 400),
            event("BEARISH", "bear-conflict", 400),
            state=default_coordinator_state(),
        )
        self.assertEqual(conflict["status"], "CONFLICT_WAIT")
        self.assertIsNone(conflict["event"])

    def test_last_direction_overrides_corrupted_next_allowed_field(self):
        stale_state = {
            "coordinator_id": "VERTEX_DIRECTION_COORDINATOR_V1",
            "last_emitted_direction": "BULLISH",
            "next_allowed_direction": "BULLISH",
            "sequence": 2,
        }
        same_side = coordinate_direction_signals(
            event("BULLISH", "bull-again", 200),
            None,
            state=stale_state,
        )
        self.assertIsNone(same_side["event"])
        self.assertEqual(same_side["expected_direction"], "BEARISH")
        self.assertEqual(same_side["state"]["next_allowed_direction"], "BEARISH")

        opposite = coordinate_direction_signals(
            None,
            event("BEARISH", "bear-next", 300),
            state=stale_state,
        )
        self.assertEqual(opposite["event"]["direction"], "BEARISH")

    def test_disabled_expected_engine_stalls_sequence_without_faking_opposite_signal(self):
        first = coordinate_direction_signals(
            event("BULLISH", "bull-1", 100),
            None,
            state=default_coordinator_state(),
        )
        waiting = coordinate_direction_signals(
            None,
            event("BEARISH", "bear-1", 200),
            state=first["state"],
            bearish_enabled=False,
        )
        self.assertIsNone(waiting["event"])
        self.assertEqual(waiting["direction"], "BULLISH")
        self.assertEqual(waiting["state"]["next_allowed_direction"], "BEARISH")
        self.assertEqual(waiting["status"], "EXPECTED_ENGINE_DISABLED")


if __name__ == "__main__":
    unittest.main()
