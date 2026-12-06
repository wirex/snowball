"""Regression tests for SETTING-controlled automatic buy allocation percentages."""
import ast
import math
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
DECISION = ROOT / "decision_engine.py"
FORECAST = ROOT / "forecast_engine.py"


def _function_node(source, name):
    tree = ast.parse(source)
    return next(
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == name
    )


class AutoBuyAllocationSettingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = SERVER.read_text(encoding="utf-8")
        cls.parser_node = _function_node(cls.server, "parse_allocation_pct_setting")
        namespace = {"math": math}
        module = ast.Module(body=[cls.parser_node], type_ignores=[])
        exec(compile(module, str(SERVER), "exec"), namespace)
        cls.parse_pct = staticmethod(namespace["parse_allocation_pct_setting"])
        cls.submit_buy = ast.get_source_segment(
            cls.server, _function_node(cls.server, "_daily_single_trade_submit_buy")
        )

    def test_percentage_parser_accepts_valid_values_including_zero(self):
        for raw, expected in (
            ("95", 95.0),
            ("50%", 50.0),
            (" 12.5 % ", 12.5),
            ("0", 0.0),
            ("100", 100.0),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(self.parse_pct(raw), expected)

    def test_percentage_parser_rejects_invalid_values(self):
        for raw in ("", None, "abc", "-0.1", "100.01", "nan", "inf"):
            with self.subTest(raw=raw):
                self.assertIsNone(self.parse_pct(raw))

    def test_setting_sync_reads_both_market_allocation_keys(self):
        self.assertIn(
            'for _allocation_key in (\n'
            '            "DECISION_ENGINE_KOR_ALLOC_PCT",\n'
            '            "DECISION_ENGINE_USA_ALLOC_PCT",',
            self.server,
        )
        self.assertIn("parse_allocation_pct_setting(_raw_allocation_pct)", self.server)
        self.assertIn("마지막 정상값 유지", self.server)
        self.assertIn('LIVE_CONFIG[_allocation_key] = _allocation_pct', self.server)

    def test_buy_sizing_uses_sheet_values_and_allows_zero_to_disable_entries(self):
        self.assertIn('LIVE_CONFIG.get("DECISION_ENGINE_KOR_ALLOC_PCT"', self.submit_buy)
        self.assertIn('LIVE_CONFIG.get("DECISION_ENGINE_USA_ALLOC_PCT"', self.submit_buy)
        self.assertIn("max(0.0, _safe_float(", self.submit_buy)
        self.assertNotIn("max(1.0, _safe_float(", self.submit_buy)

    def test_default_values_and_runtime_versions_are_synchronized(self):
        self.assertIn('"DECISION_ENGINE_KOR_ALLOC_PCT": 95.0', self.server)
        self.assertIn('"DECISION_ENGINE_USA_ALLOC_PCT": 50.0', self.server)
        server_version = re.search(r'^# Version: ([0-9.]+)$', self.server, re.M).group(1)
        self.assertRegex(server_version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f'VERSION = "{server_version}"', self.server)
        self.assertIn(f'VERSION = "{server_version}"', DECISION.read_text(encoding="utf-8"))
        self.assertIn(f'VERSION = "{server_version}"', FORECAST.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
