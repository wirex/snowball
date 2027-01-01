import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from telegram_direction_light import (
    format_direction_labels,
    normalize_telegram_direction,
    infer_telegram_market,
    normalize_telegram_market_title,
    move_telegram_title_lights_to_front,
    prepend_telegram_direction_light,
    resolve_telegram_final_direction,
)


class TelegramDirectionLightTests(unittest.TestCase):
    def test_startup_restart_checkmark_stays_before_market_tag(self):
        message = "✅ [USA] [SYSTEM RESTART] [STARTUP DIRECTION] 재시작 완료"
        normalized = normalize_telegram_market_title(message)
        moved = move_telegram_title_lights_to_front(normalized)
        self.assertIn("✅ [USA] [SYSTEM RESTART] [STARTUP DIRECTION]", moved)
        self.assertNotIn("[USA] ✅ [SYSTEM RESTART]", moved)

    def test_current_bearish_light_precedes_bullish_candidate_message(self):
        message = (
            "🟢 [USA EMA5/EMA20 골든크로스 감지 — 상승 검증 중]\n"
            "• 감지 시각: 2026-11-09 15:48:01 KST\n"
            "..."
        )
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertTrue(result.startswith("🟠 🟢 [USA EMA5/EMA20 골든크로스"))

    def test_expired_candidate_uses_yellow_second_light(self):
        message = "⚪ [USA 상승 후보 만료]"
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertEqual(result, "🟠 🟡 [USA 상승 후보 만료]")

    def test_invalidated_candidate_uses_yellow_second_light(self):
        message = "🔴 [USA 상승 후보 무효화]"
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertEqual(result, "🟠 🟡 [USA 상승 후보 무효화]")

    def test_terminal_candidate_normalizes_old_second_light_to_yellow(self):
        message = "🟢 🔴 [USA 하락 후보 취소]"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BEARISH"),
            "🟠 🟡 [USA 하락 후보 취소]",
        )

    def test_candidate_first_light_tracks_current_market_direction(self):
        message = "🔴 🟢 [USA 상승 후보 강화]"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BULLISH"),
            "🔵 🟢 [USA 상승 후보 강화]",
        )

    def test_candidate_header_prefix_is_idempotent(self):
        message = "🟠 🔴 [USA 하락 후보 강화]"
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertEqual(result, message)

    def test_choch_observation_uses_yellow_second_light(self):
        message = "🟡 📌 [CHoCH 구조 관찰] USA"
        result = prepend_telegram_direction_light(message, "BEARISH")
        expected = "🟠 🟡 📌 [CHoCH 구조 관찰] USA"
        self.assertEqual(result, expected)
        self.assertEqual(
            prepend_telegram_direction_light(expected, "BULLISH"),
            "🔵 🟡 📌 [CHoCH 구조 관찰] USA",
        )

    def test_rapid_move_guard_down_uses_red_second_light(self):
        message = "🔴 [RAPID MOVE GUARD] USA"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BULLISH"),
            "🔵 🔴 [RAPID MOVE GUARD] USA",
        )

    def test_rapid_move_guard_up_uses_green_second_light(self):
        message = "🟢 [RAPID MOVE GUARD] USA"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BEARISH"),
            "🟠 🟢 [RAPID MOVE GUARD] USA",
        )

    def test_rapid_move_guard_keeps_two_lights_when_directions_match(self):
        message = "🟢 [RAPID MOVE GUARD] USA"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BULLISH"),
            "🔵 🟢 [RAPID MOVE GUARD] USA",
        )

    def test_rapid_move_guard_recovery_is_idempotent_with_three_markers(self):
        message = "🟠 🟡 ✅ [RAPID MOVE GUARD] USA 정상화"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BEARISH"),
            message,
        )
        self.assertEqual(
            prepend_telegram_direction_light(message, "BULLISH"),
            "🔵 🟡 ✅ [RAPID MOVE GUARD] USA 정상화",
        )

    def test_rapid_move_guard_recovery_uses_market_then_yellow(self):
        message = "✅ [RAPID MOVE GUARD] USA 정상화"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BEARISH"),
            "🟠 🟡 ✅ [RAPID MOVE GUARD] USA 정상화",
        )
        self.assertEqual(
            prepend_telegram_direction_light("🟠 🟡 ✅ [RAPID MOVE GUARD] USA 정상화", "BULLISH"),
            "🔵 🟡 ✅ [RAPID MOVE GUARD] USA 정상화",
        )

    def test_session_active_header_puts_direction_light_before_blue_marker(self):
        message = "⚪ 🔵 [USA] [SESSION] ACTIVE — USA PREMARKET"
        self.assertEqual(
            prepend_telegram_direction_light(message, "BEARISH"),
            "🟠 [USA] 🔵 [SESSION] ACTIVE — USA PREMARKET",
        )

    def test_session_start_and_end_headers_use_fixed_blue_light(self):
        message = (
            "🔵 [USA] [SESSION] END — USA REGULAR 종료\n"
            "🔴 ⚪ [USA] [SESSION] START — USA AFTER 시작"
        )
        expected = (
            "🔵 [USA] 🔵 [SESSION] END — USA REGULAR 종료\n"
            "🔵 [USA] 🔵 [SESSION] START — USA AFTER 시작"
        )
        self.assertEqual(prepend_telegram_direction_light(message, "BULLISH"), expected)

    def test_session_end_title_is_bold_and_preserves_blue_after_market(self):
        message = (
            "🔵[USA] [SESSION] END — USA AFTER 애프터마켓 종료\n"
            "• 세션 시간: NY 16:00~18:00"
        )
        expected = (
            "<b>🔵 [USA] [SESSION] END — USA AFTER 애프터마켓 종료</b>\n"
            "• 세션 시간: NY 16:00~18:00"
        )
        self.assertEqual(normalize_telegram_market_title(message), expected)

    def test_decision_engine_status_uses_signal_market_category_engine_order(self):
        message = "🟢 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: BULLISH"
        expected = "<b>[USA] 🟢 [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: BULLISH</b>"
        self.assertEqual(normalize_telegram_market_title(message), expected)
        self.assertEqual(
            move_telegram_title_lights_to_front(expected),
            "<b>🟢 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: BULLISH</b>",
        )

    def test_decision_engine_runtime_authors_market_before_category(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn(
            'f"{direction_light} [{mode}] [DIRECTION] [{algorithm}]',
            runtime,
        )

    def test_usa_regular_statistics_first_light_tracks_market_or_blue_fallback(self):
        message = "📊 [USA 정규장 통계] 거래일 2026-11-17"
        expected = {
            "BULLISH": "🔵 📊",
            "BEARISH": "🟠 📊",
            "NEUTRAL": "🟡 📊",
            "UNKNOWN": "🔵 📊",
        }
        for direction, prefix in expected.items():
            with self.subTest(direction=direction):
                self.assertTrue(
                    prepend_telegram_direction_light(message, direction).startswith(
                        f"{prefix} [USA 정규장 통계]"
                    )
                )

    def test_daily_report_headings_use_market_direction_in_combined_message(self):
        message = (
            "📊 [당일 누적 실현수익률] USA | 거래일 2026-11-17\n"
            "📊 [당일 가상매매 집계] USA | 거래일 2026-11-17"
        )
        expected = (
            "🟠 📊 [당일 누적 실현수익률] USA | 거래일 2026-11-17\n"
            "🟠 📊 [당일 가상매매 집계] USA | 거래일 2026-11-17"
        )
        self.assertEqual(prepend_telegram_direction_light(message, "BEARISH"), expected)

    def test_operational_headers_use_blue_only_when_direction_is_unknown(self):
        self.assertEqual(
            prepend_telegram_direction_light(
                "🔴 ⚪ [USA] [SESSION] START — USA REGULAR 시작",
                "UNKNOWN",
            ),
            "🔵 [USA] [SESSION] START — USA REGULAR 시작",
        )
        self.assertEqual(
            prepend_telegram_direction_light(
                "🟠 📊 [USA 정규장 통계] 거래일 2026-11-17",
                "PENDING",
            ),
            "🔵 📊 [USA 정규장 통계] 거래일 2026-11-17",
        )

    def test_trade_alert_uses_second_light_for_transition_direction(self):
        title = "🔴 [매매] USA — 🔴 [BEARISH]"
        self.assertEqual(
            prepend_telegram_direction_light(title, "BEARISH"),
            "🔴 🔴 [매매] USA — 🔴 [BEARISH]",
        )
        self.assertEqual(
            prepend_telegram_direction_light(title, "BULLISH"),
            "🟢 🔴 [매매] USA — 🔴 [BEARISH]",
        )

    def test_message_specific_leading_light_is_preserved(self):
        message = "🔵 🟢 [USA EMA CROSS] bullish candidate"
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertTrue(result.startswith("🟠 🟢 [USA EMA CROSS]"))

    def test_matching_leading_light_is_not_duplicated(self):
        message = "🟠 [USA FINAL DIRECTION] BEARISH"
        result = prepend_telegram_direction_light(message, "BEARISH")
        self.assertEqual(result, message)

    def test_non_trade_status_uses_nearby_direction_colors_but_trade_signals_keep_strong_colors(self):
        self.assertEqual(
            prepend_telegram_direction_light("[USA FINAL DIRECTION] BULLISH", "BULLISH"),
            "🔵 [USA FINAL DIRECTION] BULLISH",
        )
        self.assertEqual(
            prepend_telegram_direction_light("[USA FINAL DIRECTION] BEARISH", "BEARISH"),
            "🟠 [USA FINAL DIRECTION] BEARISH",
        )
        self.assertEqual(
            prepend_telegram_direction_light("[USA] [SOXL SIGNAL] BULLISH", "BULLISH"),
            "🟢 [USA] [SOXL SIGNAL] BULLISH",
        )

    def test_usa_vertex_str_and_rapid_trade_signal_headers_keep_strong_lights(self):
        for strategy_title in (
            "VERTEX DETECTION SIGNAL",
            "STR V1.1 SIGNAL",
            "RAPID MOVE SIGNAL",
        ):
            with self.subTest(strategy_title=strategy_title):
                message = f"🔵 [USA] [{strategy_title}] BEARISH"
                result = prepend_telegram_direction_light(message, "BEARISH")
                self.assertTrue(result.startswith("🔴 "))
                self.assertIn(f"[{strategy_title}]", result)

    def test_unknown_direction_uses_white_light(self):
        self.assertTrue(
            prepend_telegram_direction_light("[SYSTEM] ready", "PENDING").startswith(
                "⚪ [SYSTEM]"
            )
        )


    def test_market_embedded_in_bracket_moves_to_first_tag_and_bolds_title(self):
        self.assertEqual(
            normalize_telegram_market_title(
                "🟢 🔴 [USA 조기 반전 관찰] 단기 하락 감지\n• 본문은 그대로"
            ),
            "<b>[USA] 🟢 🔴 [조기 반전 관찰] 단기 하락 감지</b>\n• 본문은 그대로",
        )

    def test_market_after_alert_category_moves_before_category(self):
        self.assertEqual(
            normalize_telegram_market_title("🟢 [FLOW WATCH] USA — SOXL"),
            "<b>[USA] 🟢 [FLOW WATCH] — SOXL</b>",
        )
        self.assertEqual(
            normalize_telegram_market_title("📌 [매매] KOR — REGULAR"),
            "<b>[KOR] 📌 [매매] — REGULAR</b>",
        )

    def test_market_before_category_is_normalized_without_duplication(self):
        self.assertEqual(
            normalize_telegram_market_title("🚀 USA [EARLY REVERSAL WATCH] 단기 하락"),
            "<b>[USA] 🚀 [EARLY REVERSAL WATCH] 단기 하락</b>",
        )

    def test_plain_market_first_heading_is_normalized(self):
        self.assertEqual(
            normalize_telegram_market_title("🚨 USA market open — monitoring only"),
            "<b>[USA] 🚨 market open — monitoring only</b>",
        )

    def test_existing_market_first_title_is_kept_and_bolded(self):
        self.assertEqual(
            normalize_telegram_market_title("🔴 ⚪ [USA] [SESSION] START — regular"),
            "<b>🔴 [USA] 🔵 [SESSION] START — regular</b>",
        )

    def test_kor_vwap_title_reorders_market_and_keeps_instrument_text(self):
        self.assertEqual(
            normalize_telegram_market_title(
                '📌 [KOR VWAP 매수 신호] <b>KODEX 200(069500)</b> MORNING_LONG'
            ),
            "<b>[KOR] 📌 [VWAP 매수 신호] KODEX 200(069500) MORNING_LONG</b>",
        )

    def test_every_explicit_market_heading_in_combined_message_is_normalized(self):
        message = (
            "📊 [당일 누적 실현수익률] USA | 거래일 2026-11-27\n"
            "📊 [당일 가상매매 집계] KOR | 거래일 2026-11-27\n"
            "• 설명: USA/KOR 본문 문장은 변경하지 않습니다."
        )
        expected = (
            "<b>[USA] 📊 [당일 누적 실현수익률] | 거래일 2026-11-27</b>\n"
            "<b>[KOR] 📊 [당일 가상매매 집계] | 거래일 2026-11-27</b>\n"
            "• 설명: USA/KOR 본문 문장은 변경하지 않습니다."
        )
        self.assertEqual(normalize_telegram_market_title(message), expected)

    def test_usa_trade_title_keeps_market_tag_before_trade_label(self):
        title = "🟢 📌 [USA] [매매] ⚡ 5분 매우 강한 상승 추세 (+15.96°) | DAY"
        self.assertEqual(
            normalize_telegram_market_title(title),
            "<b>[USA] 🟢 📌 [매매] ⚡ 5분 매우 강한 상승 추세 (+15.96°) | DAY</b>",
        )

    def test_usa_trade_range_guard_heading_is_market_first(self):
        title = "🚨 [USA RANGE GUARD] SOXL 상한 초과 — 전량 매도 실행"
        self.assertEqual(
            normalize_telegram_market_title(title),
            "<b>[USA] 🚨 [RANGE GUARD] SOXL 상한 초과 — 전량 매도 실행</b>",
        )

    def test_reversal_watch_suffix_moves_market_tag_before_lights(self):
        message = (
            "🟢 ⚠️ [REVERSAL WATCH — USA]\n"
            "• 5분 주 추세: 🟢 BULLISH (각도 +8.85°)"
        )
        self.assertEqual(
            normalize_telegram_market_title(message),
            "<b>[USA] 🟢 ⚠️ [REVERSAL WATCH]</b>\n"
            "• 5분 주 추세: 🟢 BULLISH (각도 +8.85°)",
        )

    def test_standalone_market_line_moves_to_title_and_is_removed(self):
        message = (
            "🟢 📌 [매매] ⚡ 5분 매우 강한 상승 추세 (+15.96°) — 🟢 [BULLISH]\n"
            "USA\n"
            "DAY\n"
            "• 시각: 2026-11-27 12:22:01 KST"
        )
        self.assertEqual(
            normalize_telegram_market_title(message),
            "<b>[USA] 🟢 📌 [매매] ⚡ 5분 매우 강한 상승 추세 (+15.96°) — 🟢 [BULLISH]</b>\n"
            "DAY\n"
            "• 시각: 2026-11-27 12:22:01 KST",
        )

    def test_session_title_orders_direction_market_event_and_category(self):
        message = "🟢 🔵[USA] [SESSION] ACTIVE — USA GAP 거래 공백"
        expected = "<b>🟢 [USA] 🔵 [SESSION] ACTIVE — USA GAP 거래 공백</b>"
        normalized = normalize_telegram_market_title(message)
        self.assertEqual(normalized, expected)
        self.assertEqual(move_telegram_title_lights_to_front(normalized), expected)

    def test_title_lights_move_before_market_and_category(self):
        self.assertEqual(
            move_telegram_title_lights_to_front("<b>[USA] 🔴 ⚠️ [ALERT] — 🔴 event detail</b>"),
            "<b>🔴 [USA] ⚠️ [ALERT] — 🔴 event detail</b>",
        )
        self.assertEqual(
            move_telegram_title_lights_to_front("<b>[USA] 🟢 🔴 [REVERSAL WATCH]</b>"),
            "<b>🟢 [USA] 🔴 [REVERSAL WATCH]</b>",
        )
        self.assertEqual(
            move_telegram_title_lights_to_front("[SYSTEM] 🟡 status"),
            "🟡 [SYSTEM] status",
        )

    def test_title_without_a_traffic_light_is_unchanged(self):
        message = "[SYSTEM] ready — monitoring"
        self.assertEqual(move_telegram_title_lights_to_front(message), message)

    def test_combined_market_title_lines_are_all_reordered_and_body_is_preserved(self):
        message = (
            "<b>[USA] 🟢 📊 [USA 정규장 통계]</b>\n"
            "<b>[KOR] 🔴 📊 [당일 가상매매 집계]</b>\n"
            "• body stays as is"
        )
        expected = (
            "<b>🟢 [USA] 📊 [USA 정규장 통계]</b>\n"
            "<b>🔴 [KOR] 📊 [당일 가상매매 집계]</b>\n"
            "• body stays as is"
        )
        self.assertEqual(move_telegram_title_lights_to_front(message), expected)

    def test_market_title_normalization_is_idempotent(self):
        message = "🟢 🔴 [USA 조기 반전 관찰] 단기 하락 감지"
        normalized = normalize_telegram_market_title(message)
        self.assertEqual(normalize_telegram_market_title(normalized), normalized)

    def test_non_market_command_title_is_not_mislabeled_or_bolded(self):
        message = "ℹ️ [COMMAND] /status 실행 결과"
        self.assertEqual(normalize_telegram_market_title(message), message)

    def test_direction_labels_get_correct_lights(self):
        message = "BULLISH → BEARISH → NEUTRAL → WAIT"
        self.assertEqual(
            format_direction_labels(message),
            "🟢 BULLISH → 🔴 BEARISH → 🟡 NEUTRAL → 🟡WAIT",
        )

    def test_explicit_blue_wait_light_is_preserved(self):
        message = (
            "🔵 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: 🔵WAIT"
        )
        self.assertEqual(
            format_direction_labels(message),
            "🔵 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: 🔵WAIT",
        )

    def test_wrong_existing_direction_lights_are_repaired(self):
        message = "🔴 BULLISH / 🟢 BEARISH / 🔴 NEUTRAL / 🔴 WAIT"
        self.assertEqual(
            format_direction_labels(message),
            "🟢 BULLISH / 🔴 BEARISH / 🟡 NEUTRAL / 🟡WAIT",
        )

    def test_wait_display_is_idempotent_and_does_not_rewrite_compound_tokens(self):
        message = "status=🟡WAIT | reason=DATA_WAIT | state=WAITING | previous=NO_WAIT"
        formatted = format_direction_labels(message)
        self.assertEqual(
            formatted,
            "status=🟡WAIT | reason=DATA_WAIT | state=WAITING | previous=NO_WAIT",
        )
        self.assertEqual(format_direction_labels(formatted), formatted)

    def test_wait_is_a_known_telegram_direction_and_uses_yellow(self):
        self.assertEqual(normalize_telegram_direction("WAIT"), "WAIT")
        result = prepend_telegram_direction_light(
            "[USA] [MARKET REGIME ABCD] 최종 매매신호: WAIT", "WAIT"
        )
        self.assertTrue(result.startswith("🟡 "))
        self.assertIn("🟡WAIT", format_direction_labels(result))

    def test_active_market_ema_direction_is_authoritative(self):
        self.assertEqual(
            resolve_telegram_final_direction(
                market="USA",
                current_mode="USA",
                final_direction="BULLISH",
                usa_last_direction="BEARISH",
            ),
            "BULLISH",
        )

    def test_other_market_uses_its_own_ema_direction(self):
        self.assertEqual(
            resolve_telegram_final_direction(
                market="USA",
                current_mode="KOR",
                final_direction="BULLISH",
                usa_last_direction="BEARISH",
            ),
            "BEARISH",
        )

    def test_market_direction_does_not_borrow_another_market_state(self):
        self.assertEqual(
            resolve_telegram_final_direction(
                market="KOR",
                current_mode="USA",
                final_direction="BULLISH",
                usa_last_direction="BEARISH",
            ),
            "UNKNOWN",
        )

    def test_market_is_inferred_from_header_before_active_mode(self):
        self.assertEqual(
            infer_telegram_market("[USA FINAL DIRECTION] 🔴BEARISH", "KOR"),
            "USA",
        )
        self.assertEqual(infer_telegram_market("[SYSTEM] ready", "KOR"), "KOR")
        self.assertEqual(infer_telegram_market("🚨 [RAPID MOVE GUARD] USA", "KOR"), "USA")
        self.assertEqual(
            infer_telegram_market("🟢 📌 [매매] ...\nUSA\nDAY", "KOR"),
            "USA",
        )


if __name__ == "__main__":
    unittest.main()
