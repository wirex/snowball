import ast
import unittest
from pathlib import Path


class TestTimingTelegramDelivery(unittest.TestCase):
    def test_main_trade_alert_uses_real_telegram_send_result(self):
        server_path = Path(__file__).resolve().parents[1] / "server.py"
        source = server_path.read_text(encoding="utf-8")
        tree = ast.parse(source)

        timing_assignments = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            if any(
                isinstance(target, ast.Name) and target.id == "_timing_telegram_sent"
                for target in node.targets
            ):
                timing_assignments.append(node.value)

        self.assertTrue(timing_assignments)
        self.assertTrue(
            any(
                isinstance(value, ast.Call)
                and isinstance(value.func, ast.Name)
                and value.func.id == "bool"
                and len(value.args) == 1
                and isinstance(value.args[0], ast.Call)
                and isinstance(value.args[0].func, ast.Name)
                and value.args[0].func.id == "send_telegram_message"
                for value in timing_assignments
            ),
            "_timing_telegram_sent must reflect send_telegram_message(timing_msg)",
        )
        self.assertFalse(
            any(isinstance(value, ast.Constant) and value.value is True for value in timing_assignments),
            "A forced True must not mark a Telegram message as delivered",
        )


if __name__ == "__main__":
    unittest.main()
