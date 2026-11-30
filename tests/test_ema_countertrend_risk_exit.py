import ast
import unittest
from pathlib import Path

from ema_primary_bos_manager import update_ema_countertrend_risk_exit


ROOT = Path(__file__).resolve().parents[1]


class EMACountertrendRiskExitTests(unittest.TestCase):
    def test_requires_two_distinct_completed_minutes(self):
        first = update_ema_countertrend_risk_exit(
            {},
            primary_direction="BEARISH",
            candidate_direction="BULLISH",
            angle_degrees=4.1,
            price_aligned_bars=2,
            bar_key="202611231202",
            context_key="USA:DAY:20261123",
        )
        self.assertEqual(first["status"], "CONFIRMING")
        self.assertEqual(first["confirmation_count"], 1)
        self.assertFalse(first["triggered_now"])

        repeated_same_bar = update_ema_countertrend_risk_exit(
            first["state"],
            primary_direction="BEARISH",
            candidate_direction="BULLISH",
            angle_degrees=4.4,
            price_aligned_bars=2,
            bar_key="202611231202",
            context_key="USA:DAY:20261123",
        )
        self.assertFalse(repeated_same_bar["processed"])
        self.assertEqual(repeated_same_bar["confirmation_count"], 1)
        self.assertFalse(repeated_same_bar["triggered_now"])

        second = update_ema_countertrend_risk_exit(
            repeated_same_bar["state"],
            primary_direction="BEARISH",
            candidate_direction="BULLISH",
            angle_degrees=4.7,
            price_aligned_bars=2,
            bar_key="202611231203",
            context_key="USA:DAY:20261123",
        )
        self.assertEqual(second["status"], "TRIGGERED")
        self.assertTrue(second["triggered_now"])
        self.assertIn("BULLISH", second["event_key"])

    def test_skipped_minute_resets_confirmation_count(self):
        first = update_ema_countertrend_risk_exit(
            {},
            primary_direction="BEARISH",
            candidate_direction="BULLISH",
            angle_degrees=4.1,
            price_aligned_bars=2,
            bar_key="202611231202",
        )
        after_gap = update_ema_countertrend_risk_exit(
            first["state"],
            primary_direction="BEARISH",
            candidate_direction="BULLISH",
            angle_degrees=4.7,
            price_aligned_bars=2,
            bar_key="202611231204",
        )
        self.assertEqual(after_gap["confirmation_count"], 1)
        self.assertFalse(after_gap["triggered_now"])

    def test_one_aligned_close_is_not_enough(self):
        result = update_ema_countertrend_risk_exit(
            {},
            primary_direction="BEARISH",
            candidate_direction="BULLISH",
            angle_degrees=5.0,
            price_aligned_bars=1,
            bar_key="202611231202",
        )
        self.assertFalse(result["qualifying"])
        self.assertEqual(result["confirmation_count"], 0)
        self.assertFalse(result["triggered_now"])

    def test_angle_inside_neutral_band_is_not_a_risk_exit(self):
        result = update_ema_countertrend_risk_exit(
            {},
            primary_direction="BEARISH",
            candidate_direction="NEUTRAL",
            angle_degrees=1.8,
            price_aligned_bars=2,
            bar_key="202611231202",
        )
        self.assertFalse(result["qualifying"])
        self.assertFalse(result["triggered_now"])

    def test_same_direction_realigns_and_rearms_observer(self):
        first = update_ema_countertrend_risk_exit(
            {},
            primary_direction="BEARISH",
            candidate_direction="BULLISH",
            angle_degrees=4.1,
            price_aligned_bars=2,
            bar_key="202611231202",
        )
        second = update_ema_countertrend_risk_exit(
            first["state"],
            primary_direction="BEARISH",
            candidate_direction="BULLISH",
            angle_degrees=4.5,
            price_aligned_bars=2,
            bar_key="202611231203",
        )
        self.assertTrue(second["triggered"])
        reset = update_ema_countertrend_risk_exit(
            second["state"],
            primary_direction="BEARISH",
            candidate_direction="BEARISH",
            angle_degrees=-3.0,
            price_aligned_bars=2,
            bar_key="202611231204",
        )
        self.assertFalse(reset["triggered"])
        self.assertEqual(reset["confirmation_count"], 0)

    def test_new_session_resets_old_confirmation(self):
        first = update_ema_countertrend_risk_exit(
            {},
            primary_direction="BEARISH",
            candidate_direction="BULLISH",
            angle_degrees=4.1,
            price_aligned_bars=2,
            bar_key="202611231202",
            context_key="USA:DAY:20261123",
        )
        next_session = update_ema_countertrend_risk_exit(
            first["state"],
            primary_direction="BEARISH",
            candidate_direction="BULLISH",
            angle_degrees=4.5,
            price_aligned_bars=2,
            bar_key="202611231803",
            context_key="USA:AFTER:20261123",
        )
        self.assertEqual(next_session["confirmation_count"], 1)
        self.assertFalse(next_session["triggered_now"])

    def test_server_keeps_5m_direction_and_uses_exit_only_order_path(self):
        server = (
            (ROOT / "server.py").read_text(encoding="utf-8")
            + (ROOT / "runtime_loop.py").read_text(encoding="utf-8")
        )
        self.assertIn('VERSION = "11.30.15"', server)
        self.assertIn("update_ema_countertrend_risk_exit(", server)
        self.assertIn('"EMA_1M_COUNTERTREND_EXIT_TRIGGERED"', server)
        self.assertIn('exit_only=True,', server)
        self.assertIn('"EMA_PRIMARY_BOS_EXIT_ONLY"] = bool(', server)


    def test_bos_risk_telegram_notice_uses_real_line_breaks(self):
        sources = (
            (ROOT / "server.py").read_text(encoding="utf-8"),
            (ROOT / "runtime_loop.py").read_text(encoding="utf-8"),
        )
        trees = [ast.parse(source) for source in sources]

        def assignment_value(name):
            return next(
                node.value
                for tree in trees
                for node in ast.walk(tree)
                if isinstance(node, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id == name
                    for target in node.targets
                )
            )

        literal_parts = []
        for name in ("_risk_detail", "_bos_exit_notice"):
            literal_parts.extend(
                node.value
                for node in ast.walk(assignment_value(name))
                if isinstance(node, ast.Constant) and isinstance(node.value, str)
            )

        combined_literals = "".join(literal_parts)
        self.assertIn("\n", combined_literals)
        self.assertNotIn("\\n", combined_literals)


if __name__ == "__main__":
    unittest.main()
