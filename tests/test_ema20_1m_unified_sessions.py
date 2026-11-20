import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
README = ROOT / "README.md"
HELPER = ROOT / "ema_primary_bos_manager.py"


def _functions(source):
    tree = ast.parse(source)
    return {
        node.name: ast.get_source_segment(source, node)
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


class EMA20OneMinuteUnifiedSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.functions = _functions(cls.source)
        cls.helper_source = HELPER.read_text(encoding="utf-8")
        cls.helper_functions = _functions(cls.helper_source)
        cls.readme = README.read_text(encoding="utf-8")

    def test_version_and_canonical_engine_name(self):
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertEqual(version_line.split('"')[1], "11.20.12")
        self.assertIn("# Version: 11.20.12", self.source.splitlines()[:10])
        self.assertIn('MAIN_SIGNAL_SOURCE = "EMA20_1M"', self.source)
        self.assertIn("Current production direction engine — 11.20.12", self.readme)
        self.assertIn("**11.20.12**", self.readme)
        self.assertIn("EMA20_1M", self.readme)

    def test_all_active_sessions_map_to_ema20_one_minute(self):
        calculate = self.functions["_calculate_ema20_1m_direction"]
        tree = ast.parse(calculate)
        active_sessions = next(
            node.value for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "active_sessions"
                for target in node.targets
            )
        )
        sessions = ast.literal_eval(active_sessions)
        self.assertEqual(
            sessions,
            {
                ("KOR", "REGULAR"),
                ("USA", "REGULAR"),
                ("USA", "AFTER"),
                ("USA", "DAY"),
                ("USA", "PREMARKET"),
            },
        )
        self.assertIn("spec = (20, 1)", calculate)
        self.assertIn("ema_period, interval_minutes = 20, 1", calculate)
        self.assertIn('engine_name = "EMA20_1M"', calculate)

    def test_only_completed_one_minute_ema20_drives_direction(self):
        calculate = self.functions["_calculate_ema20_1m_direction"]
        self.assertIn("drop_forming_bar(", calculate)
        self.assertIn("ewm(", calculate)
        self.assertIn("span=ema_period", calculate)
        self.assertIn("classify_ema20_angle_direction(", calculate)
        self.assertIn("ema_pct_slope_angle_degrees(", calculate)
        self.assertIn('"SESSION_EMA_ANGLE_DEG": angle_degrees', calculate)
        self.assertIn('"EMA20_1M_ANGLE_DEG": angle_degrees', calculate)
        self.assertIn('"TREND_DIRECTION": direction', calculate)
        self.assertIn('"FINAL_SIGNAL_DIRECTION": direction', calculate)
        self.assertIn('"SIGNAL": direction', calculate)
        self.assertIn('"SESSION_EMA_ENGINE_ENABLED": True', calculate)
        self.assertNotIn('EMA20_1M_5M_CONFIRM_ENABLED', calculate)
        self.assertNotIn('"EMA20_5M_ANGLE_DEG"', calculate)
        self.assertNotIn('"EMA20_3M_ANGLE_DEG"', calculate)
        self.assertNotIn("grouped_5m", calculate)
        self.assertNotIn("span=30", calculate)

    def test_every_session_uses_the_same_plus_minus_three_degree_rule(self):
        calculate = self.functions["_calculate_ema20_1m_direction"]
        self.assertIn("classify_ema20_angle_direction(", calculate)
        self.assertIn("threshold_degrees=3.0", calculate)
        helper = self.helper_functions["classify_ema20_angle_direction"]
        self.assertIn('return "BULLISH"', helper)
        self.assertIn('return "BEARISH"', helper)
        self.assertIn('return "NEUTRAL"', helper)

    def test_telegram_evidence_has_only_three_direction_fields(self):
        evidence = self.helper_functions["build_ema_telegram_evidence"]
        self.assertIn('if bool(result.get("SESSION_EMA_ENGINE_ENABLED", False)):', evidence)
        self.assertIn("• 세션:", evidence)
        self.assertIn("• 기준: EMA20 1분봉 각도", evidence)
        self.assertIn("• 최종 방향:", evidence)
        self.assertNotIn("5분봉 EMA20 각도", evidence)
        self.assertNotIn("5분봉 확인 상태", evidence)
        updater = self.helper_functions["update_final_direction_event_state"]
        self.assertIn('direction_event_source: object = "EMA20_1M"', updater)
        self.assertIn('"EMA20_1M_ONLY"', updater)
        self.assertIn('if event_source in ("EMA20_1M", "EMA20_1M_5M_CONFIRM")', updater)

    def test_five_minute_structure_is_not_a_direction_confirmation(self):
        calculate = self.functions["_calculate_ema20_1m_direction"]
        self.assertIn("_evaluate_5m_swing_bos(", calculate)
        self.assertIn('"SWING_BOS_5M_FILTER_ENABLED": False', calculate)
        master = self.functions["master_quant_engine"]
        self.assertIn('result["DIRECTION_AUTHORITY"] = "EMA20_1M"', master)
        self.assertIn('result["SIGNAL_ENGINE"] = "EMA20_1M"', master)
        self.assertIn('result["BOS_FINAL_DIRECTION_ENABLED"] = False if MAIN_SIGNAL_SOURCE == "EMA20_1M"', master)
        self.assertIn("allow_structural_direction=False", self.source)

    def test_session_specific_ema_and_five_minute_confirm_are_not_active(self):
        self.assertNotIn('("USA", "AFTER"): (20, 3)', self.source)
        self.assertNotIn('("USA", "DAY"): (20, 5)', self.source)
        self.assertNotIn('("USA", "PREMARKET"): (30, 3)', self.source)
        self.assertNotIn('MAIN_SIGNAL_SOURCE = "SESSION_EMA"', self.source)
        self.assertIn('MAIN_SIGNAL_SOURCE = "EMA20_1M"', self.source)

    def test_existing_execution_and_risk_protections_remain(self):
        execute = self.functions["execute_decision"]
        self.assertIn("if exit_only:", execute)
        self.assertIn('if _sell_verify_status != "SOLD":', execute)
        self.assertIn("MANUAL_PROTECTED_TICKERS", execute)
        self.assertIn("update_ema_whipsaw_state(", self.source)
        self.assertIn("stop_loss_thread(", self.source)


if __name__ == "__main__":
    unittest.main()
