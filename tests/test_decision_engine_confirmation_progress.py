"""Regression tests for Decision Engine 2-sample confirmation progress display."""
from datetime import datetime, timedelta, timezone
import unittest

from market_regime_runtime import install_market_regime_runtime


class DecisionEngineConfirmationProgressTests(unittest.TestCase):
    def _build_progress(self, market_state, position=None, pending_order=None, live_config=None):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 5, 23, 0, tzinfo=kst)
        namespace = {
            "LIVE_CONFIG": live_config or {},
            "MARKET_REGIME_REVERSAL_CONFIRM_MINUTES": 2,
            "_safe_float": lambda value, default=0.0: (
                float(value) if value is not None else default
            ),
            "_as_kst_datetime": lambda value=None: value or now,
            "_market_regime_local_clock": lambda mode, value: (
                value, value.time(), "20261205"
            ),
            "_market_regime_market_state": lambda mode, date: market_state,
            "_decision_engine_trade_state_load": lambda: {
                "state_load_error": False,
                "positions": {"KOR": None, "USA": position},
                "pending_orders": {"KOR": None, "USA": pending_order},
            },
            "_market_regime_position_direction": lambda item: (
                item.get("direction", "") if isinstance(item, dict) else ""
            ),
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        return installed["_market_regime_confirmation_progress"], now

    def test_saved_first_sample_advances_to_second_for_new_distinct_bar(self):
        progress, now = self._build_progress({
            "candidate_direction": "BEARISH",
            "candidate_count": 1,
            "last_source_key": "bar-1",
            "last_trade_direction": "",
            "pending_flip_direction": "",
        })
        message = progress("USA", {
            "direction": "BEARISH", "status": "READY", "confidence": 80,
            "data_key": "bar-2",
        }, now)
        self.assertIn("BEARISH 2/2", message)
        self.assertIn("방향 확인 완료", message)

    def test_first_sample_is_shown_as_one_of_two(self):
        progress, now = self._build_progress({
            "candidate_direction": "",
            "candidate_count": 0,
            "last_source_key": "bar-0",
            "last_trade_direction": "",
            "pending_flip_direction": "",
        })
        message = progress("USA", {
            "direction": "BEARISH", "status": "READY", "confidence": 80,
            "data_key": "bar-1",
        }, now)
        self.assertIn("BEARISH 1/2", message)
        self.assertIn("다음 새 완료 표본 확인 대기", message)

    def test_direction_change_restarts_at_first_sample(self):
        progress, now = self._build_progress({
            "candidate_direction": "BULLISH",
            "candidate_count": 1,
            "last_source_key": "bar-1",
            "last_trade_direction": "",
            "pending_flip_direction": "",
        })
        message = progress("USA", {
            "direction": "BEARISH", "status": "READY", "confidence": 80,
            "data_key": "bar-2",
        }, now)
        self.assertIn("BEARISH 1/2", message)

    def test_opposite_last_trade_is_labeled_as_direction_reentry(self):
        progress, now = self._build_progress({
            "candidate_direction": "",
            "candidate_count": 0,
            "last_source_key": "bar-1",
            "last_trade_direction": "BULLISH",
            "pending_flip_direction": "",
        })
        message = progress("USA", {
            "direction": "BEARISH", "status": "READY", "confidence": 80,
            "data_key": "bar-2",
        }, now)
        self.assertIn("방향 전환 재진입 확인: BEARISH 1/2", message)

    def test_unsupported_or_low_confidence_sample_does_not_claim_confirmation(self):
        progress, now = self._build_progress({
            "candidate_direction": "BEARISH",
            "candidate_count": 1,
            "last_source_key": "bar-1",
            "last_trade_direction": "",
            "pending_flip_direction": "",
        })
        message = progress("USA", {
            "direction": "BEARISH", "status": "PARTIAL", "confidence": 59,
            "data_key": "bar-2",
        }, now)
        self.assertIn("판정 품질 미충족", message)
        self.assertNotIn("BEARISH 2/2", message)

    def test_same_direction_holding_is_not_reported_as_a_new_entry(self):
        progress, now = self._build_progress(
            {
                "candidate_direction": "",
                "candidate_count": 0,
                "last_source_key": "bar-1",
                "last_trade_direction": "",
                "pending_flip_direction": "",
            },
            position={"ticker": "SOXS", "direction": "BEARISH"},
        )
        message = progress("USA", {
            "direction": "BEARISH", "status": "READY", "confidence": 80,
            "data_key": "bar-2",
        }, now)
        self.assertIn("기존 보유 방향과 일치", message)
        self.assertNotIn("BEARISH 1/2", message)

    def test_opposite_position_is_labeled_as_reversal_confirmation(self):
        progress, now = self._build_progress(
            {
                "candidate_direction": "",
                "candidate_count": 0,
                "last_source_key": "bar-1",
                "last_trade_direction": "",
                "pending_flip_direction": "",
            },
            position={"ticker": "SOXL", "direction": "BULLISH"},
        )
        message = progress("USA", {
            "direction": "BEARISH", "status": "READY", "confidence": 80,
            "data_key": "bar-2",
        }, now)
        self.assertIn("방향 전환 확인: BEARISH 1/2", message)

    def test_timing_price_line_uses_long_etf_reference_in_both_directions(self):
        kst = timezone(timedelta(hours=9))
        now = datetime(2026, 12, 7, 19, 0, tzinfo=kst)
        requested = []
        namespace = {
            "KOR_LEV": "069500",
            "KOR_INV": "114800",
            "USA_LEV": "SOXL",
            "USA_INV": "SOXS",
            "_safe_float": lambda value, default=0.0: (
                float(value) if value is not None else default
            ),
            "_as_kst_datetime": lambda value=None: value or now,
            "fetch_current_price": lambda ticker, mode=None: (
                requested.append((mode, ticker))
                or (123.45 if mode == "USA" else 98765)
            ),
            "log_event_keepalive": lambda *_args, **_kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        timing_price_line = installed["_market_regime_timing_price_line"]

        cases = (
            ("USA", "BEARISH", "SOXL", "$123.45"),
            ("USA", "BULLISH", "SOXL", "$123.45"),
            ("KOR", "BEARISH", "069500", "₩98,765"),
            ("KOR", "BULLISH", "069500", "₩98,765"),
        )
        for mode, direction, ticker, price in cases:
            with self.subTest(mode=mode, direction=direction):
                line = timing_price_line(mode, direction, now)
                self.assertIn(ticker, line)
                self.assertIn(price, line)
                self.assertNotIn("SOXS", line)
                self.assertNotIn("KODEX 인버스", line)

        self.assertEqual(
            requested,
            [
                ("USA", "SOXL"),
                ("USA", "SOXL"),
                ("KOR", "069500"),
                ("KOR", "069500"),
            ],
        )
        # The directional target mapping still selects inverse ETFs on BEARISH.
        direction_ticker = installed["_market_regime_direction_ticker"]
        self.assertEqual(direction_ticker("USA", "BEARISH"), "SOXS")
        self.assertEqual(direction_ticker("KOR", "BEARISH"), "114800")

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_confirmed_timing_and_restart_notices_expose_progress(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        source = (root / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("방향 확인: {direction} 2/2 완료", source)
        self.assertIn("_market_regime_confirmation_progress(mode, result, now_kst=now_kst)", source)
        startup_start = source.index("def _market_regime_startup_direction_notice(")
        startup_end = source.index("def _market_regime_publish_status(", startup_start)
        startup = source[startup_start:startup_end]
        self.assertNotIn("_market_regime_confirmation_progress", startup)
        self.assertIn("STARTUP DIRECTION", startup)
        self.assertIn("ABCD 방향 재계산 대기", startup)
        self.assertIn("최종 매매신호: 🟡WAIT", startup)

    def test_runtime_versions_are_synchronized(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        server = (root / "server.py").read_text(encoding="utf-8")
        decision = (root / "decision_engine.py").read_text(encoding="utf-8")
        forecast = (root / "forecast_engine.py").read_text(encoding="utf-8")
        version = server.split('VERSION = "', 1)[1].split('"', 1)[0]
        self.assertIn(f"# Version: {version}", server)
        self.assertIn(f'VERSION = "{version}"', server)
        self.assertIn(f'VERSION = "{version}"', decision)
        self.assertIn(f'VERSION = "{version}"', forecast)


if __name__ == "__main__":
    unittest.main()
