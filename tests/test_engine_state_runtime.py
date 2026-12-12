"""Session metadata persistence; automatic direction is owned by Vertex V3."""
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from engine_state_runtime import install_engine_state_runtime


def _read(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _write(path, document, ensure_ascii=False, indent=2, fsync=False):
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=ensure_ascii, indent=indent)
        if fsync:
            handle.flush()
            os.fsync(handle.fileno())
    os.replace(temp, path)


class EngineStateRuntimeTests(unittest.TestCase):
    def _install(self, path):
        namespace = {
            "os": os, "time": time, "datetime": datetime, "ZoneInfo": ZoneInfo,
            "threading": threading, "STATE_PATH": path,
            "STATE_SAVE_LOCK": threading.Lock(),
            "LIVE_CONFIG": {"CURRENT_MODE": "USA", "_ENGINE_RESET_DATE": {"USA": "20261212"}},
            "_session_date": lambda mode: "20261212",
            "read_json_state_file": _read, "write_json_state_file_atomic": _write,
            "log_to_file": lambda _message: None,
        }
        namespace.update(install_engine_state_runtime(namespace))
        return namespace

    def test_installer_binds_session_metadata_functions(self):
        namespace = {}
        installed = install_engine_state_runtime(namespace)
        self.assertEqual(set(installed), {"_load_engine_state_document", "save_engine_state", "apply_saved_engine_state"})
        namespace.update(installed)
        self.assertTrue(all(fn.__globals__ is namespace for fn in installed.values()))

    def test_missing_file_returns_empty_v3_metadata_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            ns = self._install(os.path.join(tmp, "trading_state.json"))
            self.assertEqual(ns["_load_engine_state_document"](), {"version": 3, "updated_at": "", "sessions": {}})

    def test_legacy_direction_and_indicator_fields_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "trading_state.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"version": 2, "sessions": {"USA": {
                    "session_date": "20261212", "CURRENT_MODE": "USA",
                    "TREND_DIRECTION": "BEARISH", "AI_TREND_DIRECTION": "BULLISH",
                    "EMA520_STATE": {"direction": "BEARISH"}, "ENGINE_SESSION": "USA:20261212",
                    "SESSION_OPEN_RESET_KEY": "USA:OPEN",
                }}}, handle)
            ns = self._install(path)
            loaded = ns["_load_engine_state_document"]()
            item = loaded["sessions"]["USA"]
            self.assertEqual(loaded["version"], 3)
            self.assertEqual(item["ENGINE_SESSION"], "USA:20261212")
            self.assertNotIn("TREND_DIRECTION", item)
            self.assertNotIn("AI_TREND_DIRECTION", item)
            self.assertNotIn("EMA520_STATE", item)

    def test_flat_legacy_strategy_state_is_not_migrated_into_current_direction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "trading_state.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"CURRENT_MODE": "USA", "TREND_DIRECTION": "BEARISH", "PENDING_SIGNAL": "SELL"}, handle)
            ns = self._install(path)
            self.assertEqual(ns["_load_engine_state_document"](), {"version": 3, "updated_at": "", "sessions": {}})

    def test_save_and_restore_persist_session_markers_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "trading_state.json")
            ns = self._install(path)
            ns["LIVE_CONFIG"].update({
                "CURRENT_MODE": "USA", "_ENGINE_SESSION": "USA:20261212",
                "SESSION_OPEN_RESET_KEY": "USA:OPEN:20261212",
                "SESSION_CLOSE_RESET_KEY": "USA:CLOSE:20261212",
                "_USA_OPEN_WARMUP_SESSION_KEY": "USA:WARMUP:20261212",
                "_USA_OPEN_WARMUP_RELEASED_KEY": "USA:READY:20261212",
                "TREND_DIRECTION": "BEARISH", "EMA520_STATE": {"x": 1},
            })
            self.assertTrue(ns["save_engine_state"]())
            saved = _read(path)
            item = saved["sessions"]["USA"]
            self.assertEqual(saved["version"], 3)
            self.assertEqual(item["ENGINE_SESSION"], "USA:20261212")
            self.assertNotIn("TREND_DIRECTION", item)
            self.assertNotIn("EMA520_STATE", item)
            ns["LIVE_CONFIG"].clear()
            self.assertEqual(ns["apply_saved_engine_state"]("USA"), "restored")
            self.assertEqual(ns["LIVE_CONFIG"]["_ENGINE_SESSION"], "USA:20261212")
            self.assertEqual(ns["LIVE_CONFIG"]["SESSION_OPEN_RESET_KEY"], "USA:OPEN:20261212")
            self.assertFalse(ns["LIVE_CONFIG"]["_STATE_RESTORED"])
            self.assertEqual(ns["LIVE_CONFIG"]["_STATE_RESTORED_DIRECTION"], "NEUTRAL")

    def test_old_session_metadata_is_not_restored_as_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "trading_state.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"version": 3, "sessions": {"USA": {"session_date": "20261211", "ENGINE_SESSION": "USA:20261211"}}}, handle)
            ns = self._install(path)
            self.assertEqual(ns["apply_saved_engine_state"]("USA"), "stale")
            self.assertNotIn("_ENGINE_SESSION", ns["LIVE_CONFIG"])


if __name__ == "__main__":
    unittest.main()
