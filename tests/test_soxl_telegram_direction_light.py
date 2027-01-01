import ast
import re
import unittest
from pathlib import Path
from server_runtime_source import load_server_runtime_source


ROOT = Path(__file__).resolve().parents[1]


class TestTelegramDirectionLight(unittest.TestCase):

    def _inverse_telegram_filter(self):
        server = load_server_runtime_source()
        tree = ast.parse(server)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_filter_inverse_etf_telegram_message"
        )
        namespace = {"re": re}
        module = ast.Module(body=[function], type_ignores=[])
        exec(compile(module, str(ROOT / "server.py"), "exec"), namespace)
        return namespace["_filter_inverse_etf_telegram_message"]

    def test_confirmed_kor_bearish_timing_preserves_kodex_inverse_quote(self):
        message = (
            "🔴 [KOR] [DIRECTION] [DECISION ENGINE] [매매 타이밍] 매도 타이밍 확정\n"
            "• 시장 판단: 🔴 BEARISH | 알림 동작: SELL\n"
            "• 현재가: KODEX 인버스 (114800) ₩11,234 | 조회 시각: 11:34:00 KST\n"
            "• 총점: -10.49/100"
        )
        filtered, inverse_present = self._inverse_telegram_filter()(message)
        self.assertTrue(inverse_present)
        self.assertIn("• 현재가: KODEX 인버스 (114800) ₩11,234", filtered)

    def test_confirmed_usa_bearish_timing_preserves_soxs_quote(self):
        message = (
            "🔴 [USA] [DIRECTION] [DECISION ENGINE] [매매 타이밍] 매도 타이밍 확정\n"
            "• 시장 판단: 🔴 BEARISH | 알림 동작: SELL\n"
            "• 현재가: SOXS (SOXS) $32.10 | 조회 시각: 11:34:00 KST\n"
            "• 총점: -10.49/100"
        )
        filtered, inverse_present = self._inverse_telegram_filter()(message)
        self.assertTrue(inverse_present)
        self.assertIn("• 현재가: SOXS (SOXS) $32.10", filtered)

    def test_inverse_quote_outside_confirmed_timing_remains_filtered(self):
        message = "• 현재가: KODEX 인버스 (114800) ₩11,234"
        filtered, inverse_present = self._inverse_telegram_filter()(message)
        self.assertTrue(inverse_present)
        self.assertIsNone(filtered)



    def test_global_telegram_direction_light_can_be_disabled_per_message(self):
        server = load_server_runtime_source()
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        notification = (ROOT / "telegram_notification_runtime.py").read_text(encoding="utf-8")
        self.assertIn("def send_telegram_message(", notification)
        self.assertIn("execution_fill=False", notification)
        self.assertIn("if apply_direction_light:", notification)
        self.assertIn('globals().get("send_telegram_message")', runtime)
        self.assertIn("telegram_sender(message, apply_direction_light=False)", runtime)
        self.assertIn("_is_telegram_official_direction_status", notification)
        self.assertIn("USA_BOS_3M_ONLY_V1", notification)

    def test_all_outgoing_titles_move_signal_lights_before_market_labels(self):
        source = load_server_runtime_source()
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
