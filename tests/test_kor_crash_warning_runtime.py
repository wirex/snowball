"""Regression tests for the isolated KOR crash-risk early warning."""
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from kor_crash_warning_runtime import install_kor_crash_warning_runtime


class KorCrashWarningRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(
            2026, 12, 4, 13, 48, tzinfo=ZoneInfo("Asia/Seoul")
        )
        self.now_ts = self.now.timestamp()
        self.namespace = {"LIVE_CONFIG": {}}
        installed = install_kor_crash_warning_runtime(self.namespace)
        self.namespace.update(installed)
        self.assess = self.namespace["_kor_crash_warning_assess"]

    def _snapshot(
        self, *, now_ts=None, off_session=False, flow_current=-5524.0
    ):
        snapshot_ts = self.now_ts if now_ts is None else float(now_ts)

        def kis_row(**values):
            return {
                "source": "KIS OpenAPI",
                "timestamp": snapshot_ts - 60.0,
                **values,
            }

        current_flow = {
            "timestamp": snapshot_ts,
            "source": "KIS_CONTEXT",
            "spot_foreign_net_qty": flow_current,
            "futures_foreign_net_qty": 3139.0,
        }
        previous_flow = {
            "timestamp": snapshot_ts - 180.0,
            "source": "KIS_CONTEXT",
            "spot_foreign_net_qty": -5160.0,
        }
        return {
            "off_session": off_session,
            "futures": kis_row(
                change_1m_pct=0.02,
                change_5m_pct=0.05,
                change_15m_pct=0.10,
            ),
            "stocks": {
                "SAMSUNG": kis_row(change_1m_pct=0.10),
                "SK_HYNIX": kis_row(change_1m_pct=0.02),
            },
            "us_market": {
                "QQQ": kis_row(),
                "SOXX": kis_row(),
            },
            "foreign_flow": current_flow,
            "foreign_flow_history": [previous_flow, current_flow],
        }

    def _fragile_bullish_result(self):
        # Reproduces the 2026-12-04 13:48 contribution pattern:
        # Samsung carries most positive domestic contribution while K200F,
        # Hynix and the U.S. aggregate fail to confirm the broad rally.
        return {
            "market": "KOR",
            "status": "READY",
            "direction": "BULLISH",
            "score": 10.09,
            "confidence": 84.0,
            "data_key": "kor-20261204-1348",
            "component_scores": {
                "K200F": 4.4,
                "SAMSUNG": 47.1,
                "SK_HYNIX": 4.1,
                "US_MARKET": -9.5,
            },
            "factor_weights": {
                "K200F": 40.0,
                "SAMSUNG": 20.0,
                "SK_HYNIX": 20.0,
                "US_MARKET": 20.0,
            },
        }

    def test_fragile_bullish_composite_is_warned_before_direction_turns_bearish(self):
        warning = self.assess(
            self._snapshot(),
            self._fragile_bullish_result(),
            now_ts=self.now_ts,
        )

        self.assertEqual(warning["level"], "WATCH")
        self.assertEqual(warning["risk_score"], 60)
        self.assertEqual(warning["direction"], "BULLISH")
        self.assertEqual(warning["metrics"]["positive_leader"], "SAMSUNG")
        self.assertGreaterEqual(
            warning["metrics"]["positive_leader_share_pct"], 70.0
        )
        self.assertIn("foreign_spot_flow", warning["metrics"])
        self.assertTrue(any("한 종목" in item for item in warning["signals"]))
        self.assertTrue(any("미국시장" in item for item in warning["signals"]))
        self.assertTrue(any("외국인 현물" in item for item in warning["signals"]))

    def test_confirmed_futures_and_bluechip_breakdown_escalates_to_critical(self):
        crash_ts = self.now_ts + 120.0
        snapshot = self._snapshot(now_ts=crash_ts)
        snapshot["futures"].update({
            "change_1m_pct": -0.30,
            "change_5m_pct": -0.50,
            "change_15m_pct": -0.70,
        })
        result = self._fragile_bullish_result()
        result.update({
            "direction": "BEARISH",
            "score": -20.14,
            "component_scores": {
                "K200F": -21.4,
                "SAMSUNG": 12.3,
                "SK_HYNIX": -51.1,
                "US_MARKET": -19.1,
            },
            "data_key": "kor-20261204-1350",
        })

        warning = self.assess(snapshot, result, now_ts=crash_ts)

        self.assertEqual(warning["level"], "CRITICAL")
        self.assertEqual(warning["risk_score"], 100)
        self.assertTrue(any("선물 급격한 하방" in item for item in warning["signals"]))
        self.assertTrue(any("대형주" in item for item in warning["signals"]))

    def test_stale_futures_and_off_session_never_create_crash_alerts(self):
        stale = self._snapshot()
        stale["futures"]["timestamp"] = self.now_ts - 240.0
        result = self._fragile_bullish_result()
        stale_warning = self.assess(stale, result, now_ts=self.now_ts)
        self.assertEqual(stale_warning["level"], "NONE")
        self.assertFalse(stale_warning["evaluated"])

        off_session = self._snapshot(off_session=True)
        closed_warning = self.assess(
            off_session, result, now_ts=self.now_ts
        )
        self.assertEqual(closed_warning["level"], "NONE")
        self.assertFalse(closed_warning["evaluated"])

    def test_alert_publishes_once_then_only_on_escalation_and_new_episode(self):
        messages = []
        self.namespace["send_telegram_message"] = (
            lambda message, **_kwargs: messages.append(message) or True
        )
        self.namespace["log_to_file"] = lambda _message: None
        publisher = self.namespace["_kor_crash_warning_publish"]

        def warning(level, source_key, score):
            return {
                "level": level,
                "risk_score": score,
                "signals": ["test signal"],
                "source_key": source_key,
                "evaluated": True,
                "direction": "BULLISH",
                "decision_score": 10.0,
            }

        self.assertTrue(publisher(warning("WATCH", "bar-1", 60), self.now))
        self.assertFalse(publisher(warning("WATCH", "bar-1", 60), self.now))
        self.assertFalse(publisher(warning("WATCH", "bar-2", 60), self.now))
        self.assertTrue(publisher(warning("HIGH", "bar-3", 70), self.now))
        self.assertEqual(len(messages), 2)
        self.assertIn("[KOR] [CRASH EARLY WARNING]", messages[0])
        self.assertIn("자동 주문·자동 매도를 변경하지 않습니다", messages[0])

        self.assertFalse(publisher(
            warning("NONE", "not-calm-enough", 30), self.now
        ))
        self.assertEqual(
            self.namespace["LIVE_CONFIG"]["_KOR_CRASH_WARNING_STATE"]["recovery_count"],
            0,
        )
        for key in ("calm-1", "calm-2", "calm-3"):
            self.assertFalse(publisher(warning("NONE", key, 0), self.now))
        self.assertTrue(publisher(warning("WATCH", "bar-new-episode", 60), self.now))
        self.assertEqual(len(messages), 3)


    def test_runtime_wiring_is_isolated_and_versions_are_aligned(self):
        root = Path(__file__).resolve().parents[1]
        server = (root / "server.py").read_text(encoding="utf-8")
        decision = (root / "decision_engine.py").read_text(encoding="utf-8")
        forecast = (root / "forecast_engine.py").read_text(encoding="utf-8")
        runtime = (root / "market_regime_runtime.py").read_text(encoding="utf-8")

        for source in (server, decision, forecast):
            self.assertIn('VERSION = "12.06.01"', source)
        self.assertIn("# Version: 12.06.01", server.splitlines()[:10])

        warning_install = server.index(
            "from kor_crash_warning_runtime import install_kor_crash_warning_runtime"
        )
        regime_install = server.index(
            "from market_regime_runtime import install_market_regime_runtime"
        )
        self.assertLess(warning_install, regime_install)
        self.assertIn('"flow_history": [dict(item) for item in history[-12:]', server)
        self.assertIn('"foreign_flow_history": [', runtime)
        self.assertIn('warning = result.pop("_kor_crash_warning", None)', runtime)
        send_start = server.index("def send_telegram_message(")
        send_end = server.index("\ndef ", send_start + 10)
        send_function = server[send_start:send_end]
        self.assertIn('"[KOR] [CRASH EARLY WARNING]" in str(msg)', send_function)
        self.assertIn("or _telegram_kor_crash_warning", send_function)
        self.assertIn('sender(message, apply_direction_light=False)', (
            root / "kor_crash_warning_runtime.py"
        ).read_text(encoding="utf-8"))
        self.assertLess(
            runtime.index('warning = result.pop("_kor_crash_warning", None)'),
            runtime.index('_market_regime_publish_status("KOR", result, now_kst=now_kst)'),
        )
        self.assertIn("자동 주문·자동 매도를 변경하지 않습니다", (
            root / "kor_crash_warning_runtime.py"
        ).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
