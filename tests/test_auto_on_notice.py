from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
TELEGRAM_SOURCE = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")


class AutoOnNoticeTests(unittest.TestCase):
    def test_usa_auto_on_notice_contains_only_current_operational_rules(self):
        start = TELEGRAM_SOURCE.index('                f"🤖{_auto_on_direction_light()} 자동매매 ON\\n"')
        end = TELEGRAM_SOURCE.index("\n            )", start)
        notice = TELEGRAM_SOURCE[start:end]

        required = (
            "SETTING 허용 시간",
            "DAY/PREMARKET/REGULAR/AFTER",
            "USA GAP: KST 07:00~10:00 자동주문 중단",
            "세션 종료·뉴욕 날짜 변경만으로 강제청산하지 않음",
            "확정 전략 청산 신호 및 손절·위험관리 조건에서 실행",
        )
        for phrase in required:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, notice)

        obsolete = (
            "Decision Engine 운영시간",
            "18:00~익일 17:00",
            "17:00~18:00",
            "3분간 기존 포지션 손절 유예",
            "BULLISH+레버리지",
            "BEARISH+인버스",
            "/auto on +",
        )
        for phrase in obsolete:
            with self.subTest(phrase=phrase):
                self.assertNotIn(phrase, notice)
        self.assertIn("apply_direction_light=False", notice)

    def test_auto_robot_icon_uses_current_direction_only_while_auto_is_on(self):
        start = TELEGRAM_SOURCE.index("        def _auto_on_direction_light():")
        end = TELEGRAM_SOURCE.index('        if arg in ("on", "true"', start)
        light_helper = TELEGRAM_SOURCE[start:end]
        for mapping in (
            '"BULLISH": "🟢"',
            '"BEARISH": "🔴"',
            '"NEUTRAL": "🟡"',
            '}.get(direction, "⚪")',
        ):
            with self.subTest(mapping=mapping):
                self.assertIn(mapping, light_helper)

        off_start = TELEGRAM_SOURCE.index('        elif arg in ("off", "false"')
        off_end = TELEGRAM_SOURCE.index("        else:", off_start)
        off_notice = TELEGRAM_SOURCE[off_start:off_end]
        self.assertIn('f"{_auto_on_direction_light()} 자동매매 OFF → 모든 자동매매 차단', off_notice)
        self.assertIn("apply_direction_light=False", off_notice)
        self.assertNotIn("🤖", off_notice)
        self.assertIn("_auto_on_direction_light()", off_notice)

        self.assertIn(
            'f"🤖{_auto_on_direction_light()} 자동매매: ON"',
            TELEGRAM_SOURCE,
        )
        self.assertIn('if auto_on else f"{_auto_on_direction_light()} 자동매매: OFF"', TELEGRAM_SOURCE)


if __name__ == "__main__":
    unittest.main()
