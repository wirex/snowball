"""Telegram command market selection follows worksheet mode, not AUTO routing state."""
import unittest

from telegram_commands_runtime import resolve_telegram_command_market


class TelegramCommandMarketSelectionTests(unittest.TestCase):
    def test_explicit_usa_worksheet_mode_needs_no_country_argument(self):
        mode, parts, error = resolve_telegram_command_market(
            ["/bu", "inv"],
            {
                "SHEET_CURRENT_MODE": "USA",
                "RAW_CURRENT_MODE": "USA",
                "CURRENT_MODE": "KOR",
            },
        )
        self.assertEqual(mode, "USA")
        self.assertEqual(parts, ["/bu", "inv"])
        self.assertEqual(error, "")

    def test_explicit_kor_worksheet_mode_overrides_stale_usa_runtime_route(self):
        mode, parts, error = resolve_telegram_command_market(
            ["/se"],
            {
                "SHEET_CURRENT_MODE": "KOR",
                "RAW_CURRENT_MODE": "KOR",
                "CURRENT_MODE": "USA",
            },
        )
        self.assertEqual(mode, "KOR")
        self.assertEqual(parts, ["/se"])
        self.assertEqual(error, "")

    def test_manual_mode_override_takes_precedence_over_worksheet(self):
        mode, parts, error = resolve_telegram_command_market(
            ["/bu", "inv"],
            {
                "MANUAL_MODE_OVERRIDE": "USA",
                "SHEET_CURRENT_MODE": "KOR",
                "RAW_CURRENT_MODE": "KOR",
                "CURRENT_MODE": "KOR",
            },
        )
        self.assertEqual(mode, "USA")
        self.assertEqual(parts, ["/bu", "inv"])
        self.assertEqual(error, "")

    def test_auto_requires_country_even_when_runtime_is_temporarily_usa(self):
        mode, parts, error = resolve_telegram_command_market(
            ["/bu", "inv"],
            {
                "SHEET_CURRENT_MODE": "AUTO",
                "RAW_CURRENT_MODE": "AUTO",
                "CURRENT_MODE": "USA",
            },
        )
        self.assertEqual(mode, "AUTO")
        self.assertEqual(parts, ["/bu", "inv"])
        self.assertIn("국가를 명시", error)

    def test_auto_accepts_country_prefix_for_manual_buy(self):
        mode, parts, error = resolve_telegram_command_market(
            ["/bu", "usa", "inv"],
            {
                "SHEET_CURRENT_MODE": "AUTO",
                "RAW_CURRENT_MODE": "AUTO",
                "CURRENT_MODE": "KOR",
            },
        )
        self.assertEqual(mode, "USA")
        self.assertEqual(parts, ["/bu", "inv"])
        self.assertEqual(error, "")

    def test_auto_accepts_country_prefix_for_full_market_sell(self):
        mode, parts, error = resolve_telegram_command_market(
            ["/se", "kor"],
            {
                "SHEET_CURRENT_MODE": "AUTO",
                "RAW_CURRENT_MODE": "AUTO",
                "CURRENT_MODE": "USA",
            },
        )
        self.assertEqual(mode, "KOR")
        self.assertEqual(parts, ["/se"])
        self.assertEqual(error, "")

    def test_auto_accepts_country_prefix_for_limit_sell(self):
        mode, parts, error = resolve_telegram_command_market(
            ["/se", "usa", "inv", "32.50"],
            {"SHEET_CURRENT_MODE": "AUTO", "RAW_CURRENT_MODE": "AUTO"},
        )
        self.assertEqual(mode, "USA")
        self.assertEqual(parts, ["/se", "inv", "32.50"])
        self.assertEqual(error, "")

    def test_auto_accepts_country_prefix_for_switch_and_range(self):
        mode, parts, error = resolve_telegram_command_market(
            ["/sw", "usa", "inv"],
            {"SHEET_CURRENT_MODE": "AUTO", "RAW_CURRENT_MODE": "AUTO"},
        )
        self.assertEqual((mode, parts, error), ("USA", ["/sw", "inv"], ""))

        mode, parts, error = resolve_telegram_command_market(
            ["/rg", "kor", "4000", "5000"],
            {"SHEET_CURRENT_MODE": "AUTO", "RAW_CURRENT_MODE": "AUTO"},
        )
        self.assertEqual((mode, parts, error), ("KOR", ["/rg", "4000", "5000"], ""))

    def test_handler_resolves_worksheet_market_before_ticker_mapping(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / "telegram_commands_runtime.py").read_text(encoding="utf-8")
        handler_start = source.index("def handle_telegram_command(")
        handler_end = source.index("def install_telegram_commands(", handler_start)
        handler = source[handler_start:handler_end]
        resolver_at = handler.index("resolve_telegram_command_market(")
        ticker_mapping_at = handler.index('target_lev = USA_LEV if mode == "USA" else KOR_LEV')
        self.assertLess(resolver_at, ticker_mapping_at)
        self.assertIn('LIVE_CONFIG.get("SHEET_CURRENT_MODE")', source)
        self.assertNotIn('mode = LIVE_CONFIG.get("CURRENT_MODE", "KOR")', handler)

    def test_none_mode_blocks_market_scoped_commands(self):
        mode, parts, error = resolve_telegram_command_market(
            ["/se"],
            {"SHEET_CURRENT_MODE": "NONE", "RAW_CURRENT_MODE": "NONE"},
        )
        self.assertEqual(mode, "NONE")
        self.assertIn("NONE", error)


if __name__ == "__main__":
    unittest.main()
