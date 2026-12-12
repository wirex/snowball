import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class RetiredAccumulationIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.order = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
        tree = ast.parse(cls.server)
        cls.functions = {
            node.name: ast.get_source_segment(cls.server, node)
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
        }

    def test_accumulation_observer_is_not_attached_to_live_quote_path(self):
        fetch = self.functions["fetch_current_price"]
        self.assertNotIn("ACCUMULATION_ENGINE.update(", fetch)
        self.assertNotIn("[ACCUMULATION WATCH]", fetch)
        self.assertNotIn("send_telegram_message(_accumulation_message)", fetch)

    def test_live_direction_is_owned_by_vertex_v3(self):
        self.assertIn("analyze_usa_vertex_detection(", self.runtime)
        self.assertIn("VERTEX_DETECTION_V3", self.runtime)
        self.assertIn("def _market_regime_kor_tick(", self.runtime)
        self.assertIn("analyze_kor_vertex_detection(", self.runtime)
        self.assertNotIn("def _calculate_session_ema_direction(", self.server)

    def test_broker_execution_remains_a_separate_layer(self):
        self.assertIn("def execute_order(", self.order)
        self.assertIn("def execute_buy(", self.order)
        self.assertNotIn("execute_order(", self.functions["fetch_current_price"])

    def test_accumulation_module_is_not_instantiated_by_server(self):
        self.assertNotIn("from accumulation_engine import AccumulationEngine", self.server)
        self.assertNotIn("ACCUMULATION_ENGINE = AccumulationEngine()", self.server)


if __name__ == "__main__":
    unittest.main()
