import ast
import unittest
from pathlib import Path
from server_runtime_source import load_server_runtime_source
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
SERVER_SOURCE = load_server_runtime_source()


class _Clock:
    def __init__(self):
        self.now = 100.0

    def time(self):
        return self.now


def _function(source, name):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == name
    )
    module = ast.Module(body=[node], type_ignores=[])
    return compile(module, "<server-function>", "exec")


class TradingStatusLogThrottleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER_SOURCE

    def _status_function(self):
        clock = _Clock()
        logs = []
        status = {
            "state": "WAIT",
            "ticker": "",
            "side": "",
            "attempt": 0,
            "filled_qty": 0.0,
            "last_update": 0.0,
        }
        namespace = {
            "LIVE_CONFIG": {
                "CURRENT_MODE": "USA",
                "FINAL_SIGNAL_DIRECTION": "BEARISH",
            },
            "CURRENT_MODE": "USA",
            "KOR_LEV": "069500",
            "KOR_INV": "114800",
            "USA_LEV": "SOXL",
            "USA_INV": "SOXS",
            "TRADING_STATUS": status,
            "LAST_TRADING_STATUS_LOG_TS": 0.0,
            "LAST_TRADING_STATUS_LOG_SIGNATURE": None,
            "TRADING_STATUS_LOG_INTERVAL_SEC": 30.0,
            "time": SimpleNamespace(time=clock.time),
            "is_observation_mode": lambda: True,
            "_get_trading_session_label": lambda _mode: "REGULAR",
            "_remember_last_directional_target": lambda _mode, direction: (
                "SOXS" if direction == "BEARISH" else ""
            ),
            "log_to_file": logs.append,
        }
        exec(_function(self.source, "update_trading_status"), namespace)
        return clock, logs, namespace["update_trading_status"]

    def test_identical_observation_status_is_throttled_to_30_seconds(self):
        clock, logs, update = self._status_function()
        update(state="OBSERVATION", side="BUY", attempt=0, filled_qty=0, force=False)
        self.assertEqual(len(logs), 1)

        clock.now += 2
        update(state="OBSERVATION", side="BUY", attempt=0, filled_qty=0, force=False)
        self.assertEqual(len(logs), 1)

        clock.now += 29
        update(state="OBSERVATION", side="BUY", attempt=0, filled_qty=0, force=False)
        self.assertEqual(len(logs), 2)

    def test_status_change_logs_immediately_even_inside_throttle_window(self):
        clock, logs, update = self._status_function()
        update(state="OBSERVATION", side="BUY", attempt=0, filled_qty=0, force=False)
        clock.now += 2
        update(state="READY", side="BUY", attempt=0, filled_qty=0, force=False)
        self.assertEqual(len(logs), 2)
        self.assertIn("단계=READY", logs[-1])

        clock.now += 2
        update(state="READY", side="BUY", attempt=0, filled_qty=0, force=False)
        self.assertEqual(len(logs), 2)

    def test_force_still_allows_order_lifecycle_event_logs(self):
        clock, logs, update = self._status_function()
        update(state="BUYING", side="BUY", attempt=1, filled_qty=0, force=True)
        clock.now += 1
        update(state="BUYING", side="BUY", attempt=1, filled_qty=0, force=True)
        self.assertEqual(len(logs), 2)


    def test_status_update_keeps_duplicate_log_throttle(self):
        status_source = self.source[self.source.index("def update_trading_status("):]
        self.assertIn("not force", status_source)
        self.assertIn("same_status", status_source)
        self.assertIn("TRADING_STATUS_LOG_INTERVAL_SEC", status_source)


    def test_event_keepalive_honors_a_180_second_window(self):
        clock = _Clock()
        clock.now = 10_000.0
        logs = []
        namespace = {
            "time": SimpleNamespace(time=clock.time),
            "_LAST_EVENT_KEEPALIVE_LOG": {},
            "EVENT_KEEPALIVE_LOG_INTERVAL_SEC": 30.0,
            "log_to_file": logs.append,
        }
        exec(_function(self.source, "log_event_keepalive"), namespace)
        keepalive = namespace["log_event_keepalive"]
        keepalive("rapid", "first", interval_sec=180.0)
        clock.now += 179
        keepalive("rapid", "blocked", interval_sec=180.0)
        self.assertEqual(logs, ["first"])
        clock.now += 1
        keepalive("rapid", "second", interval_sec=180.0)
        self.assertEqual(logs, ["first", "second"])

    def test_source_version_is_date_based_and_current(self):
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertRegex(version_line, r'VERSION = "\d{1,2}\.\d{2}\.\d{2}"')
        version = version_line.split('"')[1]
        self.assertIn(f"# Version: {version}", self.source.splitlines()[:10])


if __name__ == "__main__":
    unittest.main()
