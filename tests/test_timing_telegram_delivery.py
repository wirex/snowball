import ast
import unittest
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from server_runtime_source import load_server_runtime_source

from market_regime_runtime import install_market_regime_runtime
from trading_time_policy import get_trade_allowed_windows


class TestDecisionEngineTelegramDelivery(unittest.TestCase):
    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_notifier_disables_neutral_score_momentum_alerts(self):
        path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        node = next(
            item for item in tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name == "_market_regime_notify_direction_change"
        )
        function_source = ast.get_source_segment(source, node)
        self.assertIn('action = "BUY" if direction == "BULLISH" else "SELL"', function_source)
        self.assertIn("telegram_neutral_count", function_source)
        self.assertIn("telegram_neutral_score", function_source)
        self.assertIn('if direction == "NEUTRAL" and not neutral_ready:', function_source)
        self.assertIn('if direction in {"BULLISH", "BEARISH"}:', function_source)
        self.assertIn('"telegram_neutral_candidate_action": ""', function_source)
        self.assertIn('"telegram_neutral_candidate_deltas": []', function_source)
        self.assertNotIn("abs(delta)", function_source)
        self.assertIn("send_telegram_message(message", function_source)
        self.assertNotIn("is_regular_auto_trade_session", function_source)
        self.assertIn("get_trade_allowed_windows", function_source)
        self.assertIn("_market_regime_notify_fast_usa_timing(", function_source)
        self.assertNotIn("is_trade_time_allowed", function_source)
        self.assertNotIn("get_usa_session", function_source)
        self.assertNotIn('("QQQ", "SOXX")', function_source)

    def _timing_notifier_harness(self, price_lookup=None, now=None, telegram_success=True):
        messages = []
        state = {"notifications": {"USA": {}}, "sheet_rows": [], "file_logs": []}
        fixed_now = now or datetime(
            2026, 12, 3, 10, 45, tzinfo=timezone(timedelta(hours=9))
        )

        def safe_float(value, default=0.0):
            try:
                return float(value) if value is not None else default
            except (TypeError, ValueError, OverflowError):
                return default

        def fetch_price(ticker, mode="KOR"):
            if callable(price_lookup):
                return price_lookup(ticker, mode)
            prices = {
                "069500": 12345.0,
                "114800": 11234.0,
                "SOXL": 45.67,
                "SOXS": 32.10,
            }
            return prices.get(ticker, 0.0)

        namespace = {
            "__builtins__": __builtins__,
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_safe_float": safe_float,
            "KOR_LEV": "069500",
            "KOR_INV": "114800",
            "USA_LEV": "SOXL",
            "USA_INV": "SOXS",
            "LIVE_CONFIG": {
                "REGULAR_TRADING_HOURS_OPEN_KOR": "1030",
                "REGULAR_TRADING_HOURS_CLOSE_KOR": "1520",
            },
            "get_trade_allowed_windows": get_trade_allowed_windows,
            "fetch_current_price": fetch_price,
            "send_telegram_message": (
                lambda message, **kwargs: messages.append(message) or telegram_success
            ),
            "COL_SUMM": 14,
            "log_to_all": lambda column, message, trend_direction=None: (
                state["sheet_rows"].append((column, message, trend_direction)) or True
            ),
            "log_event_keepalive": lambda *args, **kwargs: None,
            "log_to_file": lambda *args, **kwargs: state["file_logs"].append(str(args[0])) if args else None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)

        # The installer publishes the real persistence functions into the
        # rebound namespace. Override them only after installation so this
        # notifier unit test stays isolated from disk and runtime locks.
        namespace["_market_regime_state_load"] = lambda: state
        namespace["_market_regime_state_save"] = lambda: True
        raw_notify = installed["_market_regime_notify_direction_change"]

        def notify(mode, result, now_kst=None):
            return raw_notify(mode, dict(result), now_kst=now_kst)

        return notify, messages, state, fixed_now

    def test_abcd_wait_transition_is_notified_for_manual_trading_with_auto_off(self):
        notify, messages, state, now = self._timing_notifier_harness()

        def signal(direction, key, status="READY"):
            return {
                "direction_source": "MARKET_REGIME_DETECTOR_V1",
                "direction": direction,
                "final_trade_signal": direction,
                "status": status,
                "evaluated": True,
                "duplicate_bar": False,
                "data_key": key,
                "market_regime_abcd": {
                    "selected_strategy": "A",
                    "regime": "TREND",
                    "entry_allowed": direction in {"BULLISH", "BEARISH"} and status == "READY",
                    "reason": "완료 5분봉 확인 조건 평가",
                },
            }

        # The harness has no AUTO setting: official notifications are still
        # delivered because manual users trade from this same signal stream.
        self.assertTrue(notify("KOR", signal("BULLISH", "abcd-1"), now))
        self.assertTrue(notify("KOR", signal("WAIT", "abcd-2", "WAIT"), now))
        self.assertFalse(notify("KOR", signal("WAIT", "abcd-3", "WAIT"), now))
        self.assertTrue(notify("KOR", signal("BEARISH", "abcd-4"), now))

        self.assertEqual(len(messages), 3)
        self.assertIn("최종 매매신호: A-🟢 BULLISH", messages[0])
        self.assertIn("수동·자동 매매에 동일하게 적용", messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", messages[1])
        self.assertIn("BULLISH → WAIT", messages[1])
        self.assertIn("신규 방향 진입 대기", messages[1])
        self.assertIn("기존 보유 포지션의 청산 판단", messages[1])
        self.assertIn("최종 매매신호: A-🔴 BEARISH", messages[2])
        self.assertIn("방향 매핑/매수 대상: 114800", messages[2])
        self.assertEqual(
            state["notifications"]["KOR"]["last_abcd_notified_direction"],
            "BEARISH",
        )

    def test_initial_abcd_wait_is_sent_when_no_startup_wait_notice_was_sent(self):
        notify, messages, state, now = self._timing_notifier_harness()
        first_wait = {
            "direction_source": "MARKET_REGIME_DETECTOR_V1",
            "direction": "WAIT",
            "final_trade_signal": "WAIT",
            "status": "WAIT",
            "evaluated": True,
            "duplicate_bar": False,
            "data_key": "first-wait-bar",
            "market_regime_abcd": {
                "selected_strategy": "D",
                "regime": "SIDEWAYS",
                "reason": "신규 진입 조건 없음",
            },
        }
        self.assertTrue(notify("KOR", first_wait, now))
        self.assertEqual(len(messages), 1)
        self.assertIn("최종 매매신호: 🟡WAIT", messages[0])
        self.assertIn("초기 평가 → WAIT", messages[0])
        self.assertEqual(
            state["notifications"]["KOR"]["last_abcd_notified_direction"],
            "WAIT",
        )

    def test_abcd_feed_loss_emits_wait_even_without_a_bar_key(self):
        notify, messages, state, now = self._timing_notifier_harness()
        bullish = {
            "direction_source": "MARKET_REGIME_DETECTOR_V1",
            "direction": "BULLISH",
            "final_trade_signal": "BULLISH",
            "status": "READY",
            "evaluated": True,
            "duplicate_bar": False,
            "data_key": "valid-bar-1",
            "market_regime_abcd": {
                "selected_strategy": "B", "regime": "VOL_EXPANSION",
                "entry_allowed": True,
            },
        }
        feed_wait = {
            "direction_source": "MARKET_REGIME_DETECTOR_V1",
            "direction": "WAIT",
            "final_trade_signal": "WAIT",
            "status": "DATA_WAIT",
            "evaluated": False,
            "duplicate_bar": False,
            "data_key": "",
            "reason": "KIS 분봉 데이터 수신 중단",
            "market_regime_abcd": {
                "selected_strategy": "D",
                "regime": "DATA_WAIT",
                "reason": "KIS 분봉 데이터 수신 중단",
            },
        }

        self.assertTrue(notify("USA", bullish, now))
        self.assertTrue(notify("USA", feed_wait, now))
        self.assertFalse(notify("USA", feed_wait, now))
        self.assertEqual(len(messages), 2)
        self.assertIn("최종 매매신호: 🟡WAIT", messages[1])
        self.assertIn("KIS 분봉 데이터 수신 중단", messages[1])
        self.assertEqual(
            state["notifications"]["USA"]["last_abcd_notified_direction"],
            "WAIT",
        )

    def test_unapproved_d_directional_candidate_is_published_as_wait(self):
        notify, messages, state, now = self._timing_notifier_harness()
        result = {
            "direction_source": "MARKET_REGIME_DETECTOR_V1",
            "direction": "BULLISH",
            "final_trade_signal": "BULLISH",
            "status": "READY",
            "evaluated": True,
            "duplicate_bar": False,
            "data_key": "unapproved-d-candidate",
            "market_regime_abcd": {
                "selected_strategy": "D",
                "regime": "RAPID_RISK",
                "entry_allowed": False,
            },
        }
        self.assertTrue(notify("USA", result, now))
        self.assertEqual(len(messages), 1)
        self.assertIn("최종 매매신호: 🟡WAIT", messages[0])
        self.assertNotIn("BULLISH", messages[0])
        self.assertEqual(
            state["notifications"]["USA"]["last_abcd_notified_direction"],
            "WAIT",
        )

    def test_telegram_filter_explicitly_allows_abcd_bull_bear_and_wait_signals(self):
        source = (Path(__file__).resolve().parents[1] / "telegram_notification_runtime.py").read_text(
            encoding="utf-8"
        )
        send_start = source.index("def send_telegram_message(")
        send = source[send_start:]
        self.assertIn("_telegram_abcd_direction = (", send)
        self.assertIn('"[MARKET REGIME ABCD]" in str(msg)', send)
        self.assertIn('("BULLISH", "BEARISH", "WAIT")', send)
        self.assertIn("or _telegram_abcd_direction", send)

    def test_neutral_score_whipsaw_never_emits_timing_alerts(self):
        notify, messages, state, now = self._timing_notifier_harness()
        scores = (4.83, -0.98, 6.89, 0.96, 2.00, -4.20, -8.10)
        for index, score in enumerate(scores, start=1):
            sent = notify("USA", {
                "evaluated": True,
                "data_key": f"neutral-{index}",
                "status": "READY",
                "direction": "NEUTRAL",
                "confidence": 60.0,
                "score": score,
            }, now_kst=now)
            self.assertFalse(sent)

        self.assertEqual(messages, [])
        market_state = state["notifications"]["USA"]
        self.assertNotIn("last_timing_action", market_state)
        self.assertEqual(market_state.get("telegram_neutral_candidate_action"), "")
        self.assertEqual(market_state.get("telegram_neutral_candidate_count"), 0)
        self.assertEqual(market_state.get("telegram_neutral_candidate_deltas"), [])

    def test_neutral_score_changes_are_suppressed_at_any_confidence(self):
        notify, messages, state, now = self._timing_notifier_harness()
        samples = (
            ("n1", 0.0, 60.0),
            ("n2", 4.0, 59.0),
            ("n3", 8.0, 60.0),
            ("n4", 10.0, 60.0),
            ("n5", 13.0, 75.0),
            ("n6", 16.0, 80.0),
        )
        for key, score, confidence in samples:
            self.assertFalse(notify("USA", {
                "evaluated": True,
                "data_key": key,
                "status": "READY",
                "direction": "NEUTRAL",
                "confidence": confidence,
                "score": score,
            }, now_kst=now))

        self.assertEqual(messages, [])
        market_state = state["notifications"]["USA"]
        self.assertNotIn("last_timing_action", market_state)
        self.assertEqual(market_state.get("telegram_neutral_candidate_action"), "")
        self.assertEqual(market_state.get("telegram_neutral_candidate_count"), 0)

    def test_kor_and_usa_neutral_score_changes_are_both_suppressed(self):
        for mode in ("KOR", "USA"):
            with self.subTest(mode=mode):
                notify, messages, state, now = self._timing_notifier_harness()
                scores = (0.0, -4.5, -8.0)
                for index, score in enumerate(scores, start=1):
                    sent = notify(mode, {
                        "evaluated": True,
                        "data_key": f"{mode.lower()}-neutral-{index}",
                        "status": "READY",
                        "direction": "NEUTRAL",
                        "confidence": 65.0,
                        "score": score,
                    }, now_kst=now)
                    self.assertFalse(sent)
                self.assertEqual(messages, [])
                market_state = state["notifications"][mode]
                self.assertNotIn("last_timing_action", market_state)
                self.assertEqual(market_state.get("telegram_neutral_candidate_count"), 0)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_bullish_bearish_two_sample_confirmation_is_unchanged(self):
        notify, messages, state, now = self._timing_notifier_harness()
        for index in (1, 2):
            sent = notify("USA", {
                "evaluated": True,
                "data_key": f"bull-{index}",
                "status": "READY",
                "direction": "BULLISH",
                "direction_source": "VERTEX_DETECTION_V3",
                "confidence": 70.0,
                "score": 25.0,
                "usa_timing_5m_bucket": 100 + index,
                "usa_timing_5m_diagnostic": "SOXX_VERTEX_5M",
            }, now_kst=now)
            self.assertEqual(sent, index == 2)
        self.assertEqual(messages, [])
        self.assertTrue(any("[DIRECTION TIMING — FILE LOG ONLY]" in line for line in state["file_logs"]))
        self.assertTrue(any("공식 방향: 역피봇 고점 상승 = BULLISH" in line for line in state["file_logs"]))
        self.assertTrue(any("BULLISH 2/2 완료" in line for line in state["file_logs"]))
        self.assertEqual(state["sheet_rows"], [])

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_usa_bearish_timing_logs_first_of_two_completed_5m_samples(self):
        notify, messages, state, now = self._timing_notifier_harness()
        base = {
            "evaluated": True,
            "status": "READY",
            "direction": "BEARISH",
            "direction_source": "VERTEX_DETECTION_V3",
            "confidence": 82.0,
            "score": -35.52,
            "usa_timing_5m_diagnostic": "SOXX_VERTEX_5M",
        }
        self.assertFalse(notify("USA", {
            **base, "data_key": "bearish-5m-100", "usa_timing_5m_bucket": 100,
        }, now_kst=now))
        self.assertTrue(any(
            "USA BEARISH 확인 진행 1/2" in line for line in state["file_logs"]
        ))
        self.assertEqual(messages, [])
        self.assertTrue(notify("USA", {
            **base, "data_key": "bearish-5m-101", "usa_timing_5m_bucket": 101,
        }, now_kst=now))
        self.assertEqual(messages, [])
        self.assertTrue(any("[DIRECTION TIMING — FILE LOG ONLY]" in line for line in state["file_logs"]))
        self.assertTrue(any("BEARISH 2/2 완료" in line for line in state["file_logs"]))
        self.assertTrue(any("공식 방향: 정피봇 저점 하락 = BEARISH" in line for line in state["file_logs"]))
        self.assertEqual(state["sheet_rows"], [])

    def test_failed_telegram_delivery_does_not_write_timing_row_to_sheet(self):
        notify, messages, state, now = self._timing_notifier_harness(
            telegram_success=False
        )
        for index in (1, 2):
            self.assertFalse(notify("USA", {
                "evaluated": True,
                "data_key": f"failed-delivery-{index}",
                "status": "READY",
                "direction": "BULLISH",
                "confidence": 75.0,
                "score": 18.68,
                "usa_timing_5m_bucket": 200 + index,
                "usa_timing_5m_diagnostic": "SOXX_VERTEX_5M",
            }, now_kst=now))
        self.assertEqual(len(messages), 1)
        self.assertEqual(state["sheet_rows"], [])

    def test_timing_alert_includes_directional_target_current_price(self):
        cases = (
            ("KOR", "BULLISH", "069500", "KODEX 200 (069500) ₩12,345"),
            ("KOR", "BEARISH", "069500", "KODEX 200 (069500) ₩12,345"),
            ("USA", "BULLISH", "SOXL", "SOXL (SOXL) $45.67"),
            ("USA", "BEARISH", "SOXL", "SOXL (SOXL) $45.67"),
        )
        for mode, direction, expected_ticker, expected_price in cases:
            with self.subTest(mode=mode, direction=direction):
                requested_quotes = []
                notify, messages, _state, now = self._timing_notifier_harness(
                    price_lookup=lambda ticker, quote_mode: (
                        requested_quotes.append((ticker, quote_mode))
                        or {
                            "069500": 12345.0,
                            "SOXL": 45.67,
                        }.get(ticker, 0.0)
                    )
                )
                for index in (1, 2):
                    payload = {
                        "evaluated": True,
                        "data_key": f"{mode.lower()}-{direction.lower()}-price-{index}",
                        "status": "READY",
                        "direction": direction,
                        "confidence": 85.0,
                        "score": 24.0 if direction == "BULLISH" else -24.0,
                    }
                    if mode == "USA":
                        payload.update({
                            "usa_timing_5m_bucket": 300 + index,
                            "usa_timing_5m_diagnostic": "SOXX_VERTEX_5M",
                        })
                    sent = notify(mode, payload, now_kst=now)
                    self.assertEqual(sent, index == 2)

                self.assertEqual(len(messages), 1)
                self.assertIn(f"• 현재가: {expected_price}", messages[0])
                self.assertIn("조회 시각: 10:45:00 KST", messages[0])
                self.assertEqual(requested_quotes, [(expected_ticker, mode)])


    def test_fast_usa_timing_requires_two_samples_and_does_not_change_main_direction(self):
        notify, messages, state, now = self._timing_notifier_harness()
        result = {
            "evaluated": True,
            "status": "READY",
            "direction": "BULLISH",
            "confidence": 80.0,
            "score": 12.5,
            "fast_timing_signal": {
                "ready": True,
                "direction": "BEARISH",
                "score": -48.5,
                "core_scores": {"QQQ": -43.0, "SOXX": -52.5},
            },
        }
        self.assertFalse(
            notify("USA", {**result, "data_key": "fast-bar-1"}, now_kst=now)
        )
        self.assertEqual(messages, [])
        self.assertTrue(
            notify("USA", {**result, "data_key": "fast-bar-2"}, now_kst=now)
        )
        self.assertEqual(len(messages), 1)
        self.assertEqual(len(state["sheet_rows"]), 1)
        self.assertEqual(state["sheet_rows"][0][2], "BEARISH")
        self.assertEqual(state["sheet_rows"][0][1], messages[0])
        self.assertIn("조기 매도 신호 확정", messages[0])
        self.assertIn("단기 방향: 🔴 BEARISH", messages[0])
        self.assertIn("종합 Decision Engine: 🟢 BULLISH", messages[0])
        self.assertIn("SOXL (SOXL) $45.67", messages[0])
        self.assertIn("실제 주문은 기본 Decision Engine 방향", messages[0])
        self.assertEqual(
            state["notifications"]["USA"].get("telegram_fast_candidate_count"), 2
        )

        # Keep the contradictory main BUY suppressed while the fast bearish
        # confirmation remains active; do not repeat the fast alert each minute.
        self.assertFalse(
            notify("USA", {**result, "data_key": "fast-bar-3"}, now_kst=now)
        )
        self.assertEqual(len(messages), 1)

        # Once the full engine catches up to the already alerted direction,
        # the normal alert path must not send a duplicate SELL.
        bearish = {
            **result,
            "direction": "BEARISH",
            "score": -20.0,
            "data_key": "fast-bar-4",
        }
        self.assertFalse(notify("USA", bearish, now_kst=now))
        bearish["data_key"] = "fast-bar-5"
        self.assertFalse(notify("USA", bearish, now_kst=now))
        self.assertEqual(len(messages), 1)

        # Three distinct samples without a fast signal end that alert episode.
        neutral = {
            **result,
            "direction": "NEUTRAL",
            "fast_timing_signal": {
                "ready": False,
                "direction": "NEUTRAL",
                "score": 0.0,
                "core_scores": {"QQQ": 0.0, "SOXX": 0.0},
            },
        }
        for index in range(1, 4):
            self.assertFalse(
                notify(
                    "USA",
                    {**neutral, "data_key": f"fast-neutral-{index}"},
                    now_kst=now,
                )
            )
        self.assertNotIn(
            "telegram_fast_last_alert_direction",
            state["notifications"]["USA"],
        )

        # The same bearish direction can alert again as a new episode.
        for index in (1, 2):
            sent = notify(
                "USA",
                {**result, "data_key": f"fast-rearmed-{index}"},
                now_kst=now,
            )
            self.assertEqual(sent, index == 2)
        self.assertEqual(len(messages), 2)


    def test_kor_sell_timing_is_allowed_during_final_ten_minute_window(self):
        now = datetime(2026, 12, 7, 15, 25, tzinfo=timezone(timedelta(hours=9)))
        notify, messages, _state, _fixed_now = self._timing_notifier_harness(now=now)
        for index in (1, 2):
            sent = notify("KOR", {
                "evaluated": True,
                "data_key": f"kor-final-sell-{index}",
                "status": "READY",
                "direction": "BEARISH",
                "confidence": 85.0,
                "score": -24.0,
            }, now_kst=now)
            self.assertEqual(sent, index == 2)
        self.assertEqual(len(messages), 1)
        self.assertIn("매도 타이밍 확정", messages[0])

    def test_kor_buy_timing_is_suppressed_during_final_ten_minute_window(self):
        now = datetime(2026, 12, 7, 15, 25, tzinfo=timezone(timedelta(hours=9)))
        notify, messages, _state, _fixed_now = self._timing_notifier_harness(now=now)
        for index in (1, 2):
            sent = notify("KOR", {
                "evaluated": True,
                "data_key": f"kor-final-buy-{index}",
                "status": "READY",
                "direction": "BULLISH",
                "confidence": 85.0,
                "score": 24.0,
            }, now_kst=now)
            self.assertFalse(sent)
        self.assertEqual(messages, [])

    def test_kor_timing_alert_is_suppressed_after_1530_close(self):
        now = datetime(2026, 12, 7, 15, 35, tzinfo=timezone(timedelta(hours=9)))
        notify, messages, _state, _fixed_now = self._timing_notifier_harness(now=now)
        for index in (1, 2):
            sent = notify("KOR", {
                "evaluated": True,
                "data_key": f"kor-after-close-{index}",
                "status": "READY",
                "direction": "BEARISH",
                "confidence": 88.0,
                "score": -13.57,
            }, now_kst=now)
            self.assertFalse(sent)
        self.assertEqual(messages, [])

    def test_price_lookup_failure_does_not_block_confirmed_timing_alert(self):
        notify, messages, _state, now = self._timing_notifier_harness(
            price_lookup=lambda _ticker, _mode: 0.0
        )
        for index in (1, 2):
            sent = notify("USA", {
                "evaluated": True,
                "data_key": f"usa-price-missing-{index}",
                "status": "READY",
                "direction": "BULLISH",
                "confidence": 85.0,
                "score": 24.0,
                "usa_timing_5m_bucket": 400 + index,
                "usa_timing_5m_diagnostic": "SOXX_VERTEX_5M",
            }, now_kst=now)
            self.assertEqual(sent, index == 2)

        self.assertEqual(len(messages), 1)
        self.assertIn("• 현재가: SOXL (SOXL) 조회 불가", messages[0])

    def test_notifier_runs_from_publisher_but_full_status_is_not_sent(self):
        path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def _market_regime_publish_status(")
        end = source.index("def _market_regime_try_buy(", start)
        publisher = source[start:end]
        self.assertIn("_market_regime_notify_direction_change(", publisher)
        self.assertIn("log_to_file(message)", publisher)
        self.assertNotIn("log_to_all(", publisher)
        self.assertNotIn("send_telegram_message(", publisher)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_usa_reference_diagnostics_are_file_logged_every_five_minutes_when_status_is_deduped(self):
        fixed_now = datetime(
            2026, 12, 10, 9, 3, 4, tzinfo=timezone(timedelta(hours=9))
        )
        file_logs = []
        sheet_rows = []
        diagnostic_calls = []
        persisted = {
            "state_load_error": False,
            "markets": {"USA": {}},
            "notifications": {
                "USA": {"usa_abcd_status_key": "SOXL:1m:1796783520"}
            },
        }

        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {},
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
            "_market_regime_record_confirmed_direction": lambda *args, **kwargs: False,
            "_market_regime_startup_direction_notice": lambda *args, **kwargs: False,
            "_market_regime_notify_direction_change": lambda *args, **kwargs: False,
            "_market_regime_notify_structure_break": lambda *args, **kwargs: False,
            "_market_regime_status_message": (
                lambda mode, result, now_kst=None, include_quality_diagnostics=False: (
                    diagnostic_calls.append(
                        (mode, include_quality_diagnostics, now_kst)
                    )
                    or "REFERENCE DIAGNOSTICS\n• 추세 품질 진단: SOXX:READY"
                )
            ),
            "get_usa_session": lambda _now=None: "AFTER",
            "log_to_file": lambda message: file_logs.append(str(message)),
            "log_to_all": lambda *args, **kwargs: sheet_rows.append(args),
            "COL_SUMM": 14,
            "log_event_keepalive": lambda *args, **kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        # Rebind callbacks after installation so the publisher uses the test
        # harness and never touches persisted state, Telegram, or real Sheets.
        namespace["_market_regime_state_load"] = lambda: persisted
        namespace["_market_regime_state_save"] = lambda: True
        namespace["_market_regime_record_confirmed_direction"] = lambda *args, **kwargs: False
        namespace["_market_regime_startup_direction_notice"] = lambda *args, **kwargs: False
        namespace["_market_regime_notify_direction_change"] = lambda *args, **kwargs: False
        namespace["_market_regime_notify_structure_break"] = lambda *args, **kwargs: False
        namespace["_market_regime_status_message"] = (
            lambda mode, result, now_kst=None, include_quality_diagnostics=False: (
                diagnostic_calls.append(
                    (mode, include_quality_diagnostics, now_kst)
                )
                or "REFERENCE DIAGNOSTICS\n• 추세 품질 진단: SOXX:READY"
            )
        )

        publish = namespace["_market_regime_publish_status"]
        result = {
            "evaluated": True,
            "direction": "WAIT",
            "direction_source": "MARKET_REGIME_DETECTOR_V1",
            "data_key": "SOXL:1m:1796783520",
            "status": "WAIT",
            "usa_strategy_signal": {
                "source_key": "SOXL:1m:1796783520",
                "session": "AFTER",
                "reason": "STR V1.1 완료봉 신호 대기",
            },
        }

        # The official status key is already persisted, so the normal status
        # and worksheet publication is suppressed. File-only diagnostics must
        # still appear, including the full ETF quality section.
        self.assertFalse(publish("USA", result, now_kst=fixed_now))
        self.assertEqual(len(file_logs), 1)
        self.assertIn("[DIAGNOSTICS ONLY]", file_logs[0])
        self.assertIn("REFERENCE DIAGNOSTICS", file_logs[0])
        self.assertIn("공식 ABCD 방향과 주문에 미반영", file_logs[0])
        self.assertEqual(diagnostic_calls[0][0:2], ("USA", True))
        self.assertEqual(sheet_rows, [])

        # No duplicate diagnostic is written inside the same five-minute bucket.
        self.assertFalse(
            publish(
                "USA",
                result,
                now_kst=fixed_now + timedelta(minutes=1),
            )
        )
        self.assertEqual(len(file_logs), 1)
        self.assertEqual(sheet_rows, [])

        # The next bucket records another read-only reference snapshot even
        # though SOXX structure and the ordinary status key remain unchanged.
        self.assertFalse(
            publish(
                "USA",
                result,
                now_kst=fixed_now + timedelta(minutes=2),
            )
        )
        self.assertEqual(len(file_logs), 2)
        self.assertEqual(len(diagnostic_calls), 2)
        self.assertTrue(all(call[1] for call in diagnostic_calls))
        self.assertEqual(sheet_rows, [])

    def test_telegram_gate_does_not_allow_session_or_full_status_messages(self):
        source = (Path(__file__).resolve().parents[1] / "telegram_notification_runtime.py").read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        gate_start = source.index("    if not (", start)
        gate_end = source.index("    # 11.30.02:", gate_start)
        gate = source[gate_start:gate_end]
        self.assertIn("_manual_command_output", gate)
        self.assertIn("_verified_trade_fill", gate)
        self.assertIn("_telegram_market_timing", gate)
        self.assertIn("_telegram_startup_direction", gate)
        self.assertNotIn("_telegram_session_boundary", gate)
        self.assertNotIn("_telegram_startup_notice", gate)
        self.assertIn("_telegram_decision_status", gate)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_usa_full_startup_restore_is_allowed_through_telegram_inverse_filter(self):
        regime_path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = load_server_runtime_source()
        regime = regime_path.read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        end = source.index("def kis_request(", start)
        sender = source[start:end]
        inverse_start = sender.index("if (\n        not _manual_command_output")
        inverse_end = sender.index("# USA NY 20:00", inverse_start)
        inverse_filter = sender[inverse_start:inverse_end]
        self.assertIn("_telegram_usa_startup_restore = bool(", sender)
        self.assertIn("MARKET_REGIME_DETECTOR_V1", regime)
        self.assertIn("and not _telegram_usa_startup_restore", inverse_filter)
        self.assertIn("과거 상태 복원 전용이며 신규 매수·매도 주문 지시가 아닙니다.", sender)

    def test_usa_final_status_message_is_persisted_for_process_restart(self):
        path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def _market_regime_publish_status(")
        end = source.index("def _market_regime_try_buy(", start)
        publisher = source[start:end]
        self.assertIn('saved_messages["USA"]', publisher)
        self.assertIn('"message": str(message or "")', publisher)
        self.assertIn('"created_at": now_kst.isoformat(timespec="seconds")', publisher)

    def test_standard_strategy_trade_event_passes_telegram_and_inverse_etf_filters(self):
        source = load_server_runtime_source()
        start = source.index("def send_telegram_message(")
        end = source.index("def kis_request(", start)
        sender = source[start:end]
        self.assertIn("_telegram_strategy_trade_signal = _is_telegram_strategy_trade_signal(msg)", sender)
        self.assertIn("or _telegram_strategy_trade_signal", sender)
        self.assertIn("and not _telegram_strategy_trade_signal", sender)
        self.assertIn("[매매]", sender)
        self.assertIn(r"•\s*알고리즘", sender)
        self.assertIn("_filter_inverse_etf_telegram_message(msg)", sender)

    def test_timing_bypasses_regular_open_warmup_and_usa_gap_quiet(self):
        source = load_server_runtime_source()
        start = source.index("def send_telegram_message(")
        warmup_start = source.index(
            "if (\n        is_market_opening_warmup_active(_opening_warmup_mode)",
            start,
        )
        token_start = source.index("    token = CONFIG.get(\"TELEGRAM_TOKEN\")", warmup_start)
        warmup = source[warmup_start:token_start]
        self.assertIn("and not _telegram_market_timing", warmup)
        self.assertIn("and not _telegram_startup_direction", warmup)
        gap_start = source.index("    if (\n        _telegram_usa_gap", start)
        gap_end = source.index("    # 10.21.02:", gap_start)
        gap = source[gap_start:gap_end]
        self.assertIn("and not _telegram_market_timing", gap)
        self.assertIn("and not _telegram_startup_direction", gap)
        background_start = source.index("    if (\n        _background_only", start)
        background_end = source.index("    if (\n        is_market_opening_warmup_active", background_start)
        background_gate = source[background_start:background_end]
        self.assertIn("and not _telegram_startup_direction", background_gate)

    def test_startup_direction_wait_notice_is_one_shot_until_live_timing_alert(self):
        messages = []
        pending = {"USA"}
        fixed_now = datetime(
            2026, 12, 4, 15, 31, 33, tzinfo=timezone(timedelta(hours=9))
        )
        persisted = {
            "state_load_error": False,
            "markets": {"KOR": {}, "USA": {}},
            "notifications": {"KOR": {}, "USA": {}},
        }
        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {
                "SHEET_CURRENT_MODE": "USA",
                "RAW_CURRENT_MODE": "USA",
                "CURRENT_MODE": "USA",
                "DUAL_MARKET_MONITOR_ENABLED": False,
                "_STARTUP_DIRECTION_NOTICE_PENDING": pending,
                "_STARTUP_DIRECTION_WAIT_NOTICE_SENT": set(),
            },
            "CURRENT_MODE": "USA",
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_safe_float": lambda value, default=0.0: (
                float(value) if value is not None else default
            ),
            "_market_regime_mode_selected": lambda mode: mode == "USA",
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
            "get_usa_session": lambda _now=None: "DAY",
            "send_telegram_message": lambda message, **kwargs: (
                messages.append(message) or True
            ),
            "log_to_sheet_col": lambda *_args, **kwargs: (
                kwargs.get("on_complete", lambda *_a, **_k: None)(True) or True
            ),
            "COL_SUMM": 14,
            "log_event_keepalive": lambda *args, **kwargs: None,
            "log_to_file": lambda *args, **kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        namespace["_market_regime_state_load"] = lambda: persisted
        namespace["_market_regime_state_save"] = lambda: True
        notice = installed["_market_regime_startup_direction_notice"]

        self.assertTrue(notice("USA", None, now_kst=fixed_now))
        self.assertIn("[USA] ✅ [SYSTEM RESTART] [STARTUP DIRECTION]", messages[0])
        self.assertIn("USA_EMA12_EMA26_3M_PRIMARY_V1", messages[0])
        self.assertIn("최종 매매신호: 🟡WAIT", messages[0])
        self.assertNotIn("NEUTRAL", messages[0])
        self.assertEqual(pending, set())

        live_bullish = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": "STRATEGY_PLUGIN_V1",
            "composite_reference": {"score": -13.95, "confidence": 45.0},
            "usa_timing_5m_bucket": 401,
        }
        self.assertFalse(notice("USA", live_bullish, now_kst=fixed_now))
        self.assertEqual(len(messages), 1)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_startup_direction_uses_live_soxx_direction_not_saved_direction(self):
        messages = []
        sheet_rows = []
        pending = {"KOR", "USA"}
        fixed_now = datetime(
            2026, 12, 9, 20, 5, 0, tzinfo=timezone(timedelta(hours=9))
        )
        persisted = {
            "state_load_error": False,
            "markets": {
                "KOR": {
                    "last_confirmed_direction": "BEARISH",
                    "last_confirmed_status": "READY",
                    "last_confirmed_score": -42.76,
                    "last_confirmed_confidence": 90.0,
                    "last_confirmed_at": "2026-12-09T15:16:00+09:00",
                    "last_confirmed_direction_source": "KOR_DECISION_ENGINE",
                },
                "USA": {
                    "last_confirmed_direction": "BEARISH",
                    "last_confirmed_status": "READY",
                    "last_confirmed_score": -13.95,
                    "last_confirmed_confidence": 77.0,
                    "last_confirmed_at": "2026-12-09T19:35:00+09:00",
                    "last_confirmed_direction_source": "VERTEX_DETECTION_V3",
                    "last_confirmed_sample_count": 2,
                    "last_confirmed_sample_bucket": 401,
                },
            },
            "notifications": {"KOR": {}, "USA": {}},
        }

        def safe_float(value, default=0.0):
            try:
                return float(value) if value is not None else default
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {
                "SHEET_CURRENT_MODE": "AUTO",
                "RAW_CURRENT_MODE": "AUTO",
                "CURRENT_MODE": "AUTO",
                "DUAL_MARKET_MONITOR_ENABLED": True,
                "_STARTUP_DIRECTION_NOTICE_PENDING": pending,
                "_STARTUP_DIRECTION_WAIT_NOTICE_SENT": set(),
            },
            "CURRENT_MODE": "AUTO",
            "MARKET_REGIME_REVERSAL_CONFIRM_MINUTES": 2,
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_safe_float": safe_float,
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
            "datetime": datetime,
            "dtime": dtime,
            "KOR_HOLIDAYS": set(),
            "get_usa_session": lambda _now=None: "DAY",
            "send_telegram_message": (
                lambda message, **kwargs: messages.append(message) or True
            ),
            "COL_SUMM": 14,
            "log_to_sheet_col": lambda column, message, dedup_sec=None, trend_direction=None: (
                sheet_rows.append((column, message, dedup_sec, trend_direction)) or True
            ),
            "log_event_keepalive": lambda *args, **kwargs: None,
            "log_to_file": lambda *args, **kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        namespace["_market_regime_state_load"] = lambda: persisted
        namespace["_market_regime_state_save"] = lambda: True
        notice = installed["_market_regime_startup_direction_notice"]

        # KOR retains its existing persisted restart snapshot behavior.
        self.assertTrue(notice("KOR", None, now_kst=fixed_now))
        self.assertIn("최종 매매신호: 🟡WAIT", messages[0])
        self.assertIn("MARKET_REGIME_DETECTOR_V1", messages[0])
        self.assertNotIn("2026-12-09T15:16:00+09:00", messages[0])
        self.assertNotIn("-42.76/100", messages[0])
        self.assertEqual(sheet_rows, [])  # KOR startup notices are also excluded.
        self.assertEqual(pending, {"USA"})

        # USA must not present a saved BEARISH snapshot as the current direction.
        self.assertTrue(notice("USA", None, now_kst=fixed_now))
        self.assertIn("최종 매매신호: 🟡WAIT", messages[1])
        self.assertNotIn("현재 방향: BEARISH", messages[1])
        self.assertNotIn("저장된 마지막 확정 방향", messages[1])
        # The one-shot WAIT startup notice consumes the startup slot. Later
        # live direction changes are handled by timing/trade events, not replayed
        # as another startup notification.
        self.assertEqual(pending, set())
        self.assertEqual(sheet_rows, [])

        live_bullish = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": "STEADY_TREND_REVERSAL_V1",
            "composite_reference": {"score": -13.95, "confidence": 45.0},
            "usa_direction_confirmation_count": 0,
            "usa_direction_confirmed": True,
            "data_key": "SOXL:1m:1796846400",
        }
        self.assertFalse(notice("USA", live_bullish, now_kst=fixed_now))
        self.assertEqual(len(messages), 2)
        self.assertEqual(sheet_rows, [])

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_confirmed_direction_snapshot_is_saved_and_survives_market_date_rollover(self):
        fixed_now = datetime(
            2026, 12, 9, 20, 6, 0, tzinfo=timezone(timedelta(hours=9))
        )
        persisted = {
            "state_load_error": False,
            "markets": {
                "USA": {
                    "session_date": "20261208",
                    "last_direction": "WAIT",
                    "last_confirmed_direction": "",
                    "last_vertex_pivot_snapshot": {
                        "algorithm": "VERTEX_DETECTION_V3",
                        "symbol": "SOXL",
                        "direction": "BEARISH",
                        "high": {"timestamp": 1796846400.0, "price": 32.5},
                    },
                }
            },
            "notifications": {"USA": {}},
        }

        def safe_float(value, default=0.0):
            try:
                return float(value) if value is not None else default
            except (TypeError, ValueError, OverflowError):
                return default

        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {},
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_safe_float": safe_float,
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        namespace["_market_regime_state_load"] = lambda: persisted
        namespace["_market_regime_state_save"] = lambda: True
        record = installed["_market_regime_record_confirmed_direction"]
        result = {
            "evaluated": True,
            "status": "READY",
            "direction": "BEARISH",
            "direction_source": "MARKET_REGIME_DETECTOR_V1",
            "score": -100.0,
            "confidence": 100.0,
            "bar_key": "USA:1796846400",
            "duplicate_bar": False,
            "market_regime_abcd": {"strategy_switch_confirm_bars": 2, "latest_5m_timestamp": 1796846400},
            "composite_reference": {"score": -9.43, "confidence": 77.0},
        }

        self.assertTrue(record("USA", result, now_kst=fixed_now))
        self.assertEqual(result["usa_direction_confirmation_count"], 2)
        self.assertTrue(result["usa_direction_confirmed"])
        saved = persisted["markets"]["USA"]
        self.assertEqual(saved["last_confirmed_direction"], "BEARISH")
        self.assertEqual(saved["last_confirmed_score"], -100.0)
        self.assertEqual(saved["last_confirmed_direction_source"], "MARKET_REGIME_DETECTOR_V1")
        self.assertEqual(saved["last_confirmed_at"], "2026-12-09T20:06:00+09:00")
        self.assertEqual(saved["last_confirmed_sample_count"], 2)
        self.assertEqual(saved["last_confirmed_sample_bucket"], 1796846400.0)

        rolled = installed["_market_regime_market_state"]("USA", "20261209")
        self.assertEqual(rolled["last_direction"], "WAIT")
        self.assertEqual(rolled["last_confirmed_direction"], "BEARISH")
        self.assertEqual(rolled["last_confirmed_score"], -100.0)
        self.assertEqual(rolled["last_confirmed_direction_source"], "MARKET_REGIME_DETECTOR_V1")
        self.assertEqual(rolled["last_confirmed_sample_count"], 2)
        self.assertEqual(rolled["last_confirmed_sample_bucket"], 1796846400.0)

    @unittest.skip('Superseded USA ETF-score direction contract. Since 12.23.18, completed SOXL 3m EMA12/EMA26 is the official USA direction; current regression coverage is in test_trading_strategy_trend_only.py, test_trading_strategy_box_breakout.py, test_usa_strategy_integration.py and test_market_regime_confirmed_direction_persistence.py.')
    def test_startup_direction_is_attempted_before_duplicate_usa_status_return(self):
        fixed_now = datetime(
            2026, 12, 9, 20, 7, 0, tzinfo=timezone(timedelta(hours=9))
        )
        startup_calls = []
        persisted = {
            "state_load_error": False,
            "markets": {"USA": {}},
            "notifications": {"USA": {"usa_abcd_status_key": "same-structure-key"}},
        }
        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {"_STARTUP_DIRECTION_NOTICE_PENDING": {"USA"}},
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
            "_market_regime_notify_direction_change": lambda *args, **kwargs: False,
            "_market_regime_record_confirmed_direction": (
                lambda mode, result, now_kst=None: False
            ),
            "_market_regime_startup_direction_notice": (
                lambda mode, result, now_kst=None: startup_calls.append(
                    (mode, result.get("direction"))
                ) or True
            ),
            "_market_regime_notify_structure_break": lambda *args, **kwargs: False,
            "_market_regime_status_message": lambda *args, **kwargs: "status",
            "log_to_all": lambda *args, **kwargs: True,
            "log_to_file": lambda *args, **kwargs: None,
            "get_usa_session": lambda _now=None: "DAY",
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        namespace["_market_regime_notify_direction_change"] = lambda *args, **kwargs: False
        namespace["_market_regime_state_load"] = lambda: persisted
        namespace["_market_regime_state_save"] = lambda: True
        namespace["_market_regime_record_confirmed_direction"] = (
            lambda mode, result, now_kst=None: False
        )
        namespace["_market_regime_startup_direction_notice"] = (
            lambda mode, result, now_kst=None: startup_calls.append(
                (mode, result.get("direction"))
            ) or True
        )
        publish = installed["_market_regime_publish_status"]
        result = {
            "evaluated": True,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": "MARKET_REGIME_DETECTOR_V1",
            "data_key": "same-structure-key",
            "market_regime_abcd": {"source_key": "same-structure-key"},
            "usa_strategy_signal": {
                "source_key": "same-structure-key",
                "session": "DAY",
                "reason": "STR V1.1 confirmed direction",
            },
        }

        self.assertFalse(publish("USA", result, now_kst=fixed_now))
        self.assertEqual(startup_calls, [("USA", "BULLISH")])

    def test_startup_direction_notice_does_not_send_unselected_market(self):
        messages = []
        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {
                "SHEET_CURRENT_MODE": "USA",
                "RAW_CURRENT_MODE": "USA",
                "CURRENT_MODE": "USA",
                "DUAL_MARKET_MONITOR_ENABLED": True,
                "_STARTUP_DIRECTION_NOTICE_PENDING": {"KOR"},
            },
            "CURRENT_MODE": "USA",
            "_as_kst_datetime": lambda value=None: value,
            "_safe_float": lambda value, default=0.0: float(value) if value is not None else default,
            "send_telegram_message": lambda message, **kwargs: messages.append(message) or True,
            "log_event_keepalive": lambda *args, **kwargs: None,
            "log_to_file": lambda *args, **kwargs: None,
        }
        installed = install_market_regime_runtime(namespace)
        namespace.update(installed)
        notice = installed["_market_regime_startup_direction_notice"]
        self.assertFalse(notice("KOR", {
            "evaluated": True, "status": "READY", "direction": "BEARISH",
            "score": -20.0, "confidence": 80.0,
        }))
        self.assertEqual(messages, [])
        self.assertEqual(namespace["LIVE_CONFIG"]["_STARTUP_DIRECTION_NOTICE_PENDING"], {"KOR"})

    def test_session_notices_are_file_logged_only(self):
        source = load_server_runtime_source()
        start = source.index("def notify_market_session_boundaries():")
        end = source.index("def is_usa_open_warmup_active", start)
        notice = source[start:end]
        self.assertIn("log_to_file(message)", notice)
        self.assertNotIn("log_to_sheet_col(", notice)
        self.assertNotIn('for channel in ("SHEET",):', notice)
        self.assertIn("channels=FILE", notice)
        self.assertNotIn("send_telegram_message(", notice)


if __name__ == "__main__":
    unittest.main()

