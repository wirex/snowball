"""Unit tests for shared JSON persistence and market state bucket helpers."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from state_persistence_runtime import install_state_persistence_runtime


class StatePersistenceRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.namespace = {"json": json, "os": os}
        self.functions = install_state_persistence_runtime(self.namespace)
        self.namespace.update(self.functions)

    def test_installer_rebinds_all_shared_helpers(self):
        self.assertEqual(
            set(self.functions),
            {
                "read_json_state_file",
                "write_json_state_file_atomic",
                "set_market_state_bucket",
                "remove_market_state_bucket",
            },
        )
        self.assertTrue(
            all(function.__globals__ is self.namespace for function in self.functions.values())
        )

    def test_read_json_state_file_reads_existing_state_and_propagates_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            path.write_text('{"positions":{"SOXL":{"qty":3}}}', encoding="utf-8")
            loaded = self.functions["read_json_state_file"](str(path))
            self.assertEqual(loaded["positions"]["SOXL"]["qty"], 3)
            with self.assertRaises(FileNotFoundError):
                self.functions["read_json_state_file"](str(path.with_name("missing.json")))

    def test_atomic_writer_preserves_json_options_and_replaces_target(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "state.json"
            state = {"시장": "KOR", "saved_at": object()}
            self.functions["write_json_state_file_atomic"](
                str(path), state, ensure_ascii=False, indent=2, default=str, fsync=True
            )
            loaded = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["시장"], "KOR")
            self.assertIn("object at", loaded["saved_at"])
            self.assertFalse(Path(str(path) + ".tmp").exists())

    def test_compact_json_format_and_fsync_opt_out_are_supported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "compact.json"
            self.functions["write_json_state_file_atomic"](
                str(path), {"a": 1, "b": 2}, indent=None, separators=(",", ":"), fsync=False
            )
            self.assertEqual(path.read_text(encoding="utf-8"), '{"a":1,"b":2}')

    def test_set_market_state_bucket_changes_only_requested_market(self):
        original = {
            "KOR": {"direction": "BULLISH"},
            "USA": {"direction": "BEARISH"},
            "OTHER": 7,
        }
        updated = self.functions["set_market_state_bucket"](
            original, "kor", {"direction": "WAIT"}
        )
        self.assertEqual(updated["KOR"], {"direction": "WAIT"})
        self.assertEqual(updated["USA"], {"direction": "BEARISH"})
        self.assertEqual(updated["OTHER"], 7)
        self.assertEqual(original["KOR"], {"direction": "BULLISH"})
        self.assertIsNot(updated, original)

    def test_remove_market_state_bucket_changes_only_requested_market(self):
        original = {"KOR": {"risk": 1}, "USA": {"risk": 2}, "OTHER": 7}
        updated = self.functions["remove_market_state_bucket"](original, "KOR")
        self.assertNotIn("KOR", updated)
        self.assertEqual(updated["USA"], {"risk": 2})
        self.assertEqual(updated["OTHER"], 7)
        self.assertIn("KOR", original)

    def test_market_bucket_helpers_reject_unknown_market(self):
        with self.assertRaises(ValueError):
            self.functions["set_market_state_bucket"]({}, "AUTO", {})
        with self.assertRaises(ValueError):
            self.functions["remove_market_state_bucket"]({}, "AUTO")


if __name__ == "__main__":
    unittest.main()
