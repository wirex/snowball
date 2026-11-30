"""Regression checks for USA same-direction entry-ready Telegram alerts."""

from pathlib import Path
import re
import unittest


class TestUSAEntryReadyTelegramAlert(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.source = (
            (root / "server.py").read_text(encoding="utf-8")
            + (root / "runtime_loop.py").read_text(encoding="utf-8")
        )

    def test_same_direction_entry_ready_release_is_tracked_per_session(self):
        start = self.source.index(
            "# 11.24.13: USA must publish [매매] when the already-active 5m direction"
        )
        end = self.source.index(
            "# 10.20.10: 재시작 직후 현재 Quant 방향", start
        )
        block = self.source[start:end]
        self.assertIn('"_LAST_USA_ACTIONABLE_SIGNAL"', block)
        self.assertIn('usa_session_now in ("DAY", "PREMARKET", "REGULAR", "AFTER")', block)
        self.assertIn("and entry_filter_allowed", block)
        self.assertIn("usa_actionable_flip = True", block)

    def test_entry_ready_release_can_send_without_a_new_direction_event(self):
        outer_start = self.source.index(
            "            # 11.04.14: /auto on은 USA DAY/PREMARKET/REGULAR/AFTER"
        )
        outer_end = self.source.index(
            "                # 10.03.07: 가격패턴 CORE", outer_start
        )
        outer_gate = self.source[outer_start:outer_end]
        self.assertIn("or usa_entry_ready_release_signal", outer_gate)

        start = self.source.index("            timing_alert_allowed = (")
        end = self.source.index(
            "            # 11.10.17: Publish one confirmed startup Direction", start
        )
        block = self.source[start:end]
        self.assertIn("or usa_entry_ready_release_signal", block)
        self.assertIn("or kor_entry_ready_release_signal", block)

    def test_observation_mode_is_explicit_in_trade_status(self):
        self.assertIn(
            "관망모드(자동매매 OFF) — 신호만 알림, 실제 주문 미실행",
            self.source,
        )
        self.assertIn('f"• 진입 판정: {_entry_status_label}\\n"', self.source)

    def test_usa_latch_is_saved_only_after_successful_telegram_delivery(self):
        start = self.source.index("if _timing_telegram_sent:")
        end = self.source.index(
            "# Switch the price-reference ticker only after an actual USA [매매] alert",
            start,
        )
        block = self.source[start:end]
        self.assertIn("usa_actionable_alert_map[usa_actionable_alert_key] = new_signal", block)

    def test_version_is_bumped(self):
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertEqual(version_line.split('"')[1], "11.30.16")



if __name__ == "__main__":
    unittest.main()
