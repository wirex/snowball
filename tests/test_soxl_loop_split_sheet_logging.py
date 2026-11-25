import ast
import threading
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"


class FakeWorksheet:
    def __init__(self, headers=None):
        self.headers = list(headers or [])
        self.rows = []
        self.appended = []
        self.updated = []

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


class FakeSpreadsheet:
    def __init__(self, worksheet):
        self.ws = worksheet
        self.names = []

    def worksheet(self, name):
        self.names.append(name)
        if name not in ("LOOP", "SPLIT"):
            raise AssertionError("unexpected worksheet")
        return self.ws


class FakeClient:
    def __init__(self, doc):
        self.doc = doc

    def open_by_key(self, _spreadsheet_id):
        return self.doc


def _load_worker(source, namespace):
    tree = ast.parse(source)
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_soxl_audit_sheet_write_worker"
    )
    module = ast.Module(body=[function], type_ignores=[])
    exec(compile(module, "<soxl-audit-sheet-worker>", "exec"), namespace)


class TestSOXLLoopAndSplitSheetLogging(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")

    def _run_worker(self, sheet_name, headers, worksheet, record):
        doc = FakeSpreadsheet(worksheet)
        logs = []
        namespace = {
            "_sheet_quota_is_blocked": lambda: False,
            "get_gspread_client": lambda: FakeClient(doc),
            "CONFIG": {"SPREADSHEET_ID": "test-sheet-id"},
            "SHEET_LOG_INSERT_LOCK": threading.Lock(),
            "log_to_file": logs.append,
            "log_event_keepalive": lambda *args, **kwargs: logs.append(
                args[1] if len(args) > 1 else ""
            ),
        }
        _load_worker(self.source, namespace)
        result = namespace["_soxl_audit_sheet_write_worker"](
            sheet_name, headers, record
        )
        return result, doc, logs

    def test_loop_writer_targets_existing_loop_tab(self):
        headers = ["EVENT", "TICKER"]
        ws = FakeWorksheet(headers)
        result, doc, _logs = self._run_worker(
            "LOOP", ["EVENT", "TICKER", "FILL_QTY"], ws,
            {"EVENT": "BUY_FILL", "TICKER": "SOXL", "FILL_QTY": 10},
        )
        self.assertTrue(result)
        self.assertEqual(doc.names, ["LOOP"])
        row = ws.rows[-1]
        self.assertEqual(row[ws.headers.index("EVENT")], "BUY_FILL")
        self.assertEqual(row[ws.headers.index("FILL_QTY")], 10)

    def test_split_writer_targets_existing_split_tab(self):
        headers = ["TIMESTAMP_KST", "EVENT", "TICKER"]
        ws = FakeWorksheet(headers)
        result, doc, _logs = self._run_worker(
            "SPLIT", headers, ws,
            {"TIMESTAMP_KST": "2026-11-26 12:00:00", "EVENT": "WATCH_UPDATE", "TICKER": "SOXL"},
        )
        self.assertTrue(result)
        self.assertEqual(doc.names, ["SPLIT"])
        self.assertEqual(ws.rows[-1][1], "WATCH_UPDATE")

    def test_missing_user_created_sheet_is_not_silently_created(self):
        class MissingDoc:
            def worksheet(self, name):
                raise RuntimeError("missing " + name)
        logs = []
        namespace = {
            "_sheet_quota_is_blocked": lambda: False,
            "get_gspread_client": lambda: FakeClient(MissingDoc()),
            "CONFIG": {"SPREADSHEET_ID": "test-sheet-id"},
            "SHEET_LOG_INSERT_LOCK": threading.Lock(),
            "log_to_file": logs.append,
            "log_event_keepalive": lambda *args, **kwargs: logs.append(
                args[1] if len(args) > 1 else ""
            ),
        }
        _load_worker(self.source, namespace)
        self.assertFalse(namespace["_soxl_audit_sheet_write_worker"](
            "SPLIT", ["EVENT"], {"EVENT": "WATCH_UPDATE"}
        ))
        self.assertTrue(any("기록 실패" in item for item in logs if isinstance(item, str)))

    def test_split_schema_contains_required_accumulation_metrics(self):
        for field in (
            "DRAWDOWN_52W_PCT", "RSI14", "SCORE", "STAGE",
            "SOXX_DIRECTION", "SOX_DIRECTION", "MACRO_STATUS",
            "CREDIT_STRESS", "SEASONALITY_BIAS",
        ):
            self.assertIn('"' + field + '"', self.source)

    def test_lifecycle_events_are_routed_to_separate_sheets(self):
        for marker in (
            '_soxl_audit_sheet_queue("LOOP"',
            '_soxl_audit_sheet_queue("SPLIT"',
            'event="CYCLE_STARTED"', 'event="BUY_FILL"', 'else "SELL_FILL"',
            'event="CYCLE_CLOSED"', 'event="WATCH_UPDATE"', 'event="WATCH_DATA_WAIT"',
            '"event": "WAIT_STATUS"', '"event": "POSITION_STATUS"',
        ):
            self.assertIn(marker, self.source)
        self.assertNotIn('add_worksheet("LOOP")', self.source)
        self.assertNotIn('add_worksheet("SPLIT")', self.source)

    def test_loop_sheet_contains_five_stage_exit_audit_columns(self):
        for field in ("EXIT_STAGE", "EXIT_TARGET_PCT", "EXIT_SELL_PCT", "EXIT_REFERENCE_QTY", "EXIT_SOLD_QTY"):
            self.assertIn('"' + field + '"', self.source)

    def test_source_version_matches_current_release(self):
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertEqual(version_line, 'VERSION = "11.26.04"')


if __name__ == "__main__":
    unittest.main()
