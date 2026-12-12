"""Regression checks that the retired USA blackout timetable was removed."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
ORDER = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
TIME = (ROOT / "usa_market_time.py").read_text(encoding="utf-8")


class RetiredBlackoutScheduleTests(unittest.TestCase):
    def test_old_table_and_helpers_are_absent(self):
        for source in (SERVER, ORDER, TIME):
            for token in ("USA_AUTO_TRADE_BLACKOUT_WINDOWS","usa_auto_trade_blackout_reason","usa_auto_trade_blackout_window"):
                self.assertNotIn(token, source)

    def test_old_notice_worker_and_events_are_absent(self):
        for token in ("notify_usa_trade_blackout_boundaries","_usa_trade_blackout_window_label","_USA_TRADE_BLACKOUT_NOTICE_STATE"):
            self.assertNotIn(token, SERVER)


if __name__ == "__main__":
    unittest.main()
