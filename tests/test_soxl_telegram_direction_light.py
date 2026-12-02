import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestTelegramDirectionLight(unittest.TestCase):


    def test_global_telegram_direction_light_can_be_disabled_per_message(self):
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("def send_telegram_message(", server)
        self.assertIn("execution_fill=False", server)
        self.assertIn("if apply_direction_light:", server)
        self.assertIn("send_telegram_message(message, apply_direction_light=False)", runtime)

    def test_all_outgoing_titles_move_signal_lights_before_market_labels(self):
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("normalize_telegram_market_title", source)
        self.assertIn("move_telegram_title_lights_to_front", source)
        self.assertIn("if apply_direction_light:", source)
        self.assertIn(
            "telegram_msg = normalize_telegram_market_title(telegram_msg)",
            source,
        )
        light_position = source.index(
            "telegram_msg = prepend_telegram_direction_light("
        )
        fill_restore_position = source.index("if _verified_trade_fill:")
        fill_light_position = source.index(
            "telegram_msg = prepend_telegram_direction_light(",
            fill_restore_position,
        )
        title_position = source.index(
            "telegram_msg = normalize_telegram_market_title(telegram_msg)"
        )
        move_position = source.index(
            "telegram_msg = move_telegram_title_lights_to_front(telegram_msg)"
        )
        html_position = source.index("telegram_msg = escape_telegram_html(telegram_msg)")
        self.assertLess(light_position, fill_restore_position)
        self.assertLess(fill_restore_position, fill_light_position)
        self.assertLess(fill_light_position, title_position)
        self.assertLess(title_position, move_position)
        self.assertLess(move_position, html_position)


if __name__ == "__main__":
    unittest.main()
