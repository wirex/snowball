import ast
import unittest
from pathlib import Path


class TestDecisionEngineTelegramDelivery(unittest.TestCase):
    def test_every_decision_engine_snapshot_is_sent_without_confirmation_filters(self):
        runtime_path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = runtime_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(
            item for item in tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name == "_market_regime_notify_direction_change"
        )
        function_source = ast.get_source_segment(source, node)
        self.assertIn(
            "sent = bool(send_telegram_message(message, apply_direction_light=False))",
            function_source,
        )
        self.assertIn("if not sent:", function_source)
        self.assertIn("return True", function_source)
        self.assertNotIn("candidate_count", function_source)
        self.assertNotIn("notification_status", function_source)
        self.assertNotIn('result.get("evaluated") is False', function_source)

    def test_decision_engine_telegram_is_not_suppressed_during_opening_warmup(self):
        server_path = Path(__file__).resolve().parents[1] / "server.py"
        source = server_path.read_text(encoding="utf-8")
        send_start = source.index("def send_telegram_message(")
        warmup_start = source.index(
            "if (\n        is_market_opening_warmup_active(_opening_warmup_mode)",
            send_start,
        )
        token_start = source.index("    token = CONFIG.get(\"TELEGRAM_TOKEN\")", warmup_start)
        warmup_block = source[warmup_start:token_start]
        self.assertIn("and not _telegram_decision_status", warmup_block)
        self.assertIn(
            '_telegram_decision_status = (\n        "[DECISION ENGINE]" in str(msg)',
            source[send_start:warmup_start],
        )


if __name__ == "__main__":
    unittest.main()
