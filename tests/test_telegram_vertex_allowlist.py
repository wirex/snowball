"""Regression tests for the Telegram Vertex Detection V3 allowlist."""
import ast
import re
import unittest
from pathlib import Path


def _load_vertex_notice_filter():
    source = (Path(__file__).resolve().parents[1] / "server.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(source, filename="server.py")
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_is_telegram_usa_vertex_notice"
    )
    module = ast.Module(body=[function], type_ignores=[])
    namespace = {"re": re}
    exec(compile(module, "server.py", "exec"), namespace)
    return namespace[function.name]


class TelegramVertexAllowlistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.is_allowed = staticmethod(_load_vertex_notice_filter())

    def _message(self, direction, strategy="VERTEX_DETECTION_V3"):
        light = "🟢" if direction == "BULLISH" else "🔴"
        return (
            f"{light} [USA] [VERTEX DETECTION] {direction}\n"
            f"• 알고리즘: {strategy}"
        )

    def test_v3_bullish_notice_is_allowed(self):
        self.assertTrue(self.is_allowed(self._message("BULLISH")))

    def test_v3_bearish_notice_is_allowed(self):
        self.assertTrue(self.is_allowed(self._message("BEARISH")))

    def test_retired_v1_and_v2_notices_are_not_allowed(self):
        self.assertFalse(self.is_allowed(self._message("BEARISH", "VERTEX_DETECTION_V1")))
        self.assertFalse(self.is_allowed(self._message("BEARISH", "VERTEX_DETECTION_V2")))

    def test_malformed_or_wait_notice_is_not_allowed(self):
        self.assertFalse(
            self.is_allowed(
                "🟡 [USA] [VERTEX DETECTION] WAIT\n"
                "• 알고리즘: VERTEX_DETECTION_V3"
            )
        )
        self.assertFalse(
            self.is_allowed(
                "🟢 [USA] [VERTEX DETECTION] BULLISH\n"
                "• 알고리즘: OTHER_ALGORITHM"
            )
        )


if __name__ == "__main__":
    unittest.main()
