import ast
import unittest
from pathlib import Path


class TestDecisionEngineTelegramDelivery(unittest.TestCase):
    def test_direction_change_uses_real_telegram_send_result(self):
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
        self.assertIn("_market_regime_state_save()", function_source)
        self.assertIn("return True", function_source)


if __name__ == "__main__":
    unittest.main()
