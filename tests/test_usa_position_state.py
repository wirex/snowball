import unittest

from usa_position_state import (
    CASH_WAIT,
    HOLD_SOXL,
    HOLD_SOXS,
    can_enter_after_exit,
    default_usa_position_state,
    prepare_exit,
    reconcile_position,
    record_entry_pending,
    state_for_ticker,
)


class UsaPositionStateTests(unittest.TestCase):
    def test_default_state_is_cash_wait_for_first_entry(self):
        state = default_usa_position_state()
        self.assertEqual(state["state"], CASH_WAIT)
        self.assertFalse(state["requires_fresh_entry"])
        allowed, reason = can_enter_after_exit(
            state, "BULLISH", "STR:1700000060", "SOXL:1m:1700000060"
        )
        self.assertTrue(allowed)
        self.assertEqual(reason, "INITIAL_ENTRY")

    def test_exit_request_does_not_claim_flat_before_broker_confirmation(self):
        state = prepare_exit(
            {"state": HOLD_SOXL, "held_ticker": "SOXL"},
            held_ticker="SOXL",
            signal_key="STR:1700000000",
            source_key="SOXL:1m:1700000000",
            reason="REVERSAL",
        )
        self.assertEqual(state["state"], HOLD_SOXL)
        self.assertTrue(state["exit_pending"])
        allowed, reason = can_enter_after_exit(
            state, "BEARISH", "STR:1700000060", "SOXL:1m:1700000060"
        )
        self.assertFalse(allowed)
        self.assertEqual(reason, "POSITION_ALREADY_HELD")

    def test_only_verified_flat_transitions_to_cash_wait(self):
        state = prepare_exit(
            {"state": HOLD_SOXL, "held_ticker": "SOXL"},
            held_ticker="SOXL",
            signal_key="STR:1700000000",
            source_key="SOXL:1m:1700000000",
            reason="REVERSAL",
        )
        still_held = reconcile_position(
            state, "SOXL", source_key="SOXL:1m:1700000060"
        )
        self.assertEqual(still_held["state"], HOLD_SOXL)
        self.assertTrue(still_held["exit_pending"])

        cash = reconcile_position(
            still_held, None, source_key="SOXL:1m:1700000120"
        )
        self.assertEqual(cash["state"], CASH_WAIT)
        self.assertFalse(cash["exit_pending"])
        self.assertTrue(cash["requires_fresh_entry"])
        self.assertEqual(cash["exit_source_timestamp"], 1700000000.0)

    def test_reversal_signal_cannot_be_reused_after_sell(self):
        exited = prepare_exit(
            {"state": HOLD_SOXL, "held_ticker": "SOXL"},
            held_ticker="SOXL",
            signal_key="RAPID:1700000000:BEARISH",
            source_key="RAPID:SOXL:1m:1700000000",
            reason="RAPID_REVERSAL",
        )
        cash = reconcile_position(exited, None, source_key="SOXL:1m:1700000060")

        same_signal = can_enter_after_exit(
            cash, "BEARISH", "RAPID:1700000000:BEARISH",
            "RAPID:SOXL:1m:1700000060", signal_timestamp=1700000000,
        )
        stale_signal = can_enter_after_exit(
            cash, "BEARISH", "STR:1700000000",
            "SOXL:1m:1700000000", signal_timestamp=1700000000,
        )
        fresh_signal = can_enter_after_exit(
            cash, "BEARISH", "STR:1700000120",
            "SOXL:1m:1700000120", signal_timestamp=1700000120,
        )
        self.assertFalse(same_signal[0])
        self.assertFalse(stale_signal[0])
        self.assertTrue(fresh_signal[0])
        self.assertEqual(fresh_signal[1], "FRESH_SIGNAL_AFTER_CASH_WAIT")

    def test_existing_holding_blocks_opposite_entry_and_state_maps_ticker(self):
        state = reconcile_position(default_usa_position_state(), "SOXS")
        self.assertEqual(state["state"], HOLD_SOXS)
        self.assertEqual(state_for_ticker("SOXL"), HOLD_SOXL)
        self.assertEqual(state_for_ticker("SOXS"), HOLD_SOXS)
        allowed, reason = can_enter_after_exit(
            state, "BULLISH", "STR:1700000060", "SOXL:1m:1700000060"
        )
        self.assertFalse(allowed)
        self.assertEqual(reason, "POSITION_ALREADY_HELD")

    def test_pending_entry_signal_cannot_be_submitted_twice(self):
        state = record_entry_pending(
            default_usa_position_state(), "BULLISH", "STR:1700000060"
        )
        allowed, reason = can_enter_after_exit(
            state, "BULLISH", "STR:1700000120", "SOXL:1m:1700000120"
        )
        self.assertFalse(allowed)
        self.assertEqual(reason, "ENTRY_ALREADY_PENDING")


if __name__ == "__main__":
    unittest.main()
