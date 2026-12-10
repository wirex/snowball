"""USA runtime wording and wiring for Vertex Detection V2."""
import unittest
from pathlib import Path

from market_regime_runtime import install_market_regime_runtime
from vertex_detection import STRATEGY_ID_V2 as STRATEGY_ID


ROOT = Path(__file__).resolve().parents[1]


class UsaVertexDetectionRuntimeTests(unittest.TestCase):
    def test_strategy_id_and_usa_vertex_functions_are_installed(self):
        self.assertEqual(STRATEGY_ID, "VERTEX_DETECTION_V2")
        installed = install_market_regime_runtime({})
        for name in (
            "_market_regime_usa_vertex_detection_snapshot",
            "_market_regime_usa_vertex_direction_result",
            "_market_regime_notify_usa_vertex_detection",
            "_market_regime_apply_usa_vertex_detection",
            "_market_regime_usa_vertex_detection_basis_line",
        ):
            self.assertTrue(callable(installed.get(name)), name)

    def test_position_ticker_overrides_stale_saved_direction(self):
        installed = install_market_regime_runtime({
            "KOR_LEV": "KOR_LEV",
            "KOR_INV": "KOR_INV",
            "USA_LEV": "SOXL",
            "USA_INV": "SOXS",
        })
        resolve = installed["_market_regime_position_direction"]
        self.assertEqual(resolve({"ticker": "SOXL", "direction": "BEARISH"}), "BULLISH")
        self.assertEqual(resolve({"ticker": "SOXS", "direction": "BULLISH"}), "BEARISH")

    def test_restored_or_same_direction_vertex_cannot_trigger_position_exit(self):
        installed = install_market_regime_runtime({})
        is_reversal = installed["_market_regime_usa_vertex_is_direction_reversal"]
        self.assertFalse(is_reversal({
            "new_vertex": False,
            "direction_changed": False,
        }))
        self.assertFalse(is_reversal({
            "new_vertex": True,
            "direction_changed": False,
        }))
        self.assertFalse(is_reversal({
            "new_vertex": False,
            "direction_changed": True,
        }))
        self.assertTrue(is_reversal({
            "new_vertex": True,
            "direction_changed": True,
        }))

    def test_existing_opposite_position_exit_is_gated_by_real_vertex_reversal(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        adapter_start = runtime.index("def _market_regime_apply_usa_vertex_detection(")
        adapter_end = runtime.index("\ndef _market_regime_usa_tick(", adapter_start)
        adapter = runtime[adapter_start:adapter_end]
        self.assertIn(
            "direction_reversal = _market_regime_usa_vertex_is_direction_reversal(vertex)",
            adapter,
        )
        self.assertIn("direction_reversal\n            and (", adapter)
        self.assertNotIn(
            "or (\n                entry_direction\n                and held_direction",
            adapter,
        )

    def test_vertex_algorithm_uses_soxl_two_pivot_structure_and_excludes_other_inputs(self):
        source = (ROOT / "vertex_detection.py").read_text(encoding="utf-8")
        self.assertIn('STRATEGY_ID_V2 = "VERTEX_DETECTION_V2"', source)
        self.assertIn("def analyze_vertex_detection_v2(", source)
        self.assertIn("rows = _clean_bars(candles)", source)
        self.assertIn("_merge_confirmed_pivot_history(pivot_high_history, detected_highs)", source)
        self.assertIn("_merge_confirmed_pivot_history(pivot_low_history, detected_lows)", source)
        self.assertIn("high_delta > 0 and low_delta > 0", source)
        self.assertIn("high_delta < 0 and low_delta < 0", source)
        self.assertNotIn("VIXY", source)


    def test_runtime_has_no_retired_soxx_structure_algorithm_or_vixy_strategy_fetch(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("from vertex_detection import", runtime)
        self.assertIn("_market_regime_usa_vertex_detection_snapshot", runtime)
        self.assertIn("_market_regime_apply_usa_vertex_detection", runtime)
        self.assertNotIn("swing_structure_trade", runtime)
        self.assertNotIn("SOXX_STRUCTURE_EDGE_V1", runtime)
        snapshot_start = runtime.index("def _market_regime_usa_vertex_detection_snapshot(")
        snapshot_end = runtime.index("\ndef ", snapshot_start + 1)
        snapshot = runtime[snapshot_start:snapshot_end]
        self.assertIn('"SOXL", 1, max_bars=1600', snapshot)
        self.assertIn("pivot_high_history=pivot_high_history", snapshot)
        self.assertIn("pivot_low_history=pivot_low_history", snapshot)
        self.assertIn("aggregate_completed_15m_bars(bars_1m, now_ts=now_ts)", snapshot)
        self.assertIn("entry_candidate_direction == candidate_direction", snapshot)
        self.assertIn('"15M_DIRECTION_1M_ENTRY"', snapshot)
        self.assertNotIn('"SOXX"', snapshot)
        self.assertNotIn('"VIXY"', snapshot)

    def test_usa_status_describes_inverse_pivot_high_comparison(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("[VERTEX DETECTION] 최종 방향", runtime)
        self.assertIn("당일 누적 확정 SOXL 피봇", runtime)
        self.assertIn("HH+HL=BULLISH", runtime)
        self.assertIn("LH+LL=BEARISH", runtime)
        self.assertIn("완료 15분봉", runtime)
        self.assertIn("완료 1분봉", runtime)
        self.assertNotIn("구조 돌파 확인: 미발생 — 완료봉 종가 2회 확인 대기", runtime)
        self.assertIn("VERTEX_DETECTION_V2", runtime)
        self.assertIn("추가 매수 없음", runtime)

    def test_vertex_trade_alerts_are_deduplicated_by_direction_not_each_new_pivot(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        adapter_start = runtime.index("def _market_regime_apply_usa_vertex_detection(")
        adapter_end = runtime.index("\ndef _market_regime_usa_tick(", adapter_start)
        adapter = runtime[adapter_start:adapter_end]
        self.assertIn('market_state.get("last_vertex_entry_alert_direction")', adapter)
        self.assertIn('market_state.get("last_vertex_entry_sheet_direction")', adapter)
        self.assertIn("entry_telegram_direction != signal_entry_direction", adapter)
        self.assertIn("entry_sheet_direction != signal_entry_direction", adapter)
        self.assertIn('market_state.get("last_vertex_unheld_sell_telegram_direction")', adapter)
        self.assertIn('market_state.get("last_vertex_unheld_sell_sheet_direction")', adapter)
        self.assertIn("sell_telegram_direction != signal_entry_direction", adapter)
        self.assertIn("sell_sheet_direction != signal_entry_direction", adapter)
        self.assertIn('"last_vertex_entry_alert_direction"', runtime)
        self.assertIn('"last_vertex_entry_sheet_direction"', runtime)

    def test_reversal_keeps_the_pivot_active_until_the_opposite_buy_is_accepted(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        adapter_start = runtime.index("def _market_regime_apply_usa_vertex_detection(")
        adapter_end = runtime.index("\ndef _market_regime_usa_tick(", adapter_start)
        adapter = runtime[adapter_start:adapter_end]
        sell_start = adapter.index("# Do not advance the pivot baseline on the SELL leg")
        sell_end = adapter.index("if not entry_direction:", sell_start)
        self.assertNotIn("persist_vertex_baseline()", adapter[sell_start:sell_end])
        self.assertIn("notice_delivered = not callable(structure_notifier)", adapter)
        self.assertIn("last_entry_direction=last_entry_direction", runtime)
        self.assertIn("복원된 BULLISH 방향의 첫 진입 신호", runtime)
        self.assertIn("target_side_accepted", adapter)
        self.assertIn("if target_side_accepted:", adapter)
        self.assertIn('stale_exit_reason.startswith("USA_VERTEX_DETECTION:")', adapter)
        self.assertIn("[USA VERTEX EXIT CANCELLED]", adapter)
        self.assertIn('_market_regime_apply_direction("USA", trade_result', adapter)

        snapshot_start = runtime.index("def _market_regime_usa_vertex_detection_snapshot(")
        snapshot_end = runtime.index("\ndef _market_regime_usa_soxl_reference_quote(", snapshot_start)
        snapshot = runtime[snapshot_start:snapshot_end]
        self.assertIn('market_state["last_vertex_pivot_snapshot"] = history_snapshot', snapshot)
        self.assertIn("Persist both timeframes independently", snapshot)
        self.assertIn('"pivot_highs_1m"', snapshot)
        self.assertIn('"pivot_lows_1m"', snapshot)
        self.assertIn('history_snapshot["high"] = None', snapshot)
        self.assertNotIn('history_snapshot["direction"] = str(signal.get("market_direction"))', snapshot)


if __name__ == "__main__":
    unittest.main()
