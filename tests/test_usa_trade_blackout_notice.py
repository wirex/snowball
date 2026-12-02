"""USA blackout start/end notification tests for Telegram and worksheet."""
import ast
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from usa_market_time import (
    USA_AUTO_TRADE_BLACKOUT_WINDOWS,
    usa_auto_trade_blackout_window,
    usa_auto_trade_blackout_reason,
    usa_exchange_clock_to_kst,
)

ROOT = Path(__file__).resolve().parents[1]
SERVER_SOURCE = (ROOT / "server.py").read_text(encoding="utf-8")
KST = ZoneInfo("Asia/Seoul")


class FakeClock:
    def __init__(self, value=1000.0):
        self.value = float(value)

    def time(self):
        return self.value


class USABlackoutBoundaryNoticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse(SERVER_SOURCE)
        names = {
            "_usa_trade_blackout_window_label",
            "notify_usa_trade_blackout_boundaries",
        }
        cls.functions = [
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name in names
        ]
        found = {node.name for node in cls.functions}
        if found != names:
            raise AssertionError(f"Missing notification functions: {names - found}")

    def _namespace(self):
        now = {"value": datetime(2026, 11, 25, 6, 59, tzinfo=KST)}
        clock = FakeClock()
        telegram = []
        worksheet = []
        keepalive = []
        telegram_results = []
        worksheet_results = []

        def send(message, apply_direction_light=False):
            telegram.append(message)
            return telegram_results.pop(0) if telegram_results else True

        def sheet(_column, message, dedup_sec=5):
            worksheet.append(message)
            return worksheet_results.pop(0) if worksheet_results else True

        namespace = {
            "LIVE_CONFIG": {},
            "USA_AUTO_TRADE_BLACKOUT_WINDOWS": USA_AUTO_TRADE_BLACKOUT_WINDOWS,
            "usa_auto_trade_blackout_window": usa_auto_trade_blackout_window,
            "usa_auto_trade_blackout_reason": usa_auto_trade_blackout_reason,
            "usa_exchange_clock_to_kst": usa_exchange_clock_to_kst,
            "_as_kst_datetime": lambda: now["value"],
            "time": clock,
            "send_telegram_message": send,
            "log_to_sheet_col": sheet,
            "log_to_file": lambda *_args, **_kwargs: None,
            "log_event_keepalive": lambda *args, **kwargs: keepalive.append((args, kwargs)),
            "COL_SUMM": 14,
        }
        module = ast.Module(body=self.functions, type_ignores=[])
        exec(compile(module, "server.py", "exec"), namespace)
        namespace["_test_now"] = now
        namespace["_telegram"] = telegram
        namespace["_worksheet"] = worksheet
        namespace["_clock"] = clock
        namespace["_telegram_results"] = telegram_results
        namespace["_worksheet_results"] = worksheet_results
        return namespace

    def test_start_and_end_each_send_once_to_telegram_and_worksheet(self):
        ns = self._namespace()
        notify = ns["notify_usa_trade_blackout_boundaries"]

        # Baseline outside every blackout.
        notify()
        self.assertEqual(ns["_telegram"], [])
        self.assertEqual(ns["_worksheet"], [])

        # Enter KST 07:00~10:00 blackout.
        ns["_test_now"]["value"] = datetime(2026, 11, 25, 7, 0, tzinfo=KST)
        notify()
        self.assertEqual(len(ns["_telegram"]), 1)
        self.assertEqual(len(ns["_worksheet"]), 1)
        self.assertIn("[USA 매매중단 시작]", ns["_telegram"][0])
        self.assertIn("KST 07:00~10:00", ns["_telegram"][0])
        self.assertIn("모든 신규 주문 중단", ns["_telegram"][0])
        self.assertIn("24시간 분석은 계속 유지", ns["_telegram"][0])
        self.assertEqual(ns["_worksheet"], ns["_telegram"])

        # Repeated polling while blocked must not duplicate the notice.
        notify()
        self.assertEqual(len(ns["_telegram"]), 1)
        self.assertEqual(len(ns["_worksheet"]), 1)

        # Leave the blackout at the exclusive 10:00 boundary.
        ns["_test_now"]["value"] = datetime(2026, 11, 25, 10, 0, tzinfo=KST)
        notify()
        self.assertEqual(len(ns["_telegram"]), 2)
        self.assertEqual(len(ns["_worksheet"]), 2)
        self.assertIn("[USA 매매중단 종료]", ns["_telegram"][1])
        self.assertIn("KST 07:00~10:00", ns["_telegram"][1])
        self.assertEqual(ns["_worksheet"][1], ns["_telegram"][1])

        notify()
        self.assertEqual(len(ns["_telegram"]), 2)
        self.assertEqual(len(ns["_worksheet"]), 2)

    def test_ny_blackout_notice_includes_dst_aware_kst_equivalent(self):
        ns = self._namespace()
        now = ns["_test_now"]
        now["value"] = datetime(2026, 7, 15, 21, 30, tzinfo=KST)
        ns["notify_usa_trade_blackout_boundaries"]()
        self.assertTrue(ns["_telegram"])
        self.assertIn("NY 08:30~10:30 ET", ns["_telegram"][0])
        self.assertIn("KST 21:30~23:30", ns["_telegram"][0])

    def test_failed_channel_is_retried_independently_without_duplicate_success(self):
        ns = self._namespace()
        notify = ns["notify_usa_trade_blackout_boundaries"]
        notify()
        ns["_telegram_results"].append(True)
        ns["_worksheet_results"].append(False)
        ns["_test_now"]["value"] = datetime(2026, 11, 25, 7, 0, tzinfo=KST)
        notify()
        self.assertEqual(len(ns["_telegram"]), 1)
        self.assertEqual(len(ns["_worksheet"]), 1)

        ns["_clock"].value += 31.0
        notify()
        self.assertEqual(len(ns["_telegram"]), 1)
        self.assertEqual(len(ns["_worksheet"]), 2)
        self.assertEqual(ns["_worksheet"][0], ns["_worksheet"][1])

    def test_server_invokes_notifier_at_boot_and_during_main_loop(self):
        self.assertGreaterEqual(
            SERVER_SOURCE.count("notify_usa_trade_blackout_boundaries()"), 3
        )


if __name__ == "__main__":
    unittest.main()
