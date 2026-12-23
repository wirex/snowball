"""Shared KOR/USA common-pattern official direction tests."""
import unittest
from pathlib import Path

from market_regime_runtime import (
    _market_regime_usa_str_event_diagnostic,
    install_market_regime_runtime,
)


ROOT = Path(__file__).resolve().parents[1]
STR_ID = "STEADY_TREND_REVERSAL_V1"


class UsaScoreOfficialRuntimeTests(unittest.TestCase):
    def test_str_diagnostic_handles_missing_pending_event_during_wait(self):
        observation = {"reason": "STR V1.1 방향 진입 신호 대기"}
        self.assertEqual(
            _market_regime_usa_str_event_diagnostic(None, observation),
            observation["reason"],
        )
        self.assertEqual(
            _market_regime_usa_str_event_diagnostic({}, observation),
            observation["reason"],
        )
        self.assertEqual(
            _market_regime_usa_str_event_diagnostic(
                {"reason": "STR V1.1 confirmed signal"}, observation
            ),
            "STR V1.1 confirmed signal",
        )
    def test_legacy_strategy_helpers_remain_installed_but_are_not_official(self):
        installed = install_market_regime_runtime({})
        for name in (
            "_market_regime_usa_steady_trend_reversal_snapshot",
            "_market_regime_usa_steady_trend_reversal_direction_result",
            "_market_regime_usa_str_make_trade_signal",
            "_market_regime_usa_str_clear_pending_if_accepted",
            "_market_regime_usa_str_status_message",
            "_market_regime_apply_usa_strategy_signal",
            "_market_regime_apply_usa_vertex_detection",
            "_market_regime_usa_tick",
        ):
            self.assertTrue(callable(installed.get(name)), name)
        self.assertEqual(installed["USA_STEADY_TREND_REVERSAL_V1_ID"], STR_ID)

    def test_usa_tick_uses_common_pattern_engine_as_official_direction(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_tick(")
        end = runtime.index("\ndef usa_market_regime_thread(", start)
        tick = runtime[start:end]
        self.assertIn("_market_regime_common_pattern_snapshot(", tick)
        self.assertIn('_market_regime_common_pattern_direction_fields(', tick)
        self.assertIn('"SOXL"', tick)
        self.assertIn("STRATEGY_PLUGIN_V1", tick)
        self.assertIn("usa_etf_confirmation=usa_etf_confirmation", tick)
        self.assertIn("_market_regime_usa_etf_confirmation_snapshot(", tick)
        self.assertIn("evaluate_usa_entry_risk(", tick)
        self.assertIn('_market_regime_apply_direction("USA", result', tick)
        self.assertNotIn("pattern_evaluator(\"SOXL\"", tick)


    def test_legacy_str_snapshot_remains_separate_from_official_score_flow(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_steady_trend_reversal_snapshot(")
        end = runtime.index("\ndef _market_regime_usa_steady_trend_reversal_direction_result(", start)
        snapshot = runtime[start:end]
        self.assertIn('bar_reader("SOXL", 1, max_bars=1600', snapshot)
        self.assertIn("stamp + 60.0 > now_ts", snapshot)
        self.assertIn("analyze_steady_trend_reversal_v1(", snapshot)
        self.assertIn('"usa_steady_trend_reversal_v1_state"', snapshot)
        self.assertIn('"usa_str_pending_events"', snapshot)
        self.assertIn('"last_usa_str_snapshot_log_key"', snapshot)
        self.assertIn('bootstrap=bool(not previous_state.get("initialized"))', snapshot)
        self.assertNotIn("suppress_signals", snapshot)

    def test_str_contract_maps_bullish_to_soxl_and_bearish_to_soxs(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_str_make_trade_signal(")
        end = runtime.index("\ndef _market_regime_usa_steady_trend_reversal_snapshot(", start)
        bridge = runtime[start:end]
        self.assertIn('ticker = str(event.get("entry_ticker") or "").upper().strip()', bridge)
        self.assertIn('"SOXL" if direction == "BULLISH" else "SOXS"', bridge)
        self.assertIn("strategy_id=USA_STEADY_TREND_REVERSAL_V1_ID", bridge)
        self.assertIn('"STR_FAILED_REBOUND"', bridge)
        self.assertIn('"STR_PULLBACK_BREAKOUT"', bridge)

    def test_retired_strategy_order_adapters_remain_separate_from_score_orders(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_apply_usa_strategy_signal(")
        end = runtime.index("\ndef _market_regime_apply_usa_vertex_detection(", start)
        adapter = runtime[start:end]
        self.assertIn('USA_STEADY_TREND_REVERSAL_V1_ID: "AUTO_ENABLED"', adapter)
        self.assertNotIn('AUTO2_ENABLED', adapter)
        self.assertIn("if not strategy_enabled:", adapter)
        self.assertIn("required_switch=", adapter)
        self.assertIn("_decision_engine_reconcile_pending(\"USA\", fast_state)", adapter)
        self.assertIn("pending_orders", adapter)
        self.assertIn('_market_regime_apply_direction("USA", trade_result', adapter)
        buy_start = runtime.index("def _market_regime_try_buy(")
        buy_end = runtime.index("\ndef _market_regime_usa_transition_action(", buy_start)
        buy_gate = runtime[buy_start:buy_end]
        self.assertIn('is_regular_auto_trade_session(mode, "BUY", now_kst)', buy_gate)
        self.assertIn("BUY_DISABLED", buy_gate)
        self.assertIn("TRADING_SHUTDOWN_TODAY", buy_gate)
        self.assertIn("SELL", adapter)
        self.assertIn("BUY", adapter)

    def test_kor_and_usa_share_common_pattern_engine_as_official_direction_authority(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        kor_start = runtime.index("def _market_regime_kor_result(")
        kor_end = runtime.index("def _market_regime_kor_tick(", kor_start)
        kor_result = runtime[kor_start:kor_end]
        usa_start = runtime.index("def _market_regime_usa_tick(")
        usa_end = runtime.index("def usa_market_regime_thread(", usa_start)
        usa_tick = runtime[usa_start:usa_end]
        engine = (ROOT / "common_pattern_engine.py").read_text(encoding="utf-8")

        self.assertIn('_market_regime_common_pattern_snapshot(\n        "KOR"', kor_result)
        self.assertIn('_market_regime_common_pattern_direction_fields(\n            "KOR"', kor_result)
        self.assertIn('_market_regime_common_pattern_snapshot(\n        "USA"', usa_tick)
        self.assertIn('_market_regime_common_pattern_direction_fields(\n        "USA"', usa_tick)
        self.assertIn("STRATEGY_PLUGIN_V1", runtime)
        self.assertIn('"069500"', runtime)
        self.assertIn('"SOXL"', runtime)
        self.assertIn('"RAPID_MOVE": 100', engine)
        self.assertIn('"CLASSIC_PATTERN": 80', engine)
        self.assertIn('"PIVOT_STRUCTURE": 70', engine)
        self.assertIn('"TREND_30M": 50', engine)
        self.assertIn('"COUNTERTREND_15M": 40', engine)
        self.assertIn('"shadow_only": False', engine)
        self.assertIn('"broker_order_submitted": False', engine)
        self.assertIn('_market_regime_apply_direction("KOR", result', runtime)
        self.assertIn('_market_regime_apply_direction("USA", result', usa_tick)


if __name__ == "__main__":
    unittest.main()
