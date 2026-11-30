import ast
import unittest
from pathlib import Path

from ema_primary_bos_manager import update_ema_reversal_watch


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"


class EMAReversalWatchTests(unittest.TestCase):
    def _watch(self, state=None, **overrides):
        values = {
            "state": state or {},
            "primary_direction": "BEARISH",
            "candidate_direction": "BULLISH",
            "angle_degrees": 9.02,
            "angle_improving": True,
            "price_aligned_bars": 2,
            "structure_confirmed": False,
            "bar_key": "202611230720",
            "context_key": "USA:DAY:20261123",
            "threshold_degrees": 2.5,
        }
        values.update(overrides)
        return update_ema_reversal_watch(**values)

    def test_sample_like_strong_opposite_1m_move_activates_watch(self):
        result = self._watch()
        self.assertTrue(result["active"])
        self.assertEqual(result["watch_direction"], "BULLISH")
        self.assertTrue(result["triggered_now"])
        self.assertIn("BEARISH", result["reason"])
        self.assertIn("BULLISH", result["reason"])

    def test_same_completed_minute_never_repeats_activation_pulse(self):
        first = self._watch()
        duplicate = self._watch(
            state=first["state"],
            angle_degrees=9.25,
        )
        self.assertTrue(duplicate["active"])
        self.assertFalse(duplicate["processed"])
        self.assertFalse(duplicate["triggered_now"])

    def test_watch_requires_two_completed_closes(self):
        result = self._watch(price_aligned_bars=1)
        self.assertFalse(result["active"])
        self.assertFalse(result["triggered_now"])

    def test_watch_requires_opposite_angle_to_exceed_neutral_band(self):
        result = self._watch(angle_degrees=2.4)
        self.assertFalse(result["active"])

    def test_watch_requires_angle_improvement_or_structure_support(self):
        result = self._watch(angle_improving=False, structure_confirmed=False)
        self.assertFalse(result["active"])

        supported = self._watch(
            angle_improving=False,
            structure_confirmed=True,
            bar_key="202611230721",
        )
        self.assertTrue(supported["active"])

    def test_active_watch_stays_latched_through_neutral_1m_readings(self):
        first = self._watch()
        neutral = self._watch(
            state=first["state"],
            candidate_direction="NEUTRAL",
            angle_degrees=1.0,
            angle_improving=False,
            price_aligned_bars=0,
            bar_key="202611230721",
        )
        self.assertTrue(neutral["active"])
        self.assertFalse(neutral["cleared_now"])

    def test_watch_clears_when_two_completed_1m_bars_realign_to_primary(self):
        first = self._watch()
        cleared = self._watch(
            state=first["state"],
            primary_direction="BEARISH",
            candidate_direction="BEARISH",
            angle_degrees=-4.0,
            angle_improving=True,
            price_aligned_bars=2,
            bar_key="202611230721",
        )
        self.assertFalse(cleared["active"])
        self.assertTrue(cleared["cleared_now"])
        self.assertFalse(cleared["cleared_by_primary"])

    def test_primary_5m_flip_resolves_watch_even_without_new_1m_bar(self):
        first = self._watch()
        confirmed = self._watch(
            state=first["state"],
            primary_direction="BULLISH",
            candidate_direction="BULLISH",
            bar_key="202611230720",
        )
        self.assertFalse(confirmed["active"])
        self.assertTrue(confirmed["cleared_now"])
        self.assertTrue(confirmed["cleared_by_primary"])

    def test_new_session_resets_previous_watch_context(self):
        first = self._watch()
        next_session = self._watch(
            state=first["state"],
            context_key="USA:AFTER:20261123",
            bar_key="202611231803",
            price_aligned_bars=1,
        )
        self.assertFalse(next_session["active"])
        self.assertFalse(next_session["triggered_now"])

    def test_reversal_watch_telegram_uses_real_newlines(self):
        source_files = (
            SERVER.read_text(encoding="utf-8"),
            (ROOT / "runtime_loop.py").read_text(encoding="utf-8"),
        )
        trees = [ast.parse(source) for source in source_files]

        message_nodes = []
        for tree in trees:
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign):
                    continue
                if any(
                    isinstance(target, ast.Name)
                    and target.id in ("_watch_message", "_watch_clear_message")
                    for target in node.targets
                ):
                    message_nodes.append(node.value)

        literal_parts = []
        for message_node in message_nodes:
            literal_parts.extend(
                child.value
                for child in ast.walk(message_node)
                if isinstance(child, ast.Constant) and isinstance(child.value, str)
            )
        combined = "".join(literal_parts)
        self.assertIn("\n", combined)
        self.assertNotIn("\\n", combined)

    def test_server_keeps_watch_separate_and_blocks_entries_but_not_exit_only(self):
        source = SERVER.read_text(encoding="utf-8")
        runtime_source = (ROOT / "runtime_loop.py").read_text(encoding="utf-8")
        combined_source = source + runtime_source
        ast.parse(source)
        ast.parse(runtime_source)
        self.assertIn('"EMA_REVERSAL_WATCH_ACTIVE": _reversal_watch_active', combined_source)
        self.assertIn('not _reversal_watch_active', combined_source)
        order_source = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
        execute_tree = ast.parse(order_source)
        execute = next(
            node for node in execute_tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "execute_decision"
        )
        execute_source = ast.get_source_segment(order_source, execute)
        self.assertIn("not exit_only", execute_source)
        self.assertIn("EMA_REVERSAL_WATCH_ACTIVE", execute_source)
        self.assertIn("REVERSAL_WATCH", execute_source)
        self.assertIn("EMA_REVERSAL_WATCH_TRIGGERED_NOW", combined_source)


    def test_cached_quant_results_clear_one_shot_watch_and_risk_exit_pulses(self):
        runtime_source = (ROOT / "runtime_loop.py").read_text(encoding="utf-8")
        tree = ast.parse(runtime_source)
        data_thread = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "data_thread"
        )
        pulse_loop = next(
            node for node in ast.walk(data_thread)
            if isinstance(node, ast.For)
            and isinstance(node.target, ast.Name)
            and node.target.id == "_pulse_key"
            and isinstance(node.iter, (ast.Tuple, ast.List))
        )
        pulse_keys = {
            item.value for item in pulse_loop.iter.elts
            if isinstance(item, ast.Constant) and isinstance(item.value, str)
        }
        self.assertIn("EMA_REVERSAL_WATCH_TRIGGERED_NOW", pulse_keys)
        self.assertIn("EMA_REVERSAL_WATCH_CLEARED_NOW", pulse_keys)
        self.assertIn("EMA_1M_COUNTERTREND_EXIT_TRIGGERED", pulse_keys)
        # Persistent watch state must survive cache reuse; only event pulses reset.
        self.assertNotIn("EMA_REVERSAL_WATCH_ACTIVE", pulse_keys)


if __name__ == "__main__":
    unittest.main()
