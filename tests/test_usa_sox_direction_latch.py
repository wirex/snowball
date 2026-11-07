import unittest

from usa_direction_state import update_sox_intraday_reversal_state


class TestUsaSoxIntradayReversalLatch(unittest.TestCase):
    def _update(self, state, ts, strict, daily="BULLISH", trade_date="2026-11-06", recent=True):
        return update_sox_intraday_reversal_state(
            state,
            trade_date=trade_date,
            snapshot_ts=ts,
            daily_direction=daily,
            strict_direction=strict,
            monitor_recent=recent,
        )

    def test_first_countertrend_direction_requires_two_distinct_snapshots(self):
        state = self._update({}, 100.0, "BEARISH")
        self.assertEqual(state["confirmed_direction"], "")
        self.assertEqual(state["candidate_direction"], "BEARISH")
        self.assertEqual(state["candidate_count"], 1)

        state = self._update(state, 160.0, "BEARISH")
        self.assertEqual(state["confirmed_direction"], "BEARISH")
        self.assertEqual(state["candidate_count"], 0)

    def test_confirmed_direction_survives_neutral_or_stale_monitor_polls(self):
        state = self._update({}, 100.0, "BEARISH")
        state = self._update(state, 160.0, "BEARISH")

        state = self._update(state, 220.0, "UNCONFIRMED")
        self.assertEqual(state["confirmed_direction"], "BEARISH")

        state = self._update(state, 280.0, "BULLISH", recent=False)
        self.assertEqual(state["confirmed_direction"], "BEARISH")

    def test_releasing_latch_requires_two_fresh_opposite_completed_snapshots(self):
        state = self._update({}, 100.0, "BEARISH")
        state = self._update(state, 160.0, "BEARISH")

        state = self._update(state, 220.0, "BULLISH")
        self.assertEqual(state["confirmed_direction"], "BEARISH")
        self.assertEqual(state["candidate_count"], 1)

        state = self._update(state, 280.0, "BULLISH")
        self.assertEqual(state["confirmed_direction"], "BULLISH")
        self.assertEqual(state["candidate_count"], 0)

    def test_duplicate_snapshot_does_not_count_twice(self):
        state = self._update({}, 100.0, "BEARISH")
        state = self._update(state, 100.0, "BEARISH")
        self.assertEqual(state["confirmed_direction"], "")
        self.assertEqual(state["candidate_count"], 1)

    def test_new_usa_trade_date_clears_previous_day_latch(self):
        state = self._update({}, 100.0, "BEARISH")
        state = self._update(state, 160.0, "BEARISH")
        state = self._update(
            state,
            100.0,
            "UNCONFIRMED",
            daily="BULLISH",
            trade_date="2026-11-09",
        )
        self.assertEqual(state["trade_date"], "2026-11-09")
        self.assertEqual(state["confirmed_direction"], "")

    def test_legacy_confirmed_state_is_migrated(self):
        state = self._update(
            {"trade_date": "2026-11-06", "direction": "BEARISH", "count": 2, "last_snapshot_ts": 100.0},
            160.0,
            "UNCONFIRMED",
        )
        self.assertEqual(state["confirmed_direction"], "BEARISH")


if __name__ == "__main__":
    unittest.main()
