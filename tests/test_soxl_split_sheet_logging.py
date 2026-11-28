import ast
import threading
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"


class FakeWorksheet:
    def __init__(self, headers=None, col_count=15, row_count=1000, rows=None, title="SPLIT"):
        self.headers = list(headers or [])
        self.rows = [list(row) for row in (rows or [])]
        self.col_count = max(int(col_count), len(self.headers))
        self.row_count = int(row_count)
        self.title = title
        self.updated = []
        self.inserted = []
        self.cleared = False

    def add_cols(self, count):
        self.col_count += int(count)

    def add_rows(self, count):
        self.row_count += int(count)

    def get_all_values(self):
        return ([list(self.headers)] if self.headers else []) + [
            list(row) for row in self.rows
        ]

    def update_cell(self, row, col, value):
        grid = self.get_all_values()
        while len(grid) < row:
            grid.append([])
        while len(grid[row - 1]) < col:
            grid[row - 1].append("")
        grid[row - 1][col - 1] = value
        self._set_grid(grid)

    def update(self, values, range_name=None, value_input_option=None):
        if isinstance(values, str):
            # Compatibility with gspread 5.x: update(range_name, values, ...).
            values, range_name = range_name, values
        values = [list(row) for row in values]
        self.updated.append((range_name, values))
        start_col, start_row = 1, 1
        if range_name:
            import re
            match = re.match(r"([A-Z]+)([0-9]+)", range_name)
            if match:
                letters, row_text = match.groups()
                start_row = int(row_text)
                start_col = 0
                for character in letters:
                    start_col = start_col * 26 + ord(character) - 64
        grid = self.get_all_values()
        for row_index, values_row in enumerate(values):
            target_row = start_row - 1 + row_index
            while len(grid) <= target_row:
                grid.append([])
            for col_index, value in enumerate(values_row):
                target_col = start_col - 1 + col_index
                while len(grid[target_row]) <= target_col:
                    grid[target_row].append("")
                grid[target_row][target_col] = value
        self._set_grid(grid)
        return {}

    def insert_cols(self, values, col=1, value_input_option=None):
        # gspread's input is a list containing one list for each inserted column.
        if len(values) != 1:
            raise AssertionError("expected a single inserted column")
        new_column = list(values[0])
        self.inserted.append((col, new_column))
        grid = self.get_all_values()
        required_rows = max(len(grid), len(new_column))
        while len(grid) < required_rows:
            grid.append([])
        for row_index in range(required_rows):
            row = list(grid[row_index])
            insert_at = max(0, int(col) - 1)
            while len(row) < insert_at:
                row.append("")
            row.insert(
                insert_at,
                new_column[row_index] if row_index < len(new_column) else "",
            )
            grid[row_index] = row
        self._set_grid(grid)
        self.col_count += 1
        self.row_count = max(self.row_count, required_rows)

    def clear(self):
        self.cleared = True
        self.headers = []
        self.rows = []

    def _set_grid(self, grid):
        self.headers = list(grid[0]) if grid else []
        self.rows = [list(row) for row in grid[1:]] if len(grid) > 1 else []


class FakeSpreadsheet:
    def __init__(self, worksheet):
        self.ws = worksheet
        self.names = []
        self.backups = []

    def worksheet(self, name):
        self.names.append(name)
        if name == "SPLIT":
            return self.ws
        for item in self.backups:
            if item.title == name:
                return item
        raise RuntimeError("missing " + name)

    def worksheets(self):
        return [self.ws] + list(self.backups)

    def add_worksheet(self, title, rows, cols):
        backup = FakeWorksheet(
            col_count=cols, row_count=rows, title=title
        )
        self.backups.append(backup)
        return backup


class FakeClient:
    def __init__(self, doc):
        self.doc = doc

    def open_by_key(self, _spreadsheet_id):
        return self.doc


def _load_worker(source, namespace):
    tree = ast.parse(source)
    wanted = {
        "_soxl_split_update_range",
        "_soxl_split_append_rows",
        "_soxl_split_horizontal_snapshots",
        "_soxl_split_long_snapshots",
        "_soxl_split_snapshot_matrix",
        "_soxl_split_backup_legacy_sheet",
        "_soxl_split_write_worker",
        "_soxl_audit_sheet_write_worker",
    }
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    module = ast.Module(body=nodes, type_ignores=[])
    exec(compile(module, "<soxl-split-sheet-worker>", "exec"), namespace)


