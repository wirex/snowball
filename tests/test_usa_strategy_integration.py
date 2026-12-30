import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestDecisionEngineStrategyIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.regime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.strategy = (ROOT / "market_regime_strategy.py").read_text(encoding="utf-8")
        cls.order_source = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")

    def test_version_and_single_strategy_authority(self):
        version_line = next(line for line in self.server.splitlines() if line.startswith("# Version:"))
        version = version_line.split(":", 1)[1].strip()
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        constant_line = next(line for line in self.server.splitlines() if line.startswith('VERSION = "'))
        self.assertEqual(version, constant_line.split('"')[1])
        self.assertIn(f"# Version: {version}", self.server.splitlines()[:10])
        self.assertIn("MARKET_REGIME_TRADING_ENABLED = True", self.server)
        self.assertIn(f'VERSION = "{version}"', self.regime)
        plugin = (ROOT / "strategy_plugin.py").read_text(encoding="utf-8")
        self.assertIn('ENGINE_ID = "STRATEGY_PLUGIN_V1"', plugin)
        self.assertIn('STRATEGY_MODULE = "trading_strategy"', plugin)
        self.assertIn(f'VERSION = "{version}"', plugin)
        strategy_module = (ROOT / "trading_strategy.py").read_text(encoding="utf-8")
        self.assertIn(f'VERSION = "{version}"', strategy_module)
        self.assertIn("evaluate_strategy_plugin", self.regime)
        self.assertIn('STRATEGY_ID = "USA_EMA12_EMA26_3M_PRIMARY_V1"', strategy_module)
        self.assertIn("TREND_TIMEFRAME_MINUTES = 3", strategy_module)
        self.assertIn('"ema_can_block_official_direction": True', strategy_module)
        self.assertIn('"etf_can_block_official_direction": False', strategy_module)
        self.assertIn('"etf_confirmation_filter_enabled": False', strategy_module)
        self.assertNotIn("PIVOT_BREAKOUT_V2", strategy_module)
        self.assertNotIn("_confirmed_pivots", strategy_module)
        self.assertNotIn("_micro_structure_signal", strategy_module)
        self.assertIn("BOS_LOOKBACK_BARS = 10", strategy_module)
        self.assertIn("BOS_MAX_AGE_BARS = 10", strategy_module)
        self.assertIn("elif bos_direction != ema_direction:", strategy_module)
        self.assertIn('"official_direction_confirmation": "EMA_AND_BOS_SAME_DIRECTION"', strategy_module)
        self.assertIn('"bos_confirmation_enabled": True', strategy_module)
        self.assertNotIn("evaluate_usa_rapid_move", strategy_module)
        self.assertNotIn('"USA_SOXX_RAPID_SHOCK_V1"', strategy_module)
        self.assertIn('symbol="SOXX"', self.regime)
        self.assertIn("USA SOXX RAPID RISK", self.regime)
        self.assertIn('official_direction_algorithm = "USA_EMA12_EMA26_3M_PRIMARY_V1"', self.regime)
        self.assertIn("usa_soxx_rapid_risk_alert=soxx_rapid_risk_alert", self.regime)
        self.assertNotIn("USA_SOXX_RAPID_SHOCK_V1", self.regime)
        self.assertNotIn("soxx_rapid_primary_event", self.regime)
        self.assertNotIn("DECISION_ENGINE.evaluate_minute(", self.regime)

        kor_start = self.regime.index("def _market_regime_kor_result(")
        kor_end = self.regime.index("def _market_regime_flash_flip_action(", kor_start)
        kor_result = self.regime[kor_start:kor_end]
        tick_start = self.regime.index("def _market_regime_usa_tick(")
        tick_end = self.regime.index("\ndef usa_market_regime_thread(", tick_start)
        usa_tick = self.regime[tick_start:tick_end]

        self.assertIn('_market_regime_common_pattern_snapshot(\n        "KOR"', kor_result)
        self.assertIn('_market_regime_common_pattern_snapshot(\n        "USA"', usa_tick)
        self.assertIn("usa_etf_confirmation=usa_etf_confirmation", usa_tick)
        self.assertNotIn("_usa_pattern_detect_v1(", usa_tick)
        self.assertNotIn('pattern_evaluator("SOXL"', usa_tick)
        self.assertNotIn("PATTERN_DETECT_V1", usa_tick)
        self.assertNotIn("evaluate_market_regime_abcd(", usa_tick)
        self.assertIn("_market_regime_common_pattern_direction_fields(", usa_tick)
        self.assertIn("_market_regime_publish_status(\"USA\", result", usa_tick)
        self.assertIn("evaluate_usa_entry_risk(", usa_tick)
        self.assertIn('_market_regime_apply_direction("USA", result', usa_tick)
        self.assertIn("strategy_entry_allowed = bool(result.get(\"entry_allowed\"))", self.regime)
        self.assertIn("if _strategy_entry_gate():", self.regime)
        self.assertNotIn("t_usa_30m_pattern_filter.start()", self.server)
        self.assertNotIn("t_adaptive_weights.start()", self.server)
        self.assertNotIn("from market_regime_strategy import analyze_trend", self.server)
        self.assertNotIn("from runtime_loop import", self.server)
        self.assertNotIn("t_data.start()", self.server)


    def test_kor_program_flow_sends_required_exchange_and_market_codes(self):
        start = self.server.index("def _fetch_kor_program_flow():")
        end = self.server.index("\ndef _collect_kor_market_flow(", start)
        source = self.server[start:end]
        self.assertIn('"EXCH_DIV_CLS_CODE": "J"', source)
        self.assertIn('"MRKT_DIV_CLS_CODE": "1"', source)

    def test_kor_and_usa_use_the_same_completed_bar_trend_algorithm(self):
        self.forecast = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
        self.market_data = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        self.assertIn("def analyze_completed_trend(", self.forecast)
        self.assertIn("analyze_completed_trend,", self.strategy)
        self.assertIn("analyze_completed_trend(", self.market_data)
        self.assertNotIn("def analyze_trend(values):", self.strategy)
        self.assertNotIn("ema20_ema50_spread_pct", self.strategy)
        self.assertNotIn("day_score = _scaled(day_pct", self.strategy)
        self.assertNotIn('if close > vwap:', self.strategy)

    def test_retired_strategy_workers_are_absent(self):
        for marker in (
            "def _fast_stochastic_observe_ticker(",
            "def detect_bearish_bos_3m(",
            "def soxl_accumulation_watcher_thread(",
            "def _soxl_split_sheet_log(",
            "[BOS 3분봉 청산 신호]",
            "[INVEST]",
            "[MONITOR]",
        ):
            self.assertNotIn(marker, self.server)

    def test_broker_execution_bridge_remains_separate_from_direction_engine(self):
        self.assertIn("def execute_order(", self.order_source)
        self.assertIn("def execute_buy(", self.order_source)
        self.assertIn("def _decision_engine_process_exit(", (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
