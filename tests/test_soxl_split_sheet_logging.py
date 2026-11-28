import ast
import threading
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"


class FakeWorksheet:
    def __init__(self, headers=None, col_count=15, row_count=2, rows=None, title="SPLIT"):
        self.headers = list(headers or [])
        self.rows = [list(row) for row in (rows or [])]
        self.appended = []
        self.updated = []
        self.cleared = False
        self.title = title
        self.col_count = max(int(col_count), len(self.headers))
        self.row_count = int(row_count)

    def add_cols(self, count):
        self.col_count += int(count)

    def add_rows(self, count):
        self.row_count += int(count)

    def get_all_values(self):
        return ([list(self.headers)] if self.headers else []) + [list(row) for row in self.rows]

    def row_values(self, row):
        return list(self.headers) if row == 1 else []

    def update_cell(self, row, col, value):
        self.updated.append((row, col, value))
        while len(self.headers) < col:
            self.headers.append("")
        self.headers[col - 1] = value

    def append_row(self, values, value_input_option=None):
        values = list(values)
        self.appended.append((values, value_input_option))
        if not self.headers:
            self.headers = list(values)
        else:
            self.rows.append(values)

    def append_rows(self, values, value_input_option=None):
        for row in values:
            self.append_row(row, value_input_option=value_input_option)

    def clear(self):
        self.cleared = True
        self.headers = []
        self.rows = []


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
            headers=[], col_count=cols, row_count=rows, title=title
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
        "_soxl_split_append_rows",
        "_soxl_split_vertical_record_rows",
        "_soxl_split_legacy_to_vertical_rows",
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
    VERTICAL_HEADERS = [
        "TIMESTAMP_KST", "EVENT", "TICKER", "DIRECTION",
        "BAR_DATE", "FIELD", "VALUE",
    ]

    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")

    def _run_worker(self, headers, worksheet, record):
        doc = FakeSpreadsheet(worksheet)
        logs = []
        namespace = {
            "_sheet_quota_is_blocked": lambda: False,
            "get_gspread_client": lambda: FakeClient(doc),
            "CONFIG": {"SPREADSHEET_ID": "test-sheet-id"},
            "SHEET_LOG_INSERT_LOCK": threading.Lock(),
            "SOXL_SPLIT_SHEET_HEADERS": list(self.VERTICAL_HEADERS),
            "log_to_file": logs.append,
            "log_event_keepalive": lambda *args, **kwargs: logs.append(
                args[1] if len(args) > 1 else ""
            ),
        }
        _load_worker(self.source, namespace)
        result = namespace["_soxl_audit_sheet_write_worker"](
            "SPLIT", self.VERTICAL_HEADERS, record
        )
        return result, doc, logs

    def test_split_writer_stores_each_metric_as_a_vertical_row(self):
        ws = FakeWorksheet(self.VERTICAL_HEADERS, col_count=7, row_count=20)
        record = {
            "TIMESTAMP_KST": "2026-11-28 12:00:00",
            "EVENT": "WATCH_UPDATE",
            "TICKER": "SOXL",
            "DIRECTION": "BULLISH",
            "BAR_DATE": "20261127",
            "STATUS": "WATCH",
            "BUY_DECISION": "BUY1 검토",
            "RSI14": 32.95,
        }
        result, doc, _logs = self._run_worker(self.VERTICAL_HEADERS, ws, record)
        self.assertTrue(result)
        self.assertEqual(doc.names, ["SPLIT"])
        self.assertEqual(len(ws.rows), 3)
        self.assertEqual(ws.rows[0], [
            "2026-11-28 12:00:00", "WATCH_UPDATE", "SOXL",
            "BULLISH", "20261127", "STATUS", "WATCH",
        ])
        self.assertEqual(ws.rows[1][5:], ["BUY_DECISION", "BUY1 검토"])
        self.assertEqual(ws.rows[2][5:], ["RSI14", 32.95])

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
            "SOXL_SPLIT_SHEET_HEADERS": list(self.VERTICAL_HEADERS),
            "log_to_file": logs.append,
            "log_event_keepalive": lambda *args, **kwargs: logs.append(
                args[1] if len(args) > 1 else ""
            ),
        }
        _load_worker(self.source, namespace)
        self.assertFalse(namespace["_soxl_audit_sheet_write_worker"](
            "SPLIT", self.VERTICAL_HEADERS, {"EVENT": "WATCH_UPDATE"}
        ))
        self.assertTrue(any("기록 실패" in item for item in logs if isinstance(item, str)))

    def test_legacy_horizontal_sheet_is_backed_up_and_migrated(self):
        legacy_headers = [
            "TIMESTAMP_KST", "EVENT", "TICKER", "DIRECTION", "BAR_DATE",
            "STATUS", "STAGE", "BUY_DECISION", "SCORE",
        ]
        legacy_row = [
            "2026-11-27 10:00:00", "WATCH_UPDATE", "SOXS", "BEARISH",
            "20261126", "WATCH", "1", "BLOCKED", "53",
        ]
        ws = FakeWorksheet(
            legacy_headers, col_count=len(legacy_headers), row_count=30,
            rows=[legacy_row],
        )
        new_record = {
            "TIMESTAMP_KST": "2026-11-28 12:00:00",
            "EVENT": "WATCH_UPDATE",
            "TICKER": "SOXL",
            "DIRECTION": "BULLISH",
            "BAR_DATE": "20261127",
            "STATUS": "WATCH",
            "BUY_DECISION": "WATCH",
        }
        result, doc, _logs = self._run_worker(legacy_headers, ws, new_record)
        self.assertTrue(result)
        self.assertEqual(ws.headers, self.VERTICAL_HEADERS)
        self.assertTrue(ws.cleared)
        self.assertEqual(len(doc.backups), 1)
        backup = doc.backups[0]
        self.assertEqual(backup.headers, legacy_headers)
        self.assertEqual(backup.rows, [legacy_row])

        migrated = {
            row[5]: row[6] for row in ws.rows
            if row[2] == "SOXS" and row[4] == "20261126"
        }
        self.assertEqual(migrated["STATUS"], "WATCH")
        self.assertEqual(migrated["STAGE"], "1")
        self.assertEqual(migrated["BUY_DECISION"], "BLOCKED")
        self.assertEqual(migrated["SCORE"], "53")
        self.assertTrue(any(row[2] == "SOXL" and row[5] == "BUY_DECISION" for row in ws.rows))

    def test_vertical_sheet_preserves_custom_columns(self):
        headers = self.VERTICAL_HEADERS + ["MY_NOTE"]
        ws = FakeWorksheet(headers, col_count=8, row_count=20)
        record = {
            "TIMESTAMP_KST": "2026-11-28 12:00:00",
            "EVENT": "WATCH_UPDATE",
            "TICKER": "SOXL",
            "DIRECTION": "BULLISH",
            "BAR_DATE": "20261127",
            "BUY_DECISION": "BUY1 검토",
        }
        result, _doc, _logs = self._run_worker(headers, ws, record)
        self.assertTrue(result)
        self.assertEqual(ws.headers[-1], "MY_NOTE")
        self.assertEqual(ws.rows[0][-1], "")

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

    def test_split_schema_contains_vertical_headers_and_buy_decision(self):
        for field in self.VERTICAL_HEADERS:
            self.assertIn('"' + field + '"', self.source)
        self.assertIn('"BUY_DECISION"', self.source)

    def test_no_loop_sheet_writer_is_reintroduced(self):
        self.assertNotIn('_soxl_audit_sheet_queue("LOOP"', self.source)
        self.assertIn('_soxl_audit_sheet_queue("SPLIT"', self.source)
        self.assertNotIn("SOXL_LOOP_SHEET_HEADERS", self.source)

    def test_source_version_matches_current_release(self):
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertEqual(version_line, 'VERSION = "11.28.09"')


if __name__ == "__main__":
    unittest.main()
