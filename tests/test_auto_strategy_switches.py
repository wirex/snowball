"""Regression coverage for RAPID-first, independently selected USA strategies."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")


class AutoStrategySwitchTests(unittest.TestCase):
    def test_rapid_detector_is_not_embedded_in_str_snapshot(self):
        start = RUNTIME.index("def _market_regime_usa_steady_trend_reversal_snapshot(")
        end = RUNTIME.index("\ndef _market_regime_usa_rapid_move_snapshot(", start)
        str_snapshot = RUNTIME[start:end]
        self.assertNotIn("evaluate_usa_rapid_move(", str_snapshot)
        self.assertNotIn('"rapid_move": rapid_move', str_snapshot)

    def test_auto2_only_does_not_call_rapid_detector(self):
        start = RUNTIME.index("def _market_regime_usa_tick(")
        end = RUNTIME.index("\ndef usa_market_regime_thread(", start)
        tick = RUNTIME[start:end]
        rapid_gate = tick.index("if auto1_enabled:")
        rapid_call = tick.index("_market_regime_usa_rapid_move_snapshot(", rapid_gate)
        str_gate = tick.index("if auto2_enabled:")
        str_call = tick.index("_market_regime_usa_steady_trend_reversal_snapshot(", str_gate)
        self.assertLess(rapid_gate, rapid_call)
        self.assertLess(rapid_call, str_gate)
        self.assertLess(str_gate, str_call)

    def test_rapid_shock_bootstraps_str_and_blocks_same_bar_replay(self):
        start = RUNTIME.index("def _market_regime_usa_steady_trend_reversal_snapshot(")
        end = RUNTIME.index("\ndef _market_regime_usa_rapid_move_snapshot(", start)
        str_snapshot = RUNTIME[start:end]
        self.assertIn("suppress_signals", str_snapshot)
        self.assertIn("bootstrap=bool(suppress_signals or not previous_state.get(\"initialized\"))", str_snapshot)
        self.assertIn('market_state.pop("usa_str_pending_events", None)', str_snapshot)

    def test_rapid_and_str_pending_queues_are_separate(self):
        self.assertIn('"usa_rapid_pending_events"', RUNTIME)
        self.assertIn('"usa_str_pending_events"', RUNTIME)
        self.assertIn("def _market_regime_usa_rapid_clear_pending_if_accepted(", RUNTIME)
        self.assertIn("def _market_regime_usa_str_clear_pending_if_accepted(", RUNTIME)

    def test_disabling_str_discards_old_state_before_reenable(self):
        start = RUNTIME.index("def _market_regime_usa_clear_strategy_pending(")
        end = RUNTIME.index("\ndef _market_regime_usa_rapid_direction_result(", start)
        clearer = RUNTIME[start:end]
        self.assertIn('state.pop("usa_str_pending_events", None)', clearer)
        self.assertIn('state.pop("usa_steady_trend_reversal_v1_state", None)', clearer)

    def test_rapid_signal_contract_uses_a_distinct_strategy_id(self):
        self.assertIn('USA_RAPID_MOVE_V1_ID = "USA_RAPID_MOVE_V1"', RUNTIME)
        self.assertIn('strategy_id=USA_RAPID_MOVE_V1_ID', RUNTIME)
        self.assertIn('"RAPID MOVE"', (ROOT / "trade_signal_contract.py").read_text(encoding="utf-8"))
        self.assertIn("RAPID MOVE", SERVER)


if __name__ == "__main__":
    unittest.main()
