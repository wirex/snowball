import ast
import unittest
from pathlib import Path


class TestDecisionEngineTelegramDelivery(unittest.TestCase):
    def test_only_confirmed_market_timing_is_the_automatic_status_alert(self):
        runtime_path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = runtime_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(
            item for item in tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name == "_market_regime_notify_direction_change"
        )
        function_source = ast.get_source_segment(source, node)
        self.assertIn("candidate_count", function_source)
        self.assertIn("MARKET_REGIME_REVERSAL_CONFIRM_MINUTES", function_source)
        self.assertIn("confidence >= 60.0", function_source)
        self.assertIn("[매매 타이밍]", function_source)
        self.assertIn(
            "sent = bool(send_telegram_message(message, apply_direction_light=False))",
            function_source,
        )
        self.assertNotIn("is_regular_auto_trade_session", function_source)
        self.assertNotIn("is_trade_time_allowed", function_source)
        self.assertNotIn("get_usa_session", function_source)

    def test_telegram_gate_does_not_allow_session_or_full_status_messages(self):
        server_path = Path(__file__).resolve().parents[1] / "server.py"
        source = server_path.read_text(encoding="utf-8")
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

    def test_market_timing_bypasses_regular_open_warmup_and_usa_gap_quiet(self):
        server_path = Path(__file__).resolve().parents[1] / "server.py"
        source = server_path.read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        warmup_start = source.index(
            "if (\n        is_market_opening_warmup_active(_opening_warmup_mode)",
            start,
        )
        token_start = source.index("    token = CONFIG.get(\"TELEGRAM_TOKEN\")", warmup_start)
        warmup_block = source[warmup_start:token_start]
        self.assertIn("and not _telegram_market_timing", warmup_block)
        gap_start = source.index("    if (\n        _telegram_usa_gap", start)
        gap_end = source.index("    # 10.21.02:", gap_start)
        gap_block = source[gap_start:gap_end]
        self.assertIn("and not _telegram_market_timing", gap_block)


if __name__ == "__main__":
    unittest.main()
