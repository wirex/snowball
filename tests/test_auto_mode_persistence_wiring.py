"""Wiring tests for explicit AUTO enable and always-OFF startup."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
TELEGRAM = (ROOT / "telegram_commands_runtime.py").read_text(encoding="utf-8")


def _block(source, start, end):
    start_at = source.index(start)
    end_at = source.index(end, start_at)
    return source[start_at:end_at]


class AutoModePersistenceWiringTests(unittest.TestCase):
    def test_startup_always_defaults_auto_to_off(self):
        self.assertIn("AUTO_MODE_RESTORED_ENABLED = False", SERVER)
        self.assertIn("OBSERVATION_MODE = True", SERVER)
        self.assertNotIn("load_auto_mode_state(", SERVER)
        self.assertNotIn("_auto_restore_arm_until", SERVER)
        self.assertIn("재시작 시 항상 OFF", SERVER)
        self.assertIn('"OBSERVATION_MODE": OBSERVATION_MODE', SERVER)

    def test_auto_on_persists_before_enabling_live_orders(self):
        command = _block(
            TELEGRAM,
            'if arg in ("on", "true", "1", "auto", "자동"):',
            'elif arg in ("off", "false", "0", "관망"):',
        )
        persist_at = command.index("save_auto_mode_state(AUTO_MODE_STATE_PATH, True)")
        enable_at = command.index("OBSERVATION_MODE = False")
        self.assertLess(persist_at, enable_at)
        self.assertIn("if not save_auto_mode_state", command)
        self.assertIn("안전을 위해 자동매매 OFF 유지", command)
        self.assertIn('LIVE_CONFIG["_AUTO_ON_POSITION_RECONCILE_PENDING"]', command)
        self.assertIn("_market_regime_mode_selected(_candidate)", command)
        self.assertIn("다음 유효 방향 표본에서 계좌 방향 일치 여부 확인; 반대 보유분은 3분 유예 후에도 불일치할 때 매도", command)

    def test_auto_off_persists_even_though_runtime_turns_off_immediately(self):
        command = _block(
            TELEGRAM,
            'elif arg in ("off", "false", "0", "관망"):',
            'else:\n            auto_on = not is_observation_mode()',
        )
        persist_at = command.index("save_auto_mode_state(AUTO_MODE_STATE_PATH, False)")
        enable_off_at = command.index("OBSERVATION_MODE = True")
        self.assertLess(persist_at, enable_off_at)
        self.assertIn("AUTO OFF 영구저장 실패", command)


if __name__ == "__main__":
    unittest.main()
