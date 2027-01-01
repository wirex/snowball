"""Regression checks for the shared KOR/USA completed-3m BOS strategy."""
from pathlib import Path
import unittest

from strategy_plugin import ENGINE_ID, STRATEGY_MODULE, strategy_is_registered


ROOT = Path(__file__).resolve().parents[1]
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
STRATEGY = (ROOT / "trading_strategy.py").read_text(encoding="utf-8")
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")


class BOSOfficialDirectionTests(unittest.TestCase):
    def test_registered_strategy_is_the_bos_module(self):
        self.assertEqual(ENGINE_ID, "STRATEGY_PLUGIN_V1")
        self.assertEqual(STRATEGY_MODULE, "trading_strategy")
        self.assertTrue(strategy_is_registered())
        self.assertIn("importlib.import_module(STRATEGY_MODULE)", (ROOT / "strategy_plugin.py").read_text(encoding="utf-8"))

    def test_completed_three_minute_bos_is_the_only_official_direction(self):
        start = STRATEGY.index("def evaluate_strategy(market, bars_1m, bars_5m, context):")
        end = STRATEGY.index("\ndef ", start + 10)
        evaluator = STRATEGY[start:end]

        self.assertIn("bars_3m = _completed_3m_bars(one_minute_bars, now_ts)", evaluator)
        self.assertIn("bos_reference = _bos_snapshot(bars_3m)", evaluator)
        self.assertIn("direction = bos_direction", evaluator)
        self.assertIn('"official_direction_confirmation": "BOS_ONLY"', evaluator)
        self.assertNotIn("direction = ema_direction", evaluator)
        self.assertNotIn("direction = etf_direction", evaluator)
        self.assertIn("BOS_LOOKBACK_BARS = 10", STRATEGY)
        self.assertIn("BOS_MAX_AGE_BARS = 10", STRATEGY)

    def test_both_markets_use_the_correct_bos_reference_symbol(self):
        start = STRATEGY.index("def evaluate_strategy(market, bars_1m, bars_5m, context):")
        end = STRATEGY.index("\ndef ", start + 10)
        evaluator = STRATEGY[start:end]

        self.assertIn('symbol = "069500" if market == "KOR" else "SOXL"', evaluator)
        self.assertIn("KOR_STRATEGY_ID", evaluator)
        self.assertIn("STRATEGY_ID", evaluator)

    def test_both_market_runtime_paths_use_the_same_plugin_adapter(self):
        adapter_start = REGIME.index("def _market_regime_common_pattern_snapshot(")
        adapter_end = REGIME.index("\ndef _market_regime_kor_vertex_detection_snapshot(", adapter_start)
        adapter = REGIME[adapter_start:adapter_end]

        kor_start = REGIME.index("def _market_regime_kor_result(")
        kor_end = REGIME.index("\ndef _market_regime_flash_flip_action(", kor_start)
        kor_result = REGIME[kor_start:kor_end]

        usa_start = REGIME.index("def _market_regime_usa_tick(")
        usa_end = REGIME.index("\ndef usa_market_regime_thread(", usa_start)
        usa_tick = REGIME[usa_start:usa_end]

        self.assertIn("evaluate_common_pattern(", adapter)
        self.assertIn('"KOR_BOS_3M_ONLY_V1" if mode == "KOR" else "USA_BOS_3M_ONLY_V1"', adapter)
        self.assertIn('_market_regime_common_pattern_snapshot(\n        "KOR"', kor_result)
        self.assertIn('_market_regime_common_pattern_snapshot(\n        "USA"', usa_tick)
        self.assertIn('_market_regime_apply_direction("KOR", result', REGIME)
        self.assertIn('_market_regime_apply_direction("USA", result', usa_tick)

    def test_server_starts_only_the_plugin_market_workers_and_execution_guards(self):
        self.assertIn("target=kor_decision_engine_thread", SERVER)
        self.assertIn("target=usa_market_regime_thread", SERVER)
        self.assertIn("target=decision_engine_exit_monitor_thread", SERVER)
        self.assertIn("target=stop_loss_thread", SERVER)
        self.assertIn("target=telegram_command_thread", SERVER)
        self.assertIn("AUTO OFF (재시작 시 항상 안전 기본값)", SERVER)


if __name__ == "__main__":
    unittest.main()
