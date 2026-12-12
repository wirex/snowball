import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
README = ROOT / "README.md"

def _functions(source):
    tree = ast.parse(source)
    return {node.name: ast.get_source_segment(source, node) for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}

class DirectionSheetQuoteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.functions = _functions(cls.source)
        cls.readme = README.read_text(encoding="utf-8")

    def test_sheet_price_columns_are_reserved_for_symbol_and_price(self):
        writer = self.functions["log_to_sheet_col"]
        self.assertIn('((4, "SYMBOL"), (5, "PRICE"))', writer)
        self.assertIn('sheet.update_cell(1, _quote_col, _quote_header)', writer)
        self.assertIn('if not _existing_header:', writer)

    def test_direction_rows_map_to_market_specific_target_ticker(self):
        writer = self.functions["log_to_sheet_col"]
        self.assertIn("is_direction_row", writer)
        self.assertIn("is_start_direction_row", writer)
        self.assertIn("is_final_direction_row", writer)
        self.assertIn('sheet_trend_direction in ("BULLISH", "BEARISH")', writer)
        direction_start = writer.index('elif sheet_trend_direction in ("BULLISH", "BEARISH"):')
        direction_end = writer.index("# Preserve a price embedded in the event message", direction_start)
        usa_direction_price = writer[direction_start:direction_end]
        self.assertIn("sheet_price_ticker = USA_LEV", usa_direction_price)
        self.assertNotIn("USA_INV", usa_direction_price)
        self.assertIn('KOR_LEV if sheet_trend_direction == "BULLISH" else KOR_INV', writer)

    def test_order_history_direction_reads_the_matching_market_state(self):
        writer = self.functions["log_to_sheet_col"]
        self.assertIn("_markets.get(_sheet_event_market_code)", writer)
        self.assertNotIn('_markets.get("USA")', writer)
        self.assertIn('(_market_state or {}).get("last_confirmed_direction")', writer)

    def test_usa_soxx_structure_rows_always_record_soxl_reference_quote(self):
        writer = self.functions["log_to_sheet_col"]
        self.assertIn("sheet_price_ticker = USA_LEV", writer)
        self.assertIn(r'r"(?m)^\s*•\s*SOXL 현재가:', writer)
        self.assertIn("sheet_event_price_snapshot = quoted_price", writer)

    def test_async_writer_records_price_without_blocking_quant_thread(self):
        writer = self.functions["log_to_sheet_col"]
        outer = ast.parse(writer).body[0]
        worker = next(
            node for node in ast.walk(outer)
            if isinstance(node, ast.FunctionDef) and node.name == "_worker"
        )
        worker_source = ast.get_source_segment(writer, worker)
        self.assertIn("fetch_current_price(event_price_ticker, mode=event_market_mode)", worker_source)
        self.assertIn('new_row_data[3] = event_price_ticker or ""', worker_source)
        self.assertIn('new_row_data[4] = event_price if event_price > 0 else ""', worker_source)
        self.assertIn("sheet_price_market_mode, sheet_price_ticker", writer)

    def test_both_markets_classify_nonstandard_direction_rows_as_vertex_v3(self):
        writer = self.functions["log_to_sheet_col"]
        self.assertIn('_sheet_event_market_code in ("KOR", "USA")', writer)
        self.assertNotIn('if _sheet_event_market_code == "USA" else "MANUAL_OR_SYSTEM"', writer)

    def test_readme_documents_structure_and_reference_price_separately(self):
        self.assertIn('`SYMBOL` and `PRICE`', self.readme)
        self.assertIn("The KOR reference is KODEX 200 (069500)", self.readme)
        self.assertIn("display the live SOXL reference price", self.readme)
        self.assertIn("actual order ticker remains SOXL for BULLISH and SOXS for BEARISH", self.readme)
        self.assertIn("KOR rows retain BULLISH → 069500 and BEARISH → 114800", self.readme)

if __name__ == "__main__":
    unittest.main()
