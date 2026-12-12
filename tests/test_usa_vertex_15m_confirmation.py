"""USA STR V1.1 runtime authority and KOR VERTEX V3 isolation tests."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class UsaStrRuntimeTests(unittest.TestCase):
    def test_usa_official_tick_uses_str_and_never_usa_vertex(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_tick(")
        end = runtime.index("\ndef usa_market_regime_thread(", start)
        tick = runtime[start:end]
        self.assertIn("_market_regime_usa_steady_trend_reversal_snapshot(", tick)
        self.assertIn("_market_regime_usa_steady_trend_reversal_direction_result(", tick)
        self.assertIn('result.get("usa_strategy_signal")', tick)
        self.assertIn("_market_regime_apply_usa_strategy_signal(", tick)
        self.assertNotIn("_market_regime_usa_vertex_detection_snapshot(", tick)
        self.assertNotIn("_market_regime_usa_vertex_direction_result(", tick)

        strategy = (ROOT / "steady_trend_reversal_v1.py").read_text(encoding="utf-8")
        self.assertIn('ENGINE_ID = "STEADY_TREND_REVERSAL_V1"', strategy)
        self.assertIn("TREND_FAST_EMA = 5", strategy)
        self.assertIn("TREND_SLOW_EMA = 13", strategy)
        self.assertIn("ENTRY_EMA_PERIOD = 9", strategy)
        self.assertIn("ENTRY_BREAKOUT_LOOKBACK = 3", strategy)

    def test_str_stale_feed_fails_closed_and_never_creates_ready_order_contract(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_steady_trend_reversal_snapshot(")
        end = runtime.index("\ndef _market_regime_usa_steady_trend_reversal_direction_result(", start)
        snapshot = runtime[start:end]
        wait_start = snapshot.index("    def _wait(")
        wait_end = snapshot.index("\n    previous_state =", wait_start)
        wait = snapshot[wait_start:wait_end]
        self.assertIn('"market_direction": "WAIT"', wait)
        self.assertIn('"data_status": "DATA_WAIT"', wait)
        self.assertIn('"status": "DATA_WAIT"', wait)
        self.assertIn('"trade_signal": trade_signal', wait)
        self.assertIn('bar_reader("SOXL", 1, max_bars=1600', snapshot)
        self.assertIn("stamp + 60.0 > now_ts", snapshot)
        self.assertIn("age > max_age", snapshot)
        self.assertIn("USA_STR_SOXL_MAX_BAR_AGE_SEC", snapshot)
        self.assertIn("return _wait(", snapshot)

    def test_kor_keeps_its_separate_vertex_v3_direction_builder(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_kor_result(")
        end = runtime.index("\ndef _market_regime_flash_flip_action(", start)
        kor_result = runtime[start:end]
        self.assertIn("_market_regime_kor_vertex_detection_snapshot(", kor_result)
        self.assertIn('result["direction_source"] = "VERTEX_DETECTION_V3"', kor_result)
        self.assertNotIn("analyze_steady_trend_reversal_v1(", kor_result)


    def test_usa_tick_does_not_invoke_flash_crash_and_priority_is_inside_strategy_snapshot(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_tick(")
        end = runtime.index("\ndef usa_market_regime_thread(", start)
        tick = runtime[start:end]
        self.assertNotIn("_market_regime_usa_flash_crash_snapshot(", tick)
        self.assertNotIn("_market_regime_apply_usa_flash_crash(", tick)
        start = runtime.index("def _market_regime_usa_steady_trend_reversal_snapshot(")
        end = runtime.index("\ndef _market_regime_usa_steady_trend_reversal_direction_result(", start)
        snapshot = runtime[start:end]
        self.assertLess(
            snapshot.index("rapid_move = evaluate_usa_rapid_move("),
            snapshot.index("observation = analyze_steady_trend_reversal_v1("),
        )
        self.assertIn("USA_RAPID_MOVE_V1_ID", runtime)
        buy_start = runtime.index("def _market_regime_try_buy(")
        buy_end = runtime.index("\ndef _market_regime_usa_transition_action(", buy_start)
        self.assertIn('if mode == "KOR" and', runtime[buy_start:buy_end])

    def test_startup_diagnostics_identify_usa_str_and_kor_vertex(self):
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("USA RAPID MOVE V1 first on completed SOXL 1m bars", server)
        self.assertIn("STR V1.1 only when rapid classification is NORMAL", server)
        self.assertIn("RAPID_UP/RAPID_DOWN suppresses same-bar STR", server)
        self.assertIn("KOR VERTEX_DETECTION_V3 on KODEX 200 completed 1m bars remains active", server)
        self.assertIn("KOR retains independent VERTEX V3 split engines", server)
        market_data = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        self.assertIn('"latest_source_timezone"', market_data)
        self.assertIn('"latest_raw_local_clock"', market_data)
        self.assertIn('"latest_raw_kst_clock"', market_data)


if __name__ == "__main__":
    unittest.main()
