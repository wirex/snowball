import unittest
from datetime import datetime, timezone

from whipsaw_observation import (
    HEADERS, MARKET_TYPE, append_whipsaw_observation,
    build_whipsaw_observation_row, get_or_create_whipsaw_worksheet,
    record_whipsaw_observation,
)


class FakeWorksheet:
    def __init__(self):
        self.rows = []

    def row_values(self, row):
        return self.rows[row - 1] if len(self.rows) >= row else []

    def col_values(self, col):
        return [row[col - 1] for row in self.rows if len(row) >= col]

    def append_row(self, row, value_input_option=None):
        self.rows.append(list(row))


class FakeSpreadsheet:
    def __init__(self):
        self.worksheets = {}

    def worksheet(self, title):
        if title not in self.worksheets:
            raise KeyError(title)
        return self.worksheets[title]

    def add_worksheet(self, title, rows, cols):
        sheet = FakeWorksheet()
        self.worksheets[title] = sheet
        return sheet


class WhipsawObservationTests(unittest.TestCase):
    def _row(self, **overrides):
        values = {
            "market": "USA", "session_date": "2026-11-14", "session": "REGULAR",
            "event": {"from": "BULLISH", "to": "BEARISH", "bar_key": "202611131030"},
            "whipsaw_state": {"flip_count_10m": 2, "whipsaw_count_10m": 1},
            "metrics": {"ema_gap_pct": -0.02, "relative_volume": 1.4, "prior_5bar_breakout": False},
            "observed_at": datetime(2026, 11, 13, 15, 0, tzinfo=timezone.utc),
        }
        values.update(overrides)
        return build_whipsaw_observation_row(**values)

    def test_row_is_marked_observation_and_converts_timestamp_to_kst(self):
        row = self._row()
        self.assertIsNotNone(row)
        values = dict(zip(HEADERS, row))
        self.assertEqual(values["MARKET_TYPE"], MARKET_TYPE)
        self.assertEqual(values["TIMESTAMP_KST"], "2026-11-14T00:00:00+09:00")
        self.assertEqual(values["PREVIOUS_DIRECTION"], "BULLISH")
        self.assertEqual(values["CANDIDATE_DIRECTION"], "BEARISH")
        self.assertEqual(values["FLIPS_IN_WINDOW"], 2)
        self.assertFalse(values["BREAKOUT_5BAR"])

    def test_invalid_or_non_flip_event_is_ignored(self):
        self.assertIsNone(self._row(market="OTHER"))
        self.assertIsNone(self._row(event={"from": "BULLISH", "to": "BULLISH", "bar_key": "x"}))

    def test_worksheet_is_created_and_header_written(self):
        spreadsheet = FakeSpreadsheet()
        worksheet = get_or_create_whipsaw_worksheet(spreadsheet)
        self.assertEqual(worksheet.rows[0], list(HEADERS))
        self.assertIs(get_or_create_whipsaw_worksheet(spreadsheet), worksheet)
        self.assertEqual(len(worksheet.rows), 1)

    def test_append_is_idempotent_by_event_key(self):
        worksheet = FakeWorksheet()
        worksheet.append_row(list(HEADERS))
        row = self._row()
        self.assertTrue(append_whipsaw_observation(worksheet, row))
        self.assertFalse(append_whipsaw_observation(worksheet, row))
        self.assertEqual(len(worksheet.rows), 2)

    def test_record_helper_creates_tab_and_writes_event(self):
        spreadsheet = FakeSpreadsheet()
        self.assertTrue(record_whipsaw_observation(
            spreadsheet, market="KOR", session_date="2026-11-14", session="REGULAR",
            event={"from": "BEARISH", "to": "BULLISH", "bar_key": "202611140900"},
            whipsaw_state={"flip_count_10m": 1},
        ))
        self.assertEqual(len(spreadsheet.worksheets["WHIPSAW_OBSERVATION"].rows), 2)


if __name__ == "__main__":
    unittest.main()