def _load_buy_decision(source):
    tree = ast.parse(source)
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_soxl_split_buy_decision"
    )
    module = ast.Module(body=[function], type_ignores=[])
    namespace = {}
    exec(compile(module, "<soxl-split-buy-decision>", "exec"), namespace)
    return namespace["_soxl_split_buy_decision"]


class TestSOXLAccumulationSplitSheetLogging(unittest.TestCase):
    HEADERS = [
        "EVENT", "TICKER", "DIRECTION", "BAR_DATE", "STATUS", "BUY_DECISION", "DECISION",
        "STAGE", "SCORE", "SCORE_COMPLETE", "CLOSE_USD", "RSI14",
    ]

    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")

    def _run_worker(self, worksheet, record):
        doc = FakeSpreadsheet(worksheet)
        logs = []
        namespace = {
            "_sheet_quota_is_blocked": lambda: False,
            "get_gspread_client": lambda: FakeClient(doc),
            "CONFIG": {"SPREADSHEET_ID": "test-sheet-id"},
            "SHEET_LOG_INSERT_LOCK": threading.Lock(),
            "SOXL_SPLIT_SHEET_HEADERS": list(self.HEADERS),
            "log_to_file": logs.append,
            "log_event_keepalive": lambda *args, **kwargs: logs.append(
                args[1] if len(args) > 1 else ""
            ),
        }
        _load_worker(self.source, namespace)
        result = namespace["_soxl_audit_sheet_write_worker"](
            "SPLIT", self.HEADERS, record
        )
        return result, doc, logs

    def test_new_split_uses_column_a_for_titles_and_column_b_for_latest_values(self):
        ws = FakeWorksheet()
        record = {
            "TIMESTAMP_KST": "2026-11-28 12:00:00",
            "EVENT": "WATCH_UPDATE",
            "TICKER": "SOXL",
            "DIRECTION": "BULLISH",
            "BAR_DATE": "20261127",
            "STATUS": "WATCH",
            "BUY_DECISION": "BUY1 검토",
            "DECISION": "WAIT",
            "STAGE": 1,
            "SCORE": 35,
            "SCORE_COMPLETE": False,
            "CLOSE_USD": 32.02,
            "RSI14": 32.95,
        }
        result, doc, _logs = self._run_worker(ws, record)
        self.assertTrue(result)
        self.assertEqual(doc.names, ["SPLIT"])
        self.assertEqual(ws.headers[:2], ["항목", "2026-11-28 12:00:00"])
        labels = {row[0]: row[1] for row in ws.rows}
        self.assertEqual(labels["TICKER"], "SOXL")
        self.assertEqual(labels["BUY_DECISION"], "BUY1 검토")
        self.assertEqual(labels["DECISION"], "WAIT")
        self.assertEqual(labels["RSI14"], 32.95)

    def test_each_new_snapshot_inserts_b_and_shifts_previous_b_to_c(self):
        ws = FakeWorksheet(
            headers=["항목", "2026-11-27 12:00:00"],
            rows=[
                ["TICKER", "SOXS"],
                ["BUY_DECISION", "WATCH"],
                ["RSI14", 53.3],
            ],
        )
        record = {
            "TIMESTAMP_KST": "2026-11-28 12:00:00",
            "TICKER": "SOXL",
            "BUY_DECISION": "BUY1 검토",
            "RSI14": 32.9,
        }
        result, _doc, _logs = self._run_worker(ws, record)
        self.assertTrue(result)
        self.assertEqual(ws.headers[:3], [
            "항목", "2026-11-28 12:00:00", "2026-11-27 12:00:00",
        ])
        self.assertEqual(ws.rows[0][:3], ["TICKER", "SOXL", "SOXS"])
        self.assertEqual(ws.rows[1][:3], ["BUY_DECISION", "BUY1 검토", "WATCH"])
        self.assertEqual(ws.rows[2][:3], ["RSI14", 32.9, 53.3])

    def test_horizontal_legacy_sheet_is_backed_up_and_migrated(self):
        legacy_headers = [
            "TIMESTAMP_KST", "EVENT", "TICKER", "DIRECTION", "BAR_DATE",
            "STATUS", "BUY_DECISION", "STAGE", "SCORE", "RSI14",
        ]
        old_row = [
            "2026-11-27 12:00:00", "WATCH_UPDATE", "SOXS", "BEARISH",
            "20261126", "WATCH", "BLOCKED", 1, 53, 53.3,
        ]
        ws = FakeWorksheet(
            headers=legacy_headers, col_count=20, row_count=100,
            rows=[old_row],
        )
        new_record = {
            "TIMESTAMP_KST": "2026-11-28 12:00:00",
            "EVENT": "WATCH_UPDATE", "TICKER": "SOXL",
            "DIRECTION": "BULLISH", "BAR_DATE": "20261127",
            "STATUS": "WATCH", "BUY_DECISION": "BUY1 검토",
            "STAGE": 1, "SCORE": 35, "RSI14": 32.9,
        }
        result, doc, _logs = self._run_worker(ws, new_record)
        self.assertTrue(result)
        self.assertTrue(ws.cleared)
        self.assertEqual(ws.headers[:3], [
            "항목", "2026-11-28 12:00:00", "2026-11-27 12:00:00",
        ])
        labels = {row[0]: row[1:] for row in ws.rows}
        self.assertEqual(labels["TICKER"], ["SOXL", "SOXS"])
        self.assertEqual(labels["BUY_DECISION"], ["BUY1 검토", "BLOCKED"])
        self.assertEqual(len(doc.backups), 1)
        self.assertEqual(doc.backups[0].headers, legacy_headers)
        self.assertEqual(doc.backups[0].rows, [old_row])

    def test_previous_long_form_is_backed_up_and_migrated(self):
        legacy_headers = [
            "TIMESTAMP_KST", "EVENT", "TICKER", "DIRECTION",
            "BAR_DATE", "FIELD", "VALUE",
        ]
        old_rows = [
            ["2026-11-27 12:00:00", "WATCH_UPDATE", "SOXS", "BEARISH", "20261126", "BUY_DECISION", "WATCH"],
            ["2026-11-27 12:00:00", "WATCH_UPDATE", "SOXS", "BEARISH", "20261126", "RSI14", "53.3"],
        ]
        ws = FakeWorksheet(
            headers=legacy_headers, col_count=20, row_count=100,
            rows=old_rows,
        )
        new_record = {
            "TIMESTAMP_KST": "2026-11-28 12:00:00",
            "EVENT": "WATCH_UPDATE", "TICKER": "SOXL",
            "DIRECTION": "BULLISH", "BAR_DATE": "20261127",
            "BUY_DECISION": "BUY1 검토",
        }
        result, doc, _logs = self._run_worker(ws, new_record)
        self.assertTrue(result)
        self.assertEqual(ws.headers[:3], [
            "항목", "2026-11-28 12:00:00", "2026-11-27 12:00:00",
        ])
        labels = {row[0]: row[1:] for row in ws.rows}
        self.assertEqual(labels["TICKER"], ["SOXL", "SOXS"])
        self.assertEqual(labels["BUY_DECISION"], ["BUY1 검토", "WATCH"])
        self.assertEqual(labels["RSI14"], ["", "53.3"])
        self.assertEqual(len(doc.backups), 1)

    def test_user_defined_field_rows_are_preserved(self):
        ws = FakeWorksheet(
            headers=["항목", "old"],
            rows=[
                ["TICKER", "SOXL"],
                ["", "빈 행 데이터"],
                ["사용자 메모", "보존"],
            ],
        )
        result, _doc, _logs = self._run_worker(
            ws, {"TIMESTAMP_KST": "new", "TICKER": "SOXS"}
        )
        self.assertTrue(result)
        self.assertEqual(ws.rows[1][:3], ["", "", "빈 행 데이터"])
        self.assertEqual(ws.rows[2][:3], ["사용자 메모", "", "보존"])

    def test_missing_user_created_split_sheet_is_not_silently_created(self):
        class MissingDoc:
            def worksheet(self, name):
                raise RuntimeError("missing " + name)

        logs = []
        namespace = {
            "_sheet_quota_is_blocked": lambda: False,
            "get_gspread_client": lambda: FakeClient(MissingDoc()),
            "CONFIG": {"SPREADSHEET_ID": "test-sheet-id"},
            "SHEET_LOG_INSERT_LOCK": threading.Lock(),
            "SOXL_SPLIT_SHEET_HEADERS": list(self.HEADERS),
            "log_to_file": logs.append,
            "log_event_keepalive": lambda *args, **kwargs: logs.append(
                args[1] if len(args) > 1 else ""
            ),
        }
        _load_worker(self.source, namespace)
        self.assertFalse(namespace["_soxl_audit_sheet_write_worker"](
            "SPLIT", self.HEADERS, {"EVENT": "WATCH_UPDATE"}
        ))
        self.assertTrue(any(
            "기록 실패" in item for item in logs if isinstance(item, str)
        ))

    def test_schema_is_field_list_and_buy_decision_is_present(self):
        self.assertIn('"BUY_DECISION"', self.source)
        self.assertIn('"RSI14"', self.source)
        self.assertIn('"항목"', self.source)
        self.assertIn("worksheet.insert_cols(", self.source)
        self.assertIn("col=2", self.source)

    def test_buy_decision_maps_stage_and_risk_blocks(self):
        decide = _load_buy_decision(self.source)
        self.assertEqual(decide({"ready": False, "stage": 0}), "DATA_WAIT")
        self.assertEqual(decide({"ready": True, "stage": 0}), "WAIT")
        self.assertEqual(decide({"ready": True, "stage": 1}), "WATCH")
        self.assertEqual(decide({"ready": True, "stage": 2}), "BUY1 검토")
        self.assertEqual(decide({"ready": True, "stage": 3}), "BUY2 검토")
        self.assertEqual(decide({"ready": True, "stage": 4}), "BUY3 검토")
        self.assertEqual(
            decide({"ready": True, "stage": 2, "entry_risk_block": True}),
            "BLOCKED",
        )
        self.assertEqual(
            decide({"ready": True, "stage": 3, "invalidated": True}),
            "BLOCKED",
        )

    def test_decision_column_is_a_separate_final_gate(self):
        self.assertIn('"DECISION"', self.source)
        self.assertIn("_soxl_split_entry_gate(watch)", self.source)
        self.assertIn("_soxl_split_live_entry_decision", self.source)
        self.assertIn("order_placed", self.source)
        self.assertIn("Restore the most recent completed-daily-bar candidates", self.source)
        self.assertIn("VWAP 계산 보류", self.source)

    def _load_live_decision_helpers(self):
        tree = ast.parse(self.source)
        wanted = {"_soxl_split_entry_gate", "_soxl_split_live_entry_decision"}
        nodes = [
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name in wanted
        ]
        namespace = {"pd": pd}
        exec(compile(ast.Module(body=nodes, type_ignores=[]),
                     "<soxl-split-live-decision>", "exec"), namespace)
        return namespace["_soxl_split_entry_gate"], namespace["_soxl_split_live_entry_decision"]

    def _buy1_ready_watch(self):
        return {
            "ready": True, "stage": 2, "score_complete": True,
            "entry_risk_block": False, "invalidated": False,
            "buy1_trigger_price": 100.0,
            "buy1_confirmation": {
                "drawdown_ok": True, "rsi_recovery": True, "no_new_low": True,
                "higher_closes": True, "structure_break": True,
                "volatility_ok": True, "macro_credit_ok": True, "entry_risk_ok": True,
            },
        }

    def test_decision_waits_for_intraday_5m_retest_and_vwap_reclaim(self):
        gate, live_decision = self._load_live_decision_helpers()
        watch = self._buy1_ready_watch()
        self.assertEqual(gate(watch)["decision"], "WAIT")
        now_ny = datetime(2026, 11, 30, 9, 50, tzinfo=ZoneInfo("America/New_York"))
        rows = []
        for minute in range(30, 45):
            last_five = minute >= 40
            rows.append({
                "minute_key": f"20261130{9:02d}{minute:02d}",
                "open": 100.5 if not last_five else 100.0,
                "high": 101.0 if not last_five else 102.0,
                "low": 100.0 if not last_five else 99.0,
                "close": 100.5 if not last_five else 101.0,
                "volume": 100.0,
            })
        result = live_decision(watch, pd.DataFrame(rows), now_ny)
        self.assertEqual(result["decision"], "BUY")
        self.assertGreater(result["entry_price"], result["trigger_price"])
        self.assertGreater(result["entry_price"], result["vwap"])

    def test_decision_never_buys_when_daily_data_is_incomplete_or_risk_blocked(self):
        gate, live_decision = self._load_live_decision_helpers()
        watch = self._buy1_ready_watch()
        watch["score_complete"] = False
        self.assertFalse(gate(watch)["eligible"])
        watch = self._buy1_ready_watch()
        watch["entry_risk_block"] = True
        self.assertEqual(gate(watch)["decision"], "BLOCK")
        now_ny = datetime(2026, 11, 30, 9, 50, tzinfo=ZoneInfo("America/New_York"))
        result = live_decision(watch, pd.DataFrame(), now_ny)
        self.assertEqual(result["decision"], "BLOCK")

    def test_source_version_matches_current_release(self):
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertEqual(version_line, 'VERSION = "11.28.12"')


if __name__ == "__main__":
    unittest.main()
