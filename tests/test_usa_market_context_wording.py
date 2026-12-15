"""KOR Vertex and USA six-ETF score official direction tests."""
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

    def test_usa_tick_uses_only_the_six_etf_score_as_official_direction(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_tick(")
        end = runtime.index("\ndef usa_market_regime_thread(", start)
        tick = runtime[start:end]
        self.assertIn("DECISION_ENGINE.evaluate_minute(", tick)
        self.assertIn('result["direction_source"] = "USA_ETF_SCORE_V1"', tick)
        self.assertIn("evaluate_usa_entry_risk(", tick)
        self.assertNotIn("_market_regime_usa_vertex_detection_snapshot(", tick)
        self.assertNotIn("_market_regime_usa_vertex_direction_result(result)", tick)
        self.assertNotIn("_market_regime_abcd_observe(", tick)
        self.assertNotIn("_market_regime_abcd_direction_result(result)", tick)
        self.assertNotIn("_market_regime_usa_steady_trend_reversal_snapshot(", tick)
        self.assertIn('_market_regime_apply_direction("USA", result', tick)
        self.assertIn("-10 BEARISH -> SOXS BUY", tick)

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

    def test_kor_vertex_and_usa_score_are_separate_official_direction_authorities(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        kor_start = runtime.index("def _market_regime_kor_tick(")
        kor_end = runtime.index("def _market_regime_usa_flash_crash_snapshot(", kor_start)
        kor_tick = runtime[kor_start:kor_end]
        usa_start = runtime.index("def _market_regime_usa_tick(")
        usa_end = runtime.index("def usa_market_regime_thread(", usa_start)
        usa_tick = runtime[usa_start:usa_end]
        self.assertIn("_market_regime_kor_result(now_kst, market)", kor_tick)
        self.assertNotIn("_market_regime_abcd_observe(", kor_tick)
        self.assertNotIn("_market_regime_abcd_direction_result(result)", kor_tick)
        self.assertIn('_market_regime_apply_direction("KOR", result', kor_tick)
        self.assertIn("DECISION_ENGINE.evaluate_minute(", usa_tick)
        self.assertIn('result["direction_source"] = "USA_ETF_SCORE_V1"', usa_tick)
        self.assertNotIn("_market_regime_usa_vertex_detection_snapshot(", usa_tick)
        self.assertNotIn("_market_regime_usa_vertex_direction_result(result)", usa_tick)
        self.assertNotIn("_market_regime_abcd_observe(", usa_tick)
        self.assertIn('_market_regime_apply_direction("USA", result', usa_tick)
        self.assertIn('live_config.get("KOR_VERTEX_REVERSAL_PERCENT"), 0.18', runtime)
        self.assertIn('live_config.get("KOR_VERTEX_MIN_DIRECTION_CHANGE_PERCENT"), 0.15', runtime)
    def test_usa_score_status_uses_score_authority_and_not_legacy_vertex_pivot_text(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_status_message(")
        end = runtime.index("\ndef _market_regime_notify_fast_usa_timing(", start)
        builder = runtime[start:end]
        self.assertIn('direction_source == "VERTEX_DETECTION_V3"', builder)
        self.assertIn('direction_source == "USA_ETF_SCORE_V1"', builder)
        score_branch = builder[builder.index('elif direction_source == "USA_ETF_SCORE_V1"'):]
        self.assertIn("USA_ETF_SCORE_V1", score_branch)
        self.assertIn("그 외 WAIT", score_branch)

    def test_official_direction_changes_are_queued_for_sheet_and_retried_on_failure(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_publish_status(")
        end = runtime.index("\ndef _market_regime_try_buy(", start)
        publisher = runtime[start:end]
        self.assertIn("_DIRECTION_SHEET_LAST_SIGNATURES", publisher)
        self.assertIn("_DIRECTION_SHEET_PENDING_SIGNATURES", publisher)
        self.assertIn("trend_direction=publication_direction", publisher)
        self.assertIn("on_complete=_direction_sheet_write_completed", publisher)
        self.assertIn("_direction_sheet_write_completed(False)", publisher)
        self.assertIn("telegram_sender(message, apply_direction_light=False)", publisher)
        self.assertIn("_DIRECTION_TELEGRAM_LAST_SIGNATURES", publisher)


if __name__ == "__main__":
    unittest.main()
