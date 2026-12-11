"""USA rapid-move override persistence and AUTO behavior tests."""
from datetime import datetime, timezone
from unittest.mock import patch
import unittest

import market_regime_runtime as runtime


def _safe_float(value, default=0.0):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return result if result == result and abs(result) != float("inf") else default


def _rapid_down(timestamp=1_800_000_240):
    return {
        "ready": True,
        "confirmed": True,
        "category": "RAPID_DOWN",
        "direction": "BEARISH",
        "source_key": str(int(timestamp)),
        "timestamp": timestamp,
        "horizon_minutes": 1,
        "threshold_pct": 1.0,
        "move_pct": -1.1,
        "price": 49.0,
        "change_1m_pct": -1.1,
        "change_2m_pct": -1.2,
        "change_3m_pct": -1.4,
    }


class USARapidMoveVertexOverrideTests(unittest.TestCase):
    def test_rapid_move_override_is_evaluated_before_vertex_v3(self):
        runtime_source = (runtime.__file__ and open(runtime.__file__, encoding="utf-8").read()) or ""
        start = runtime_source.index("def _market_regime_usa_vertex_detection_snapshot(")
        end = runtime_source.index("def _market_regime_usa_soxl_reference_quote(", start)
        snapshot = runtime_source[start:end]
        rapid_eval = snapshot.index("evaluate_usa_rapid_move(bars_1m")
        rapid_override = snapshot.index("_market_regime_usa_rapid_move_strategy_signal(")
        rapid_return = snapshot.index("if isinstance(rapid_signal, dict):")
        vertex_v3 = snapshot.index("analyze_usa_vertex_detection(")
        self.assertLess(rapid_eval, rapid_override)
        self.assertLess(rapid_override, rapid_return)
        self.assertLess(rapid_return, vertex_v3)

    def test_seven_bar_state_log_emits_kst_ohlc_candle_and_close_states(self):
        rows = [
            {
                "timestamp": 1_800_000_000 + index * 60,
                "open": 100.0 + index,
                "high": 101.0 + index,
                "low": 99.0 + index,
                "close": 100.5 + index,
            }
            for index in range(8)
        ]
        calls = []
        with patch.object(runtime, "_safe_float", _safe_float, create=True), \
             patch.object(runtime, "log_event_keepalive",
                           lambda *args, **kwargs: calls.append((args, kwargs)), create=True):
            message = runtime._market_regime_usa_vertex_seven_bar_state_log(rows)

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0][0], "USA_VERTEX_SOXL_7_BAR_STATE")
        self.assertEqual(calls[0][1]["interval_sec"], 60)
        self.assertIn("최근 7개] 7/7", message)
        self.assertIn("양봉=7", message)
        self.assertIn("2027-01-15", message)
        self.assertIn("O=101.0000 H=102.0000 L=100.0000 C=101.5000", message)
        self.assertIn("🟢 종가↑", message)
        self.assertIn("신호등 🟢 상승=7 🔴 하락=0 ⚪ 보합=0 ⚫ 기준없음=0", message)

    def test_seven_bar_state_log_colors_close_to_close_down_flat_and_up(self):
        closes = [100.5, 101.0, 100.5, 100.5, 102.0, 101.0, 101.0, 100.9]
        rows = [
            {
                "timestamp": 1_800_000_000 + index * 60,
                "open": close,
                "high": close + 0.1,
                "low": close - 0.1,
                "close": close,
            }
            for index, close in enumerate(closes)
        ]
        with patch.object(runtime, "_safe_float", _safe_float, create=True):
            message = runtime._market_regime_usa_vertex_seven_bar_state_log(rows)

        self.assertIn("신호등 🟢 상승=2 🔴 하락=3 ⚪ 보합=2 ⚫ 기준없음=0", message)
        self.assertIn("🟢 종가↑ +0.498%", message)
        self.assertIn("🔴 종가↓ -0.495%", message)
        self.assertIn("⚪ 종가= 0.000%", message)

    def _patch_runtime(self, *, auto_on=False, positions=None):
        return patch.multiple(
            runtime,
            _safe_float=_safe_float,
            _as_kst_datetime=lambda *args, **kwargs: datetime(
                2026, 12, 11, 12, 0, tzinfo=timezone.utc
            ),
            _market_regime_state_save=lambda: True,
            log_to_file=lambda *args, **kwargs: None,
            _decision_engine_trade_state_load=lambda: {
                "state_load_error": False,
                "positions": positions or {},
                "pending_orders": {},
            },
            _market_regime_position_direction=lambda position: (
                str(position.get("direction") or "").upper()
                if isinstance(position, dict) else ""
            ),
            LIVE_CONFIG={"OBSERVATION_MODE": not auto_on},
            create=True,
        )

    def test_confirmed_rapid_direction_resets_v3_inverse_pivot_history(self):
        state = {
            "last_vertex_pivot_snapshot": {
                "algorithm": "VERTEX_DETECTION_V3",
                "symbol": "SOXL",
                "direction": "BULLISH",
                "pivot_highs": [{"price": 60.0}],
            }
        }
        bar_ts = 1_800_000_240
        with self._patch_runtime(auto_on=False):
            signal = runtime._market_regime_usa_rapid_move_strategy_signal(
                _rapid_down(bar_ts),
                state,
                "BULLISH",
                bar_ts + 60,
                "REGULAR",
                "USA-CYCLE",
                latest_bar_timestamp=bar_ts,
            )

        self.assertEqual(state["usa_rapid_move_pending_direction"], "BEARISH")
        self.assertEqual(state["usa_vertex_reset_after_timestamp"], bar_ts)
        snapshot = state["last_vertex_pivot_snapshot"]
        self.assertEqual(snapshot["direction"], "BEARISH")
        self.assertEqual(snapshot["pivot_highs"], [])
        self.assertEqual(snapshot["version"], 3)
        self.assertEqual(snapshot["timeframe"], "1M_4L_3R")
        self.assertEqual(snapshot["pivot_lows"], [])
        self.assertIsNone(snapshot["low"])
        self.assertNotIn("pivot_highs_1m", snapshot)
        self.assertNotIn("pivot_lows_1m", snapshot)
        self.assertTrue(signal["vertex"]["rapid_move_confirmed"])
        self.assertEqual(signal["trade_signal"]["entry"]["direction"], "BEARISH")
        self.assertEqual(signal["trade_signal"]["entry"]["ticker"], "SOXS")

    def test_auto_off_records_rapid_event_once_then_releases_vertex_analysis(self):
        state = {}
        bar_ts = 1_800_000_240
        with self._patch_runtime(auto_on=False):
            first = runtime._market_regime_usa_rapid_move_strategy_signal(
                _rapid_down(bar_ts),
                state,
                "BULLISH",
                bar_ts + 60,
                "REGULAR",
                "USA-CYCLE",
                latest_bar_timestamp=bar_ts,
            )
            subsequent = runtime._market_regime_usa_rapid_move_strategy_signal(
                _rapid_down(bar_ts + 60),
                state,
                "BEARISH",
                bar_ts + 120,
                "REGULAR",
                "USA-CYCLE",
                latest_bar_timestamp=bar_ts + 60,
            )

        self.assertIsNotNone(first)
        self.assertIsNone(subsequent)
        self.assertEqual(state["usa_rapid_move_pending_direction"], "BEARISH")

    def test_auto_on_keeps_retrying_same_rapid_trade_until_target_is_held(self):
        state = {}
        bar_ts = 1_800_000_240
        with self._patch_runtime(auto_on=True):
            first = runtime._market_regime_usa_rapid_move_strategy_signal(
                _rapid_down(bar_ts),
                state,
                "BULLISH",
                bar_ts + 60,
                "REGULAR",
                "USA-CYCLE",
                latest_bar_timestamp=bar_ts,
            )
            retry = runtime._market_regime_usa_rapid_move_strategy_signal(
                {"ready": True, "confirmed": False, "category": "NORMAL"},
                state,
                "BEARISH",
                bar_ts + 120,
                "REGULAR",
                "USA-CYCLE",
                latest_bar_timestamp=bar_ts + 60,
            )

        self.assertEqual(first["trade_signal"]["entry"]["signal_key"], retry["trade_signal"]["entry"]["signal_key"])
        self.assertNotEqual(first["source_key"], retry["source_key"])
        self.assertEqual(retry["trade_signal"]["entry"]["ticker"], "SOXS")

    def test_matching_account_position_clears_pending_rapid_trade(self):
        state = {
            "usa_rapid_move_pending_direction": "BEARISH",
            "usa_rapid_move_pending_source_key": "SOXL:RAPID:1800000240:BEARISH",
            "usa_rapid_move_previous_direction": "BULLISH",
            "usa_rapid_move_pending_details": {"move_pct": -1.1},
        }
        with self._patch_runtime(auto_on=True, positions={"USA": {"direction": "BEARISH"}}):
            signal = runtime._market_regime_usa_rapid_move_strategy_signal(
                {"ready": True, "confirmed": False, "category": "NORMAL"},
                state,
                "BEARISH",
                1_800_000_360,
                "REGULAR",
                "USA-CYCLE",
                latest_bar_timestamp=1_800_000_300,
            )

        self.assertIsNone(signal)
        self.assertNotIn("usa_rapid_move_pending_direction", state)
        self.assertNotIn("usa_rapid_move_pending_source_key", state)


    def test_process_restart_clears_saved_vertex_state_but_preserves_execution_and_risk_state(self):
        started_at = 1_800_000_240.0
        fresh_bar_start = float((int(started_at // 60) + 1) * 60)
        state = {
            "usa_vertex_process_start_timestamp": started_at - 3600,
            "last_vertex_pivot_snapshot": {
                "algorithm": "VERTEX_DETECTION_V3",
                "symbol": "SOXL",
                "direction": "BULLISH",
                "high": {"timestamp": started_at - 600, "price": 32.27},
                "pivot_highs": [{"timestamp": started_at - 600, "price": 32.27}],
            },
            "last_vertex_entry_direction": "BULLISH",
            "last_vertex_entry_alert_direction": "BULLISH",
            "last_vertex_entry_sheet_direction": "BULLISH",
            "last_confirmed_direction": "BULLISH",
            "last_confirmed_direction_source": "VERTEX_DETECTION_V3",
            "last_confirmed_sample_count": 2,
            "direction_candidate": "BULLISH",
            "direction_candidate_count": 2,
            "usa_rapid_move_pending_direction": "BEARISH",
            "usa_rapid_move_pending_source_key": "old-bar-event",
            "last_trade_direction": "BULLISH",
            "pending_broker_order": {"id": "broker-order-1"},
            "risk_guard": {"active": True},
        }
        with patch.object(runtime, "log_to_file", lambda *args, **kwargs: None, create=True), patch.object(runtime, "_market_regime_state_save", lambda: True, create=True):
             patch.object(runtime, "_market_regime_state_save", lambda: True, create=True):
            cutoff = runtime._market_regime_usa_vertex_reset_for_process_start(
                state, started_at
            )

        self.assertEqual(cutoff, fresh_bar_start)
        self.assertNotIn("last_vertex_pivot_snapshot", state)
        self.assertNotIn("last_vertex_entry_direction", state)
        self.assertNotIn("last_vertex_entry_alert_direction", state)
        self.assertNotIn("last_vertex_entry_sheet_direction", state)
        self.assertNotIn("last_confirmed_direction", state)
        self.assertNotIn("direction_candidate", state)
        self.assertNotIn("usa_rapid_move_pending_direction", state)
        self.assertEqual(state["last_direction"], "WAIT")
        self.assertEqual(state["last_trade_direction"], "BULLISH")
        self.assertEqual(state["pending_broker_order"], {"id": "broker-order-1"})
        self.assertEqual(state["risk_guard"], {"active": True})
        self.assertEqual(state["usa_vertex_process_start_timestamp"], started_at)

    def test_same_process_does_not_reset_fresh_vertex_state_again(self):
        started_at = 1_800_000_240.0
        fresh_bar_start = float((int(started_at // 60) + 1) * 60)
        snapshot = {"algorithm": "VERTEX_DETECTION_V3", "direction": "BULLISH"}
        state = {
            "usa_vertex_process_start_timestamp": started_at,
            "usa_vertex_fresh_bar_start_timestamp": fresh_bar_start,
            "last_vertex_pivot_snapshot": snapshot,
            "last_vertex_entry_direction": "BULLISH",
        }
        cutoff = runtime._market_regime_usa_vertex_reset_for_process_start(
            state, started_at
        )
        self.assertEqual(cutoff, fresh_bar_start)
        self.assertIs(state["last_vertex_pivot_snapshot"], snapshot)
        self.assertEqual(state["last_vertex_entry_direction"], "BULLISH")

    def test_process_bar_filter_excludes_every_prestart_minute_candle(self):
        started_at = 1_800_000_240.0
        fresh_bar_start = float((int(started_at // 60) + 1) * 60)
        rows = [
            {"timestamp": fresh_bar_start - 120, "close": 100.0},
            {"timestamp": fresh_bar_start - 60, "close": 99.0},
            {"timestamp": fresh_bar_start, "close": 98.0},
            {"timestamp": fresh_bar_start + 60, "close": 97.0},
        ]
        fresh = runtime._market_regime_usa_vertex_filter_process_bars(
            rows, fresh_bar_start
        )
        self.assertEqual(
            [row["timestamp"] for row in fresh],
            [fresh_bar_start, fresh_bar_start + 60],
        )


if __name__ == "__main__":
    unittest.main()
