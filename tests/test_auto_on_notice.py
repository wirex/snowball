from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
TELEGRAM_SOURCE = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")


class AutoOnNoticeTests(unittest.TestCase):
    def test_usa_auto_on_notice_contains_only_current_operational_rules(self):
        start = TELEGRAM_SOURCE.index('                "🤖 자동매매 ON\\n"')
        end = TELEGRAM_SOURCE.index("\\n            )", start)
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


if __name__ == "__main__":
    unittest.main()
