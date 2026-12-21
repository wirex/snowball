"""Regression coverage for KOR's three scheduled cycles plus one rapid extra cycle."""
import ast
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")


def _function(name, namespace):
    tree = ast.parse(RUNTIME)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == name
    )
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(module, f"<{name}>", "exec"), namespace)
    return namespace[name]


class KorScheduledTradeCycleTests(unittest.TestCase):
    def _buy_adapter(self, *, submitted=True):
        clock = {"now": 1000.0}
        broker_state = {
            "positions": {"KOR": {"ticker": "069500"}},
            "pending_orders": {"KOR": None},
        }
        calls = []
        namespace = {
            "_safe_float": lambda value, default=0.0: (
                float(value) if value is not None else default
            ),
            "log_event_keepalive": lambda *args, **kwargs: None,
            "log_to_file": lambda *args, **kwargs: None,
            "_market_regime_engine_window_active": lambda *_args: True,
            "BUY_DISABLED": False,
            "TRADING_SHUTDOWN_TODAY": False,
            "STOP_LOSS_IN_PROGRESS": False,
            "LIVE_CONFIG": {},
            "is_regular_auto_trade_session": lambda *_args: True,

            "time": SimpleNamespace(time=lambda: clock["now"]),
            "_market_regime_direction_ticker": lambda *_args: "069500",
            "_market_regime_state_save": lambda: True,
            "_daily_single_trade_submit_buy": lambda *args, **kwargs: (
                calls.append((args, kwargs)) or submitted
            ),
            "_decision_engine_trade_state_load": lambda: broker_state,
        }
        now_kst = datetime(2026, 12, 17, 11, 30, tzinfo=timezone(timedelta(hours=9)))
        return _function("_market_regime_try_buy", namespace), broker_state, calls, clock, now_kst

    def test_normal_cycle_quota_increments_only_after_buy_is_accepted(self):
        buy, _state, calls, _clock, now_kst = self._buy_adapter()
        market_state = {
            "kor_pending_cycle_kind": "NORMAL_SLOT",
            "kor_normal_cycles_started": 2,
            "kor_rapid_cycles_started": 0,
        }
        self.assertTrue(
            buy("KOR", "BULLISH", "11:30 scheduled cycle", now_kst, market_state, "cycle-2")
        )
        self.assertEqual(market_state["kor_normal_cycles_started"], 3)
        self.assertEqual(market_state["kor_rapid_cycles_started"], 0)
        self.assertEqual(market_state["kor_last_counted_cycle_key"], "cycle-2")
        self.assertEqual(len(calls), 1)
        self.assertEqual(market_state["kor_pending_cycle_kind"], "")

    def test_rejected_buy_does_not_consume_cycle_quota_and_remains_retryable(self):
        buy, broker_state, calls, _clock, now_kst = self._buy_adapter(submitted=False)
        broker_state["positions"]["KOR"] = None
        market_state = {
            "kor_pending_cycle_kind": "NORMAL_SLOT",
            "kor_pending_cycle_signal_key": "retry-cycle",
            "kor_normal_cycles_started": 1,
            "kor_rapid_cycles_started": 0,
        }
        self.assertFalse(
            buy("KOR", "BULLISH", "scheduled cycle", now_kst, market_state, "retry-cycle")
        )
        self.assertEqual(market_state["kor_normal_cycles_started"], 1)
        self.assertEqual(market_state["kor_pending_cycle_kind"], "NORMAL_SLOT")
        self.assertEqual(market_state["kor_pending_cycle_signal_key"], "retry-cycle")
        self.assertEqual(len(calls), 1)

    def test_normal_cycle_three_limit_and_rapid_extra_one_limit_are_independent(self):
        buy, _state, calls, _clock, now_kst = self._buy_adapter()
        normal_state = {
            "kor_pending_cycle_kind": "NORMAL_SLOT",
            "kor_normal_cycles_started": 3,
            "kor_rapid_cycles_started": 0,
        }
        self.assertFalse(
            buy("KOR", "BULLISH", "blocked fourth normal cycle", now_kst, normal_state, "normal-4")
        )
        self.assertEqual(len(calls), 0)

        rapid_state = {
            "kor_pending_cycle_kind": "RAPID_EXTRA",
            "kor_normal_cycles_started": 3,
            "kor_rapid_cycles_started": 0,
        }
        self.assertTrue(
            buy("KOR", "BEARISH", "confirmed rapid extra", now_kst, rapid_state, "rapid-1")
        )
        self.assertEqual(rapid_state["kor_normal_cycles_started"], 3)
        self.assertEqual(rapid_state["kor_rapid_cycles_started"], 1)
        self.assertEqual(len(calls), 1)

        blocked_rapid = {
            "kor_pending_cycle_kind": "RAPID_EXTRA",
            "kor_normal_cycles_started": 3,
            "kor_rapid_cycles_started": 1,
        }
        self.assertFalse(
            buy("KOR", "BULLISH", "blocked second rapid extra", now_kst, blocked_rapid, "rapid-2")
        )
        self.assertEqual(len(calls), 1)


    def test_auto_off_discards_pending_kor_cycle_before_a_later_buy(self):
        start = RUNTIME.index("def _market_regime_apply_direction(")
        end = RUNTIME.index("\ndef _market_regime_common_pattern_snapshot(", start)
        apply_direction = RUNTIME[start:end]
        self.assertIn('globals().get("OBSERVATION_MODE", False)', apply_direction)
        self.assertIn('market_state["kor_pending_cycle_signal_key"] = ""', apply_direction)
        self.assertIn('market_state["pending_flip_direction"] = ""', apply_direction)
        self.assertIn("_discard_unexecuted_kor_cycle_when_auto_off()", apply_direction)
        self.assertNotIn("is_observation_mode()", RUNTIME)

    def test_same_direction_slot_event_is_published_as_a_trade_cycle(self):
        fields = _function(
            "_market_regime_common_pattern_direction_fields",
            {"COMMON_PATTERN_ENGINE_ID": "COMMON_PATTERN_ENGINE_V1"},
        )
        evaluation = {
            "direction": "BULLISH",
            "candidate_direction": "BULLISH",
            "previous_direction": "BULLISH",
            "status": "READY",
            "event": True,
            "entry_allowed": True,
            "trade_cycle_event": True,
            "trade_cycle_kind": "NORMAL_SLOT",
            "trade_cycle_slot": 2,
            "source_key": "KOR:COMMON:1m:123",
            "latest_1m_timestamp": 123.0,
            "selected_pattern": "PIVOT_STRUCTURE",
            "reason": "동일 방향 11:30 정규 재매매",
            "patterns": [],
        }
        result = fields("KOR", evaluation)
        self.assertTrue(result["trade_cycle_event"])
        self.assertEqual(result["trade_cycle_kind"], "NORMAL_SLOT")
        self.assertEqual(result["trade_cycle_slot"], 2)
        self.assertTrue(result["signal_event"])
        self.assertEqual(result["direction"], "BULLISH")

    def test_runtime_routes_same_direction_cycle_through_sell_then_flat_then_buy(self):
        start = RUNTIME.index("def _market_regime_apply_direction(")
        end = RUNTIME.index("\ndef _market_regime_common_pattern_snapshot(", start)
        apply_direction = RUNTIME[start:end]
        self.assertIn('if mode == "KOR" and bool(result.get("trade_cycle_event")):', apply_direction)
        self.assertIn('_decision_engine_process_exit(\n                    "KOR", ticker, "KOR_SCHEDULED_TRADE_CYCLE", now_kst', apply_direction)
        self.assertIn("kor_cycle_pending = bool(", apply_direction)
        self.assertIn("and not kor_cycle_pending", apply_direction)
        self.assertIn('market_state.get("kor_pending_cycle_signal_key")', apply_direction)
        self.assertIn('bool(result.get("signal_event"))', apply_direction)
        self.assertIn('not bool(result.get("trade_cycle_event"))', apply_direction)
        self.assertIn('KOR_DIRECTION_UPDATE_NO_TRADE_', apply_direction)


if __name__ == "__main__":
    unittest.main()
