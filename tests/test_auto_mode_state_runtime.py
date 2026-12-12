"""Tests for durable, fail-closed AUTO switch persistence."""
import json
import tempfile
import unittest
from pathlib import Path

from auto_mode_state_runtime import (
    load_auto_mode_state,
    save_auto_mode_state,
    save_auto_strategy_state,
)


class AutoModeStateRuntimeTests(unittest.TestCase):
    def test_missing_state_uses_safe_default_off(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "auto_mode_state.json"
            self.assertFalse(load_auto_mode_state(path, default=False))
            self.assertTrue(load_auto_mode_state(path, default=True))

    def test_explicit_on_and_off_round_trip(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "auto_mode_state.json"
            self.assertTrue(save_auto_mode_state(path, True))
            self.assertTrue(load_auto_mode_state(path, default=False))
            self.assertTrue(save_auto_mode_state(path, False))
            self.assertFalse(load_auto_mode_state(path, default=True))

    def test_independent_auto1_auto2_switches_persist_and_share_or_gate(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "auto_mode_state.json"

            self.assertTrue(save_auto_strategy_state(path, True, False))
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(payload["auto1_enabled"])
            self.assertFalse(payload["auto2_enabled"])
            self.assertTrue(payload["enabled"])
            self.assertTrue(load_auto_mode_state(path, default=False))

            self.assertTrue(save_auto_strategy_state(path, False, True))
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertFalse(payload["auto1_enabled"])
            self.assertTrue(payload["auto2_enabled"])
            self.assertTrue(payload["enabled"])
            self.assertTrue(load_auto_mode_state(path, default=False))

            self.assertTrue(save_auto_strategy_state(path, False, False))
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertFalse(payload["enabled"])
            self.assertFalse(load_auto_mode_state(path, default=True))

    def test_invalid_v2_strategy_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "auto_mode_state.json"
            path.write_text(
                json.dumps({
                    "version": 2,
                    "enabled": True,
                    "auto1_enabled": True,
                    "auto2_enabled": "false",
                }),
                encoding="utf-8",
            )
            self.assertFalse(load_auto_mode_state(path, default=False))

    def test_corrupt_or_unknown_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "auto_mode_state.json"
            path.write_text("{broken", encoding="utf-8")
            self.assertFalse(load_auto_mode_state(path, default=False))
            path.write_text(
                json.dumps({"version": 99, "enabled": True}),
                encoding="utf-8",
            )
            self.assertFalse(load_auto_mode_state(path, default=False))
            path.write_text(
                json.dumps({"version": 1, "enabled": "true"}),
                encoding="utf-8",
            )
            self.assertFalse(load_auto_mode_state(path, default=False))


if __name__ == "__main__":
    unittest.main()
