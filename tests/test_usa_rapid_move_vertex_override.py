"""USA rapid-move events are routed through the independent side engines."""
from datetime import datetime, timezone
import threading
from unittest.mock import patch
import unittest

import market_regime_runtime as runtime
import vertex_bullish_engine as bullish_engine
import vertex_bearish_engine as bearish_engine
from vertex_direction_coordinator import (
    coordinate_direction_signals,
    default_coordinator_state,
)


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


def _rapid_up(timestamp=1_800_000_240):
    rapid = _rapid_down(timestamp)
    rapid.update({
        "category": "RAPID_UP",
        "direction": "BULLISH",
        "move_pct": 1.1,
        "change_1m_pct": 1.1,
        "change_2m_pct": 1.2,
        "change_3m_pct": 1.4,
    })
    return rapid


class USARapidMoveSplitEngineTests(unittest.TestCase):
    def test_rapid_down_is_seen_only_by_bearish_engine(self):
        bars = [{"timestamp": 1_800_000_240, "open": 50, "high": 51, "low": 49, "close": 50}]
        with patch.object(bullish_engine, "confirmed_inverse_pivot_highs", return_value=[]), \
             patch.object(bearish_engine, "confirmed_pivot_lows", return_value=[]):
            bullish = bullish_engine.analyze_bullish_engine(
                bars, rapid_move=_rapid_down(), enabled=True,
            )
            bearish = bearish_engine.analyze_bearish_engine(
                bars, rapid_move=_rapid_down(), enabled=True,
            )
        self.assertIsNone(bullish["event"])
        self.assertEqual(bearish["event"]["direction"], "BEARISH")
        self.assertEqual(bearish["event"]["event_type"], "RAPID_MOVE")

    def test_rapid_up_is_seen_only_by_bullish_engine(self):
        bars = [{"timestamp": 1_800_000_240, "open": 50, "high": 51, "low": 49, "close": 50}]
        with patch.object(bullish_engine, "confirmed_inverse_pivot_highs", return_value=[]), \
             patch.object(bearish_engine, "confirmed_pivot_lows", return_value=[]):
            bullish = bullish_engine.analyze_bullish_engine(
                bars, rapid_move=_rapid_up(), enabled=True,
            )
            bearish = bearish_engine.analyze_bearish_engine(
                bars, rapid_move=_rapid_up(), enabled=True,
            )
        self.assertEqual(bullish["event"]["direction"], "BULLISH")
        self.assertIsNone(bearish["event"])

    def test_rapid_signal_must_follow_the_coordinator_alternation(self):
        first = coordinate_direction_signals(
            {"direction": "BULLISH", "signal_key": "BULLISH:RAPID:1",
             "timestamp": 100.0, "reason": "rapid up"},
            None,
            state=default_coordinator_state(),
        )
        self.assertEqual(first["event"]["direction"], "BULLISH")

        bearish_rapid = {
            "direction": "BEARISH", "signal_key": "BEARISH:RAPID:2",
            "timestamp": 200.0, "reason": "rapid down",
        }
        second = coordinate_direction_signals(
            None, bearish_rapid, state=first["state"],
        )
        self.assertEqual(second["event"]["direction"], "BEARISH")
        self.assertEqual(second["state"]["next_allowed_direction"], "BULLISH")

        blocked = coordinate_direction_signals(
            None,
            {"direction": "BEARISH", "signal_key": "BEARISH:RAPID:3",
             "timestamp": 300.0, "reason": "another rapid down"},
            state=second["state"],
        )
        self.assertIsNone(blocked["event"])
        self.assertEqual(blocked["direction"], "BEARISH")
        self.assertEqual(blocked["status"], "ALTERNATION_WAIT")

    def test_disabled_bearish_engine_is_paused_then_handles_a_still_fresh_rapid_down_when_activated(self):
        bars = [{"timestamp": 1_800_000_240, "open": 50, "high": 51, "low": 49, "close": 50}]
        rapid = _rapid_down()
        with patch.object(
            bearish_engine, "confirmed_pivot_lows", return_value=[]
        ) as detector:
            disabled = bearish_engine.analyze_bearish_engine(
                bars, rapid_move=rapid, enabled=False,
            )
            detector.assert_not_called()
            activated = bearish_engine.analyze_bearish_engine(
                bars, rapid_move=rapid, enabled=True, state=disabled["state"],
            )
        self.assertIsNone(disabled["event"])
        self.assertEqual(disabled["state"]["last_rapid_source_key"], "")
        self.assertEqual(activated["event"]["direction"], "BEARISH")
        self.assertEqual(activated["event"]["event_type"], "RAPID_MOVE")
        self.assertEqual(
            activated["state"]["last_rapid_source_key"], rapid["source_key"]
        )

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_runtime_uses_abcd_as_official_usa_strategy_and_keeps_rapid_str_diagnostic(self):
        runtime_source = (runtime.__file__ and open(runtime.__file__, encoding="utf-8").read()) or ""
        start = runtime_source.index("def _market_regime_usa_tick(")
        end = runtime_source.index("\ndef usa_market_regime_thread(", start)
        tick = runtime_source[start:end]
        self.assertIn("_market_regime_abcd_direction_result(result)", tick)
        self.assertIn("_market_regime_usa_steady_trend_reversal_snapshot(", tick)
        self.assertIn("allow_trade_signals=False", tick)
        self.assertIn("[STR+PROB DIAGNOSTIC ONLY]", tick)
        self.assertNotIn("_market_regime_usa_rapid_move_strategy_signal(", tick)
        self.assertNotIn("_market_regime_usa_vertex_detection_snapshot(", tick)
        self.assertIn("D 위험", runtime_source)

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

    def test_process_restart_clears_side_engines_but_preserves_coordinator_and_execution_safety(self):
        started_at = 1_800_000_240.0
        fresh_bar_start = float((int(started_at // 60) + 1) * 60)
        coordinator_state = {
            "coordinator_id": "VERTEX_DIRECTION_COORDINATOR_V1",
            "last_emitted_direction": "BULLISH",
            "next_allowed_direction": "BEARISH",
            "last_signal_key": "bull-key",
            "sequence": 7,
        }
        state = {
            "usa_vertex_process_start_timestamp": started_at - 3600,
            "last_vertex_pivot_snapshot": {
                "algorithm": "VERTEX_DETECTION_V3",
                "symbol": "SOXL",
                "direction": "BULLISH",
                "high": {"timestamp": started_at - 600, "price": 32.27},
                "pivot_highs": [{"timestamp": started_at - 600, "price": 32.27}],
            },
            "usa_vertex_bullish_state": {"last_inverse_pivot_high": {"price": 32.27}},
            "usa_vertex_bearish_state": {"last_standard_pivot_low": {"price": 31.50}},
            "usa_vertex_coordinator_state": coordinator_state,
            "last_vertex_entry_direction": "BULLISH",
            "last_vertex_entry_alert_direction": "BULLISH",
            "last_vertex_entry_sheet_direction": "BULLISH",
            "last_confirmed_direction": "BULLISH",
            "last_confirmed_direction_source": "VERTEX_DETECTION_V3",
            "last_confirmed_sample_count": 2,
            "direction_candidate": "BULLISH",
            "direction_candidate_count": 2,
            "last_trade_direction": "BULLISH",
            "pending_broker_order": {"id": "broker-order-1"},
            "risk_guard": {"active": True},
        }
        with patch.object(runtime, "log_to_file", lambda *args, **kwargs: None, create=True), \
             patch.object(runtime, "_market_regime_state_save", lambda: True, create=True):
            cutoff = runtime._market_regime_usa_vertex_reset_for_process_start(
                state, started_at
            )

        self.assertEqual(cutoff, fresh_bar_start)
        self.assertNotIn("last_vertex_pivot_snapshot", state)
        self.assertNotIn("usa_vertex_bullish_state", state)
        self.assertNotIn("usa_vertex_bearish_state", state)
        self.assertEqual(state["usa_vertex_coordinator_state"], coordinator_state)
        self.assertNotIn("last_vertex_entry_direction", state)
        self.assertNotIn("last_confirmed_direction", state)
        self.assertNotIn("direction_candidate", state)
        self.assertEqual(state["last_direction"], "WAIT")
        self.assertEqual(state["last_trade_direction"], "BULLISH")
        self.assertEqual(state["pending_broker_order"], {"id": "broker-order-1"})
        self.assertEqual(state["risk_guard"], {"active": True})
        self.assertEqual(state["usa_vertex_process_start_timestamp"], started_at)

    def test_ny_session_date_rollover_preserves_str_state_and_drops_usa_vertex_state(self):
        coordinator = {
            "coordinator_id": "VERTEX_DIRECTION_COORDINATOR_V1",
            "last_emitted_direction": "BULLISH",
            "next_allowed_direction": "BEARISH",
            "last_signal_key": "bullish-event-7",
            "sequence": 7,
        }
        old_market = {
            "session_date": "20261211",
            "last_vertex_pivot_snapshot": {
                "algorithm": "VERTEX_DETECTION_V3",
                "symbol": "SOXL",
                "direction": "BULLISH",
                "high": {"timestamp": 1_800_000_000, "price": 32.0},
            },
            "usa_vertex_coordinator_state": coordinator,
            "usa_vertex_bullish_state": {
                "last_inverse_pivot_high": {"timestamp": 1_800_000_000, "price": 32.0}
            },
            "usa_vertex_bearish_state": {
                "last_standard_pivot_low": {"timestamp": 1_800_000_000, "price": 31.0}
            },
            "usa_steady_trend_reversal_v1_state": {
                "initialized": True,
                "direction": "BULLISH",
                "last_processed_timestamp": 1_800_000_000.0,
                "cycle_key": "20261211",
            },
            "usa_str_pending_events": [{"signal_key": "STR:BULLISH:1800000000", "direction": "BULLISH"}],
            "usa_str_process_start_timestamp": 1_799_999_900.0,
        }
        root = {
            "markets": {"KOR": {}, "USA": old_market},
            "state_load_error": False,
            "notifications": {"KOR": None, "USA": None},
        }
        namespace = {
            "MARKET_REGIME_STATE": root,
            "MARKET_REGIME_STATE_LOCK": threading.RLock(),
        }
        installed = runtime.install_market_regime_runtime(namespace)
        namespace.update(installed)
        # Save is mocked in the bound server namespace; the test only verifies
        # the rollover transformation and must not write a state file.
        namespace["_market_regime_state_save"] = lambda: True
        new_market = installed["_market_regime_market_state"]("USA", "20261212")

        self.assertEqual(
            new_market["usa_steady_trend_reversal_v1_state"]["direction"],
            "BULLISH",
        )
        self.assertEqual(
            new_market["usa_steady_trend_reversal_v1_state"]["last_processed_timestamp"],
            1_800_000_000.0,
        )
        self.assertEqual(
            new_market["usa_str_pending_events"][0]["signal_key"],
            "STR:BULLISH:1800000000",
        )
        self.assertNotIn("usa_vertex_coordinator_state", new_market)
        self.assertNotIn("usa_vertex_bullish_state", new_market)
        self.assertNotIn("usa_vertex_bearish_state", new_market)

    def test_same_process_does_not_reset_fresh_coordinator_and_side_state_again(self):
        started_at = 1_800_000_240.0
        fresh_bar_start = float((int(started_at // 60) + 1) * 60)
        snapshot = {"algorithm": "VERTEX_DETECTION_V3", "direction": "BULLISH"}
        coordinator = {
            "last_emitted_direction": "BULLISH",
            "next_allowed_direction": "BEARISH",
        }
        state = {
            "usa_vertex_process_start_timestamp": started_at,
            "usa_vertex_fresh_bar_start_timestamp": fresh_bar_start,
            "last_vertex_pivot_snapshot": snapshot,
            "usa_vertex_coordinator_state": coordinator,
            "usa_vertex_bullish_state": {"last_inverse_pivot_high": {"price": 32.0}},
        }
        cutoff = runtime._market_regime_usa_vertex_reset_for_process_start(
            state, started_at
        )
        self.assertEqual(cutoff, fresh_bar_start)
        self.assertIs(state["last_vertex_pivot_snapshot"], snapshot)
        self.assertIs(state["usa_vertex_coordinator_state"], coordinator)
        self.assertEqual(
            state["usa_vertex_bullish_state"]["last_inverse_pivot_high"]["price"],
            32.0,
        )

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
