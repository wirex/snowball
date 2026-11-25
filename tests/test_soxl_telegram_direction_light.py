import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestSOXLTelegramDirectionLight(unittest.TestCase):
    def test_global_telegram_direction_light_can_be_disabled_per_message(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn(
            "def send_telegram_message(msg, manual_command=False, apply_direction_light=True):",
            source,
        )
        self.assertIn("if apply_direction_light:", source)
        self.assertIn(
            "send_telegram_message(message, apply_direction_light=False)",
            source,
        )

    def test_soxl_alert_still_uses_shared_telegram_transport(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("message = format_soxl_accumulation_alert(result)", source)
        self.assertIn(
            "send_telegram_message(message, apply_direction_light=False)",
            source,
        )


if __name__ == "__main__":
    unittest.main()
