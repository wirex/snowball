import unittest
from datetime import datetime, timezone

from whipsaw_observation import (
    HEADERS,
    MARKET_TYPE,
    append_whipsaw_observation,
    build_whipsaw_observation_row,
)


class FakeWorksheet:
    def __init__(self):
        self.rows = []

    def append_row(self, row, value_input_option=None):
        self.rows.append((row, value_input_option))


class WhipsawObservationTests(unittest.TestCase):
    def test_row_is_marked_observation_and_converts_timestamp_to_kst(self):
        row = build_whipsaw_observation_row(
            market="USA",
            session_date="2026-11-14",
            session="REGULAR",
            event={"from": "BULLISH", "to": "BEARISH", "bar_key": "202611131030"},
            whipsaw_state={"flip_count_10m": 2, "whipsaw_count_10m": 1},
            metrics={"ema_gap_pct": -0.02, "relative_volume": 1.4, "prior_5bar_breakout": False},
            observed_at=datetime(2026, 11, 13, 15, 0, tzinfo=timezone.utc),
        )
        self.assertIsNotNone(row)
        values = dict(zip(HEADERS, row))
        self.assertEqual(values["MARKET_TYPE"], MARKET_TYPE)
        self.assertEqual(values["TIMESTAMP_KST"], "2026-11-14T00:00:00+09:00")
        self.assertEqual(values["PREVIOUS_DIRECTION"], "BULLISH")
        self.assertEqual(values["CANDIDATE_DIRECTION"], "BEARISH")
        self.assertEqual(values["FLIPS_IN_WINDOW"], 2)
        self.assertFalse(values["BREAKOUT_5BAR"])

    def test_invalid_or_non_flip_event_is_ignored(self):
        common = dict(
            session_date="2026-11-14",
            session="REGULAR",
            whipsaw_state={},
        )
        self.assertIsNone(build_whipsaw_observation_row(
            market="OTHER", event={"from": "BULLISH", "to": "BEARISH", "bar_key": "x"}, **common
        ))
        self.assertIsNone(build_whipsaw_observation_row(
            market="KOR", event={"from": "BULLISH", "to": "BULLISH", "bar_key": "x"}, **common
        ))

    def test_writer_appends_only_prepared_observation_rows(self):
        worksheet = FakeWorksheet()
        row = build_whipsaw_observation_row(
            market="KOR",
            session_date="2026-11-14",
            session="REGULAR",
            event={"from": "BEARISH", "to": "BULLISH", "bar_key": "202611140900"},
            whipsaw_state={"flip_count_10m": 1},
        )
        self.assertTrue(append_whipsaw_observation(worksheet, row))
        self.assertEqual(len(worksheet.rows), 1)
        self.assertEqual(worksheet.rows[0][1], "USER_ENTERED")
        self.assertFalse(append_whipsaw_observation(worksheet, []))


if __name__ == "__main__":
    unittest.main()
