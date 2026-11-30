import ast
import unittest
from pathlib import Path


class TestRealFlipInitializationOrder(unittest.TestCase):
    def test_data_thread_assigns_real_flip_before_first_read(self):
        source_path = Path(__file__).resolve().parents[1] / "runtime_loop.py"
        source = source_path.read_text(encoding="utf-8")
        module = ast.parse(source)

        data_thread = next(
            node for node in module.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "data_thread"
        )
        real_flip_names = sorted(
            (
                node for node in ast.walk(data_thread)
                if isinstance(node, ast.Name) and node.id == "real_flip"
            ),
            key=lambda node: (node.lineno, node.col_offset),
        )
        self.assertTrue(real_flip_names, "data_thread must use real_flip")
        self.assertIsInstance(
            real_flip_names[0].ctx,
            ast.Store,
            "real_flip must be assigned before any read in data_thread",
        )


if __name__ == "__main__":
    unittest.main()
