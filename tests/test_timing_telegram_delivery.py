import ast
import unittest
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path

from market_regime_runtime import install_market_regime_runtime
from trading_time_policy import get_trade_allowed_windows


class TestDecisionEngineTelegramDelivery(unittest.TestCase):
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

    def test_bullish_bearish_two_sample_confirmation_is_unchanged(self):
        notify, messages, state, now = self._timing_notifier_harness()
        for index in (1, 2):
            sent = notify("USA", {
                "evaluated": True,
                "data_key": f"bull-{index}",
                "status": "READY",
                "direction": "BULLISH",
                "direction_source": "VERTEX_DETECTION_V1",
                "confidence": 70.0,
                "score": 25.0,
                "usa_timing_5m_bucket": 100 + index,
                "usa_timing_5m_diagnostic": "SOXX_VERTEX_5M",
            }, now_kst=now)
            self.assertEqual(sent, index == 2)
        self.assertEqual(len(messages), 1)
        self.assertIn("[VERTEX DETECTION] BULLISH 방향 확정", messages[0])
        self.assertIn("SOXX 확정 역피봇 고점 2개만 공식 방향", messages[0])
        self.assertIn("BULLISH 2/2 완료", messages[0])
        self.assertIn("새 역피봇 고점으로 방향 전환이 확정되면", messages[0])
        self.assertEqual(state["sheet_rows"], [])

    def test_usa_bearish_timing_logs_first_of_two_completed_5m_samples(self):
        notify, messages, state, now = self._timing_notifier_harness()
        base = {
            "evaluated": True,
            "status": "READY",
            "direction": "BEARISH",
            "direction_source": "VERTEX_DETECTION_V1",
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
        self.assertEqual(len(messages), 1)
        self.assertIn("BEARISH 2/2 완료", messages[0])
        self.assertIn("[VERTEX DETECTION] BEARISH 방향 확정", messages[0])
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
                "USA": {"usa_vertex_status_key": "SOXX:1796783520"}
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
            "direction_source": "VERTEX_DETECTION_V1",
            "status": "WAIT",
            "vertex_detection": {
                "source_key": "SOXX:1796783520",
                "session": "AFTER",
                "reason": "SOXX 구조 불일치·미확정 대기",
            },
        }

        # The official status key is already persisted, so the normal status
        # and worksheet publication is suppressed. File-only diagnostics must
        # still appear, including the full ETF quality section.
        self.assertFalse(publish("USA", result, now_kst=fixed_now))
        self.assertEqual(len(file_logs), 1)
        self.assertIn("[REFERENCE DIAGNOSTICS]", file_logs[0])
        self.assertIn("REFERENCE DIAGNOSTICS", file_logs[0])
        self.assertIn("파일 로그 전용", file_logs[0])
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
        path = Path(__file__).resolve().parents[1] / "server.py"
        source = path.read_text(encoding="utf-8")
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
        self.assertNotIn("_telegram_decision_status", gate)

    def test_usa_full_startup_restore_is_allowed_through_telegram_inverse_filter(self):
        path = Path(__file__).resolve().parents[1] / "server.py"
        regime_path = Path(__file__).resolve().parents[1] / "market_regime_runtime.py"
        source = path.read_text(encoding="utf-8")
        regime = regime_path.read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        end = source.index("def kis_request(", start)
        sender = source[start:end]
        inverse_start = sender.index("if (\n        not _manual_command_output")
        inverse_end = sender.index("# USA NY 20:00", inverse_start)
        inverse_filter = sender[inverse_start:inverse_end]
        self.assertIn("_telegram_usa_startup_restore = bool(", sender)
        self.assertIn("[USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION] 이전 최종 상태 복원", regime)
        self.assertIn("and not _telegram_usa_startup_restore", inverse_filter)
        self.assertIn("이 알림은 저장된 이전 평가 메시지 복원입니다.", sender)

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
        path = Path(__file__).resolve().parents[1] / "server.py"
        source = path.read_text(encoding="utf-8")
        start = source.index("def send_telegram_message(")
        end = source.index("def kis_request(", start)
        sender = source[start:end]
        self.assertIn("_telegram_strategy_trade_signal = bool(", sender)
        self.assertIn("or _telegram_strategy_trade_signal", sender)
        self.assertIn("and not _telegram_strategy_trade_signal", sender)
        self.assertIn("[매매]", sender)
        self.assertIn(r"•\s*알고리즘", sender)
        self.assertIn("_filter_inverse_etf_telegram_message(msg)", sender)

    def test_timing_bypasses_regular_open_warmup_and_usa_gap_quiet(self):
        path = Path(__file__).resolve().parents[1] / "server.py"
        source = path.read_text(encoding="utf-8")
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

    def test_startup_direction_notices_wait_then_report_first_direction_per_market(self):
        messages = []
        sheet_rows = []
        pending = {"KOR", "USA"}
        fixed_now = datetime(
            2026, 12, 4, 15, 31, 33, tzinfo=timezone(timedelta(hours=9))
        )
        market_states = {
            mode: {
                "session_date": "20261204",
                "last_source_key": f"{mode.lower()}-bar-0",
                "candidate_direction": "",
                "candidate_count": 0,
                "last_trade_direction": "",
                "pending_flip_direction": "",
            }
            for mode in ("KOR", "USA")
        }
        persisted = {
            "state_load_error": False,
            "markets": market_states,
            "notifications": {"KOR": {}, "USA": {}},
        }
        trade_state = {
            "state_load_error": False,
            "positions": {"KOR": None, "USA": None},
            "pending_orders": {"KOR": None, "USA": None},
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
            "_decision_engine_trade_state_load": lambda: trade_state,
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
        namespace["_decision_engine_trade_state_load"] = lambda: trade_state
        notice = installed["_market_regime_startup_direction_notice"]

        # Boot sends one wait notice per selected market before market data is ready.
        self.assertTrue(notice("KOR", None, now_kst=fixed_now))
        self.assertIn("[KOR] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION]", messages[0])
        self.assertIn("현재 방향: WAIT", messages[0])
        self.assertNotIn("NEUTRAL", messages[0])
        self.assertEqual(pending, {"KOR", "USA"})
        self.assertEqual(sheet_rows, [])  # WAIT notice is never written.

        # KOR preserves its one-shot startup WAIT behavior.
        self.assertFalse(notice("KOR", {
            "evaluated": True, "status": "PARTIAL", "direction": "NEUTRAL",
            "score": -23.64, "confidence": 45.0,
        }, now_kst=fixed_now))
        kor_first = {
            "evaluated": True, "status": "READY", "direction": "BEARISH",
            "score": -42.76, "confidence": 90.0, "data_key": "kor-bar-1",
        }
        self.assertFalse(notice("KOR", kor_first, now_kst=fixed_now))
        self.assertEqual(len(messages), 1)
        self.assertEqual(pending, {"USA"})
        self.assertEqual(sheet_rows, [])

        # The initial USA WAIT notice must not consume the startup latch.
        self.assertTrue(notice("USA", None, now_kst=fixed_now))
        self.assertIn("현재 방향: WAIT", messages[1])
        self.assertNotIn("BEARISH", messages[1])
        self.assertEqual(pending, {"USA"})

        # USA's current direction must come from Vertex Detection V1. The
        # reference-model confidence and the 5m persistence counter do not
        # suppress the structure direction; entry checks remain independent.
        usa_first = {
            "evaluated": True, "duplicate_bar": False, "status": "READY",
            "direction": "BULLISH", "direction_source": "VERTEX_DETECTION_V1",
            "composite_reference": {"score": 29.98, "confidence": 45.0},
            "usa_direction_confirmation_count": 1,
            "usa_direction_confirmed": False,
            "data_key": "usa-soxx-structure-1",
        }
        self.assertTrue(notice("USA", usa_first, now_kst=fixed_now))
        self.assertEqual(len(messages), 3)
        self.assertIn("[USA] [DIRECTION] [DECISION ENGINE] [STARTUP DIRECTION]", messages[2])
        self.assertIn("BULLISH (상승)", messages[2])
        self.assertIn("6개 ETF 참고 점수: +29.98/100", messages[2])
        self.assertIn("판정: READY", messages[2])
        self.assertIn("6개 ETF 참고 합의도: 45%", messages[2])
        self.assertIn("Vertex Detection V1", messages[2])
        self.assertIn("역피봇 고점", messages[2])
        self.assertNotIn("판정 품질 미충족", messages[2])
        self.assertNotIn("KOR", messages[2])
        self.assertEqual(pending, set())
        self.assertEqual(sheet_rows, [])  # Startup direction notices never enter worksheets.
        self.assertEqual(persisted["notifications"], {"KOR": {}, "USA": {}})
        # Each market sends its wait and actual direction at most once per process.
        self.assertFalse(notice("USA", usa_first, now_kst=fixed_now))
        self.assertFalse(notice("KOR", kor_first, now_kst=fixed_now))
        self.assertEqual(len(messages), 3)
        self.assertEqual(sheet_rows, [])  # No startup direction rows at all.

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
                    "last_confirmed_direction_source": "VERTEX_DETECTION_V1",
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
        self.assertIn("BEARISH (하락)", messages[0])
        self.assertIn("저장된 마지막 확정 방향", messages[0])
        self.assertIn("2026-12-09 15:16:00+09:00", messages[0])
        self.assertIn("-42.76/100", messages[0])
        self.assertEqual(sheet_rows, [])  # KOR startup notices are also excluded.
        self.assertEqual(pending, {"USA"})

        # USA must not present a saved BEARISH snapshot as the current direction.
        self.assertTrue(notice("USA", None, now_kst=fixed_now))
        self.assertIn("재시작 후 방향 확인 대기", messages[1])
        self.assertNotIn("BEARISH", messages[1])
        self.assertNotIn("저장된 마지막 확정 방향", messages[1])
        self.assertEqual(pending, {"USA"})
        self.assertEqual(sheet_rows, [])

        # A live Vertex BULLISH direction overrides the persisted BEARISH snapshot,
        # even while reference consensus is weak and 5m persistence is 1/2.
        live_bullish = {
            "evaluated": True,
            "duplicate_bar": False,
            "status": "READY",
            "direction": "BULLISH",
            "direction_source": "VERTEX_DETECTION_V1",
            "composite_reference": {"score": -13.95, "confidence": 45.0},
            "usa_direction_confirmation_count": 1,
            "usa_direction_confirmed": False,
            "data_key": "soxx-live-bullish-1",
        }
        self.assertTrue(notice("USA", live_bullish, now_kst=fixed_now))
        self.assertIn("BULLISH (상승)", messages[2])
        self.assertIn("현재 방향: BULLISH (상승)", messages[2])
        self.assertNotIn("BEARISH", messages[2])
        self.assertNotIn("저장된 마지막 확정 방향", messages[2])
        self.assertIn("6개 ETF 참고 점수: -13.95/100", messages[2])
        self.assertEqual(sheet_rows, [])  # Live USA startup direction is Telegram-only.
        self.assertEqual(pending, set())
        self.assertFalse(notice("USA", live_bullish, now_kst=fixed_now))
        self.assertEqual(len(messages), 3)
        self.assertEqual(sheet_rows, [])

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
            "direction_source": "VERTEX_DETECTION_V1",
            "bar_key": "soxx-20261209-2005",
            "usa_timing_5m_bucket": 400,
            "composite_reference": {"score": -9.43, "confidence": 77.0},
        }

        self.assertFalse(record("USA", result, now_kst=fixed_now))
        self.assertEqual(result["usa_direction_confirmation_count"], 1)
        result["usa_timing_5m_bucket"] = 401
        self.assertTrue(record("USA", result, now_kst=fixed_now))
        saved = persisted["markets"]["USA"]
        self.assertEqual(saved["last_confirmed_direction"], "BEARISH")
        self.assertEqual(saved["last_confirmed_score"], -9.43)
        self.assertEqual(saved["last_confirmed_direction_source"], "VERTEX_DETECTION_V1")
        self.assertEqual(saved["last_confirmed_at"], "2026-12-09T20:06:00+09:00")
        self.assertEqual(saved["last_confirmed_sample_count"], 2)
        self.assertEqual(saved["last_confirmed_sample_bucket"], 401)

        rolled = installed["_market_regime_market_state"]("USA", "20261209")
        self.assertEqual(rolled["last_direction"], "WAIT")
        self.assertEqual(rolled["last_confirmed_direction"], "BEARISH")
        self.assertEqual(rolled["last_confirmed_score"], -9.43)
        self.assertEqual(rolled["last_confirmed_direction_source"], "VERTEX_DETECTION_V1")
        self.assertEqual(rolled["last_confirmed_sample_count"], 2)
        self.assertEqual(rolled["last_confirmed_sample_bucket"], 401)

    def test_startup_direction_is_attempted_before_duplicate_usa_status_return(self):
        fixed_now = datetime(
            2026, 12, 9, 20, 7, 0, tzinfo=timezone(timedelta(hours=9))
        )
        startup_calls = []
        persisted = {
            "state_load_error": False,
            "markets": {"USA": {}},
            "notifications": {"USA": {"usa_vertex_status_key": "same-structure-key"}},
        }
        namespace = {
            "__builtins__": __builtins__,
            "LIVE_CONFIG": {"_STARTUP_DIRECTION_NOTICE_PENDING": {"USA"}},
            "_as_kst_datetime": lambda value=None: value or fixed_now,
            "_market_regime_state_load": lambda: persisted,
            "_market_regime_state_save": lambda: True,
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
            "direction_source": "VERTEX_DETECTION_V1",
            "composite_reference": {"score": 12.5, "confidence": 82.0},
            "vertex_detection": {
                "source_key": "same-structure-key",
                "session": "DAY",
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
        path = Path(__file__).resolve().parents[1] / "server.py"
        source = path.read_text(encoding="utf-8")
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
