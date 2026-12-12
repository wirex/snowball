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
        version_line = next(line for line in self.server.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", self.server.splitlines()[:10])
        self.assertIn("MARKET_REGIME_TRADING_ENABLED = True", self.server)
        decision = (ROOT / "decision_engine.py").read_text(encoding="utf-8")
        forecast = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
        self.assertIn(f'VERSION = "{version}"', decision)
        self.assertIn(f'VERSION = "{version}"', forecast)
        self.assertIn("analyze_completed_close_points as analyze_market_trend", self.server)
        self.assertNotIn("from market_regime_strategy import analyze_trend", self.server)
        self.assertIn("DECISION_ENGINE.evaluate_minute(", self.regime)
        self.assertIn("def _market_regime_usa_steady_trend_reversal_snapshot(", self.regime)
        self.assertIn("analyze_steady_trend_reversal_v1(", self.regime)
        self.assertIn("def _market_regime_apply_usa_strategy_signal(", self.regime)
        tick_start = self.regime.index("def _market_regime_usa_tick(")
        tick_end = self.regime.index("\ndef usa_market_regime_thread(", tick_start)
        usa_tick = self.regime[tick_start:tick_end]
        self.assertIn("_market_regime_usa_steady_trend_reversal_snapshot(", usa_tick)
        self.assertNotIn("_market_regime_usa_vertex_detection_snapshot(", usa_tick)
        self.assertIn('USA_RAPID_MOVE_V1_ID: "AUTO1_ENABLED"', self.regime)
        self.assertIn('USA_STEADY_TREND_REVERSAL_V1_ID: "AUTO2_ENABLED"', self.regime)
        self.assertIn("if not strategy_enabled:", self.regime)
        self.assertIn("allow_trade_signals=auto1_enabled", usa_tick)
        self.assertIn("allow_trade_signals=auto2_enabled", usa_tick)
        self.assertIn("_market_regime_apply_usa_strategy_signal(active_strategy_signal", usa_tick)
        self.assertIn("is_strategy_signal(trade_signal)", self.regime)
        coordinator = (ROOT / "vertex_direction_coordinator.py").read_text(encoding="utf-8")
        self.assertIn("next_allowed_direction", coordinator)
        self.assertIn("coordinate_direction_signals(", coordinator)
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
