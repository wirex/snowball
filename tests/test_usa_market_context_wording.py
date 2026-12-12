"""USA STR V1.1 authority and KOR VERTEX V3 isolation tests."""
import unittest
from pathlib import Path

from market_regime_runtime import install_market_regime_runtime


ROOT = Path(__file__).resolve().parents[1]
STR_ID = "STEADY_TREND_REVERSAL_V1"


class UsaStrOfficialRuntimeTests(unittest.TestCase):
    def test_str_is_installed_as_official_usa_runtime(self):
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
        self.assertEqual(installed["USA_RAPID_MOVE_V1_ID"], "USA_RAPID_MOVE_V1")
        self.assertEqual(installed["USA_RAPID_MOVE_PENDING_MAX_AGE_SEC"], 180.0)
        self.assertTrue(callable(installed["_market_regime_usa_rapid_move_priority"]))
        self.assertTrue(callable(installed["_market_regime_usa_rapid_move_clear_pending_if_accepted"]))
        self.assertTrue(callable(installed["_market_regime_usa_rapid_move_pending_in_flight"]))

    def test_usa_tick_uses_str_and_never_calls_usa_vertex_snapshot(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_tick(")
        end = runtime.index("\ndef usa_market_regime_thread(", start)
        tick = runtime[start:end]
        self.assertIn('_market_regime_usa_steady_trend_reversal_snapshot(', tick)
        self.assertIn('_market_regime_usa_steady_trend_reversal_direction_result(', tick)
        self.assertIn('result.get("usa_strategy_signal")', tick)
        self.assertIn('_market_regime_usa_str_clear_pending_if_accepted(', tick)
        self.assertIn('_market_regime_usa_rapid_move_clear_pending_if_accepted(', tick)
        self.assertNotIn('_market_regime_usa_flash_crash_snapshot(', tick)
        self.assertNotIn('_market_regime_apply_usa_flash_crash(', tick)
        self.assertNotIn('_market_regime_usa_vertex_detection_snapshot(', tick)
        self.assertNotIn('_market_regime_usa_vertex_direction_result(', tick)

    def test_str_snapshot_uses_completed_soxl_bars_and_persists_pending_events(self):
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
        self.assertIn("bootstrap=not bool(previous_state.get(\"initialized\"))", snapshot)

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

    def test_usa_order_adapter_fails_closed_for_retired_vertex_contracts(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_apply_usa_strategy_signal(")
        end = runtime.index("\ndef _market_regime_apply_usa_vertex_detection(", start)
        adapter = runtime[start:end]
        self.assertIn("strategy_marker not in {USA_STEADY_TREND_REVERSAL_V1_ID, USA_RAPID_MOVE_V1_ID}", adapter)
        self.assertIn("is_rapid_move_signal = strategy_marker == USA_RAPID_MOVE_V1_ID", adapter)
        self.assertIn("is_rapid_move_signal", adapter)
        self.assertIn("unsupported strategy_id=", adapter)
        self.assertIn("_decision_engine_reconcile_pending(\"USA\", fast_state)", adapter)
        self.assertIn("pending_orders", adapter)
        self.assertIn('_market_regime_apply_direction("USA", trade_result', adapter)
        buy_start = runtime.index("def _market_regime_try_buy(")
        buy_end = runtime.index("\ndef _market_regime_usa_transition_action(", buy_start)
        buy_gate = runtime[buy_start:buy_end]
        self.assertIn('is_regular_auto_trade_session(mode, "BUY", now_kst)', buy_gate)
        self.assertIn("if mode == \"KOR\" and", buy_gate)
        self.assertIn("BUY_DISABLED", buy_gate)
        self.assertIn("TRADING_SHUTDOWN_TODAY", buy_gate)
        self.assertIn("SELL", adapter)
        self.assertIn("BUY", adapter)


    def test_rapid_move_is_evaluated_before_str_and_suppresses_same_bar_str(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_steady_trend_reversal_snapshot(")
        end = runtime.index("\ndef _market_regime_usa_steady_trend_reversal_direction_result(", start)
        snapshot = runtime[start:end]
        rapid_index = snapshot.index("rapid_move = evaluate_usa_rapid_move(")
        str_index = snapshot.index("observation = analyze_steady_trend_reversal_v1(")
        self.assertLess(rapid_index, str_index)
        self.assertIn('if category in {"RAPID_UP", "RAPID_DOWN"}:', snapshot)
        rapid_contract_start = runtime.index("def _market_regime_usa_rapid_move_contract_snapshot(")
        rapid_contract_end = runtime.index("\ndef _market_regime_usa_steady_trend_reversal_snapshot(", rapid_contract_start)
        rapid_contract = runtime[rapid_contract_start:rapid_contract_end]
        self.assertIn('"SUPPRESSED_BY_RAPID_MOVE"', rapid_contract)
        self.assertIn("_market_regime_usa_rapid_move_contract_snapshot(", snapshot)
        self.assertIn('market_state["usa_str_pending_events"] = []', snapshot)
        self.assertIn('"usa_rapid_move_pending_event"', snapshot)
        self.assertIn("USA_RAPID_MOVE_PENDING_MAX_AGE_SEC", snapshot)
        self.assertLess(
            snapshot.index("pending_age ="),
            snapshot.index('if category in {"RAPID_UP", "RAPID_DOWN"}:'),
        )
        self.assertIn("반대 급변 신호 보류", snapshot)
        self.assertIn("_market_regime_usa_rapid_move_pending_in_flight(", snapshot)

    def test_kor_keeps_vertex_v3_as_its_separate_authority(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_kor_result(")
        end = runtime.index("\ndef _market_regime_flash_flip_action(", start)
        kor_result = runtime[start:end]
        self.assertIn("_market_regime_kor_vertex_detection_snapshot(", kor_result)
        self.assertIn('result["direction_source"] = "VERTEX_DETECTION_V3"', kor_result)
        self.assertIn('direction_source != "VERTEX_DETECTION_V3"', runtime)


if __name__ == "__main__":
    unittest.main()
