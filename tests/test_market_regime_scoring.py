"""Regression tests for the active KIS snapshot and completed-bar trend helpers."""
import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from unittest.mock import Mock, patch

import market_regime_strategy as strategy


class MarketRegimeStrategyTests(unittest.TestCase):
    def test_simple_usa_snapshot_uses_kis_only_for_all_six_etf_inputs(self):
        kis_rows = {
            ticker: {
                "last": 100.0, "age_sec": 20.0, "timestamp": 1_795_000_080.0,
                "source": "KIS OpenAPI",
                "trend": {"ready": True, "trend_score": 12.0,
                          "five_minute_bars": 10, "required_bars": 10},
            }
            for ticker in ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
        }
        with patch.object(
            strategy, "_fetch_intraday_snapshot_with_fallbacks", create=True
        ) as external_fallback:
            result = strategy.fetch_simple_us_market_snapshot(
                now_ts=1_795_000_100.0,
                kis_snapshot_fetcher=lambda **kwargs: {
                    **kis_rows, "source": "KIS OpenAPI", "errors": {},
                },
            )
        external_fallback.assert_not_called()
        for ticker in kis_rows:
            self.assertEqual(result[ticker]["source"], "KIS OpenAPI")
            self.assertEqual(result[ticker]["proxy_symbol"], ticker)


    def test_simple_usa_snapshot_rejects_non_kis_etf_rows(self):
        result = strategy.fetch_simple_us_market_snapshot(
            now_ts=1_795_000_100.0,
            kis_snapshot_fetcher=lambda **kwargs: {
                "source": "KIS OpenAPI",
                "QQQ": {
                    "last": 100.0, "source": "Yahoo Finance",
                    "trend": {"ready": True, "trend_score": 20.0},
                },
            },
        )
        self.assertIsNone(result["QQQ"])
        self.assertIn("비KIS 데이터 거부", result["errors"]["QQQ"])



    def test_stale_core_quote_age_blocks_direction_even_when_other_etfs_are_valid(self):
        from forecast_engine import score_usa_decision

        now_ts = 1_800_000_000.0

        def ready_factor(age_sec=30.0):
            return {
                "last": 100.0,
                "timestamp": now_ts - age_sec - 60.0,
                "age_sec": age_sec,
                "source": "KIS OpenAPI",
                "source_frequency": "1m",
                "trend": {
                    "ready": True, "trend_score": 25.0,
                    "five_minute_bars": 12, "required_bars": 10,
                },
                "trend_score": 25.0,
                "change_1m_pct": 0.10,
                "change_5m_pct": 0.30,
                "change_15m_pct": 0.50,
            }

        snapshot = {
            key: ready_factor()
            for key in ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")
        }
        snapshot["SOXX"] = ready_factor(age_sec=240.0)

        result = score_usa_decision(snapshot, now_ts=now_ts)

        self.assertEqual(result["status"], "DATA_WAIT")
        self.assertIsNone(result["component_scores"]["SOXX"])
        self.assertFalse(result["factor_rows"]["SOXX"]["freshness_ok"])
        self.assertIn("SOXX", result["core_etf_missing"])

    def test_kor_and_usa_flash_crash_latches_survive_session_date_rollover(self):
        import market_regime_runtime as runtime

        old_kor = {
            "session_date": "20261204",
            "candidate_direction": "BULLISH",
            "candidate_count": 1,
            "kor_flash_crash_active": True,
            "kor_flash_crash_direction": "DOWN",
            "kor_flash_crash_started_at": 1_800_000_000.0,
            "kor_flash_crash_last_source_key": "202612041105",
            "kor_flash_crash_reason": "KODEX 200 급락",
            "kor_flash_crash_cooldown_until": 0.0,
        }
        old_usa = {
            "session_date": "20261204",
            "candidate_direction": "BULLISH",
            "candidate_count": 1,
            "usa_flash_crash_active": True,
            "usa_flash_crash_direction": "UP",
            "usa_flash_crash_started_at": 1_800_000_000.0,
            "usa_flash_crash_last_source_key": "202612040935",
            "usa_flash_crash_reason": "SOXX 급락",
            "usa_flash_crash_cooldown_until": 0.0,
        }
        state = {
            "markets": {"KOR": old_kor, "USA": old_usa},
            "state_load_error": False,
        }
        namespace = {
            "_market_regime_state_load": lambda: state,
            "_market_regime_state_save": lambda: True,
            "_safe_float": lambda value, default=0.0: (
                float(value) if value is not None else default
            ),
        }
        installed = runtime.install_market_regime_runtime(namespace)
        new_kor = installed["_market_regime_market_state"]("KOR", "20261207")
        new_usa = installed["_market_regime_market_state"]("USA", "20261207")

        self.assertTrue(new_kor["kor_flash_crash_active"])
        self.assertEqual(new_kor["kor_flash_crash_direction"], "DOWN")
        self.assertEqual(new_kor["kor_flash_crash_last_source_key"], "202612041105")
        self.assertEqual(new_kor["kor_flash_crash_reason"], "KODEX 200 급락")
        self.assertTrue(new_usa["usa_flash_crash_active"])
        self.assertEqual(new_usa["usa_flash_crash_direction"], "UP")
        self.assertEqual(new_usa["usa_flash_crash_last_source_key"], "202612040935")
        self.assertEqual(new_usa["usa_flash_crash_reason"], "SOXX 급락")
        self.assertEqual(new_kor["candidate_direction"], "")
        self.assertEqual(new_usa["candidate_direction"], "")
        self.assertEqual(new_kor["candidate_count"], 0)
        self.assertEqual(new_usa["candidate_count"], 0)

    def test_usa_flash_crash_snapshot_uses_completed_soxx_and_qqq_minute_bars(self):
        import market_regime_runtime as runtime
        from kor_flash_crash_guard import evaluate_kor_flash_crash

        now = datetime(2026, 12, 6, 22, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        base_ts = now.timestamp() - 30 * 60
        soxx_closes = [100.0] * 24 + [
            99.95, 99.85, 99.70, 99.55, 99.30, 99.20,
        ]
        bars_by_symbol = {}
        for symbol, closes in (
            ("SOXX", soxx_closes),
            ("QQQ", [100.0] * 30),
        ):
            bars_by_symbol[symbol] = [
                {
                    "timestamp": base_ts + index * 60,
                    "open": close,
                    "high": close + 0.05,
                    "low": close - 0.05,
                    "close": close,
                    "volume": 1000.0,
                }
                for index, close in enumerate(closes)
            ]

        namespace = {
            "_as_kst_datetime": lambda value=None: value or now,
            "get_usa_session": lambda _now: "REGULAR",
            "_symbol_market_db_get_bars": lambda symbol, *_args, **_kwargs: (
                bars_by_symbol.get(symbol, [])
            ),
            "evaluate_kor_flash_crash": evaluate_kor_flash_crash,
        }
        installed = runtime.install_market_regime_runtime(namespace)
        result = installed["_market_regime_usa_flash_crash_snapshot"](now)

        self.assertTrue(result["ready"])
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["symbol"], "SOXX")
        self.assertEqual(result["profile"], "USA")
        self.assertEqual(result["session"], "REGULAR")
        self.assertFalse(result["qqq"]["emergency"])

    def test_usa_flash_snapshot_requires_qqq_emergency_to_match_soxx_warning_direction(self):
        import market_regime_runtime as runtime

        now = datetime(2026, 12, 6, 22, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        latest_stamp = now.timestamp() - 60.0
        bars_by_symbol = {
            symbol: [
                {"timestamp": latest_stamp, "symbol": symbol}
                for _ in range(20)
            ]
            for symbol in ("SOXX", "QQQ")
        }
        soxx_risk = {
            "ready": True, "warning": True,
            "warning_down": True, "warning_up": False,
            "confirmed": False, "confirmed_down": False, "confirmed_up": False,
            "emergency": False, "emergency_down": False, "emergency_up": False,
            "recovered": False, "recovered_down": False, "recovered_up": False,
            "direction": "", "reason": "SOXX 하락 관찰",
            "reason_down": "SOXX 하락 관찰", "reason_up": "SOXX 상승 관찰",
            "price": 100.0, "timestamp": latest_stamp, "source_key": "soxx-bar",
            "change_1m_pct": -0.1, "change_3m_pct": -0.3, "change_5m_pct": -0.4,
            "drawdown_15m_pct": -0.5, "runup_15m_pct": 0.0,
        }
        qqq_risk = {
            "ready": True, "warning": True,
            "warning_down": False, "warning_up": True,
            "confirmed": True, "confirmed_down": False, "confirmed_up": True,
            "emergency": True, "emergency_down": False, "emergency_up": True,
            "recovered": False, "recovered_down": False, "recovered_up": False,
            "direction": "UP", "reason": "QQQ 급격한 상승",
            "reason_down": "QQQ 하락 확정 조건 미충족",
            "reason_up": "QQQ 급격한 상승",
            "price": 100.0, "timestamp": latest_stamp, "source_key": "qqq-bar",
            "change_1m_pct": 0.4, "change_3m_pct": 0.9, "change_5m_pct": 1.2,
            "drawdown_15m_pct": 0.0, "runup_15m_pct": 1.0,
        }
        risks = {"SOXX": soxx_risk, "QQQ": qqq_risk}
        namespace = {
            "_as_kst_datetime": lambda value=None: value or now,
            "get_usa_session": lambda _now: "REGULAR",
            "_symbol_market_db_get_bars": lambda symbol, *_args, **_kwargs: (
                bars_by_symbol[symbol]
            ),
            "evaluate_kor_flash_crash": lambda bars, profile="USA": (
                dict(risks[bars[0]["symbol"]])
            ),
        }
        installed = runtime.install_market_regime_runtime(namespace)
        snapshot = installed["_market_regime_usa_flash_crash_snapshot"](now)

        # QQQ's UP emergency cannot confirm while SOXX is warning DOWN.
        self.assertFalse(snapshot["confirmed_up"])
        self.assertFalse(snapshot["confirmed"])

        # The same QQQ signal can confirm once SOXX warns in the same direction.
        soxx_risk["warning_down"] = False
        soxx_risk["warning_up"] = True
        snapshot = installed["_market_regime_usa_flash_crash_snapshot"](now)
        self.assertTrue(snapshot["confirmed_up"])
        self.assertTrue(snapshot["confirmed"])
        self.assertEqual(snapshot["direction"], "UP")

    def test_usa_bidirectional_flash_guard_is_warning_only_and_preserves_official_state(self):
        import market_regime_runtime as runtime
        from unittest.mock import Mock

        now = datetime(2026, 12, 6, 22, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        cases = ("DOWN", "UP")
        for direction in cases:
            with self.subTest(direction=direction):
                market_state = {
                    "session_date": "20261206",
                    "last_direction": "BEARISH",
                    "candidate_direction": "BULLISH",
                    "candidate_count": 1,
                    "pending_flip_direction": "BEARISH",
                    "pending_flip_reason": "official candidate",
                    "usa_flash_crash_active": False,
                    "usa_flash_crash_direction": "",
                }
                exit_request = Mock()
                notifications = []
                namespace = {
                    "_as_kst_datetime": lambda value=None: value or now,
                    "_market_regime_local_clock": lambda _mode, value: (
                        value, value.time(), "20261206"
                    ),
                    "_market_regime_state_load": lambda: {
                        "state_load_error": False,
                        "markets": {"KOR": {}, "USA": market_state},
                    },
                    "_market_regime_state_save": lambda: True,
                    "_safe_float": lambda value, default=0.0: (
                        float(value) if value is not None else default
                    ),
                    "_decision_engine_process_exit": exit_request,
                    "fetch_current_price": lambda ticker, mode=None: (
                        45.67 if ticker == "SOXL" and mode == "USA" else 0.0
                    ),
                    "USA_LIVE_QUOTE": {
                        "SOXL": {
                            "price": 45.67,
                            "prior_close": 44.55,
                            "day_change_pct": 2.51,
                        }
                    },
                    "log_to_file": lambda *_args, **_kwargs: None,
                    "log_event_keepalive": lambda *_args, **_kwargs: None,
                    "send_telegram_message": lambda message, **_kwargs: (
                        notifications.append(message) or True
                    ),
                }
                installed = runtime.install_market_regime_runtime(namespace)
                namespace.update(installed)
                namespace.update({
                    "_market_regime_state_load": lambda: {
                        "state_load_error": False,
                        "markets": {"KOR": {}, "USA": market_state},
                    },
                    "_market_regime_state_save": lambda: True,
                    "_market_regime_local_clock": lambda _mode, value: (
                        value, value.time(), "20261206"
                    ),
                })
                result = {
                    "direction": "NEUTRAL",
                    "score": 2.5,
                    "confidence": 70.0,
                    "flash_crash": {
                        "ready": True,
                        "confirmed": True,
                        "confirmed_down": direction == "DOWN",
                        "confirmed_up": direction == "UP",
                        "direction": direction,
                        "recovered_down": False,
                        "recovered_up": False,
                        "price": 40.0,
                        "source_key": f"{direction.lower()}-bar-1",
                        "change_1m_pct": -0.4 if direction == "DOWN" else 0.4,
                        "change_3m_pct": -0.6 if direction == "DOWN" else 0.6,
                        "change_5m_pct": -0.8 if direction == "DOWN" else 0.8,
                        "reason_down": "SOXX 저점 이탈",
                        "reason_up": "SOXX 고점 돌파",
                    },
                }
                installed["_market_regime_apply_usa_flash_crash"](result, now)

                self.assertTrue(market_state["usa_flash_crash_active"])
                self.assertEqual(market_state["usa_flash_crash_direction"], direction)
                self.assertEqual(market_state["last_direction"], "BEARISH")
                self.assertEqual(market_state["candidate_direction"], "BULLISH")
                self.assertEqual(market_state["candidate_count"], 1)
                self.assertEqual(market_state["pending_flip_direction"], "BEARISH")
                exit_request.assert_not_called()
                self.assertEqual(len(notifications), 1)
                self.assertIn("[USA] [FLASH WARNING]", notifications[0])
                self.assertIn("SOXL 현재가: $45.67 | 전일 대비 +2.51%", notifications[0])
                self.assertIn("급변 감지 변화(SOXX):", notifications[0])
                self.assertNotIn("| SOXX 가격:", notifications[0])
                self.assertIn("공식 방향과 2회 확인 카운터를 변경하지 않습니다", notifications[0])
                self.assertIn("자동 전환·청산·매수를 실행하지 않습니다", notifications[0])
                self.assertNotIn("DIRECTION FLIP", notifications[0])

                # Recovery clears only the temporary buy-block latch. It does
                # not close an ETF or alter the official Decision Engine state.
                recovery = {
                    "direction": "NEUTRAL",
                    "flash_crash": {
                        "ready": True,
                        "recovered_down": direction == "DOWN",
                        "recovered_up": direction == "UP",
                    },
                }
                installed["_market_regime_apply_usa_flash_crash"](recovery, now)
                self.assertFalse(market_state["usa_flash_crash_active"])
                self.assertGreaterEqual(
                    market_state["usa_flash_crash_cooldown_until"],
                    now.timestamp() + 180.0,
                )
                self.assertEqual(market_state["candidate_direction"], "BULLISH")
                self.assertEqual(market_state["candidate_count"], 1)
                exit_request.assert_not_called()
                self.assertEqual(len(notifications), 1)

    def test_kor_bidirectional_flash_guard_exits_kodex_200_or_inverse(self):
        import market_regime_runtime as runtime
        from unittest.mock import Mock

        now = datetime(2026, 12, 7, 10, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        cases = (
            ("DOWN", "069500", True),
            ("DOWN", "114800", False),
            ("UP", "114800", True),
            ("UP", "069500", False),
        )
        for direction, ticker, expected_exit in cases:
            with self.subTest(direction=direction, ticker=ticker):
                position = {"ticker": ticker}
                market_state = {
                    "session_date": "20261207",
                    "kor_flash_crash_active": False,
                    "kor_flash_crash_direction": "",
                    "candidate_direction": "BULLISH",
                    "candidate_count": 1,
                }
                trade_state = {
                    "state_load_error": False,
                    "positions": {"KOR": position, "USA": None},
                    "pending_orders": {"KOR": None, "USA": None},
                }
                exit_request = Mock()
                notifications = []
                namespace = {
                    "_as_kst_datetime": lambda value=None: value or now,
                    "_market_regime_state_load": lambda: {
                        "state_load_error": False,
                        "markets": {"KOR": market_state, "USA": {}},
                    },
                    "_market_regime_state_save": lambda: True,
                    "_safe_float": lambda value, default=0.0: (
                        float(value) if value is not None else default
                    ),
                    "_decision_engine_trade_state_load": lambda: trade_state,
                    "_decision_engine_reconcile_pending": lambda *_args, **_kwargs: "OK",
                    "_decision_engine_market_holdings": lambda _mode: {ticker: 10},
                    "_decision_engine_holding_qty": lambda _mode, holdings, symbol: int(
                        (holdings.get(symbol) or {}).get("qty", 0)
                        if isinstance(holdings.get(symbol), dict)
                        else holdings.get(symbol, 0)
                    ),
                    "_market_regime_position_direction": lambda _position: (
                        "BULLISH" if ticker == "069500" else "BEARISH"
                    ),
                    "_decision_engine_process_exit": exit_request,
                    "KOR_LEV": "069500",
                    "KOR_INV": "114800",
                    "USA_LEV": "SOXL",
                    "USA_INV": "SOXS",
                    "log_to_file": lambda *_args, **_kwargs: None,
                    "log_event_keepalive": lambda *_args, **_kwargs: None,
                    "send_telegram_message": lambda message, **_kwargs: notifications.append(message),
                }
                installed = runtime.install_market_regime_runtime(namespace)
                namespace.update(installed)
                # The installer rebinds helper names; restore the test double after installation.
                namespace["_market_regime_state_load"] = lambda: {
                    "state_load_error": False,
                    "markets": {"KOR": market_state, "USA": {}},
                }
                namespace["_market_regime_state_save"] = lambda: True
                result = {
                    "flash_crash": {
                        "ready": True,
                        "confirmed_down": direction == "DOWN",
                        "confirmed_up": direction == "UP",
                        "direction": direction,
                        "recovered_down": False,
                        "recovered_up": False,
                        "price": 82300,
                        "source_key": "kor-bar-1",
                        "change_1m_pct": -0.4 if direction == "DOWN" else 0.4,
                        "change_3m_pct": -0.6 if direction == "DOWN" else 0.6,
                        "change_5m_pct": -0.8 if direction == "DOWN" else 0.8,
                        "drawdown_15m_pct": -1.0 if direction == "DOWN" else 0.0,
                        "runup_15m_pct": 1.0 if direction == "UP" else 0.0,
                        "reason_down": "KODEX 200 저점 이탈",
                        "reason_up": "KODEX 200 고점 돌파",
                    }
                }
                installed["_market_regime_apply_kor_flash_crash"](result, now)

                self.assertTrue(market_state["kor_flash_crash_active"])
                self.assertEqual(market_state["kor_flash_crash_direction"], direction)
                self.assertEqual(exit_request.called, expected_exit)
                self.assertEqual(len(notifications), 1)
                if expected_exit:
                    target = "069500" if direction == "DOWN" else "114800"
                    exit_request.assert_called_once_with(
                        "KOR", target, f"KOR_FLASH_CRASH:{direction}:kor-bar-1", now
                    )
                else:
                    self.assertIn(f"{ticker} 기존 보유 확인 — 추가 매수 없음", notifications[0])

    def test_flash_flip_sells_existing_etf_and_buys_inverse_only_after_balance_is_flat(self):
        import market_regime_runtime as runtime
        from unittest.mock import Mock

        now = datetime(2026, 12, 7, 10, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        cases = (
            ("KOR", "DOWN", "069500", "114800", "BEARISH"),
            ("KOR", "UP", "114800", "069500", "BULLISH"),
            ("USA", "DOWN", "SOXL", "SOXS", "BEARISH"),
            ("USA", "UP", "SOXS", "SOXL", "BULLISH"),
        )
        for mode, direction, sell_ticker, buy_ticker, buy_direction in cases:
            with self.subTest(mode=mode, direction=direction):
                prefix = "kor" if mode == "KOR" else "usa"
                held_direction = "BULLISH" if sell_ticker in ("069500", "SOXL") else "BEARISH"
                state = {
                    "state_load_error": False,
                    "positions": {
                        "KOR": {"ticker": sell_ticker, "direction": held_direction}
                        if mode == "KOR" else None,
                        "USA": {"ticker": sell_ticker, "direction": held_direction}
                        if mode == "USA" else None,
                    },
                    "pending_orders": {"KOR": None, "USA": None},
                }
                market_state = {
                    "session_date": "20261207",
                    f"{prefix}_flash_crash_active": True,
                    f"{prefix}_flash_crash_direction": direction,
                    f"{prefix}_flash_crash_last_source_key": "completed-bar",
                    f"{prefix}_flash_crash_reason": "급변 확정",
                }
                holdings = {sell_ticker: 5, buy_ticker: 0}
                exit_request = Mock()
                buy_request = Mock(return_value=True)
                namespace = {
                    "_as_kst_datetime": lambda value=None: value or now,
                    "_decision_engine_trade_state_load": lambda: state,
                    "_decision_engine_reconcile_pending": lambda *_args, **_kwargs: "OK",
                    "_decision_engine_market_holdings": lambda _mode: holdings,
                    "_decision_engine_holding_qty": lambda _mode, items, ticker: int(
                        (items.get(ticker) or {}).get("qty", 0)
                        if isinstance(items.get(ticker), dict)
                        else items.get(ticker, 0)
                    ),
                    "_market_regime_position_direction": lambda position: (
                        str(position.get("direction") or "")
                        if isinstance(position, dict) else ""
                    ),
                    "_decision_engine_process_exit": exit_request,
                    "_market_regime_state_save": lambda: True,
                    "_safe_float": lambda value, default=0.0: (
                        float(value) if value is not None else default
                    ),
                    "_market_regime_try_buy": buy_request,
                    "KOR_LEV": "069500",
                    "KOR_INV": "114800",
                    "USA_LEV": "SOXL",
                    "USA_INV": "SOXS",
                    "log_event_keepalive": lambda *_args, **_kwargs: None,
                    "log_to_file": lambda *_args, **_kwargs: None,
                }
                installed = runtime.install_market_regime_runtime(namespace)
                namespace.update(installed)
                namespace["_market_regime_try_buy"] = buy_request
                namespace["_market_regime_state_save"] = lambda: True
                flip = installed["_market_regime_flash_flip_action"]

                first = flip(mode, market_state, now, {}, recovering=False)
                exit_request.assert_called_once()
                self.assertEqual(exit_request.call_args.args[0:2], (mode, sell_ticker))
                self.assertFalse(buy_request.called)
                self.assertIn("실제 잔고 0주 확인", first)

                # Simulate the broker confirming the sale and the ledger being cleared.
                state["positions"][mode] = None
                holdings[sell_ticker] = 0
                second = flip(mode, market_state, now, {}, recovering=False)
                if mode == "KOR":
                    self.assertTrue(buy_request.called)
                    self.assertEqual(buy_request.call_args.args[0:2], (mode, buy_direction))
                    self.assertTrue(buy_request.call_args.kwargs["risk_flip"])
                    self.assertIn(buy_ticker, second)
                else:
                    self.assertFalse(buy_request.called)
                    self.assertIn("CASH_WAIT", second)
                    self.assertIn("usa_position_state", market_state)
                    self.assertEqual(
                        market_state["usa_position_state"]["state"], "CASH_WAIT"
                    )

    @unittest.skip('Retired KOR composite scoring path; flow/FX are diagnostics and official direction is strategy plug-in only.')
    def test_kor_runtime_passes_flow_and_fx_context_into_scoring_snapshot(self):
        import market_regime_runtime as runtime

        now = datetime(2026, 12, 5, 10, 0, tzinfo=ZoneInfo("Asia/Seoul"))
        flow = {
            "timestamp": now.timestamp() - 60,
            "futures_foreign_net_qty": 1200.0,
            "spot_foreign_net_qty": 8000.0,
        }
        fx = {
            "status": "READY", "age_sec": 30.0,
            "trend_score": -20.0, "last": 1450.0,
        }
        engine = Mock()
        engine.evaluate_minute.return_value = {"status": "DATA_WAIT"}

        def safe_float(value, default=0.0):
            try:
                return float(value) if value is not None else default
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "_market_regime_fetch_kor_bluechips": lambda force=False: {
                "futures": None, "stocks": {},
            },
            "_market_regime_fetch_kor_us_context": (
                lambda force=False, now_ts=None: {}
            ),
            "get_usa_session": lambda _now: "CLOSED",
            "DECISION_ENGINE": engine,
            "_safe_float": safe_float,
        }
        installed = runtime.install_market_regime_runtime(namespace)
        namespace.update(installed)
        # Isolate flow/FX argument forwarding from the common pattern engine.
        namespace["_market_regime_common_pattern_snapshot"] = (
            lambda _mode, _bars_1m, bars_5m=None, now_kst=None, **_kwargs: {
                "engine_id": "COMMON_PATTERN_ENGINE_V1",
                "status": "DATA_WAIT",
                "candidate_direction": "WAIT",
                "direction": "WAIT",
                "previous_direction": "WAIT",
                "event": False,
                "state": {},
                "source_key": "",
                "patterns": [],
                "reason": "test snapshot stub",
            }
        )
        installed["_market_regime_kor_result"](now, {
            "flow_context": flow, "fx_context": fx,
        })

        passed = engine.evaluate_minute.call_args.kwargs["snapshot"]
        self.assertEqual(passed["foreign_flow"], flow)
        self.assertEqual(passed["usdkrw"], fx)

    def test_kor_us_context_scores_match_usa_engine_for_identical_etf_snapshot(self):
        from forecast_engine import score_kor_decision, score_usa_decision

        now_ts = 1_800_000_000.0

        def ready_factor(trend_score, change):
            return {
                "last": 100.0,
                "timestamp": now_ts - 60.0,
                "age_sec": 60.0,
                "source": "KIS OpenAPI",
                "session": "REGULAR",
                "source_frequency": "1m",
                "trend": {
                    "ready": True,
                    "trend_score": trend_score,
                    "five_minute_bars": 12,
                    "required_bars": 10,
                },
                "trend_score": trend_score,
                "change_1m_pct": change * 0.5,
                "change_5m_pct": change,
                "change_15m_pct": change * 1.5,
            }

        us_snapshot = {
            "QQQ": ready_factor(32.0, 0.22),
            "SOXX": ready_factor(-18.0, -0.16),
            "VIXY": ready_factor(-28.0, -0.18),
            "USO": ready_factor(14.0, 0.12),
            "IEF": ready_factor(-2.0, -0.01),
            "UUP": ready_factor(4.0, 0.01),
        }
        domestic_snapshot = {
            "off_session": True,
            "futures": ready_factor(24.0, 0.20),
            "stocks": {
                "SAMSUNG": ready_factor(12.0, 0.10),
                "SK_HYNIX": ready_factor(18.0, 0.14),
            },
            "us_market": us_snapshot,
        }

        usa_result = score_usa_decision(us_snapshot, now_ts=now_ts)
        legacy_reference = score_usa_decision(
            us_snapshot, now_ts=now_ts, apply_core_support_policy=False
        )
        kor_result = score_kor_decision(domestic_snapshot, now_ts=now_ts)

        # USA's official core/support contract is intentionally distinct from
        # the legacy six-ETF reference embedded in the KOR composite.
        self.assertNotEqual(
            usa_result["factor_weights"],
            legacy_reference["factor_weights"],
        )
        self.assertEqual(
            kor_result["us_market_scores"],
            legacy_reference["component_scores"],
        )
        self.assertAlmostEqual(
            kor_result["component_scores"]["US_MARKET"],
            legacy_reference["score"],
            places=2,
        )
        self.assertEqual(
            kor_result["us_market_rows"],
            legacy_reference["factor_rows"],
        )

    def test_kor_partial_score_lists_missing_us_context_without_blaming_ready_factors(self):
        from forecast_engine import score_kor_decision

        now_ts = 1_800_000_000.0

        def ready_factor():
            return {
                "last": 100.0,
                "timestamp": now_ts - 90.0,
                "age_sec": 30.0,
                "source": "KIS OpenAPI",
                "source_frequency": "1m",
                "trend": {
                    "ready": True, "trend_score": 20.0,
                    "five_minute_bars": 12, "required_bars": 10,
                },
                "trend_score": 20.0,
                "change_1m_pct": 0.05,
                "change_5m_pct": 0.15,
                "change_15m_pct": 0.25,
            }

        snapshot = {
            "futures": ready_factor(),
            "stocks": {
                "SAMSUNG": ready_factor(),
                "SK_HYNIX": ready_factor(),
            },
            "us_market": {
                "QQQ": ready_factor(),
                "SOXX": ready_factor(),
                "VIXY": None,
                "USO": None,
                "IEF": None,
                "UUP": None,
            },
        }

        result = score_kor_decision(snapshot, now_ts=now_ts)

        self.assertEqual(result["status"], "PARTIAL")
        self.assertIsNotNone(result["score"])
        self.assertIsNotNone(result["component_scores"]["K200F"])
        self.assertIsNotNone(result["component_scores"]["SAMSUNG"])
        self.assertIsNotNone(result["component_scores"]["SK_HYNIX"])
        self.assertIsNotNone(result["us_market_scores"]["QQQ"])
        self.assertIsNotNone(result["us_market_scores"]["SOXX"])
        self.assertIn("US_VIXY", result["reason"])
        self.assertIn("US_MARKET (2/6개 준비", result["reason"])
        self.assertNotIn("K200F (", result["reason"])
        self.assertNotIn("SAMSUNG (", result["reason"])
        self.assertNotIn("SK_HYNIX (", result["reason"])
        self.assertNotIn("US_QQQ (", result["reason"])
        self.assertNotIn("US_SOXX (", result["reason"])

    def test_kor_and_usa_share_one_completed_bar_trend_analyzer(self):
        from forecast_engine import analyze_completed_trend

        self.assertIs(strategy.analyze_usa_trend, analyze_completed_trend)
        base_ts = (1_795_000_000 // 300) * 300

        def minute_bars(prices):
            return [
                {
                    "timestamp": base_ts + index * 60,
                    "open": price,
                    "high": price + 0.03,
                    "low": price - 0.03,
                    "close": price,
                }
                for index, price in enumerate(prices)
            ]

        rising = [100.0 + index * 0.15 for index in range(150)]
        falling = [130.0 - index * 0.15 for index in range(150)]
        reversal = (
            [100.0 + index * 0.15 for index in range(100)]
            + [115.0 - index * 0.55 for index in range(100)]
        )
        up = analyze_completed_trend(minute_bars(rising))
        down = analyze_completed_trend(minute_bars(falling))
        turn = analyze_completed_trend(minute_bars(reversal))

        self.assertTrue(up["ready"])
        self.assertTrue(down["ready"])
        self.assertTrue(turn["ready"])
        self.assertEqual(up["trend_direction"], "BULLISH")
        self.assertEqual(down["trend_direction"], "BEARISH")
        self.assertLess(turn["trend_score"], 0.0)
        self.assertEqual(up["basis"], "COMMON_MULTI_HORIZON_5M_OHLC_STRUCTURE")



    def test_close_only_fx_points_use_completed_real_timestamp_bars(self):
        base_ts = (1_795_000_000 // 300) * 300
        points = [
            {
                "timestamp": base_ts + index * 60,
                "close": 1460.0 + index * 0.08,
            }
            for index in range(61)
        ]
        # The final source minute is still forming; only the first 60 are complete.
        now_ts = base_ts + 60 * 60 + 30
        result = strategy.analyze_completed_close_points(
            points,
            now_ts=now_ts,
            input_interval_minutes=1,
        )
        self.assertTrue(result["ready"])
        self.assertEqual(result["five_minute_bars"], 12)
        self.assertEqual(result["completed_source_bars"], 60)
        self.assertEqual(result["source_bar_type"], "CLOSE_ONLY_FLAT_OHLC")


    def test_shared_trend_engine_waits_without_real_bar_timestamps(self):
        result = strategy.analyze_usa_trend(
            [100.0 + index * 0.1 for index in range(120)]
        )
        self.assertFalse(result["ready"])
        self.assertEqual(result["five_minute_bars"], 0)
        self.assertIsNone(result["trend_score"])
        self.assertEqual(result["trend_direction"], "WAIT")

    def test_five_minute_aggregator_discards_any_bucket_missing_a_one_minute_candle(self):
        base_ts = (1_795_000_000 // 300) * 300
        bars = [
            {
                "timestamp": base_ts + index * 60,
                "close": 100.0 + index * 0.01,
                "high": 100.1 + index * 0.01,
                "low": 99.9 + index * 0.01,
            }
            for index in range(9)
        ]
        candles = strategy._aggregate_usa_five_minute_bars(bars)
        self.assertEqual(len(candles), 1)
        self.assertEqual(candles[0]["minute_count"], 5)
        self.assertEqual(candles[0]["bucket"], base_ts // 300)


    def test_usa_trend_waits_when_no_recent_short_horizon_exists_after_gap(self):
        base_ts = (1_795_000_000 // 300) * 300
        bars = []
        for index in range(60 * 5):
            price = 100.0 + index * 0.01
            bars.append({
                "timestamp": base_ts + index * 60,
                "close": price, "high": price + 0.02, "low": price - 0.02,
            })
        # Only two complete 5m bars exist after a one-hour source gap.
        after_gap = base_ts + 60 * 5 * 60 + 3600
        for index in range(10):
            price = 110.0 + index * 0.01
            bars.append({
                "timestamp": after_gap + index * 60,
                "close": price, "high": price + 0.02, "low": price - 0.02,
            })
        result = strategy.analyze_usa_trend(bars)
        self.assertFalse(result["ready"])
        # Sparse diagnostics count every real candle; continuity is reported separately.
        self.assertEqual(result["five_minute_bars"], 62)
        self.assertEqual(result["consecutive_five_minute_bars"], 2)
        self.assertTrue(result["gaps_present"])
        self.assertEqual(
            result["basis"], "COMMON_TIME_BASED_SPARSE_5M_STRUCTURE"
        )
        self.assertFalse(
            {"15m", "30m"} & set(result.get("horizon_returns_pct", {}))
        )
        self.assertEqual(result["required_bars"], 10)



    def test_usa_trend_is_ready_after_ten_completed_five_minute_bars(self):
        base_ts = (1_795_000_000 // 300) * 300
        bars = []
        for index in range(50):
            price = 100.0 + index * 0.03
            bars.append({
                "timestamp": base_ts + index * 60,
                "close": price,
                "high": price + 0.02,
                "low": price - 0.02,
            })

        result = strategy.analyze_usa_trend(bars)

        self.assertTrue(result["ready"])
        self.assertEqual(result["five_minute_bars"], 10)
        self.assertEqual(result["required_bars"], 10)
        self.assertIn("45m", result["horizon_returns_pct"])


    def test_usa_daymarket_premarket_regular_history_is_one_trade_cycle(self):
        kst = ZoneInfo("Asia/Seoul")
        current = datetime(2026, 11, 30, 11, 0, tzinfo=kst)
        end = datetime(2026, 12, 1, 0, 35, tzinfo=kst)
        full_history = []
        index = 0
        while current <= end:
            price = 100.0 + index * 0.01
            full_history.append({
                "timestamp": current.timestamp(),
                "open": price - 0.005,
                "high": price + 0.02,
                "low": price - 0.02,
                "close": price,
                "volume": 1000.0 + index,
            })
            current += timedelta(minutes=5)
            index += 1

        # Simulate BAA DAYMARKET history collected before the exchange handoff.
        daymarket = [
            row for row in full_history
            if datetime.fromtimestamp(row["timestamp"], timezone.utc)
            .astimezone(kst).strftime("%H%M") < "1800"
        ]
        # Simulate NAS/AMS PREMARKET + REGULAR candles collected afterwards.
        premarket_regular = [
            row for row in full_history
            if datetime.fromtimestamp(row["timestamp"], timezone.utc)
            .astimezone(kst).strftime("%H%M") >= "1800"
        ]
        now_ts = datetime(2026, 12, 1, 0, 40, tzinfo=kst).timestamp()

        merged = strategy.merge_usa_market_session_bars(
            daymarket, premarket_regular, now_ts=now_ts
        )

        self.assertEqual(strategy.usa_market_cycle_key(now_ts), "2026-11-30")
        after_market_ts = datetime(2026, 12, 1, 6, 10, tzinfo=kst).timestamp()
        self.assertEqual(strategy.usa_market_cycle_key(after_market_ts), "2026-11-30")
        self.assertEqual(len(merged), len(full_history))
        trend = strategy.analyze_usa_trend(
            merged, input_interval_minutes=5
        )
        self.assertTrue(trend["ready"])
        self.assertEqual(trend["required_bars"], 10)

        # Snapshot quote metadata may contain only the live exchange response;
        # the trend still uses the merged same-cycle candles.
        snapshot = strategy.build_usa_intraday_snapshot_from_bars(
            [full_history[-1]],
            now_ts=now_ts,
            bar_interval_minutes=5,
            source="KIS OpenAPI",
            trend_history_bars=merged,
        )
        self.assertTrue(snapshot["trend"]["ready"])
        self.assertEqual(snapshot["trend_history_bars"], 96)
        self.assertIsNone(snapshot["previous_close"])


    def test_usa_trend_uses_multi_horizon_structure_not_ema_alignment(self):
        rising_bars = []
        falling_bars = []
        base_ts = 1_795_000_000
        for index in range(600):
            rise = 100.0 + index * 0.01
            if index >= 585:
                rise -= (index - 584) * 0.04  # modest late pullback inside a larger uptrend
            falling = 150.0 - index * 0.01
            stamp = base_ts + index * 60
            rising_bars.append({
                "timestamp": stamp, "close": rise,
                "high": rise + 0.025, "low": rise - 0.025,
            })
            falling_bars.append({
                "timestamp": stamp, "close": falling,
                "high": falling + 0.025, "low": falling - 0.025,
            })

        rising = strategy.analyze_usa_trend(rising_bars)
        falling = strategy.analyze_usa_trend(falling_bars)

        self.assertTrue(rising["ready"])
        self.assertEqual(rising["trend_direction"], "BULLISH")
        self.assertGreater(rising["trend_score"], 18.0)
        self.assertGreater(rising["horizon_returns_pct"]["4h"], 0.0)
        self.assertNotIn("ema20", rising)
        self.assertNotIn("ema50", rising)
        self.assertEqual(falling["trend_direction"], "BEARISH")
        self.assertLess(falling["trend_score"], -18.0)
        self.assertIn("HH/HL", strategy.analyze_usa_trend.__doc__)


    def test_usa_snapshot_uses_confirmed_swing_pivots_for_hh_hl_and_lh_ll(self):
        from market_regime_strategy import build_usa_intraday_snapshot_from_bars

        base_ts = 1_795_000_000
        wave = (0.0, 0.5, 0.9, 0.5, 0.0, -0.5, -0.9, -0.5)

        def bars_for_direction(direction):
            rows = []
            for index in range(72):
                baseline = 100.0 + index * 0.08 if direction == "UP" else 160.0 - index * 0.08
                close = baseline + wave[index % len(wave)] * 0.45
                rows.append({
                    "timestamp": base_ts + index * 300,
                    "open": close - 0.02,
                    "high": close + 0.05,
                    "low": close - 0.05,
                    "close": close,
                    "volume": 1000.0,
                })
            return rows

        bullish = build_usa_intraday_snapshot_from_bars(
            bars_for_direction("UP"),
            now_ts=base_ts + 72 * 300,
            bar_interval_minutes=5,
        )["trend"]
        bearish = build_usa_intraday_snapshot_from_bars(
            bars_for_direction("DOWN"),
            now_ts=base_ts + 72 * 300,
            bar_interval_minutes=5,
        )["trend"]

        self.assertEqual(bullish["structure_method"], "CONFIRMED_SWING_PIVOTS")
        self.assertEqual(bullish["structure_pattern"], "HH_HL")
        self.assertGreaterEqual(bullish["structure_pivot_counts"]["high"], 2)
        self.assertGreaterEqual(bullish["structure_pivot_counts"]["low"], 2)
        self.assertEqual(bearish["structure_pattern"], "LH_LL")
        self.assertLess(bearish["structure_high_change_pct"], 0.0)
        self.assertLess(bearish["structure_low_change_pct"], 0.0)


    def test_usa_trend_waits_when_five_minute_history_is_too_short(self):
        bars = [
            {
                "timestamp": 1_795_000_000 + index * 60,
                "close": 100.0 + index * 0.01,
                "high": 100.1 + index * 0.01,
                "low": 99.9 + index * 0.01,
            }
            for index in range(45)
        ]
        result = strategy.analyze_usa_trend(bars)
        self.assertFalse(result["ready"])
        self.assertLess(result["five_minute_bars"], 10)
        self.assertIsNone(result["trend_score"])
        self.assertEqual(result["trend_direction"], "WAIT")


    def test_kis_one_minute_snapshot_reports_completed_minute_momentum_and_5m_trend(self):
        base_ts = (1_795_000_000 // 300) * 300
        bars = []
        for index in range(50):
            price = 100.0 + index * 0.10
            bars.append({
                "timestamp": base_ts + index * 60,
                "open": price - 0.02,
                "high": price + 0.03,
                "low": price - 0.03,
                "close": price,
                "volume": 1000.0 + index,
            })

        snapshot = strategy.build_usa_intraday_snapshot_from_bars(
            bars,
            now_ts=base_ts + 50 * 60,
            bar_interval_minutes=1,
            source="KIS OpenAPI",
        )

        self.assertEqual(snapshot["source_frequency"], "1m")
        self.assertEqual(snapshot["timestamp"], base_ts + 49 * 60)
        self.assertGreater(snapshot["change_1m_pct"], 0.0)
        self.assertTrue(snapshot["trend"]["ready"])
        self.assertEqual(snapshot["trend"]["five_minute_bars"], 10)


    def test_native_kis_five_minute_bars_are_scored_without_one_minute_fabrication(self):
        ny = ZoneInfo("America/New_York")
        start = datetime(2026, 11, 30, 9, 30, tzinfo=ny)
        bars = []
        for index in range(60):
            price = 100.0 + index * 0.12
            bars.append({
                "timestamp": (start + timedelta(minutes=index * 5)).timestamp(),
                "open": price - 0.03,
                "high": price + 0.05,
                "low": price - 0.05,
                "close": price,
                "volume": 1000.0 + index,
            })
        result = strategy.analyze_usa_trend(
            bars, input_interval_minutes=5
        )
        self.assertTrue(result["ready"])
        self.assertEqual(result["five_minute_bars"], 60)
        self.assertEqual(result["required_bars"], 10)
        self.assertEqual(result["trend_direction"], "BULLISH")
        self.assertEqual(result["basis"], "COMMON_MULTI_HORIZON_5M_OHLC_STRUCTURE")


    def test_kis_snapshot_uses_black_friday_early_close_not_after_hours_bar(self):
        ny = ZoneInfo("America/New_York")
        bars = []
        # Friday Nov. 27, 2026 was an early-close session at 13:00 ET.
        bars.append({
            "timestamp": datetime(2026, 11, 27, 12, 55, tzinfo=ny).timestamp(),
            "open": 104.0, "high": 105.2, "low": 103.8,
            "close": 105.0, "volume": 100.0,
        })
        # This 15:55 ET print is after-hours and must not become the session close.
        bars.append({
            "timestamp": datetime(2026, 11, 27, 15, 55, tzinfo=ny).timestamp(),
            "open": 130.0, "high": 131.0, "low": 129.0,
            "close": 130.0, "volume": 50.0,
        })
        bars.append({
            "timestamp": datetime(2026, 11, 30, 8, 25, tzinfo=ny).timestamp(),
            "open": 110.0, "high": 110.2, "low": 109.8,
            "close": 110.0, "volume": 20.0,
        })
        now_ts = datetime(2026, 11, 30, 8, 30, tzinfo=ny).timestamp()
        snapshot = strategy.build_usa_intraday_snapshot_from_bars(
            bars, now_ts=now_ts, bar_interval_minutes=5, source="KIS OpenAPI"
        )
        self.assertEqual(strategy._usa_regular_close_clock(datetime(2026, 11, 27).date()), (13, 0))
        self.assertEqual(snapshot["previous_close"], 105.0)
        self.assertEqual(snapshot["previous_close_source"], "previous_regular_session_close")
        self.assertAlmostEqual(snapshot["day_change_pct"], (110.0 / 105.0 - 1.0) * 100.0, places=4)
        self.assertEqual(snapshot["source"], "KIS OpenAPI")



if __name__ == "__main__":
    unittest.main()