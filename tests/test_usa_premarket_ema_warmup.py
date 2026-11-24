import ast
import unittest
from pathlib import Path


class TestUsaPremarketEmaWarmup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server_path = Path(__file__).resolve().parents[1] / "server.py"
        cls.source = cls.server_path.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)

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

    def test_usa_premarket_loads_only_prior_premarket_archive_for_ema_context(self):
        ema_node = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_calculate_session_ema_direction"
        )
        ema_source = ast.get_source_segment(self.source, ema_node)
        self.assertIn('session in ("DAY", "PREMARKET")', ema_source)
        self.assertIn('"PRE" if session == "PREMARKET" else "DAY"', ema_source)
        self.assertIn('work["_ts"].dt.strftime("%Y%m%d") == expected_ny_date', ema_source)
        self.assertIn('_prior_session_ema_frame["_is_current_session"] = False', ema_source)
        self.assertIn("과거 봉은 EMA 워밍업 전용", ema_source)

    def test_archived_bars_do_not_advance_today_direction_confirmation(self):
        ema_node = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_calculate_session_ema_direction"
        )
        ema_source = ast.get_source_segment(self.source, ema_node)
        self.assertIn(
            'complete_mask & grouped["current_count"].eq(interval_minutes)',
            ema_source,
        )
        self.assertIn("bar_key in current_completed_bar_keys", ema_source)

    def test_old_waiting_label_is_replaced_with_progress_and_eta(self):
        self.assertNotIn("현재 세션 데이터 준비 중", self.source)
        self.assertIn("진행률 {_quant_5m_progress_percent}%", self.source)
        self.assertIn("남은 시간 {_quant_5m_eta_text}", self.source)


if __name__ == "__main__":
    unittest.main()
