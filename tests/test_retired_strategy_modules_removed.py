"""Guardrails: Vertex Detection V3 is the only automatic direction algorithm."""
from pathlib import Path
import unittest
ROOT = Path(__file__).resolve().parents[1]

RETIRED_MODULES = (
    "decision_engine.py", "forecast_engine.py", "usa_rapid_move.py", "adaptive_weight_runtime.py",
    "kor_crash_warning_runtime.py", "kor_flash_crash_guard.py",
    "rapid_move_direction.py", "market_regime_strategy.py",
    "accumulation_engine.py", "bos_direction_state.py", "ema_cross_alert.py",
    "ema_primary_bos_manager.py", "smart_money_flow.py", "sox_bos_source.py",
    "usa_sox_trend_strategy.py", "swing_structure_trade.py", "whipsaw_observation.py",
)

class VertexV3OnlyArchitectureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=(ROOT/"server.py").read_text(encoding="utf-8")
        cls.runtime=(ROOT/"market_regime_runtime.py").read_text(encoding="utf-8")
        cls.market_data=(ROOT/"market_data_runtime.py").read_text(encoding="utf-8")
        cls.orders=(ROOT/"order_execution_runtime.py").read_text(encoding="utf-8")
        cls.exits=(ROOT/"position_exit_runtime.py").read_text(encoding="utf-8")
        cls.telegram=(ROOT/"telegram_commands_runtime.py").read_text(encoding="utf-8")

    def test_retired_algorithm_modules_are_deleted(self):
        for name in RETIRED_MODULES:
            with self.subTest(name=name): self.assertFalse((ROOT/name).exists())

    def test_active_market_direction_is_shared_vertex_v3_for_kor_and_usa(self):
        self.assertIn('ACTIVE_DIRECTION_ALGORITHM = "VERTEX_DETECTION_V3"', self.server)
        self.assertIn('def _market_regime_usa_tick(', self.runtime)
        self.assertIn('analyze_usa_vertex_detection(', self.runtime)
        self.assertIn('"VERTEX_DETECTION_V3"', self.runtime)
        self.assertIn('def _market_regime_kor_tick(', self.runtime)
        self.assertIn('analyze_kor_vertex_detection(', self.runtime)
        self.assertIn('symbol="069500"', (ROOT/"vertex_direction_coordinator.py").read_text(encoding="utf-8"))
        self.assertIn('inverse_ticker="114800"', (ROOT/"vertex_direction_coordinator.py").read_text(encoding="utf-8"))
        self.assertNotIn('Thread(target=kor_decision_engine_thread', self.server)
        self.assertNotIn('USA_ADAPTIVE_WEIGHTS_ENABLED', self.server)

    def test_vertex_v3_is_the_only_direction_source_for_persistence(self):
        self.assertIn('"direction_source": "VERTEX_DETECTION_V3"', self.runtime)
        self.assertNotIn('composite_reference', self.runtime)
        self.assertNotIn('usa_timing_5m_bucket', self.runtime)
        self.assertIn('"score": None', self.runtime)

    def test_only_soxl_completed_one_minute_bars_feed_v3(self):
        self.assertIn('_usa_kis_exchange_routes_for_symbol("SOXL", session', self.market_data)
        self.assertIn('"SOXL": {"DAY":', self.market_data)
        self.assertIn('for interval_minutes in (1,):', self.market_data)
        self.assertNotIn('"QQQ":  {"DAY":', self.market_data)
        self.assertNotIn('_fetch_kis_usa_macro_etf_snapshots', self.market_data)
        self.assertNotIn('analyze_completed_trend', self.market_data)
        self.assertNotIn('score_usa_decision', self.market_data)

    def test_v3_emits_confirmed_pivot_events_only(self):
        self.assertNotIn("RAPID_MOVE", self.runtime)
        self.assertNotIn("RAPID_MOVE", (ROOT/"vertex_bullish_engine.py").read_text(encoding="utf-8"))
        self.assertNotIn("RAPID_MOVE", (ROOT/"vertex_bearish_engine.py").read_text(encoding="utf-8"))
        self.assertNotIn("rapid_move", (ROOT/"vertex_direction_coordinator.py").read_text(encoding="utf-8"))

    def test_common_order_and_account_safety_remain_separate(self):
        self.assertIn('def execute_order(', self.orders)
        self.assertIn('def _decision_engine_process_exit(', self.exits)
        self.assertIn('def _market_close_liquidation_tick(', self.server)
        self.assertIn('MAX_DAILY_LOSS_PERCENT', self.server)
        self.assertIn('STOP_LOSS_COOLDOWN_SEC', self.server)
        self.assertIn('def manual_position_guard_thread(', self.server)
        self.assertIn('"/buy"', self.telegram)
        self.assertIn('"/sell"', self.telegram)
        self.assertNotIn('def range_guard_thread(', self.server)
        self.assertNotIn('def execute_decision(', self.orders)

    def test_kor_and_usa_share_vertex_v3_but_keep_common_order_guards(self):
        self.assertIn('def _market_regime_kor_tick(', self.runtime)
        self.assertIn('def execute_buy(', self.orders)
        self.assertIn('def execute_order(', self.orders)
        self.assertIn('is_regular_auto_trade_session(mode, "BUY", now_kst)', self.runtime)

if __name__ == "__main__": unittest.main()
