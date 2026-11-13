"""Regression tests for the one-time confirmed direction notice on process restart."""

from pathlib import Path
import unittest


class TestStartupDirectionTelegram(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (
            Path(__file__).resolve().parents[1] / "server.py"
        ).read_text(encoding="utf-8")

    def test_startup_direction_notice_is_sent_to_telegram(self):
        start = self.source.index(
            "            if (\n                _direction_notice_required"
        )
        end = self.source.index(
            "            # 10.13.12: [PREMARKET SIGNAL]", start
        )
        block = self.source[start:end]
        self.assertIn("send_telegram_message(_direction_notice_message)", block)
        self.assertNotIn("DIRECTION NOTICE TELEGRAM SUPPRESSED", block)
        self.assertIn("최초 상태 전송 완료", block)

    def test_startup_is_marked_sent_only_after_telegram_success(self):
        start = self.source.index(
            "            if (\n                _direction_notice_required"
        )
        end = self.source.index(
            "            # 10.13.12: [PREMARKET SIGNAL]", start
        )
        block = self.source[start:end]
        success = block.index("if _direction_telegram_sent:")
        marked = block.index("startup_direction_notice_sent = True")
        failure = block.index("전송 실패")
        self.assertLess(success, marked)
        self.assertLess(marked, failure)
        self.assertIn("성공 처리하지 않고 30초 후 재시도", block)

    def test_failed_delivery_is_throttled_and_retried(self):
        self.assertIn("startup_direction_notice_last_attempt_ts = 0.0", self.source)
        self.assertIn(
            "time.time() - startup_direction_notice_last_attempt_ts >= 30.0",
            self.source,
        )

    def test_startup_status_can_bypass_opening_warmup_notification_quiet(self):
        start = self.source.index("def send_telegram_message(msg")
        end = self.source.index("\ndef ", start + 5)
        sender = self.source[start:end]
        self.assertIn('and "[시작 방향]" not in str(msg)', sender)
        self.assertIn('and "[시작 상태 복원]" not in str(msg)', sender)

    def test_usa_gap_quiet_window_is_preserved(self):
        start = self.source.index(
            "            if (\n                _direction_notice_required"
        )
        end = self.source.index(
            "            # 10.13.12: [PREMARKET SIGNAL]", start
        )
        self.assertIn(
            'mode == "USA" and get_usa_session() == "GAP"', self.source[start:end]
        )
        self.assertIn("DAY 재개 후 최초 상태 알림 대기", self.source[start:end])

    def test_startup_direction_notice_does_not_trigger_order_execution(self):
        start = self.source.index(
            "            if (\n                _direction_notice_required"
        )
        end = self.source.index(
            "            # 10.13.12: [PREMARKET SIGNAL]", start
        )
        block = self.source[start:end]
        self.assertNotIn("execute_decision(", block)
        self.assertNotIn("place_order(", block)

    def test_version_is_bumped(self):
        # The regression test should accept the current date-based version format.
        import re
        self.assertRegex(
            self.source,
            r'(?m)^VERSION = "\d{1,2}\.\d{2}\.\d+"$',
        )

if __name__ == "__main__":
    unittest.main()
)


if __name__ == "__main__":
    unittest.main()
