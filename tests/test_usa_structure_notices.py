"""Telegram notices for newly confirmed SOXX swing structures in both directions."""
import time
import unittest
from pathlib import Path

from market_regime_runtime import install_market_regime_runtime


STRATEGY_ID = "SOXX_STRUCTURE_EDGE_V1"
ROOT = Path(__file__).resolve().parents[1]


class UsaStructureNoticeTests(unittest.TestCase):
    def _runtime(self, responses):
        messages = []
        logs = []
        response_iter = iter(responses)

        def sender(message, **kwargs):
            messages.append((message, kwargs))
            return next(response_iter)

        namespace = {
            "send_telegram_message": sender,
            "log_to_file": logs.append,
            "_market_regime_state_save": lambda: True,
            "fetch_current_price": lambda ticker, mode=None: 45.67 if ticker == "SOXL" and mode == "USA" else 0.0,
            "USA_LIVE_QUOTE": {
                "SOXL": {
                    "price": 45.67,
                    "prior_close": 44.55,
                    "day_change_pct": 2.51,
                    "ts": time.time(),
                }
            },
        }
        installed = install_market_regime_runtime(namespace)
        return installed["_market_regime_notify_usa_swing_structure"], messages, logs

    @staticmethod
    def _signal(pattern="LH_LL"):
        if pattern == "LH_LL":
            soxx = {
                "ready": True,
                "structure_pattern": "LH_LL",
                "bearish_setup": True,
                "bearish_breakdown": False,
                "current_price": 133.28,
                "latest_lh": {
                    "index": 134,
                    "timestamp": 1796872500,
                    "price": 133.54,
                },
                "latest_ll": {
                    "index": 132,
                    "timestamp": 1796872380,
                    "price": 133.30,
                },
            }
        else:
            soxx = {
                "ready": True,
                "structure_pattern": "HH_HL",
                "bullish_setup": True,
                "bullish_breakout": False,
                "current_price": 134.10,
                "latest_hh": {
                    "index": 114,
                    "timestamp": 1796871600,
                    "price": 134.22,
                },
                "latest_hl": {
                    "index": 121,
                    "timestamp": 1796872020,
                    "price": 133.34,
                },
            }
        return {
            "trade_signal": {
                "status": "READY",
                "strategy_id": STRATEGY_ID,
            },
            "soxx": soxx,
        }

    def test_lh_ll_notice_announces_soxs_direction_and_deduplicates_pivots(self):
        notify, messages, logs = self._runtime([False, True, True])
        state = {}
        signal = self._signal("LH_LL")

        # First Telegram failure is not persisted; the next source sample can retry.
        self.assertFalse(notify(signal, state))
        self.assertNotIn("last_swing_structure_notice_key", state)
        self.assertTrue(notify(signal, state))

        self.assertEqual(len(messages), 2)
        message, kwargs = messages[-1]
        self.assertFalse(kwargs["apply_direction_light"])
        self.assertIn("[USA] [SOXX STRUCTURE CONFIRMED] BEARISH", message)
        self.assertIn("LH/LL 하락 구조", message)
        self.assertIn("고점 LH + 저점 LL 동시 확정", message)
        self.assertIn("SOXX 피벗 가격:", message)
        self.assertIn("SOXL 현재가: $45.67 | 전일 대비 +2.51%", message)
        self.assertNotIn("SOXX 현재가:", message)
        self.assertNotIn("피벗 순서", message)
        self.assertIn("순방향 매매 신호: SOXS 매수 (BUY)", message)
        self.assertIn("새 구조 확정 알림", message)
        self.assertNotIn("BOS", message)

        # Repeated evaluations of the same confirmed pivot pair do not repeat the notice.
        self.assertFalse(notify(signal, state))
        self.assertEqual(len(messages), 2)
        self.assertTrue(logs)

        # A new confirmed pivot pair is a new structure and can be notified once.
        changed = self._signal("LH_LL")
        changed["soxx"]["latest_lh"]["timestamp"] += 60
        changed["soxx"]["latest_lh"]["price"] = 133.48
        self.assertTrue(notify(changed, state))
        self.assertEqual(len(messages), 3)

    def test_hh_hl_notice_announces_soxl_direction_and_every_new_pivot_pair(self):
        notify, messages, _logs = self._runtime([True, True])
        state = {}
        first = self._signal("HH_HL")
        self.assertTrue(notify(first, state))
        message = messages[0][0]
        self.assertIn("[USA] [SOXX STRUCTURE CONFIRMED] BULLISH", message)
        self.assertIn("HH/HL 상승 구조", message)
        self.assertIn("고점 HH + 저점 HL 동시 확정", message)
        self.assertIn("SOXL 현재가: $45.67 | 전일 대비 +2.51%", message)
        self.assertNotIn("SOXX 현재가:", message)
        self.assertNotIn("피벗 순서", message)
        self.assertIn("순방향 매매 신호: SOXL 매수 (BUY)", message)
        self.assertIn("새 구조 확정 알림", message)
        self.assertNotIn("BOS", message)

        # A newly confirmed HL pivot is a new structure pair and must notify again.
        changed = self._signal("HH_HL")
        changed["soxx"]["latest_hl"]["index"] += 1
        changed["soxx"]["latest_hl"]["timestamp"] += 60
        changed["soxx"]["latest_hl"]["price"] = 133.50
        self.assertTrue(notify(changed, state))
        self.assertEqual(len(messages), 2)

    def test_confirmed_bearish_structure_notice_bypasses_inverse_trade_filter(self):
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        send_start = server.index("def send_telegram_message(")
        filter_start = server.index(
            "if (\\n        not _manual_command_output", send_start
        )
        filter_end = server.index("# USA NY 20:00", filter_start)
        inverse_filter = server[filter_start:filter_end]
        self.assertIn("and not _telegram_usa_structure_notice", inverse_filter)


if __name__ == "__main__":
    unittest.main()
