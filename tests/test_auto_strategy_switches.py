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

    def test_both_observers_run_even_when_both_auto_switches_are_off(self):
        start = RUNTIME.index("def _market_regime_usa_tick(")
        end = RUNTIME.index("\ndef usa_market_regime_thread(", start)
        tick = RUNTIME[start:end]
        rapid_call = tick.index("_market_regime_usa_rapid_move_snapshot(")
        rapid_contract = tick.index("_market_regime_usa_rapid_move_strategy_signal(")
        str_call = tick.index("_market_regime_usa_steady_trend_reversal_snapshot(")
        self.assertLess(rapid_call, rapid_contract)
        self.assertLess(rapid_contract, str_call)
        self.assertIn("allow_trade_signals=auto1_enabled", tick)
        self.assertIn("allow_trade_signals=auto2_enabled", tick)
        self.assertIn("_market_regime_apply_usa_strategy_signal(active_strategy_signal", tick)
        rapid_start = RUNTIME.index("def _market_regime_usa_rapid_move_strategy_signal(")
        rapid_end = RUNTIME.index("\ndef _market_regime_usa_rapid_clear_pending_if_accepted(", rapid_start)
        rapid_signal = RUNTIME[rapid_start:rapid_end]
        str_start = RUNTIME.index("def _market_regime_usa_steady_trend_reversal_snapshot(")
        str_end = RUNTIME.index("\ndef _market_regime_usa_rapid_move_snapshot(", str_start)
        str_signal = RUNTIME[str_start:str_end]
        self.assertIn("not allow_trade_signals", rapid_signal)
        self.assertIn("if not allow_trade_signals:", str_signal)
        self.assertIn('state.pop("usa_rapid_pending_events", None)', rapid_signal)
        self.assertIn('market_state.pop("usa_str_pending_events", None)', str_signal)
        self.assertIn("observation_only", rapid_signal)
        self.assertIn("observation_only", str_signal)
        self.assertIn("usa_rapid_reversal_candidate", rapid_signal)
        self.assertIn("(new_events[0] if new_events else None)", str_signal)
        adapter_start = RUNTIME.index("def _market_regime_apply_usa_strategy_signal(")
        adapter_end = RUNTIME.index("\ndef _market_regime_apply_usa_vertex_detection(", adapter_start)
        adapter = RUNTIME[adapter_start:adapter_end]
        self.assertLess(adapter.index("if not strategy_enabled:"), adapter.index("dispatch_trade_event("))
        self.assertLess(adapter.index("risk_allowed = ("), adapter.index('action="BUY"'))
        self.assertLess(adapter.index("if not strategy_enabled:"), adapter.index("fast_state = _decision_engine_trade_state_load()"))
        self.assertIn("rapid_reversal_candidate", adapter)
        self.assertIn("adoption_direction", adapter)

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

    def test_rapid_opposite_direction_requires_next_completed_bar_before_buy(self):
        start = RUNTIME.index("def _market_regime_usa_rapid_move_strategy_signal(")
        end = RUNTIME.index("\ndef _market_regime_usa_rapid_clear_pending_if_accepted(", start)
        rapid = RUNTIME[start:end]
        self.assertIn('state["usa_rapid_reversal_candidate"] = candidate', rapid)
        self.assertIn('"RAPID_REVERSAL_CANDIDATE"', rapid)
        self.assertIn("candidate_confirmed = (", rapid)
        self.assertIn("continuation_pct <= -minimum_continuation_pct", rapid)
        self.assertIn("continuation_pct >= minimum_continuation_pct", rapid)
        self.assertIn("USA_RAPID_REVERSAL_CONFIRM_MIN_PCT", RUNTIME)
        self.assertIn("다음 완료 1분봉 종가", rapid)
        self.assertIn("exit_only_ready", rapid)
        self.assertIn('state.pop("usa_rapid_reversal_candidate", None)', RUNTIME)
        self.assertIn("RAPID 반대 급변 1차 감지", RUNTIME)

    def test_rapid_signal_contract_uses_a_distinct_strategy_id(self):
        self.assertIn('USA_RAPID_MOVE_V1_ID = "USA_RAPID_MOVE_V1"', RUNTIME)
        self.assertIn('strategy_id=USA_RAPID_MOVE_V1_ID', RUNTIME)
        self.assertIn('"RAPID MOVE"', (ROOT / "trade_signal_contract.py").read_text(encoding="utf-8"))
        self.assertIn("RAPID MOVE", SERVER)


if __name__ == "__main__":
    unittest.main()
