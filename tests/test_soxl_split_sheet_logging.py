import ast
import threading
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"


class FakeWorksheet:
    def __init__(self, headers=None, col_count=15, row_count=2):
        self.headers = list(headers or [])
        self.rows = []
        self.appended = []
        self.updated = []
        self.col_count = max(int(col_count), len(self.headers))
        self.row_count = int(row_count)

    def add_cols(self, count):
        self.col_count += int(count)

    def add_rows(self, count):
        self.row_count += int(count)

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
        if name != "SPLIT":
            raise AssertionError("only SPLIT observer worksheet is supported")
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
            "log_to_file": logs.append,
            "log_event_keepalive": lambda *args, **kwargs: logs.append(
                args[1] if len(args) > 1 else ""
            ),
        }
        _load_worker(self.source, namespace)
        result = namespace["_soxl_audit_sheet_write_worker"]("SPLIT", headers, record)
        return result, doc, logs

    def test_split_writer_targets_existing_split_tab(self):
        headers = ["TIMESTAMP_KST", "EVENT", "TICKER"]
        ws = FakeWorksheet(headers)
        result, doc, _logs = self._run_worker(
            headers, ws,
            {"TIMESTAMP_KST": "2026-11-26 12:00:00", "EVENT": "WATCH_UPDATE", "TICKER": "SOXL"},
        )
        self.assertTrue(result)
        self.assertEqual(doc.names, ["SPLIT"])
        self.assertEqual(ws.rows[-1][1], "WATCH_UPDATE")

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

    def test_split_writer_expands_15_column_2_row_grid_before_writing(self):
        headers = [f"FIELD_{index}" for index in range(1, 52)]
        ws = FakeWorksheet(headers[:15], col_count=15, row_count=2)
        result, _doc, _logs = self._run_worker(
            headers, ws,
            {"FIELD_16": "P_VALUE", "FIELD_51": "AY_VALUE"},
        )
        self.assertTrue(result)
        self.assertEqual(ws.col_count, 51)
        self.assertEqual(ws.row_count, 1000)
        self.assertEqual(ws.headers[15], "FIELD_16")
        self.assertEqual(ws.headers[50], "FIELD_51")
        self.assertEqual(ws.rows[-1][15], "P_VALUE")
        self.assertEqual(ws.rows[-1][50], "AY_VALUE")

    def test_split_writer_preserves_unmatched_existing_headers_and_expands_past_ay(self):
        headers = [f"FIELD_{index}" for index in range(1, 52)]
        existing = [f"CUSTOM_{index}" for index in range(1, 16)]
        ws = FakeWorksheet(existing, col_count=15, row_count=2)
        result, _doc, _logs = self._run_worker(
            headers, ws,
            {"FIELD_1": "FIRST_VALUE", "FIELD_51": "LAST_VALUE"},
        )
        self.assertTrue(result)
        self.assertEqual(ws.col_count, 66)
        self.assertEqual(ws.row_count, 1000)
        self.assertEqual(ws.headers[:15], existing)
        self.assertEqual(ws.headers[15], "FIELD_1")
        self.assertEqual(ws.headers[65], "FIELD_51")
        self.assertEqual(ws.rows[-1][15], "FIRST_VALUE")
        self.assertEqual(ws.rows[-1][65], "LAST_VALUE")

    def test_split_schema_contains_required_accumulation_metrics(self):
        for field in (
            "DRAWDOWN_52W_PCT", "RSI14", "SCORE", "STAGE", "BUY_DECISION",
            "SOXX_DIRECTION", "SOX_DIRECTION", "MACRO_STATUS",
            "CREDIT_STRESS", "SEASONALITY_BIAS",
        ):
            self.assertIn('"' + field + '"', self.source)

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

    def test_split_row_logs_buy_decision(self):
        headers = ["TIMESTAMP_KST", "STATUS", "BUY_DECISION"]
        ws = FakeWorksheet(headers)
        result, _doc, _logs = self._run_worker(
            headers, ws,
            {
                "TIMESTAMP_KST": "2026-11-28 12:00:00",
                "STATUS": "BUY1_READY",
                "BUY_DECISION": "BUY1 검토",
            },
        )
        self.assertTrue(result)
        self.assertEqual(ws.rows[-1][2], "BUY1 검토")

    def test_removed_loop_has_no_separate_sheet_writer(self):
        self.assertNotIn('_soxl_audit_sheet_queue("LOOP"', self.source)
        self.assertIn('_soxl_audit_sheet_queue("SPLIT"', self.source)
        self.assertNotIn("SOXL_LOOP_SHEET_HEADERS", self.source)

    def test_source_version_matches_current_release(self):
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertEqual(version_line, 'VERSION = "11.28.08"')


if __name__ == "__main__":
    unittest.main()
