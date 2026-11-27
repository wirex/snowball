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

    def test_all_outgoing_titles_use_market_first_normalization(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("normalize_telegram_market_title", source)
        self.assertIn(
            "telegram_msg = normalize_telegram_market_title(telegram_msg)",
            source,
        )
        light_position = source.index(
            "telegram_msg = prepend_telegram_direction_light("
        )
        title_position = source.index(
            "telegram_msg = normalize_telegram_market_title(telegram_msg)"
        )
        html_position = source.index("telegram_msg = escape_telegram_html(telegram_msg)")
        self.assertLess(light_position, title_position)
        self.assertLess(title_position, html_position)

    def test_soxl_alert_still_uses_shared_telegram_transport(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("message = format_soxl_accumulation_alert(result)", source)
        self.assertIn(
            "send_telegram_message(message, apply_direction_light=False)",
            source,
        )


if __name__ == "__main__":
    unittest.main()
