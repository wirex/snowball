from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
TELEGRAM_SOURCE = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")
SERVER_SOURCE = (ROOT / "server.py").read_text(encoding="utf-8")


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
            "[USA] GAP: KST 09:00~10:00 (서머타임) / 10:00~11:00 (표준시) 자동주문 중단",
            "[USA] 청산: 매일 KST 05:50~06:00 보유분 전량 청산 (실제 자동청산은 /auto ON 필요)",
            "[공통] 기존 보유분: AUTO ON 후 첫 유효한 확정 방향과 반대이면 즉시 매도 우선",
            "선택된 시장 없음",
        )
        for phrase in required:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, builder)

        self.assertIn("_auto_on_market_notice(_auto_selected_modes)", TELEGRAM_SOURCE)
        self.assertIn("_market_regime_mode_selected(_candidate)", TELEGRAM_SOURCE)
        self.assertIn("apply_direction_light=False", TELEGRAM_SOURCE)

    def test_auto_on_does_not_delay_emergency_hard_stop(self):
        command_start = TELEGRAM_SOURCE.index('        if arg in ("on", "true"')
        command_end = TELEGRAM_SOURCE.index('        elif arg in ("off", "false"', command_start)
        auto_on = TELEGRAM_SOURCE[command_start:command_end]

        # Emergency Hard Stop has no 180-second startup delay.
        self.assertNotIn("STOP_ARM_TS", auto_on)
        self.assertNotIn("STOP_ARM", auto_on)

        # The unrelated anti-whipsaw delay for normal opposite-ETF switching remains.
        self.assertIn('LIVE_CONFIG["AUTO_SWITCH_ARM_TS"] = time.time() + 180', auto_on)

        stop_start = SERVER_SOURCE.index("def stop_loss_thread():")
        stop_end = SERVER_SOURCE.find("\ndef ", stop_start + 1)
        stop_thread = SERVER_SOURCE[stop_start:] if stop_end < 0 else SERVER_SOURCE[stop_start:stop_end]
        self.assertNotIn("STOP_ARM_TS", stop_thread)
        self.assertNotIn("[STOP_ARM]", stop_thread)
        self.assertNotIn("if is_observation_mode():", stop_thread)
        self.assertIn("_execute_stop_loss_order(", stop_thread)
        self.assertIn('LIVE_CONFIG.get("MARKET_CLOSE_IN_PROGRESS", False)', stop_thread)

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
        self.assertIn('f"{_auto_on_direction_light()} 자동매매 OFF — KIS 자동주문만 차단', off_notice)
        self.assertIn("시장 감시·방향 분석·HH/HL·LH/LL·BOS 판정은 계속 수행합니다.", off_notice)
        self.assertIn("Telegram 알림·워크시트 기록·KIS 잔고/체결 대조도 계속 수행합니다.", off_notice)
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
