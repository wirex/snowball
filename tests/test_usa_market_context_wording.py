import ast
import unittest
from pathlib import Path


SERVER_PATH = Path(__file__).resolve().parents[1] / "server.py"


class TestUsaMarketContextWording(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER_PATH.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)
        cls.functions = {
            node.name: ast.get_source_segment(cls.source, node)
            for node in cls.tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

    def test_macro_report_is_explicitly_observation_only(self):
        formatter = self.functions["_format_usa_macro_mood_message"]
        self.assertIn("USA MARKET CONTEXT — 참고 정보 (매매 미반영)", formatter)
        self.assertIn("매매 방향 결정: 미사용", formatter)
        self.assertIn("SOXL/SOXS 완료봉 QUANT만 사용", formatter)

    def test_macro_report_does_not_publish_a_sox_final_verdict(self):
        formatter = self.functions["_format_usa_macro_mood_message"]
        self.assertNotIn("SOX 최종 방향:", formatter)
        self.assertNotIn("상승 우세 — SOX BULLISH", formatter)
        self.assertNotIn("하락 우세 — SOX BEARISH", formatter)
        self.assertNotIn("SOXL 우호 / SOXS 불리", formatter)
        self.assertNotIn("SOXL 주의 / SOXS 우호", formatter)

    def test_each_macro_metric_is_labeled_as_reference_only(self):
        formatter = self.functions["_format_usa_macro_metric"]
        self.assertIn("[참고/매매 미반영]", formatter)

    def test_manual_ai_fallback_uses_context_only_title(self):
        self.assertIn("USA MARKET CONTEXT — 참고 정보 (매매 미반영)", self.source)
        self.assertNotIn('"🌎 [USA MACRO MONITOR]\\n"', self.source)

    def test_usa_local_ai_labels_phlx_as_reference_only(self):
        formatter = self.functions["_format_local_ai_message"]
        self.assertIn("PHLX SOX: 참고 정보 (매매 미반영)", formatter)
        self.assertIn("USA QUANT 최종 방향", formatter)


if __name__ == "__main__":
    unittest.main()
