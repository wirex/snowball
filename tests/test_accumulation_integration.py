import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"


class AccumulationEngineIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)
        cls.functions = {
            node.name: ast.get_source_segment(cls.source, node)
            for node in cls.tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

    def test_engine_is_separate_and_instantiated(self):
        self.assertIn("from accumulation_engine import AccumulationEngine", self.source)
        self.assertIn("ACCUMULATION_ENGINE = AccumulationEngine()", self.source)

    def test_existing_kis_quote_path_feeds_observer(self):
        fetch = self.functions["fetch_current_price"]
        self.assertIn("ACCUMULATION_ENGINE.update(", fetch)
        self.assertIn("cumulative_volume=tvol", fetch)
        self.assertIn("session=usa_session", fetch)
        self.assertIn("[ACCUMULATION WATCH]", fetch)
        self.assertIn("send_telegram_message(_accumulation_message)", fetch)

    def test_icon_explanation_is_removed_but_title_direction_lights_remain(self):
        fetch = self.functions["fetch_current_price"]
        self.assertIn(
            'f"{_accumulation_current_icon} {_accumulation_icon} [ACCUMULATION WATCH]',
            fetch,
        )
        self.assertNotIn("• 아이콘: 첫 번째=현재 QUANT 방향", fetch)

    def test_observer_does_not_control_direction_or_orders(self):
        fetch = self.functions["fetch_current_price"]
        self.assertNotIn("execute_buy(", fetch)
        self.assertNotIn("execute_order(", fetch)
        self.assertIn("관찰 전용", fetch)
        self.assertIn("EMA20/QUANT", fetch)


if __name__ == "__main__":
    unittest.main()
