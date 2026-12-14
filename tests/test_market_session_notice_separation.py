import ast
import unittest
from datetime import datetime
from pathlib import Path
from server_runtime_source import load_server_runtime_source
from types import SimpleNamespace
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SERVER_SOURCE = load_server_runtime_source()


class FakeClock:
    def __init__(self, value):
        self.value = value
    def time(self):
        return self.value


class SessionNoticeSeparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = load_server_runtime_source()
        tree = ast.parse(source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "notify_market_session_boundaries"
        )
        cls.function_source = ast.get_source_segment(source, function)

    def _namespace(self, sheet_results=None):
        # Legacy argument is intentionally ignored; session notices no longer
        # attempt worksheet delivery.
        sent = []
        send_flags = []
        sheet_rows = []
        keepalive = []
        file_logs = []
        now = datetime(2026, 11, 20, 18, 0, 1, tzinfo=ZoneInfo("Asia/Seoul"))
        previous = {
            "session": "DAY",
            "session_key": "USA:2026-11-20:DAY",
            "label": "USA DAY 주간거래",
            "range": "NY 21:00~04:00 / KST 10:00~17:00 (서머타임) / 11:00~18:00 (표준시)",
            "date": "2026-11-20",
        }
        live = {
            "MANUAL_MODE_OVERRIDE": "USA",
            "RAW_CURRENT_MODE": "USA",
            "MarketType": "USA",
            "_MARKET_SESSION_NOTICE_STATE": {"USA": previous},
        }
        clock = FakeClock(1000.0)
        def send(message, apply_direction_light=True):
            sent.append(message)
            send_flags.append(apply_direction_light)
            return False
        namespace = {
            "LIVE_CONFIG": live,
            "_as_kst_datetime": lambda: now,
            "ZoneInfo": ZoneInfo,
            "is_trading_day": lambda **kwargs: (True, "OPEN"),
            "get_usa_session": lambda _now=None: "PREMARKET",
            "_usa_trade_date_for_session": lambda _now, _session: "2026-11-20",
            "_usa_session_time_range_label": lambda _session: "NY 04:00~09:30 / KST 18:00~23:30 (표준시)",
            "get_trade_allowed_windows": lambda _settings: {
                "KOR": {"label": "KST 10:30~15:20", "liquidation_label": "KST 15:20~15:30"},
                "USA": {"label": "KST 11:00 (표준시) / 10:00 (서머타임)~익일 05:50 + AFTER", "liquidation_label": "KST 05:50~06:00 + AFTER 청산전용2 09:50~10:00 (표준시) / 08:50~09:00 (서머타임)"},
            },
            "is_trade_time_allowed": lambda market, now, settings, side=None: False,
            "VERSION": "12.08.16",
            "time": clock,
            "send_telegram_message": send,
            "log_to_sheet_col": lambda _col, message, dedup_sec=5: (
                sheet_rows.append(message)
                or (sheet_results.pop(0) if sheet_results else True)
            ),
            "log_to_file": lambda message: file_logs.append(message),
            "log_event_keepalive": lambda *args, **kwargs: keepalive.append(args),
            "COL_SUMM": 14,
        }
        exec(compile(self.function_source, "server.py", "exec"), namespace)
        return namespace, sent, sheet_rows, clock, live, send_flags, file_logs, keepalive

    def test_session_changes_and_order_windows_are_file_logged_only(self):
        namespace, sent, sheet_rows, _clock, live, send_flags, file_logs, keepalive = self._namespace([])
        namespace["notify_market_session_boundaries"]()
        self.assertEqual(sent, [])
        self.assertEqual(send_flags, [])
        self.assertEqual(sheet_rows, [])
        messages = [line for line in file_logs if "[SESSION] END" in line or "[SESSION] START" in line]
        self.assertEqual(len(messages), 2)
        self.assertIn("[SESSION] END", messages[0])
        self.assertNotIn("[SESSION] START", messages[0])
        self.assertIn("[SESSION] START", messages[1])
        self.assertNotIn("[SESSION] END", messages[1])
        for message in messages:
            self.assertIn("주문 허용 시간(SETTING): KST 11:00 (표준시) / 10:00 (서머타임)", message)
            self.assertIn(
                "청산 전용 시간(SETTING): KST 05:50~06:00 + AFTER 청산전용2 09:50~10:00 (표준시) / 08:50~09:00 (서머타임)",
                message,
            )
            self.assertIn("현재 시각의 주문 시간창 구분: 허용 시간 외", message)
            self.assertIn("감지 시각:", message)
        self.assertEqual(live["_MARKET_SESSION_NOTICE_STATE"]["USA"]["session"], "PREMARKET")
        self.assertEqual(keepalive, [])

    def test_gap_session_uses_its_specific_ny_kst_range_label(self):
        namespace, sent, sheet_rows, _clock, _live, _send_flags, file_logs, _keepalive = self._namespace([])
        namespace["get_usa_session"] = lambda _now=None: "GAP"
        namespace["_usa_session_time_range_label"] = lambda session: (
            "NY 20:00~21:00 / KST 09:00~10:00 (서머타임) / "
            "10:00~11:00 (표준시) — 신규 주문 중단"
            if session == "GAP" else ""
        )

        namespace["notify_market_session_boundaries"]()

        self.assertEqual(sent, [])
        self.assertEqual(sheet_rows, [])
        messages = [line for line in file_logs if "[SESSION] END" in line or "[SESSION] START" in line]
        self.assertEqual(len(messages), 2)
        self.assertIn(
            "세션 시간: NY 20:00~21:00 / KST 09:00~10:00 (서머타임) / "
            "10:00~11:00 (표준시) — 신규 주문 중단",
            messages[1],
        )

    def test_session_transition_is_not_retried_after_file_logging(self):
        namespace, sent, sheet_rows, clock, live, _send_flags, file_logs, keepalive = self._namespace([False])
        namespace["notify_market_session_boundaries"]()
        self.assertEqual(sent, [])
        self.assertEqual(sheet_rows, [])
        messages = [line for line in file_logs if "[SESSION] END" in line or "[SESSION] START" in line]
        self.assertEqual(len(messages), 2)
        self.assertEqual(live["_MARKET_SESSION_NOTICE_STATE"]["USA"]["session"], "PREMARKET")
        self.assertEqual(live["_MARKET_SESSION_NOTICE_PARTIALS"], {})
        self.assertEqual(keepalive, [])

        first_log_count = len(file_logs)
        clock.value = 1031.0
        namespace["notify_market_session_boundaries"]()
        self.assertEqual(len(file_logs), first_log_count)
        self.assertEqual(sheet_rows, [])
        self.assertEqual(keepalive, [])


if __name__ == "__main__":
    unittest.main()
