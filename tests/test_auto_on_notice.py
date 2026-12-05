from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
TELEGRAM_SOURCE = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")


class AutoOnNoticeTests(unittest.TestCase):
    def test_auto_on_notice_builds_market_specific_rules_for_selected_markets(self):
        start = TELEGRAM_SOURCE.index("        def _auto_on_market_notice(selected_modes):")
        end = TELEGRAM_SOURCE.index('        if arg in ("on", "true"', start)
        builder = TELEGRAM_SOURCE[start:end]

        required = (
            '"KOR" in selected',
            '"USA" in selected',
            "자동매매 대상:",
            "[KOR] 자동주문: SETTING 허용 시간 + KRX 정규장 시간에서 실행",
            "[KOR] 대상 종목: KODEX 200(069500) / KODEX 인버스(114800)",
            "[KOR] 포지션: SETTING CLOSE 시각 + 10분 청산 규칙 적용",
            "[USA] 자동주문: SETTING 허용 시간 + DAY/PREMARKET/REGULAR/AFTER 세션에서 실행",
            "[USA] GAP: KST 07:00~10:00 자동주문 중단",
            "[USA] 포지션: 세션 종료·뉴욕 날짜 변경만으로 강제청산하지 않음",
            "[공통] 기존 보유분: AUTO ON 후 첫 유효한 확정 방향과 반대이면 즉시 매도 우선",
            "선택된 시장 없음",
        )
        for phrase in required:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, builder)

        self.assertIn("_auto_on_market_notice(_auto_selected_modes)", TELEGRAM_SOURCE)
        self.assertIn("_market_regime_mode_selected(_candidate)", TELEGRAM_SOURCE)
        self.assertIn("apply_direction_light=False", TELEGRAM_SOURCE)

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
