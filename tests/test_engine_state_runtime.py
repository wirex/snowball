"""Tests for versioned engine-state persistence and recovery ownership."""
import json
import os
import tempfile
import unittest

from engine_state_runtime import install_engine_state_runtime


class EngineStateRuntimeTests(unittest.TestCase):
    def _install(self, path):
        messages = []
        def read_state(file_path):
            with open(file_path, "r", encoding="utf-8") as handle:
                return json.load(handle)
        namespace = {
            "os": os,
            "STATE_PATH": path,
            "read_json_state_file": read_state,
            "log_to_file": messages.append,
        }
        namespace.update(install_engine_state_runtime(namespace))
        return namespace, messages

    def test_installer_binds_all_functions_to_shared_server_namespace(self):
        namespace = {}
        installed = install_engine_state_runtime(namespace)
        self.assertEqual(
            set(installed),
            {"_load_engine_state_document", "save_engine_state", "apply_saved_engine_state"},
        )
        namespace.update(installed)
        for function in installed.values():
            self.assertIs(function.__globals__, namespace)

    def test_missing_state_file_returns_version_two_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            namespace, _ = self._install(os.path.join(tmp, "trading_state.json"))
            self.assertEqual(
                namespace["_load_engine_state_document"](),
                {"version": 2, "updated_at": "", "sessions": {}},
            )

    def test_version_two_document_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "trading_state.json")
            payload = {
                "version": 2,
                "updated_at": "2026-12-01T12:00:00+09:00",
                "sessions": {
                    "KOR": {"session_date": "2026-12-01", "TREND_DIRECTION": "BULLISH"},
                    "USA": {"session_date": "2026-11-30", "TREND_DIRECTION": "BEARISH"},
                },
            }
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            namespace, _ = self._install(path)
            self.assertEqual(namespace["_load_engine_state_document"](), payload)

    def test_legacy_single_market_state_migrates_to_version_two_bucket(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "trading_state.json")
            legacy = {
                "CURRENT_MODE": "USA",
                "ts": 123.0,
                "session_date": "2026-11-30",
                "TREND_DIRECTION": "BEARISH",
                "AI_TREND_DIRECTION": "BULLISH",
                "PENDING_SIGNAL": "SELL",
                "PENDING_COUNT": 1,
                "ST_FLIP_TS": 42.0,
            }
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(legacy, handle)
            namespace, _ = self._install(path)
            migrated = namespace["_load_engine_state_document"]()
            self.assertEqual(migrated["version"], 2)
            self.assertEqual(migrated["sessions"]["USA"]["TREND_DIRECTION"], "BEARISH")
            self.assertEqual(migrated["sessions"]["USA"]["AI_TREND_DIRECTION"], "BULLISH")
            self.assertEqual(migrated["sessions"]["USA"]["PENDING_SIGNAL"], "SELL")
            self.assertEqual(migrated["sessions"]["USA"]["PENDING_COUNT"], 1)
            self.assertEqual(migrated["sessions"]["USA"]["ST_FLIP_TS"], 42.0)
            self.assertNotIn("KOR", migrated["sessions"])


if __name__ == "__main__":
    unittest.main()
