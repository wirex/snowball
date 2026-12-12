import unittest

from trade_signal_contract import (
    dispatch_trade_event,
    format_trade_event,
    is_strategy_signal,
    make_strategy_signal,
    make_trade_event,
)


STRATEGY_ID = "VERTEX_DETECTION_V3"


class TradeSignalContractTests(unittest.TestCase):
    def make_signal(self):
        return make_strategy_signal(
            market="USA",
            strategy_id=STRATEGY_ID,
            source_key="SOXL:1m:1800000000",
            status="READY",
            entry={
                "direction": "BULLISH",
                "ticker": "SOXL",
                "signal_key": "BULLISH:INVERSE_HIGH:1800000000",
                "reason_code": "VERTEX_BULLISH_HIGHER_INVERSE_PIVOT",
                "reason": "SOXL higher inverse-pivot high 상향 BOS 확인",
            },
            exit_by_direction={
                "BULLISH": {
                    "triggered": False,
                    "reason_code": "",
                    "reason": "",
                },
                "BEARISH": {
                    "triggered": True,
                    "signal_direction": "BULLISH",
                    "signal_key": "BULLISH:INVERSE_HIGH:1800000000:105.20000000",
                    "reason_code": "VERTEX_DIRECTION_REVERSAL",
                    "reason": "SOXL higher inverse-pivot high 상승 구조 전환",
                },
            },
            evidence={
                "summary": "SOXL HIGHER_INVERSE_PIVOT",
                "observations": [
                    {
                        "symbol": "SOXL",
                        "structure": "HIGHER_INVERSE_PIVOT",
                        "price": 105.2,
                        "currency": "$",
                        "levels": {"HH": 105.0, "HL": 101.0},
                    },
                ],
            },
        )

    def test_strategy_signal_has_a_stable_valid_schema(self):
        signal = self.make_signal()
        self.assertTrue(is_strategy_signal(signal))
        self.assertEqual(signal["schema_version"], 1)
        self.assertEqual(signal["market"], "USA")
        self.assertEqual(signal["strategy_id"], STRATEGY_ID)
        self.assertEqual(signal["entry"]["ticker"], "SOXL")
        self.assertTrue(signal["exit_by_direction"]["BEARISH"]["triggered"])
        self.assertEqual(signal["exit_by_direction"]["BEARISH"]["signal_direction"], "BULLISH")
        self.assertTrue(signal["exit_by_direction"]["BEARISH"]["signal_key"].startswith("BULLISH:INVERSE_HIGH:"))

    def test_invalid_market_strategy_or_direction_is_rejected(self):
        with self.assertRaises(ValueError):
            make_strategy_signal(market="US", strategy_id=STRATEGY_ID)
        with self.assertRaises(ValueError):
            make_strategy_signal(market="USA", strategy_id="bad id")
        with self.assertRaises(ValueError):
            make_strategy_signal(
                market="USA",
                strategy_id=STRATEGY_ID,
                status="READY",
                entry={"direction": "SIDEWAYS", "ticker": "SOXL"},
            )
        with self.assertRaises(ValueError):
            make_strategy_signal(
                market="USA",
                strategy_id=STRATEGY_ID,
                exit_by_direction={
                    "BEARISH": {"signal_direction": "NEUTRAL"}
                },
            )

    def test_trade_event_formatter_carries_strategy_and_entry_evidence(self):
        signal = self.make_signal()
        event = make_trade_event(
            signal,
            action="BUY",
            ticker="SOXL",
            direction="BULLISH",
            reason_code=signal["entry"]["reason_code"],
            reason=signal["entry"]["reason"],
            signal_key=signal["entry"]["signal_key"],
            confirmation="서로 다른 완료 1분 표본 2개",
            reference_quote={
                "symbol": "SOXL",
                "price": 45.67,
                "day_change_pct": 1.23,
                "quote_age_sec": 0.2,
            },
        )
        message = format_trade_event(event)
        self.assertIn("[USA] [VERTEX DETECTION SIGNAL] BULLISH", message)
        self.assertIn("SOXL 구조: HIGHER_INVERSE_PIVOT", message)
        self.assertIn("SOXL Vertex Detection 방향:", message)
        self.assertIn("SOXL 현재가: $45.67 | 전일 대비 +1.23%", message)
        self.assertNotIn("SOXX 현재가:", message)
        self.assertIn("주문 종목:", message)
        self.assertIn(f"• 알고리즘: {STRATEGY_ID}", message)
        self.assertIn("🟢 [USA] [VERTEX DETECTION SIGNAL] BULLISH", message)
        self.assertIn("• SOXL Vertex Detection 방향: 🟢 매수 방향 (BULLISH)", message)
        self.assertNotIn("기초시장 방향", message)
        self.assertNotIn("종목 방향", message)
        self.assertIn("SOXL 구조: HIGHER_INVERSE_PIVOT", message)
        self.assertNotIn("SOXL 구조: HIGHER_INVERSE_PIVOT | 현재가", message)
        self.assertNotIn("VIXY", message)
        self.assertIn("서로 다른 완료 1분 표본 2개", message)
        self.assertNotIn("SnowBall 버전:", message)

    def test_same_confirmed_event_is_sent_to_telegram_and_sheet(self):
        signal = self.make_signal()
        event = make_trade_event(
            signal,
            action="SELL",
            ticker="SOXS",
            direction="BULLISH",
            held_direction="BEARISH",
            next_direction="BULLISH",
            reason_code="VERTEX_DIRECTION_REVERSAL",
            reason="SOXL higher inverse-pivot high 상승 구조 전환",
            signal_key="BULLISH:INVERSE_HIGH:1800000000:105.20000000",
            confirmation="SOXL higher inverse-pivot high 상승 구조 전환 확인",
            reference_quote={
                "symbol": "SOXL",
                "price": 45.67,
                "day_change_pct": 1.23,
                "quote_age_sec": 0.2,
            },
        )
        telegram_rows = []
        sheet_rows = []

        def telegram_sender(message, **kwargs):
            telegram_rows.append((message, kwargs))
            return True

        def sheet_writer(column, message, **kwargs):
            sheet_rows.append((column, message, kwargs))
            return True

        result = dispatch_trade_event(
            event,
            telegram_sender=telegram_sender,
            sheet_writer=sheet_writer,
            sheet_column="P",
        )
        self.assertTrue(result["telegram_sent"])
        self.assertTrue(result["sheet_written"])
        self.assertEqual(telegram_rows[0][0], sheet_rows[0][1])
        self.assertEqual(telegram_rows[0][0], result["message"])
        self.assertEqual(sheet_rows[0][0], "P")
        self.assertEqual(sheet_rows[0][2]["dedup_sec"], 0)
        self.assertEqual(sheet_rows[0][2]["trend_direction"], "BULLISH")
        self.assertIn(f"• 알고리즘: {STRATEGY_ID}", result["message"])
        self.assertIn("🟢 [USA] [VERTEX DETECTION SIGNAL] BULLISH", result["message"])
        self.assertIn("• 이벤트: 보유 BEARISH 포지션 청산 — SOXS 매도 (SELL)", result["message"])
        self.assertIn("• 전환 방향: BULLISH", result["message"])
        self.assertIn("주문 종목: SOXS — 매도 (SELL)", result["message"])
        self.assertIn("SOXL 구조: HIGHER_INVERSE_PIVOT", result["message"])
        self.assertIn("SOXL 현재가: $45.67 | 전일 대비 +1.23%", result["message"])
        self.assertIn("• SOXL Vertex Detection 방향: 🟢 매수 방향 (BULLISH)", result["message"])
        self.assertNotIn("SOXX 현재가:", result["message"])
        self.assertNotIn("기초시장 방향", result["message"])
        self.assertNotIn("종목 방향", result["message"])
        self.assertNotIn("다음 진입 후보", result["message"])
        self.assertIn("SOXL higher inverse-pivot high 상승 구조 전환", result["message"])
        self.assertIn("SOXL higher inverse-pivot high", result["message"])
        self.assertNotIn("신호 ID:", result["message"])
        self.assertEqual(event["signal_key"], "BULLISH:INVERSE_HIGH:1800000000:105.20000000")
        self.assertNotIn("VIXY", result["message"])
        self.assertNotIn("SnowBall 버전:", result["message"])


    def test_inverse_ticker_orders_are_always_described_in_soxx_direction(self):
        signal = self.make_signal()
        cases = (
            ("BUY", "SOXL", "BULLISH", "🟢 [USA] [VERTEX DETECTION SIGNAL] BULLISH"),
            ("SELL", "SOXS", "BULLISH", "🟢 [USA] [VERTEX DETECTION SIGNAL] BULLISH"),
            ("BUY", "SOXS", "BEARISH", "🔴 [USA] [VERTEX DETECTION SIGNAL] BEARISH"),
            ("SELL", "SOXL", "BEARISH", "🔴 [USA] [VERTEX DETECTION SIGNAL] BEARISH"),
        )
        for action, ticker, direction, expected in cases:
            with self.subTest(action=action, ticker=ticker):
                event = make_trade_event(
                    signal,
                    action=action,
                    ticker=ticker,
                    direction=direction,
                    reason_code="TEST_MAPPING",
                    reference_quote={
                        "symbol": "SOXL",
                        "price": 45.67,
                        "day_change_pct": 1.23,
                    },
                )
                message = format_trade_event(event)
                self.assertIn(expected, message)
                self.assertIn("SOXL 구조: HIGHER_INVERSE_PIVOT", message)
                self.assertIn("SOXL Vertex Detection 방향:", message)
                self.assertIn("SOXL 현재가: $45.67 | 전일 대비 +1.23%", message)
                self.assertIn("주문 종목:", message)
                self.assertNotIn("VIXY", message)
                self.assertNotIn("종목 방향", message)
                self.assertNotIn("기초시장 방향", message)

    def test_telegram_false_result_is_reported_but_sheet_still_receives_event(self):
        signal = self.make_signal()
        event = make_trade_event(
            signal,
            action="BUY",
            ticker="SOXL",
            direction="BULLISH",
        )
        sheet_calls = []

        def telegram_not_sent(_message, **_kwargs):
            return False

        def sheet_writer(column, message, **kwargs):
            sheet_calls.append((column, message, kwargs))
            return True

        result = dispatch_trade_event(
            event,
            telegram_sender=telegram_not_sent,
            sheet_writer=sheet_writer,
            sheet_column="P",
        )
        self.assertFalse(result["telegram_sent"])
        self.assertTrue(result["sheet_written"])
        self.assertTrue(any(item == "telegram:not_sent" for item in result["errors"]))
        self.assertEqual(len(sheet_calls), 1)

    def test_telegram_failure_does_not_prevent_sheet_delivery(self):
        signal = self.make_signal()
        event = make_trade_event(
            signal,
            action="BUY",
            ticker="SOXL",
            direction="BULLISH",
        )
        sheet_calls = []

        def failing_telegram(_message, **_kwargs):
            raise RuntimeError("telegram unavailable")

        def sheet_writer(column, message, **kwargs):
            sheet_calls.append((column, message, kwargs))
            return True

        result = dispatch_trade_event(
            event,
            telegram_sender=failing_telegram,
            sheet_writer=sheet_writer,
            sheet_column="P",
        )
        self.assertFalse(result["telegram_sent"])
        self.assertTrue(result["sheet_written"])
        self.assertEqual(len(sheet_calls), 1)
        self.assertTrue(any(item.startswith("telegram:RuntimeError") for item in result["errors"]))



    def test_str_v1_1_trade_event_uses_str_title_and_direction_label(self):
        signal = make_strategy_signal(
            market="USA",
            strategy_id="STEADY_TREND_REVERSAL_V1",
            source_key="SOXL:1m:1800000060",
            status="READY",
            entry={
                "direction": "BULLISH",
                "ticker": "SOXL",
                "signal_key": "STR:BULLISH:1800000060",
                "reason_code": "PULLBACK_BREAKOUT",
                "reason": "STR V1.1 completed 5m uptrend and 1m pullback breakout",
            },
            exit_by_direction={
                "BULLISH": {"triggered": False},
                "BEARISH": {
                    "triggered": True,
                    "signal_direction": "BEARISH",
                    "signal_key": "STR:BEARISH:1800000120",
                    "reason_code": "FAILED_REBOUND",
                    "reason": "STR V1.1 rebound pivot failed",
                },
            },
            evidence={
                "summary": "STR V1.1 BULLISH",
                "observations": [{"symbol": "SOXL", "structure": "PULLBACK_BREAKOUT"}],
            },
        )
        self.assertTrue(is_strategy_signal(signal))
        event = make_trade_event(
            signal,
            action="BUY",
            ticker="SOXL",
            direction="BULLISH",
            reason_code="PULLBACK_BREAKOUT",
            reason="STR V1.1 completed 5m trend and 1m pullback breakout",
            signal_key="STR:BULLISH:1800000060",
            confirmation="완료 5분봉 상승 추세 + 완료 1분봉 눌림·돌파",
        )
        message = format_trade_event(event)
        self.assertIn("[USA] [STR V1.1 SIGNAL] BULLISH", message)
        self.assertIn("• 알고리즘: STEADY_TREND_REVERSAL_V1", message)
        self.assertIn("• SOXL STR 방향:", message)
        self.assertIn("주문 종목: SOXL", message)
        self.assertNotIn("VERTEX DETECTION", message)


    def test_rapid_move_trade_event_has_its_own_priority_label(self):
        signal = make_strategy_signal(
            market="USA",
            strategy_id="USA_RAPID_MOVE_V1",
            source_key="SOXL:1m:1800000060",
            status="READY",
            entry={
                "direction": "BEARISH",
                "ticker": "SOXS",
                "signal_key": "USA_RAPID_MOVE_V1:BEARISH:1800000060:1m",
                "reason_code": "USA_RAPID_MOVE_1M",
                "reason": "SOXL 1분 급락 -1.05% (기준 -1.00%)",
            },
            exit_by_direction={
                "BULLISH": {
                    "triggered": True,
                    "signal_direction": "BEARISH",
                    "reason_code": "USA_RAPID_MOVE_REVERSAL",
                    "reason": "급락 우선 신호로 BEARISH 전환",
                },
                "BEARISH": {"triggered": False},
            },
            evidence={
                "summary": "USA RAPID MOVE V1 WAIT → BEARISH",
                "observations": [
                    {"symbol": "SOXL", "structure": "RAPID_MOVE", "price": 31.25, "currency": "$"}
                ],
                "confirmation": "1분 급락 감지 — STR보다 먼저 방향 채택",
            },
        )
        event = make_trade_event(
            signal,
            action="BUY",
            ticker="SOXS",
            direction="BEARISH",
            reason_code="USA_RAPID_MOVE_1M",
            reason=signal["entry"]["reason"],
            signal_key=signal["entry"]["signal_key"],
            confirmation="1분 급락 우선 매수 신호",
        )
        message = format_trade_event(event)
        self.assertIn("[USA] [RAPID MOVE V1 SIGNAL] BEARISH", message)
        self.assertIn("• 알고리즘: USA_RAPID_MOVE_V1", message)
        self.assertIn("SOXL 급등락 우선 방향:", message)
        self.assertIn("주문 종목: SOXS — 매수 (BUY)", message)
        self.assertNotIn("VERTEX DETECTION", message)

if __name__ == "__main__":
    unittest.main()
