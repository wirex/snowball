import unittest

from trade_signal_contract import (
    dispatch_trade_event,
    format_trade_event,
    is_strategy_signal,
    make_strategy_signal,
    make_trade_event,
)


STRATEGY_ID = "SOXX_HH_HL_LH_LL_V1"


class TradeSignalContractTests(unittest.TestCase):
    def make_signal(self):
        return make_strategy_signal(
            market="USA",
            strategy_id=STRATEGY_ID,
            source_key="SOXX:1800000000",
            status="READY",
            entry={
                "direction": "BULLISH",
                "ticker": "SOXL",
                "signal_key": "BULLISH:HH_HL:1800000000",
                "reason_code": "SOXX_HH_BREAK",
                "reason": "SOXX HH/HL 상향 BOS 확인",
            },
            exit_by_direction={
                "BULLISH": {
                    "triggered": False,
                    "reason_code": "",
                    "reason": "",
                },
                "BEARISH": {
                    "triggered": True,
                    "reason_code": "SOXX_LH_BREAK",
                    "reason": "SOXX LH 저항선 회복",
                },
            },
            evidence={
                "summary": "SOXX HH_HL (VIXY diagnostic only)",
                "observations": [
                    {
                        "symbol": "SOXX",
                        "structure": "HH_HL",
                        "price": 105.2,
                        "currency": "$",
                        "levels": {"HH": 105.0, "HL": 101.0},
                    },
                    {
                        "symbol": "VIXY",
                        "structure": "LH_LL",
                        "price": 25.5,
                        "currency": "$",
                        "levels": {"LH": 29.0, "LL": 25.0},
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
        )
        message = format_trade_event(event, app_version="12.09.19")
        self.assertIn("[USA] [매매] BUY SOXL", message)
        self.assertTrue(message.endswith("• SnowBall 버전: 12.09.19"))
        self.assertIn(f"• 알고리즘: {STRATEGY_ID}", message)
        self.assertIn("🟢 [USA] [매매] BUY SOXL", message)
        self.assertIn("• SOXX 순방향 신호: 🟢 매수 (BULLISH)", message)
        self.assertNotIn("기초시장 방향", message)
        self.assertNotIn("종목 방향", message)
        self.assertIn("SOXX: HH_HL", message)
        self.assertIn("VIXY: LH_LL", message)
        self.assertIn("서로 다른 완료 1분 표본 2개", message)

    def test_same_confirmed_event_is_sent_to_telegram_and_sheet(self):
        signal = self.make_signal()
        event = make_trade_event(
            signal,
            action="SELL",
            ticker="SOXS",
            direction="BEARISH",
            held_direction="BEARISH",
            next_direction="BULLISH",
            reason_code="SOXX_LH_BREAK",
            reason="SOXX LH 저항선을 2개 연속 완료 1분봉 종가로 돌파",
            signal_key="EXIT:SOXX:1800000000",
            confirmation="SOXX LH 상단을 서로 다른 완료 1분봉 종가 2회 연속 돌파 확인",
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
            app_version="12.09.19",
        )
        self.assertTrue(result["telegram_sent"])
        self.assertTrue(result["sheet_written"])
        self.assertEqual(telegram_rows[0][0], sheet_rows[0][1])
        self.assertEqual(telegram_rows[0][0], result["message"])
        self.assertEqual(sheet_rows[0][0], "P")
        self.assertEqual(sheet_rows[0][2]["dedup_sec"], 0)
        self.assertEqual(sheet_rows[0][2]["trend_direction"], "BEARISH")
        self.assertIn(f"• 알고리즘: {STRATEGY_ID}", result["message"])
        self.assertIn("🔴 [USA] [매매] SELL SOXS", result["message"])
        self.assertIn("• SOXX 순방향 신호: 🟢 매수 (BULLISH)", result["message"])
        self.assertNotIn("기초시장 방향", result["message"])
        self.assertNotIn("종목 방향", result["message"])
        self.assertNotIn("다음 진입 후보", result["message"])
        self.assertIn("2회 연속 돌파 확인", result["message"])
        self.assertTrue(result["message"].endswith("• SnowBall 버전: 12.09.19"))
        self.assertTrue(telegram_rows[0][0].endswith("• SnowBall 버전: 12.09.19"))
        self.assertTrue(sheet_rows[0][1].endswith("• SnowBall 버전: 12.09.19"))


    def test_inverse_ticker_orders_are_always_described_in_soxx_direction(self):
        signal = self.make_signal()
        cases = (
            ("BUY", "SOXS", "BEARISH", "🔴 매도 (BEARISH)"),
            ("SELL", "SOXL", "BULLISH", "🔴 매도 (BEARISH)"),
        )
        for action, ticker, direction, expected in cases:
            with self.subTest(action=action, ticker=ticker):
                event = make_trade_event(
                    signal,
                    action=action,
                    ticker=ticker,
                    direction=direction,
                    reason_code="TEST_MAPPING",
                )
                message = format_trade_event(event)
                self.assertIn(f"• SOXX 순방향 신호: {expected}", message)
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

    def test_dispatch_omits_version_only_when_caller_does_not_supply_it(self):
        signal = self.make_signal()
        event = make_trade_event(
            signal,
            action="BUY",
            ticker="SOXL",
            direction="BULLISH",
        )
        message = format_trade_event(event)
        self.assertNotIn("SnowBall 버전:", message)

    def test_runtime_passes_the_source_version_into_both_trade_signal_paths(self):
        from pathlib import Path

        runtime = (Path(__file__).resolve().parents[1] / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertEqual(runtime.count('app_version=globals().get("VERSION")'), 2)


if __name__ == "__main__":
    unittest.main()
