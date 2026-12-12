"""Tests for independent BULLISH/BEARISH Vertex engines and their coordinator."""
import unittest
from unittest.mock import patch

import vertex_bullish_engine as bullish_engine
import vertex_bearish_engine as bearish_engine
from vertex_direction_coordinator import (
    analyze_kor_vertex_detection_split,
    analyze_usa_vertex_detection_split,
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
    def test_kor_wrapper_emits_kor_signal_and_routes_bullish_to_069500(self):
        import vertex_direction_coordinator as coordinator_module

        def result(engine_id, direction, enabled, event_value=None):
            return {
                "engine_id": engine_id,
                "direction": direction,
                "configured_enabled": enabled,
                "active": enabled,
                "event": event_value,
                "state": {},
                "pivot_history": [],
                "previous_pivot": None,
                "latest_pivot": None,
                "observed_pivot_count": 0,
                "last_eligible_pivot_timestamp": 400.0 if event_value else None,
                "reason": "test",
            }

        bullish_event = {
            "direction": "BULLISH",
            "signal_key": "069500:BULLISH:400",
            "timestamp": 400.0,
            "reason": "higher inverse pivot",
            "event_type": "CONFIRMED_PIVOT",
            "trigger_type": "HIGHER_INVERSE_PIVOT",
            "previous_pivot": pivot(100, 100.0),
            "latest_pivot": pivot(400, 100.5),
            "change_pct": 0.5,
        }
        with patch.object(
            coordinator_module, "analyze_bullish_engine",
            side_effect=lambda *args, **kwargs: result(
                "VERTEX_BULLISH_ENGINE_V3", "BULLISH",
                kwargs["enabled"], bullish_event if kwargs["enabled"] else None,
            ),
        ), patch.object(
            coordinator_module, "analyze_bearish_engine",
            side_effect=lambda *args, **kwargs: result(
                "VERTEX_BEARISH_ENGINE_V3", "BEARISH", kwargs["enabled"], None,
            ),
        ):
            signal = analyze_kor_vertex_detection_split(
                [], kodex200_price=35000.0, source_key="069500:1m:400",
                coordinator_state=default_coordinator_state(),
            )

        self.assertEqual(signal["market_direction"], "BULLISH")
        self.assertEqual(signal["trade_signal"]["market"], "KOR")
        self.assertEqual(signal["trade_signal"]["strategy_id"], "VERTEX_DETECTION_V3")
        self.assertEqual(signal["trade_signal"]["entry"]["ticker"], "069500")
        observation = signal["trade_signal"]["evidence"]["observations"][0]
        self.assertEqual(observation["symbol"], "069500")
        self.assertEqual(observation["price"], 35000.0)
        self.assertEqual(observation["currency"], "KRW")

    def test_kor_wrapper_emits_bearish_to_114800_only_after_bullish_turn(self):
        import vertex_direction_coordinator as coordinator_module

        def result(engine_id, direction, enabled, event_value=None):
            return {
                "engine_id": engine_id,
                "direction": direction,
                "configured_enabled": enabled,
                "active": enabled,
                "event": event_value,
                "state": {},
                "pivot_history": [],
                "previous_pivot": None,
                "latest_pivot": None,
                "observed_pivot_count": 0,
                "last_eligible_pivot_timestamp": 700.0 if event_value else None,
                "reason": "test",
            }

        bearish_event = {
            "direction": "BEARISH",
            "signal_key": "069500:BEARISH:700",
            "timestamp": 700.0,
            "reason": "lower standard pivot low",
            "event_type": "CONFIRMED_PIVOT",
            "trigger_type": "LOWER_STANDARD_PIVOT_LOW",
            "previous_pivot": pivot(400, 100.0),
            "latest_pivot": pivot(700, 99.5),
            "change_pct": -0.5,
        }
        coordinator_state = default_coordinator_state("BULLISH")
        with patch.object(
            coordinator_module, "analyze_bullish_engine",
            side_effect=lambda *args, **kwargs: result(
                "VERTEX_BULLISH_ENGINE_V3", "BULLISH", kwargs["enabled"], None,
            ),
        ), patch.object(
            coordinator_module, "analyze_bearish_engine",
            side_effect=lambda *args, **kwargs: result(
                "VERTEX_BEARISH_ENGINE_V3", "BEARISH",
                kwargs["enabled"], bearish_event if kwargs["enabled"] else None,
            ),
        ):
            signal = analyze_kor_vertex_detection_split(
                [], kodex200_price=34800.0, source_key="069500:1m:700",
                coordinator_state=coordinator_state,
            )

        self.assertEqual(signal["market_direction"], "BEARISH")
        self.assertEqual(signal["trade_signal"]["market"], "KOR")
        self.assertEqual(signal["trade_signal"]["entry"]["ticker"], "114800")
        self.assertEqual(signal["trade_signal"]["entry"]["direction"], "BEARISH")
        self.assertTrue(signal["vertex"]["direction_changed"])

    def test_bullish_engine_emits_only_bullish_from_higher_inverse_pivot_high(self):
        previous = pivot(100, 100.0)
        latest = pivot(400, 100.4, 1)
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
                [{"timestamp": 400, "high": 101, "low": 99, "close": 100}],
                state=state,
            )
        self.assertEqual(result["event"]["direction"], "BULLISH")
        self.assertEqual(result["event"]["trigger_type"], "HIGHER_INVERSE_PIVOT")
        self.assertEqual(result["engine_id"], "VERTEX_BULLISH_ENGINE_V3")
        self.assertNotIn("BEARISH", result["event"]["direction"])

    def test_bearish_engine_emits_only_bearish_from_lower_standard_pivot_low(self):
        previous = pivot(100, 100.0)
        latest = pivot(400, 99.5, 1)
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
                [{"timestamp": 400, "high": 101, "low": 99, "close": 100}],
                state=state,
            )
        self.assertEqual(result["event"]["direction"], "BEARISH")
        self.assertEqual(result["event"]["trigger_type"], "LOWER_STANDARD_PIVOT_LOW")
        self.assertEqual(result["engine_id"], "VERTEX_BEARISH_ENGINE_V3")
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
                "VERTEX_BULLISH_ENGINE_V3", "BULLISH",
                kwargs["enabled"], bullish_event if kwargs["enabled"] else None,
            ),
        ) as bullish, patch.object(
            coordinator_module, "analyze_bearish_engine",
            side_effect=lambda *args, **kwargs: result(
                "VERTEX_BEARISH_ENGINE_V3", "BEARISH",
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

    def test_first_bullish_vertex_pair_requires_a_full_five_minute_gap(self):
        close_but_too_soon = [
            pivot(100, 100.0),
            pivot(399, 100.5, 1),
        ]
        with patch.object(
            bullish_engine, "confirmed_inverse_pivot_highs",
            return_value=close_but_too_soon,
        ):
            too_soon = bullish_engine.analyze_bullish_engine(
                [{"timestamp": 399, "high": 101, "low": 99, "close": 100}],
                state=None,
            )
        self.assertIsNone(too_soon["event"])
        self.assertEqual(
            too_soon["state"]["last_inverse_pivot_high"]["timestamp"], 399.0
        )

        exactly_five_minutes = [
            pivot(100, 100.0),
            pivot(400, 100.5, 1),
        ]
        with patch.object(
            bullish_engine, "confirmed_inverse_pivot_highs",
            return_value=exactly_five_minutes,
        ):
            at_boundary = bullish_engine.analyze_bullish_engine(
                [{"timestamp": 400, "high": 101, "low": 99, "close": 100}],
                state=None,
            )
        self.assertEqual(at_boundary["event"]["direction"], "BULLISH")
        self.assertEqual(at_boundary["event"]["previous_pivot"]["timestamp"], 100.0)
        self.assertEqual(at_boundary["event"]["latest_pivot"]["timestamp"], 400.0)

    def test_bearish_engine_suppresses_a_pivot_before_the_minimum_vertex_timestamp(self):
        previous = pivot(100, 100.0)
        latest = pivot(399, 99.5, 1)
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
                [{"timestamp": 399, "high": 101, "low": 99, "close": 100}],
                state=state,
                minimum_pivot_timestamp=400,
            )
        self.assertIsNone(result["event"])
        self.assertEqual(result["state"]["last_standard_pivot_low"]["timestamp"], 100.0)
        self.assertEqual(result["minimum_interval_filtered_count"], 1)

    def test_bullish_engine_suppresses_a_pivot_before_the_minimum_vertex_timestamp(self):
        previous = pivot(100, 100.0)
        latest = pivot(399, 100.5, 1)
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
                [{"timestamp": 399, "high": 101, "low": 99, "close": 100}],
                state=state,
                minimum_pivot_timestamp=400,
            )
        self.assertIsNone(result["event"])
        self.assertEqual(result["state"]["last_inverse_pivot_high"]["timestamp"], 100.0)
        self.assertEqual(result["minimum_interval_filtered_count"], 1)

    def test_bullish_engine_suppresses_a_pivot_before_the_minimum_vertex_timestamp(self):
        previous = pivot(100, 100.0)
        latest = pivot(399, 100.5, 1)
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
                [{"timestamp": 399, "high": 101, "low": 99, "close": 100}],
                state=state,
                minimum_pivot_timestamp=400,
            )
        self.assertIsNone(result["event"])
        self.assertEqual(result["state"]["last_inverse_pivot_high"]["timestamp"], 100.0)
        self.assertEqual(result["minimum_interval_filtered_count"], 1)

    def test_coordinator_enforces_five_minute_spacing_for_pivots_only(self):
        first = coordinate_direction_signals(
            event("BULLISH", "bull-first", 100),
            None,
            state=default_coordinator_state(),
        )
        too_close = coordinate_direction_signals(
            None,
            event("BEARISH", "bear-too-close", 399),
            state=first["state"],
        )
        self.assertIsNone(too_close["event"])
        self.assertEqual(too_close["status"], "VERTEX_INTERVAL_WAIT")
        self.assertTrue(too_close["interval_suppressed"])
        self.assertEqual(too_close["state"]["last_emitted_direction"], "BULLISH")
        self.assertEqual(too_close["state"]["last_confirmed_vertex_timestamp"], 100.0)

        at_boundary = coordinate_direction_signals(
            None,
            event("BEARISH", "bear-five-minutes", 400),
            state=too_close["state"],
        )
        self.assertEqual(at_boundary["event"]["direction"], "BEARISH")
        self.assertEqual(
            at_boundary["state"]["last_confirmed_vertex_timestamp"], 400.0
        )


    def test_split_adapter_migrates_last_pivot_timestamp_into_coordinator_state(self):
        import vertex_direction_coordinator as coordinator_module

        def empty_engine(engine_id, direction, enabled):
            return {
                "engine_id": engine_id,
                "direction": direction,
                "enabled": enabled,
                "active": enabled,
                "event": None,
                "state": {},
                "pivot_history": [],
                "previous_pivot": None,
                "latest_pivot": None,
                "observed_pivot_count": 0,
                "reason": "test",
            }

        bullish_state = {"last_inverse_pivot_high": pivot(1000, 101.0)}
        with patch.object(
            coordinator_module, "analyze_bullish_engine",
            side_effect=lambda *args, **kwargs: empty_engine(
                "VERTEX_BULLISH_ENGINE_V3", "BULLISH", kwargs["enabled"]
            ),
        ), patch.object(
            coordinator_module, "analyze_bearish_engine",
            side_effect=lambda *args, **kwargs: empty_engine(
                "VERTEX_BEARISH_ENGINE_V3", "BEARISH", kwargs["enabled"]
            ),
        ) as bearish:
            result = coordinator_module.analyze_usa_vertex_detection_split(
                [],
                soxl_price=100.0,
                source_key="migration",
                bullish_state=bullish_state,
                bearish_state={},
                coordinator_state={
                    "last_emitted_direction": "BULLISH",
                    "sequence": 4,
                },
            )
        self.assertEqual(
            result["coordinator"]["state"]["last_confirmed_vertex_timestamp"],
            1000.0,
        )
        self.assertEqual(
            bearish.call_args.kwargs["minimum_pivot_timestamp"],
            1300.0,
        )

    def test_split_adapter_advances_global_gap_clock_for_a_non_directional_pivot(self):
        import vertex_direction_coordinator as coordinator_module

        def engine_result(engine_id, direction, enabled, latest_timestamp=None):
            return {
                "engine_id": engine_id,
                "direction": direction,
                "enabled": enabled,
                "active": enabled,
                "event": None,
                "state": {},
                "pivot_history": [],
                "previous_pivot": None,
                "latest_pivot": None,
                "observed_pivot_count": 0,
                "last_eligible_pivot_timestamp": latest_timestamp,
                "reason": "test observation",
            }

        with patch.object(
            coordinator_module, "analyze_bullish_engine",
            side_effect=lambda *args, **kwargs: engine_result(
                "VERTEX_BULLISH_ENGINE_V3", "BULLISH", kwargs["enabled"]
            ),
        ), patch.object(
            coordinator_module, "analyze_bearish_engine",
            side_effect=lambda *args, **kwargs: engine_result(
                "VERTEX_BEARISH_ENGINE_V3", "BEARISH", kwargs["enabled"], 400.0
            ),
        ):
            result = coordinator_module.analyze_usa_vertex_detection_split(
                [],
                soxl_price=100.0,
                source_key="non-directional-pivot",
                bullish_state={},
                bearish_state={},
                coordinator_state={
                    "last_emitted_direction": "BULLISH",
                    "last_confirmed_vertex_timestamp": 100.0,
                },
            )
        self.assertEqual(result["market_direction"], "BULLISH")
        self.assertEqual(
            result["coordinator"]["state"]["last_confirmed_vertex_timestamp"],
            400.0,
        )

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
            event("BEARISH", "bear-1", 400),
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
