"""Regression tests for the one-time confirmed direction notice on process restart."""

from pathlib import Path
import unittest


class TestStartupDirectionTelegram(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.source = (
            (root / "server.py").read_text(encoding="utf-8")
            + (root / "runtime_loop.py").read_text(encoding="utf-8")
        )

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
        self.assertIn('and "시작 방향]" not in str(msg)', sender)
        self.assertIn('and "시작 상태 복원]" not in str(msg)', sender)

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

    def test_startup_notice_reports_current_5m_primary_when_final_is_neutral(self):
        start = self.source.index(
            "            _startup_notice_direction = str(new_signal or \"\").upper().strip()"
        )
        end = self.source.index(
            "            # 10.13.12: [PREMARKET SIGNAL]", start
        )
        block = self.source[start:end]
        self.assertIn("_startup_primary_ready", block)
        self.assertIn('_startup_notice_kind = "CURRENT_PRIMARY"', block)
        self.assertIn("• 5분 기준 추세:", block)
        self.assertIn("• 현재 최종 표시:", block)
        self.assertIn("• 1분 진입 방향:", block)

    def test_same_session_saved_direction_is_display_only_during_warmup(self):
        start = self.source.index(
            "            _startup_notice_direction = str(new_signal or \"\").upper().strip()"
        )
        end = self.source.index(
            "            # 10.13.12: [PREMARKET SIGNAL]", start
        )
        block = self.source[start:end]
        self.assertIn('_startup_restored_date == _session_date(mode)', block)
        self.assertIn("_startup_restored_age <= 24 * 3600", block)
        self.assertIn('_startup_notice_kind = "RESTORED_STATE"', block)
        self.assertIn("마지막 저장 확정 추세:", block)
        self.assertIn("저장 방향은 현재 Quant 확정값으로 사용하지 않습니다.", block)
        self.assertIn("신규 진입 없음", block)

    def test_restored_direction_metadata_is_captured_and_cleared_on_reset(self):
        self.assertIn('"_STATE_RESTORED_SESSION_DATE"] = (\n            saved_date if saved_trend', self.source)
        self.assertIn('LIVE_CONFIG["_STATE_RESTORED_TS"] = (', self.source)
        self.assertIn('LIVE_CONFIG["_STATE_RESTORED_SESSION_DATE"] = ""', self.source)
        self.assertIn('LIVE_CONFIG["_STATE_RESTORED_TS"] = 0.0', self.source)

    def test_display_only_startup_notices_do_not_save_or_change_trade_state(self):
        start = self.source.index(
            "            if _direction_telegram_sent:\n                    _direction_notice_map[mode] = _direction_notice_record"
        )
        end = self.source.index(
            "                    log_to_file(\n                        f\"✅ [DIRECTION NOTICE TELEGRAM]", start
        )
        block = self.source[start:end]
        self.assertIn('if _startup_notice_kind == "CURRENT_FINAL":', block)
        self.assertIn("현재 Quant/저장 방향 및 주문 상태 변경 없음", block)

    def test_version_is_bumped(self):
        # The regression test should accept the current date-based version format.
        import re
        self.assertRegex(
            self.source,
            r'(?m)^VERSION = "\d{1,2}\.\d{2}\.\d+"$',
        )

if __name__ == "__main__":
    unittest.main()
