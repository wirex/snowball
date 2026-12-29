import unittest

from sell_balance_verification import observe_sell_balance_snapshot


class TestSellBalanceVerification(unittest.TestCase):
    def test_ignores_pre_fill_request_even_when_cache_is_newer(self):
        status, state = observe_sell_balance_snapshot(
            {}, request_ts=99.0, cache_timestamp=101.0, filled_at=100.0,
            remaining_qty=29, min_interval=5.0,
        )
        self.assertEqual(status, "PENDING")
        self.assertEqual(state, {})

    def test_ignores_rate_limited_cached_balance(self):
        status, state = observe_sell_balance_snapshot(
            {}, request_ts=102.0, cache_timestamp=98.0, filled_at=100.0,
            remaining_qty=29, min_interval=5.0,
        )
        self.assertEqual(status, "PENDING")
        self.assertEqual(state, {})

    def test_one_fresh_positive_snapshot_is_not_a_partial_sell(self):
        status, state = observe_sell_balance_snapshot(
            {}, request_ts=106.0, cache_timestamp=106.2, filled_at=100.0,
            remaining_qty=29, min_interval=5.0,
        )
        self.assertEqual(status, "PENDING")
        self.assertEqual(state["samples"], 1)
        self.assertEqual(state["remaining_qty"], 29)

    def test_two_fresh_positive_snapshots_confirm_partial_sell(self):
        status, state = observe_sell_balance_snapshot(
            {}, request_ts=106.0, cache_timestamp=106.2, filled_at=100.0,
            remaining_qty=29, min_interval=5.0,
        )
        self.assertEqual(status, "PENDING")
        status, state = observe_sell_balance_snapshot(
            state, request_ts=111.1, cache_timestamp=111.3, filled_at=100.0,
            remaining_qty=29, min_interval=5.0,
        )
        self.assertEqual(status, "PARTIAL")
        self.assertEqual(state["samples"], 2)
        self.assertEqual(state["remaining_qty"], 29)

    def test_pre_fill_quantity_above_expected_remainder_is_ignored_until_ledger_catches_up(self):
        status, state = observe_sell_balance_snapshot(
            {}, request_ts=106.0, cache_timestamp=106.2, filled_at=100.0,
            remaining_qty=10, min_interval=10.0, expected_remaining_qty=1,
        )
        self.assertEqual(status, "PENDING")
        self.assertEqual(state.get("samples", 0), 0)
        self.assertEqual(state["lagging_remaining_qty"], 10)
        self.assertEqual(state["expected_remaining_qty"], 1)

        status, state = observe_sell_balance_snapshot(
            state, request_ts=116.1, cache_timestamp=116.3, filled_at=100.0,
            remaining_qty=1, min_interval=10.0, expected_remaining_qty=1,
        )
        self.assertEqual(status, "PENDING")
        self.assertEqual(state["samples"], 1)

        status, state = observe_sell_balance_snapshot(
            state, request_ts=126.2, cache_timestamp=126.4, filled_at=100.0,
            remaining_qty=1, min_interval=10.0, expected_remaining_qty=1,
        )
        self.assertEqual(status, "PARTIAL")
        self.assertEqual(state["remaining_qty"], 1.0)

    def test_stale_pre_fill_positive_snapshot_then_fresh_zero_confirms_sold(self):
        status, state = observe_sell_balance_snapshot(
            {}, request_ts=99.0, cache_timestamp=106.2, filled_at=100.0,
            remaining_qty=29, min_interval=5.0,
        )
        self.assertEqual(status, "PENDING")
        self.assertEqual(state, {})
        status, state = observe_sell_balance_snapshot(
            state, request_ts=106.0, cache_timestamp=106.2, filled_at=100.0,
            remaining_qty=0, min_interval=5.0,
        )
        self.assertEqual(status, "SOLD")
        self.assertEqual(state["remaining_qty"], 0.0)

    def test_fresh_zero_confirms_sold_even_after_positive_snapshot(self):
        status, state = observe_sell_balance_snapshot(
            {}, request_ts=106.0, cache_timestamp=106.2, filled_at=100.0,
            remaining_qty=29, min_interval=5.0,
        )
        status, state = observe_sell_balance_snapshot(
            state, request_ts=111.1, cache_timestamp=111.3, filled_at=100.0,
            remaining_qty=0, min_interval=5.0,
        )
        self.assertEqual(status, "SOLD")
        self.assertEqual(state["remaining_qty"], 0.0)

    def test_duplicate_or_too_early_snapshot_does_not_confirm_partial(self):
        status, state = observe_sell_balance_snapshot(
            {}, request_ts=106.0, cache_timestamp=106.2, filled_at=100.0,
            remaining_qty=12, min_interval=5.0,
        )
        status, state = observe_sell_balance_snapshot(
            state, request_ts=106.0, cache_timestamp=106.2, filled_at=100.0,
            remaining_qty=12, min_interval=5.0,
        )
        self.assertEqual(status, "PENDING")
        self.assertEqual(state["samples"], 1)
        status, state = observe_sell_balance_snapshot(
            state, request_ts=108.0, cache_timestamp=108.2, filled_at=100.0,
            remaining_qty=12, min_interval=5.0,
        )
        self.assertEqual(status, "PENDING")
        self.assertEqual(state["samples"], 2)


if __name__ == "__main__":
    unittest.main()
