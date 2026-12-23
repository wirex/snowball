"""USA and KOR shared common-pattern direction tests."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class UsaStrRuntimeTests(unittest.TestCase):
    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_usa_official_tick_uses_abcd_and_never_uses_str_trade_contract(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_usa_tick(")
        end = runtime.index("\ndef usa_market_regime_thread(", start)
        tick = runtime[start:end]
        self.assertIn("_market_regime_abcd_direction_result(result)", tick)
        self.assertIn("_market_regime_usa_steady_trend_reversal_snapshot(", tick)
        self.assertIn("allow_trade_signals=False", tick)
        self.assertIn('result["usa_strategy_signal"] = None', tick)
        self.assertIn('_market_regime_apply_direction("USA", result', tick)
        self.assertNotIn("_market_regime_apply_usa_strategy_signal(active_strategy_signal", tick)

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

    def test_kor_uses_common_pattern_engine_on_kodex200_completed_bars(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        start = runtime.index("def _market_regime_kor_result(")
        end = runtime.index("\ndef _market_regime_flash_flip_action(", start)
        kor_result = runtime[start:end]
        self.assertIn('_market_regime_common_pattern_snapshot(\n        "KOR"', kor_result)
        self.assertIn('_market_regime_common_pattern_direction_fields(\n            "KOR"', kor_result)
        self.assertIn('index_bars if is_kor_regular and isinstance(index_bars, list)', kor_result)
        self.assertNotIn("_market_regime_kor_vertex_detection_snapshot(", kor_result)
        self.assertIn("COMMON_PATTERN_ENGINE_ID", runtime)
        self.assertNotIn('result["direction_source"] = "VERTEX_DETECTION_V3"', kor_result)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_startup_diagnostics_identify_usa_str_and_kor_vertex(self):
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("AUTO DIRECTION/ENTRY: one /auto on/off switch", server)
        self.assertIn("SOXL-only PROB 1/3/5/10-minute probabilities", server)
        self.assertIn("KOR retains VERTEX_DETECTION_V3 on KODEX 200 completed 1m bars", server)
        self.assertIn("KOR retains independent VERTEX V3 split engines", server)
        market_data = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        self.assertIn('"latest_source_timezone"', market_data)
        self.assertIn('"latest_raw_local_clock"', market_data)
        self.assertIn('"latest_raw_kst_clock"', market_data)


if __name__ == "__main__":
    unittest.main()
