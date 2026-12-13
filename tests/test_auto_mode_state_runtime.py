"""Tests for durable, fail-closed single AUTO switch persistence."""
import json
import tempfile
import unittest
from pathlib import Path

from auto_mode_state_runtime import load_auto_mode_state, save_auto_mode_state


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
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["version"], 1)
            self.assertIs(payload["enabled"], False)

    def test_legacy_v2_state_migrates_to_single_boolean_for_read_only_compatibility(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "auto_mode_state.json"
            path.write_text(json.dumps({
                "version": 2,
                "enabled": True,
                "auto1_enabled": False,
                "auto2_enabled": True,
            }), encoding="utf-8")
            self.assertTrue(load_auto_mode_state(path, default=False))

    def test_invalid_legacy_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "auto_mode_state.json"
            path.write_text(json.dumps({
                "version": 2,
                "enabled": True,
                "auto1_enabled": True,
                "auto2_enabled": "false",
            }), encoding="utf-8")
            self.assertFalse(load_auto_mode_state(path, default=False))

    def test_corrupt_or_unknown_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "auto_mode_state.json"
            path.write_text("{broken", encoding="utf-8")
            self.assertFalse(load_auto_mode_state(path, default=False))
            path.write_text(json.dumps({"version": 99, "enabled": True}), encoding="utf-8")
            self.assertFalse(load_auto_mode_state(path, default=False))
            path.write_text(json.dumps({"version": 1, "enabled": "true"}), encoding="utf-8")
            self.assertFalse(load_auto_mode_state(path, default=False))


if __name__ == "__main__":
    unittest.main()
