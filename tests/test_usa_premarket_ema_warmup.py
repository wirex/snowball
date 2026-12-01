import ast
import unittest
from pathlib import Path


class TestUsaPremarketEmaWarmup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server_path = Path(__file__).resolve().parents[1] / "server.py"
        server_source = cls.server_path.read_text(encoding="utf-8")
        root = cls.server_path.parent
        cls.market_data_source = (root / "market_data_runtime.py").read_text(encoding="utf-8")
        cls.source = server_source + "\\n" + cls.market_data_source
        cls.tree = ast.parse(server_source)
        cls.strategy_source = (root / "market_regime_strategy.py").read_text(encoding="utf-8")
        cls.runtime_source = (root / "market_regime_runtime.py").read_text(encoding="utf-8")

    def _load_helpers(self):
        helper_names = {
            "_session_ema_warmup_metrics",
            "_format_ema_warmup_eta",
        }
        nodes = [
            node for node in self.tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name in helper_names
        ]
        self.assertEqual({node.name for node in nodes}, helper_names)
        namespace = {}
        module = ast.Module(body=nodes, type_ignores=[])
        exec(compile(ast.fix_missing_locations(module), str(self.server_path), "exec"), namespace)
        return namespace

    def test_progress_and_eta_for_20_of_25_bars_with_two_minutes_in_current_bar(self):
        helpers = self._load_helpers()
        result = helpers["_session_ema_warmup_metrics"](
            completed_bars=20,
            required_bars=25,
            interval_minutes=5,
            current_partial_minutes=2,
        )
        self.assertEqual(result["progress_percent"], 80)
        self.assertEqual(result["remaining_bars"], 5)
        self.assertEqual(result["eta_minutes"], 23)
        self.assertEqual(
            helpers["_format_ema_warmup_eta"](result["eta_minutes"]),
            "약 23분",
        )

    def test_ready_warmup_reports_100_percent_and_zero_minutes(self):
        helpers = self._load_helpers()
        result = helpers["_session_ema_warmup_metrics"](
            completed_bars=30,
            required_bars=25,
            interval_minutes=5,
            current_partial_minutes=None,
        )
        self.assertEqual(result["progress_percent"], 100)
        self.assertEqual(result["remaining_bars"], 0)
        self.assertEqual(result["eta_minutes"], 0)
        self.assertEqual(helpers["_format_ema_warmup_eta"](0), "0분")

    def test_eta_is_not_guessed_when_current_minute_data_is_not_contiguous(self):
        helpers = self._load_helpers()
        result = helpers["_session_ema_warmup_metrics"](
            completed_bars=20,
            required_bars=25,
            interval_minutes=5,
            current_partial_minutes=None,
        )
        self.assertEqual(result["progress_percent"], 80)
        self.assertIsNone(result["eta_minutes"])
        self.assertIn("연속 데이터 확인", helpers["_format_ema_warmup_eta"](None))


    def test_usa_premarket_history_uses_same_completed_five_minute_cycle(self):
        self.assertIn("_usa_market_regime_history_merge(", self.market_data_source)
        self.assertIn("trend_history_bars=trend_history", self.source)
        self.assertIn("KIS DAYMARKET+PREMARKET+REGULAR", self.source)
        self.assertIn("def build_usa_intraday_snapshot_from_bars(", self.strategy_source)


    def test_incomplete_completed_bar_history_is_not_scoreable(self):
        self.assertIn("def analyze_usa_trend(", self.strategy_source)
        self.assertIn("five_minute_bars", self.strategy_source)
        self.assertIn("required_bars", self.strategy_source)
        self.assertIn("trend_ready", self.runtime_source)
        self.assertIn("trend_required_bars", self.runtime_source)


    def test_wait_status_exposes_completed_bar_progress_and_reason(self):
        self.assertIn("추세 품질 진단", self.runtime_source)
        self.assertIn("trend_bars", self.runtime_source)
        self.assertIn("trend_required_bars", self.runtime_source)
        self.assertNotIn("_quant_5m_progress_percent", self.source)

if __name__ == "__main__":
    unittest.main()
