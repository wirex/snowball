"""Ensure asynchronous TRADING worksheet functions share their decision formatter binding."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "telegram_notification_runtime.py").read_text(encoding="utf-8")


class SheetDecisionHelperBindingTests(unittest.TestCase):
    def test_sheet_decision_helper_is_part_of_installer_exports(self):
        tree = ast.parse(SOURCE)
        installer = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "install_telegram_notification_runtime"
        )
        names_assignment = next(
            node for node in installer.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "names" for target in node.targets)
        )
        names = {
            element.value for element in names_assignment.value.elts
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        }
        self.assertIn("_sheet_direction_decision_value", names)

    def test_direction_decision_mappings_are_stable(self):
        tree = ast.parse(SOURCE)
        helper = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_sheet_direction_decision_value"
        )
        module = ast.Module(body=[helper], type_ignores=[])
        namespace = {}
        exec(compile(module, "<sheet-decision-helper>", "exec"), namespace)
        fn = namespace["_sheet_direction_decision_value"]
        self.assertEqual(fn("BULLISH", True), "BUY")
        self.assertEqual(fn("BEARISH", True), "SELL")
        self.assertEqual(fn("BULLISH", True, "USA"), "BUY SOXL")
        self.assertEqual(fn("BEARISH", True, "USA"), "BUY SOXS")
        self.assertEqual(fn("WAIT", True, "USA"), "WAIT")
        self.assertEqual(fn("BULLISH", True, "KOR"), "BUY")
        self.assertEqual(fn("BEARISH", True, "KOR"), "SELL")
        self.assertEqual(fn("WAIT", True), "WAIT")
        self.assertEqual(fn("NEUTRAL", True), "WAIT")
        self.assertEqual(fn("BULLISH", False), "")


if __name__ == "__main__":
    unittest.main()
