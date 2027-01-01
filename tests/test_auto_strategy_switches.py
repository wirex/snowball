"""Regression coverage for BOS-only direction and shared order safeguards."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
STRATEGY = (ROOT / "trading_strategy.py").read_text(encoding="utf-8")
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
TELEGRAM = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")
POSITION_EXIT = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")


def _block(source, start, end=None):
    start_index = source.index(start)
    end_index = source.index(end, start_index) if end is not None else len(source)
    return source[start_index:end_index]


class AutoStrategySwitchTests(unittest.TestCase):
    def test_usa_tick_uses_the_registered_bos_plugin_as_official_direction(self):
        tick = _block(
            RUNTIME,
            "def _market_regime_usa_tick(",
            "\ndef usa_market_regime_thread(",
        )
        adapter = _block(
            RUNTIME,
            "def _market_regime_common_pattern_snapshot(",
            "\ndef _market_regime_common_pattern_direction_fields(",
        )
        self.assertIn("evaluate_common_pattern(", adapter)
        self.assertIn("_market_regime_common_pattern_snapshot(", tick)
        self.assertIn('_market_regime_apply_direction("USA", result', tick)
        self.assertIn("USA_BOS_3M_ONLY_V1", STRATEGY)
        self.assertIn('official_direction_confirmation": "BOS_ONLY"', STRATEGY)

    def test_kor_and_usa_strategy_reference_their_own_completed_three_minute_bars(self):
        evaluator = _block(
            STRATEGY,
            "def evaluate_strategy(market, bars_1m, bars_5m, context):",
            None,
        )
        self.assertIn('_completed_3m_bars(one_minute_bars, now_ts)', evaluator)
        self.assertIn('bos_reference = _bos_snapshot(bars_3m)', evaluator)
        self.assertIn('symbol = "069500" if market == "KOR" else "SOXL"', evaluator)
        self.assertIn('direction = bos_direction', evaluator)
        self.assertNotIn('direction = ema_direction', evaluator)
        self.assertNotIn('direction = etf_direction', evaluator)

    def test_order_router_requires_the_strategy_entry_gate_and_verified_account_state(self):
        apply = _block(
            RUNTIME,
            "def _market_regime_apply_direction(",
            "\ndef ",
        )
        self.assertIn("_decision_engine_reconcile_pending(", apply)
        self.assertIn("_account_adopt_startup_strategy_holding", apply)
        self.assertIn("pending_orders", apply)
        self.assertIn("_market_regime_strategy_entry_allowed(", apply)
        self.assertIn("signal_event", STRATEGY)
        self.assertIn("direction_algorithm", RUNTIME)

    def test_usa_reversal_and_flash_exit_do_not_buy_before_verified_flat(self):
        apply = _block(
            RUNTIME,
            "def _market_regime_apply_direction(",
            "\ndef ",
        )
        flash = _block(
            RUNTIME,
            "def _market_regime_flash_flip_action(",
            "\ndef _market_regime_kor_tick(",
        )
        self.assertIn("실제 잔고 0주 확인 후 CASH_WAIT", flash)
        self.assertIn("CASH_WAIT", flash)
        self.assertIn("신규 진입 보류", flash)
        self.assertIn("usa_can_enter_after_exit(", RUNTIME)
        self.assertIn("_market_regime_usa_reconcile_position_state(", apply)
        self.assertIn("_decision_engine_process_exit(", apply)

    def test_auto1_auto2_are_explicitly_rejected_and_not_aliases(self):
        self.assertIn('if cmd in {"/auto1", "/auto2"}:', TELEGRAM)
        self.assertIn("제거된 AUTO 별칭 거부", TELEGRAM)
        self.assertNotIn('elif cmd in ["/auto", "/at", "/auto1", "/auto2"]:', TELEGRAM)
        self.assertNotIn("AUTO1_ENABLED", SERVER)
        self.assertNotIn("AUTO2_ENABLED", SERVER)

    def test_retired_vertex_exit_guard_is_preserved_as_migration_safety_only(self):
        self.assertIn("def _decision_engine_clear_retired_usa_vertex_exit(", POSITION_EXIT)
        self.assertIn("_decision_engine_clear_retired_usa_vertex_exit(", POSITION_EXIT)
        self.assertIn("USA_VERTEX_DETECTION:", POSITION_EXIT)


if __name__ == "__main__":
    unittest.main()
