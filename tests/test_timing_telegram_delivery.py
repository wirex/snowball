import ast
import unittest
from pathlib import Path


class TestDecisionEngineTelegramDelivery(unittest.TestCase):
    def test_notifier_maps_direction_and_second_neutral_total_score_to_buy_sell(self):
        path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(
            item for item in tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name == "_market_regime_notify_direction_change"
        )
        function_source = ast.get_source_segment(source, node)
        self.assertIn('action = "BUY" if direction == "BULLISH" else "SELL"', function_source)
        self.assertIn("telegram_neutral_count", function_source)
        self.assertIn("telegram_neutral_score", function_source)
        self.assertIn("if delta > 0:", function_source)
        self.assertIn("elif delta < 0:", function_source)
        self.assertIn("send_telegram_message(message", function_source)
        self.assertNotIn("is_regular_auto_trade_session", function_source)
        self.assertNotIn("is_trade_time_allowed", function_source)
        self.assertNotIn("get_usa_session", function_source)

    def test_notifier_runs_from_publisher_but_full_status_is_not_sent(self):
        path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def _market_regime_publish_status(")
        end = source.index("def _market_regime_try_buy(", start)
        publisher = source[start:end]
        self.assertIn("_market_regime_notify_direction_change(", publisher)
        self.assertNotIn("send_telegram_message(", publisher)

    def test_telegram_gate_does_not_allow_session_or_full_status_messages(self):
        path = Path(__file__).resolve().parents[1] / "server.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        gate_start = source.index("    if not (", start)
        gate_end = source.index("    # 11.30.02:", gate_start)
        gate = source[gate_start:gate_end]
        self.assertIn("_manual_command_output", gate)
        self.assertIn("_verified_trade_fill", gate)
        self.assertIn("_telegram_market_timing", gate)
        self.assertNotIn("_telegram_session_boundary", gate)
        self.assertNotIn("_telegram_startup_notice", gate)
        self.assertNotIn("_telegram_decision_status", gate)

    def test_timing_bypasses_regular_open_warmup_and_usa_gap_quiet(self):
        path = Path(__file__).resolve().parents[1] / "server.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        warmup_start = source.index(
            "if (\n        is_market_opening_warmup_active(_opening_warmup_mode)",
            start,
        )
        token_start = source.index("    token = CONFIG.get(\"TELEGRAM_TOKEN\")", warmup_start)
        warmup = source[warmup_start:token_start]
        self.assertIn("and not _telegram_market_timing", warmup)
        gap_start = source.index("    if (\n        _telegram_usa_gap", start)
        gap_end = source.index("    # 10.21.02:", gap_start)
        gap = source[gap_start:gap_end]
        self.assertIn("and not _telegram_market_timing", gap)

    def test_session_notices_are_sheet_only(self):
        path = Path(__file__).resolve().parents[1] / "server.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def notify_market_session_boundaries():")
        end = source.index("def is_usa_open_warmup_active", start)
        notice = source[start:end]
        self.assertNotIn("send_telegram_message(", notice)
        self.assertIn('for channel in ("SHEET",):', notice)


if __name__ == "__main__":
    unittest.main()
