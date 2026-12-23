"""Regression coverage for the single USA STR+PROB strategy path."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
TELEGRAM = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")


def _block(source, start, end):
    return source[source.index(start):source.index(end, source.index(start))]


class AutoStrategySwitchTests(unittest.TestCase):
    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_usa_tick_uses_abcd_as_only_official_direction(self):
        tick = _block(RUNTIME, "def _market_regime_usa_tick(", "\ndef usa_market_regime_thread(")
        self.assertIn("_market_regime_abcd_observe", tick)
        self.assertIn("_market_regime_abcd_direction_result(result)", tick)
        self.assertIn('result["usa_strategy_signal"] = None', tick)
        self.assertIn("allow_trade_signals=False", tick)
        self.assertIn('_market_regime_apply_direction("USA", result', tick)
        self.assertNotIn("_market_regime_apply_usa_strategy_signal(active_strategy_signal", tick)
        self.assertNotIn("_market_regime_usa_steady_trend_reversal_direction_result(result)", tick)

    def test_str_observer_runs_when_auto_off_but_only_auto_on_queues_events(self):
        str_snapshot = _block(
            RUNTIME,
            "def _market_regime_usa_steady_trend_reversal_snapshot(",
            "\ndef _market_regime_usa_steady_trend_reversal_direction_result(",
        )
        self.assertIn("if not allow_trade_signals:", str_snapshot)
        self.assertIn('market_state.pop("usa_str_pending_events", None)', str_snapshot)
        self.assertIn("if allow_trade_signals and event_key", str_snapshot)
        self.assertIn("Always observe STR V1.1", str_snapshot)
        self.assertNotIn("suppress_signals", str_snapshot)
        self.assertIn("_market_regime_usa_str_probability_snapshot(", str_snapshot)

    def test_probability_gate_is_applied_only_after_held_position_exit_branch(self):
        adapter = _block(
            RUNTIME,
            "def _market_regime_apply_usa_strategy_signal(",
            "\ndef _market_regime_apply_usa_vertex_detection(",
        )
        self.assertIn("probability_gate = (", adapter)
        self.assertIn("PROB 확률 데이터/검증 부족", adapter)
        position_exit_start = adapter.index("if isinstance(position, dict):")
        probability_gate_start = adapter.index("probability_gate = (")
        self.assertLess(position_exit_start, probability_gate_start)
        self.assertIn("구조 청산/보호 로직은 PROB와 독립", adapter)

    def test_probability_blocked_str_signal_is_consumed_not_reused_later(self):
        clearer = _block(
            RUNTIME,
            "def _market_regime_usa_str_clear_pending_if_accepted(",
            "\ndef _market_regime_usa_vertex_detection_snapshot(",
        )
        adapter = _block(
            RUNTIME,
            "def _market_regime_apply_usa_strategy_signal(",
            "\ndef _market_regime_apply_usa_vertex_detection(",
        )
        self.assertIn("usa_str_probability_blocked_signal_key", adapter)
        self.assertIn("usa_str_probability_blocked_signal_key", clearer)
        self.assertIn("last_usa_str_probability_blocked_signal_key", clearer)
        self.assertIn("market_state.pop", clearer)
        self.assertIn("market_state[\"usa_str_pending_events\"]", clearer)

    def test_reversal_still_uses_sell_then_verified_flat_cash_wait(self):
        adapter = _block(
            RUNTIME,
            "def _market_regime_apply_usa_strategy_signal(",
            "\ndef _market_regime_apply_usa_vertex_detection(",
        )
        self.assertIn("실제 잔고 0주 확인 후 CASH_WAIT", adapter)
        self.assertIn("never pre-authorizes", adapter)
        self.assertIn("usa_can_enter_after_exit(", adapter)
        self.assertIn('action="SELL"', adapter)
        self.assertIn('action="BUY"', adapter)

    def test_auto1_auto2_are_explicitly_rejected_and_not_aliases(self):
        self.assertIn('if cmd in {"/auto1", "/auto2"}:', TELEGRAM)
        self.assertIn("제거된 AUTO 별칭 거부", TELEGRAM)
        self.assertNotIn('elif cmd in ["/auto", "/at", "/auto1", "/auto2"]:', TELEGRAM)
        self.assertNotIn("AUTO1_ENABLED", SERVER)
        self.assertNotIn("AUTO2_ENABLED", SERVER)

    def test_str_clear_resets_pending_queue_before_reenable(self):
        clearer = _block(
            RUNTIME,
            "def _market_regime_usa_clear_strategy_pending(",
            "\ndef _market_regime_usa_rapid_direction_result(",
        )
        self.assertIn('state.pop("usa_str_pending_events", None)', clearer)
        self.assertIn('state.pop("usa_steady_trend_reversal_v1_state", None)', clearer)
        self.assertNotIn("AUTO2", clearer)


if __name__ == "__main__":
    unittest.main()
