"""Unit tests for persisted daily risk state snapshots."""
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from daily_risk_state_runtime import install_daily_risk_state_runtime


def _read_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_json_atomic(path, document, ensure_ascii=False, indent=2, fsync=True):
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    temp_path = path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=ensure_ascii, indent=indent)
        if fsync:
            handle.flush()
            os.fsync(handle.fileno())
    os.replace(temp_path, path)


class DailyRiskStatePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.session_date = "20261203"
        self.logs = []
        self.namespace = {
            "__name__": "daily_risk_state_test",
            "__builtins__": __builtins__,
            "os": os,
            "time": time,
            "datetime": datetime,
            "ZoneInfo": ZoneInfo,
            "DAILY_RISK_STATE_PATH": os.path.join(self.tempdir.name, "daily_risk_state.json"),
            "DAILY_RISK_STATE_LOCK": threading.RLock(),
            "read_json_state_file": _read_json,
            "write_json_state_file_atomic": _write_json_atomic,
            "LIVE_CONFIG": {
                "CURRENT_MODE": "KOR",
                "DAILY_EQUITY_BASELINE": {},
                "DAILY_EQUITY_CURRENT": {},
                "DAILY_EQUITY_LOSS_PCT": {},
                "DAILY_EQUITY_SESSION": {},
                "DAILY_EQUITY_BASELINE_REASON": {},
                "DAILY_EQUITY_BASELINE_TS": {},
                "DAILY_EQUITY_LAST_SAMPLE_TS": {},
                "_LAST_EQUITY_LOG_PCT": {},
                "_EMA520_WHIPSAW_GUARD_STATE": {},
            },
            "CURRENT_MODE": "KOR",
            "_session_date": lambda mode: self.session_date,
            "resolve_session_mode": lambda: ("KOR", "KOR"),
            "log_to_file": self.logs.append,
            "TODAY_TRADE_COUNT": 0,
            "TODAY_LOSS_COUNT": 0,
            "TODAY_TOTAL_LOSS_COUNT": 0,
            "TODAY_NET_RETURN": 0.0,
            "TODAY_CUMULATIVE_LOSS_PCT": 0.0,
            "TRADING_SHUTDOWN_TODAY": False,
            "CONSECUTIVE_LOSS_COUNT": 0,
            "STOP_LOSS_COOLDOWN_UNTIL": 0.0,
            "STOP_LOSS_IN_PROGRESS": False,
            "STOP_LOSS_COOLDOWN_DICT": {},
            "REENTRY_WAIT_STATE": {
                "KOR": {"active": False, "blocked_direction": "", "ticker": "", "reason": ""},
                "USA": {"active": False, "blocked_direction": "", "ticker": "", "reason": ""},
            },
        }
        self.functions = install_daily_risk_state_runtime(self.namespace)
        self.namespace.update(self.functions)

    def tearDown(self):
        self.tempdir.cleanup()

    def test_same_session_snapshot_restores_counters_equity_and_guards(self):
        now = time.time()
        ns = self.namespace
        ns["TODAY_TRADE_COUNT"] = 4
        ns["TODAY_LOSS_COUNT"] = 2
        ns["TODAY_TOTAL_LOSS_COUNT"] = 3
        ns["TODAY_NET_RETURN"] = -1.75
        ns["TODAY_CUMULATIVE_LOSS_PCT"] = 2.25
        ns["TRADING_SHUTDOWN_TODAY"] = True
        ns["CONSECUTIVE_LOSS_COUNT"] = 2
        ns["STOP_LOSS_COOLDOWN_UNTIL"] = now + 90
        ns["STOP_LOSS_IN_PROGRESS"] = True
        ns["STOP_LOSS_COOLDOWN_DICT"] = {
            "SOXL": now + 120,
            "EXPIRED": now - 10,
        }
        ns["REENTRY_WAIT_STATE"]["KOR"] = {
            "active": True, "blocked_direction": "BULLISH", "ticker": "SOXL", "reason": "SELL"
        }
        ns["LIVE_CONFIG"]["_EMA520_WHIPSAW_GUARD_STATE"] = {
            "KOR": {"paused": True, "reason": "CONFIRMED_REVERSAL"}
        }
        ns["LIVE_CONFIG"]["EMA520_WHIPSAW_LIQUIDATION_PENDING"] = {"SOXL": {"qty": 2}}
        ns["LIVE_CONFIG"]["EMA520_WHIPSAW_BUY_BLOCK"] = True
        ns["LIVE_CONFIG"]["EMA520_WHIPSAW_BUY_BLOCK_REASON"] = "PENDING_SELL"
        ns["LIVE_CONFIG"]["DAILY_EQUITY_BASELINE"] = {"KOR": 100000.0}
        ns["LIVE_CONFIG"]["DAILY_EQUITY_CURRENT"] = {"KOR": 97500.0}
        ns["LIVE_CONFIG"]["DAILY_EQUITY_LOSS_PCT"] = {"KOR": 2.5}
        ns["LIVE_CONFIG"]["DAILY_EQUITY_SESSION"] = {"KOR": "KOR:20261203"}
        ns["LIVE_CONFIG"]["DAILY_EQUITY_BASELINE_REASON"] = {"KOR": "KOR_OPEN_SESSION"}
        ns["LIVE_CONFIG"]["DAILY_EQUITY_BASELINE_TS"] = {"KOR": "2026-12-03T09:00:00+09:00"}
        ns["LIVE_CONFIG"]["DAILY_EQUITY_LAST_SAMPLE_TS"] = {"KOR": now - 25}
        ns["LIVE_CONFIG"]["_LAST_EQUITY_LOG_PCT"] = {"KOR": 2.4}

        self.assertTrue(self.functions["save_daily_risk_state"]("KOR", "UNIT_TEST"))

        ns["TODAY_TRADE_COUNT"] = 0
        ns["TODAY_LOSS_COUNT"] = 0
        ns["TODAY_TOTAL_LOSS_COUNT"] = 0
        ns["TODAY_NET_RETURN"] = 0.0
        ns["TODAY_CUMULATIVE_LOSS_PCT"] = 0.0
        ns["TRADING_SHUTDOWN_TODAY"] = False
        ns["CONSECUTIVE_LOSS_COUNT"] = 0
        ns["STOP_LOSS_COOLDOWN_UNTIL"] = 0.0
        ns["STOP_LOSS_IN_PROGRESS"] = True
        ns["STOP_LOSS_COOLDOWN_DICT"] = {}
        ns["REENTRY_WAIT_STATE"]["KOR"] = {"active": False}
        ns["LIVE_CONFIG"]["_EMA520_WHIPSAW_GUARD_STATE"] = {}
        ns["LIVE_CONFIG"]["DAILY_EQUITY_BASELINE"] = {}
        ns["LIVE_CONFIG"]["DAILY_EQUITY_CURRENT"] = {}
        ns["LIVE_CONFIG"]["DAILY_EQUITY_LOSS_PCT"] = {}
        ns["LIVE_CONFIG"]["DAILY_EQUITY_SESSION"] = {}

        self.assertTrue(self.functions["restore_daily_risk_state"]("KOR"))
        self.assertEqual(ns["TODAY_TRADE_COUNT"], 4)
        self.assertEqual(ns["TODAY_LOSS_COUNT"], 2)
        self.assertEqual(ns["TODAY_TOTAL_LOSS_COUNT"], 3)
        self.assertAlmostEqual(ns["TODAY_NET_RETURN"], -1.75)
        self.assertAlmostEqual(ns["TODAY_CUMULATIVE_LOSS_PCT"], 2.25)
        self.assertTrue(ns["TRADING_SHUTDOWN_TODAY"])
        self.assertEqual(ns["CONSECUTIVE_LOSS_COUNT"], 2)
        self.assertFalse(ns["STOP_LOSS_IN_PROGRESS"])
        self.assertIn("SOXL", ns["STOP_LOSS_COOLDOWN_DICT"])
        self.assertNotIn("EXPIRED", ns["STOP_LOSS_COOLDOWN_DICT"])
        self.assertTrue(ns["REENTRY_WAIT_STATE"]["KOR"]["active"])
        self.assertTrue(ns["LIVE_CONFIG"]["_EMA520_WHIPSAW_GUARD_STATE"]["KOR"]["paused"])
        self.assertEqual(ns["LIVE_CONFIG"]["DAILY_EQUITY_BASELINE"]["KOR"], 100000.0)
        self.assertEqual(ns["LIVE_CONFIG"]["DAILY_EQUITY_CURRENT"]["KOR"], 97500.0)
        self.assertEqual(ns["LIVE_CONFIG"]["DAILY_EQUITY_SESSION"]["KOR"], "KOR:20261203")
        self.assertTrue(ns["LIVE_CONFIG"]["EMA520_WHIPSAW_BUY_BLOCK"])

    def test_prior_session_snapshot_is_not_restored_or_treated_as_current(self):
        ns = self.namespace
        ns["TODAY_TRADE_COUNT"] = 6
        self.assertTrue(self.functions["save_daily_risk_state"]("KOR", "UNIT_TEST"))
        self.session_date = "20261204"
        ns["TODAY_TRADE_COUNT"] = 9

        self.assertFalse(self.functions["has_current_daily_risk_state"]("KOR"))
        self.assertFalse(self.functions["restore_daily_risk_state"]("KOR"))
        self.assertEqual(ns["TODAY_TRADE_COUNT"], 9)

    def test_corrupt_snapshot_fails_closed(self):
        path = self.namespace["DAILY_RISK_STATE_PATH"]
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{ invalid json")

        self.assertFalse(self.functions["restore_daily_risk_state"]("KOR"))
        self.assertTrue(self.namespace["TRADING_SHUTDOWN_TODAY"])
        self.assertTrue(self.namespace["LIVE_CONFIG"]["DAILY_RISK_STATE_RESTORE_ERROR"])
        self.assertTrue(any("신규 자동진입 차단" in line for line in self.logs))

    def test_invalid_daily_risk_state_blocks_automatic_entries_but_not_confirmed_exits(self):
        root = os.path.dirname(os.path.dirname(__file__))
        with open(os.path.join(root, "order_execution_runtime.py"), "r", encoding="utf-8") as handle:
            orders = handle.read()
        with open(os.path.join(root, "market_regime_runtime.py"), "r", encoding="utf-8") as handle:
            regime = handle.read()

        self.assertIn('LIVE_CONFIG.get("DAILY_RISK_STATE_RESTORE_ERROR")', orders)
        self.assertIn('and not is_manual', orders)
        self.assertIn('LIVE_CONFIG.get("DAILY_RISK_STATE_RESTORE_ERROR")', regime)
        self.assertIn('or TRADING_SHUTDOWN_TODAY', regime)
        self.assertIn('or STOP_LOSS_IN_PROGRESS', regime)

    def test_explicit_reset_can_rebuild_corrupt_snapshot(self):
        ns = self.namespace
        path = ns["DAILY_RISK_STATE_PATH"]
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{ invalid json")
        ns["LIVE_CONFIG"]["DAILY_RISK_STATE_RESTORE_ERROR"] = True
        ns["TODAY_TRADE_COUNT"] = 0
        ns["TRADING_SHUTDOWN_TODAY"] = False

        self.assertFalse(self.functions["save_daily_risk_state"]("KOR", "NORMAL_UPDATE"))
        self.assertTrue(
            self.functions["save_daily_risk_state"](
                "KOR", "TELEGRAM_RESET_ALL", reset_invalid=True
            )
        )
        self.assertFalse(ns["LIVE_CONFIG"]["DAILY_RISK_STATE_RESTORE_ERROR"])
        document = _read_json(path)
        self.assertEqual(document["version"], 1)
        self.assertEqual(document["sessions"]["KOR"]["counters"]["trade_count"], 0)

    def test_reset_all_persists_both_market_snapshots(self):
        ns = self.namespace
        ns["TODAY_TRADE_COUNT"] = 0
        for market in ("KOR", "USA"):
            self.assertTrue(
                self.functions["save_daily_risk_state"](
                    market, "TELEGRAM_RESET_ALL", reset_invalid=True
                )
            )
        document = _read_json(ns["DAILY_RISK_STATE_PATH"])
        self.assertEqual(set(document["sessions"]), {"KOR", "USA"})

    def test_market_records_are_preserved_when_another_market_is_saved(self):
        ns = self.namespace
        self.assertTrue(self.functions["save_daily_risk_state"]("KOR", "KOR_TEST"))
        ns["LIVE_CONFIG"]["CURRENT_MODE"] = "USA"
        self.namespace["CURRENT_MODE"] = "USA"
        self.assertTrue(self.functions["save_daily_risk_state"]("USA", "USA_TEST"))

        document = _read_json(ns["DAILY_RISK_STATE_PATH"])
        self.assertIn("KOR", document["sessions"])
        self.assertIn("USA", document["sessions"])
        self.assertEqual(document["sessions"]["KOR"]["session_date"], "20261203")
        self.assertEqual(document["sessions"]["USA"]["session_date"], "20261203")


if __name__ == "__main__":
    unittest.main()
