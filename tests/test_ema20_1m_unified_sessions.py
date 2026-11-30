import ast
import unittest
from pathlib import Path

from ema_primary_bos_manager import build_ema_angle_strength_title


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
README = ROOT / "README.md"
HELPER = ROOT / "ema_primary_bos_manager.py"
RUNTIME = ROOT / "runtime_loop.py"
ORDER_RUNTIME = ROOT / "order_execution_runtime.py"


def _functions(source):
    tree = ast.parse(source)
    return {
        node.name: ast.get_source_segment(source, node)
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


class SessionEMAEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.functions = _functions(cls.source)
        cls.runtime_source = RUNTIME.read_text(encoding="utf-8")
        cls.functions.update(_functions(cls.runtime_source))
        cls.order_source = ORDER_RUNTIME.read_text(encoding="utf-8")
        cls.functions.update(_functions(cls.order_source))
        cls.helper_source = HELPER.read_text(encoding="utf-8")
        cls.helper_functions = _functions(cls.helper_source)
        cls.readme = README.read_text(encoding="utf-8")

    def test_version_and_canonical_engine_name(self):
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith('VERSION = "')
        )
        self.assertEqual(version_line.split('"')[1], "11.30.15")
        self.assertIn("# Version: 11.30.15", self.source.splitlines()[:10])
        self.assertIn('MAIN_SIGNAL_SOURCE = "SESSION_EMA"', self.source)
        self.assertIn("Current production architecture — 11.30.15", self.readme)
        self.assertIn("11.25.10", self.readme)

    def test_quant_cache_keeps_live_poll_but_runs_once_per_completed_bar(self):
        data_thread = self.functions["data_thread"]
        self.assertIn('USA_DATA_LOOP_INTERVAL_SEC if mode == "USA" else 10.0', self.source)
        self.assertIn("_latest_completed_1m_bar_cache_key(df_lev, mode)", data_thread)
        self.assertIn("last_quant_result_cache = dict(quant_result or {})", data_thread)
        self.assertIn("quant_result = dict(last_quant_result_cache)", data_thread)
        self.assertIn("if _quant_should_log:", data_thread)

    def test_exact_session_ema_period_and_candle_mapping(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        tree = ast.parse(calculate)
        session_specs = next(
            node.value for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "session_specs"
                for target in node.targets
            )
        )
        self.assertEqual(
            ast.literal_eval(session_specs),
            {
                ("KOR", "REGULAR"): (20, 5),
                ("USA", "REGULAR"): (20, 5),
                ("USA", "AFTER"): (20, 5),
                ("USA", "DAY"): (20, 5),
                ("USA", "PREMARKET"): (20, 5),
            },
        )
        self.assertIn('engine_name = f"EMA{ema_period}_{interval_minutes}M"', calculate)
        self.assertIn('"SESSION_EMA_PERIOD": ema_period', calculate)
        self.assertIn('"SESSION_EMA_INTERVAL_MINUTES": interval_minutes', calculate)

    def test_ema20_angle_uses_fixed_five_completed_candles(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn("lookback_bars = 5", calculate)
        self.assertIn("base_ema = float(ema_series.iloc[-1 - lookback_bars])", calculate)
        self.assertIn("required_bars = int(ema_period + lookback_bars)", calculate)
        self.assertIn("five completed 5m candles earlier", calculate)
        self.assertNotIn("SESSION_EMA_SLOPE_LOOKBACK_BARS", calculate)
        self.assertIn('f"• 5분봉 EMA20 각도: {_quant_angle_text}', self.source)
        self.assertIn('진행률 {_quant_5m_progress_percent}%', self.source)
        self.assertIn('남은 시간 {_quant_5m_eta_text}', self.source)

    def test_only_the_active_session_ema_selects_direction(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn("drop_forming_bar(", calculate)
        self.assertIn("span=ema_period", calculate)
        self.assertIn("classify_ema20_angle_direction(", calculate)
        self.assertIn("ema_pct_slope_angle_degrees(", calculate)
        self.assertIn('"SESSION_EMA_ANGLE_DEG": angle_degrees', calculate)
        self.assertIn('"SESSION_EMA_PRIMARY_DIRECTION": direction', calculate)
        self.assertIn('"SESSION_EMA_DIRECTION": published_direction', calculate)
        self.assertIn('"SESSION_EMA_FINAL_DIRECTION": published_direction', calculate)
        self.assertIn('"TREND_DIRECTION": published_direction', calculate)
        self.assertIn('"FINAL_SIGNAL_DIRECTION": published_direction', calculate)
        self.assertIn('"SIGNAL": published_direction', calculate)
        self.assertIn('"SESSION_EMA_ENGINE_ENABLED": True', calculate)
        self.assertIn('"EMA20_5M_ANGLE_DEG": angle_degrees', calculate)
        self.assertIn('"EMA20_1M_ANGLE_DEG": entry_angle_degrees', calculate)
        self.assertNotIn("EMA20_1M_5M_CONFIRM", calculate)
        self.assertNotIn("EMA20_5M_CONFIRMED", calculate)
        self.assertNotIn("direction_5m", calculate)
        previous_direction = self.helper_functions["resolve_trade_alert_previous_direction"]
        self.assertIn('"EMA20_5M"', previous_direction)
        self.assertIn("classify_ema_trend_persistence(", calculate)
        self.assertIn('"EMA_TREND_PERSISTENCE_STATUS": str(persistence.get("status") or "WAIT")', calculate)
        execute = self.functions["execute_decision"]
        self.assertIn("EMA_TREND_PERSISTENCE", execute)
        self.assertIn("not exit_only", execute)

    def test_only_exact_completed_aggregated_candles_are_used(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn('groupby("_bucket", sort=True)', calculate)
        self.assertIn('count=("close", "count")', calculate)
        self.assertIn("interval_minutes - 1", calculate)
        self.assertIn('grouped["count"].eq(interval_minutes)', calculate)
        self.assertIn('grouped["first_ts"].eq(grouped.index)', calculate)
        self.assertIn('grouped["last_ts"].eq(expected_last)', calculate)
        self.assertIn("required_bars = int(ema_period + lookback_bars)", calculate)
        self.assertIn("direction = \"NEUTRAL\"", calculate)

    def test_usa_regular_ema_uses_same_date_premarket_history(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn('if session == "REGULAR":', calculate)
        self.assertIn('expected_ny_date = now_ny.strftime("%Y%m%d")', calculate)
        self.assertIn('minute_of_day >= 4 * 60', calculate)
        self.assertIn('minute_of_day < 16 * 60', calculate)
        self.assertIn("USA REGULAR continues from same-date PREMARKET 5-minute history", self.readme)
        self.assertIn("including the same-date PREMARKET warm-up in USA REGULAR", self.readme)
        self.assertIn("_current_session_alias", self.source)
        self.assertIn("_prior_gainz_context_rows >= 125", self.source)
        self.assertIn("day_minute_of_day >= day_start_minute", calculate)

    def test_direction_requires_two_distinct_completed_bars(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn("update_ema_direction_confirmation(", calculate)
        self.assertIn("A distinct completed 5-minute bar", calculate)
        self.assertIn("서로 다른 완료 5분봉", calculate)
        self.assertIn("required_confirmations=2", calculate)
        self.assertIn('"EMA520_REQUIRED_CONFIRM_BARS": 2', calculate)
        self.assertIn('"EMA520_PENDING_DIRECTION": pending_direction', calculate)
        self.assertIn('"EMA520_PENDING_COUNT": pending_count', calculate)
        self.assertIn('bar_key != str(confirmation_state.get("last_bar_key") or "")', calculate)
        self.assertIn("SESSION_EMA_DIRECTION_CONFIRMATION_STATE", self.source)
        self.assertIn("SESSION_EMA_DIRECTION_CONFIRMATION_STATE", self.functions["save_engine_state"])
        self.assertIn("SESSION_EMA_DIRECTION_CONFIRMATION_STATE", self.functions["apply_saved_engine_state"])
        self.assertIn('"engine_name": engine_name', calculate)
        self.assertIn('confirmation_state.get("engine_name") or ""', calculate)
        self.assertIn('confirmation_state["pending_count"] = 0', calculate)
        self.assertIn('confirmation_state["last_bar_key"] = ""', calculate)
        self.assertIn('previous_angle_record.get("engine_name") or ""', calculate)

    def test_non_regular_usa_sessions_keep_their_own_history_isolation(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn('session_aliases = {', calculate)
        self.assertIn('normalized_sessions.isin(normalized_aliases)', calculate)
        self.assertIn('if session == "PREMARKET":', calculate)
        self.assertIn('else:  # AFTER', calculate)

    def test_every_session_uses_the_same_adaptive_atr_angle_rule(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn("calculate_adaptive_ema_angle_threshold(", calculate)
        self.assertIn('base_threshold_degrees=LIVE_CONFIG.get("EMA_ANGLE_BASE_THRESHOLD_DEG", 2.5)', calculate)
        self.assertIn('minimum_threshold_degrees=LIVE_CONFIG.get("EMA_ANGLE_MIN_THRESHOLD_DEG", 1.5)', calculate)
        self.assertIn('maximum_threshold_degrees=LIVE_CONFIG.get("EMA_ANGLE_MAX_THRESHOLD_DEG", 4.5)', calculate)
        self.assertIn('adaptive_enabled=bool(LIVE_CONFIG.get("EMA_ANGLE_ADAPTIVE_ENABLED", True))', calculate)
        classifier = self.helper_functions["classify_ema20_angle_direction"]
        self.assertIn('return "BULLISH"', classifier)
        self.assertIn('return "BEARISH"', classifier)
        self.assertIn('return "NEUTRAL"', classifier)

    def test_telegram_title_uses_4_6_8_degree_bands_symmetrically(self):
        cases = (
            ("BULLISH", 4.0, "🔥 5분 상승 추세 강화 (+4.00°)"),
            ("BULLISH", 5.99, "🔥 5분 상승 추세 강화 (+5.99°)"),
            ("BULLISH", 6.0, "🚀 5분 강한 상승 추세 (+6.00°)"),
            ("BULLISH", 8.0, "⚡ 5분 매우 강한 상승 추세 (+8.00°)"),
            ("BEARISH", -4.0, "🔥 5분 하락 추세 강화 (-4.00°)"),
            ("BEARISH", -6.0, "🚀 5분 강한 하락 추세 (-6.00°)"),
            ("BEARISH", -8.0, "⚡ 5분 매우 강한 하락 추세 (-8.00°)"),
        )
        for direction, angle, expected in cases:
            with self.subTest(direction=direction, angle=angle):
                self.assertEqual(
                    build_ema_angle_strength_title(direction, angle), expected
                )

    def test_telegram_title_stays_plain_for_weak_or_conflicting_angles(self):
        for direction, angle in (
            ("BULLISH", 3.99),
            ("BEARISH", -3.99),
            ("BULLISH", -8.5),
            ("BEARISH", 8.5),
            ("NEUTRAL", 9.0),
            ("BULLISH", None),
            ("BULLISH", "invalid"),
            ("BULLISH", float("nan")),
        ):
            with self.subTest(direction=direction, angle=angle):
                self.assertEqual(
                    build_ema_angle_strength_title(direction, angle), ""
                )

    def test_trade_telegram_title_uses_5m_angle_and_preserves_sheet_prefix(self):
        self.assertIn("build_ema_angle_strength_title(", self.source)
        self.assertIn('quant_result.get("EMA20_5M_ANGLE_DEG")', self.source)
        self.assertIn('if bool(quant_result.get("SESSION_EMA_ENGINE_ENABLED", False))', self.source)
        self.assertIn('_timing_market_tag = (', self.source)
        self.assertIn('"[USA] " if str(mode or "").strip().upper() == "USA" else ""', self.source)
        self.assertIn('f"📌 {_timing_market_tag}[매매] {_timing_angle_title}{_timing_market_suffix} | {_session_display}"', self.source)
        self.assertIn('f"📌 {_timing_market_tag}[매매]{_timing_market_suffix} | {_session_display}"', self.source)
        self.assertIn('r"(?m)^\\s*📌\\s*\\[매매\\]\\s"', self.source)

    def test_session_telegram_evidence_separates_5m_trend_from_1m_entry_direction(self):
        evidence = self.helper_functions["build_ema_telegram_evidence"]
        self.assertIn('if bool(result.get("SESSION_EMA_ENGINE_ENABLED", False)):', evidence)
        session_branch = evidence[
            evidence.index('if bool(result.get("SESSION_EMA_ENGINE_ENABLED", False)):'):
            evidence.index("    if status_only:")
        ]
        self.assertIn("최종 방향(5분 기준 추세)", session_branch)
        self.assertIn("1분 진입방향", session_branch)
        self.assertIn("EMA_TREND_DIRECTION_ALIGNMENT", session_branch)
        self.assertIn("신규진입: 차단", session_branch)
        self.assertNotIn("BOS", session_branch)
        self.assertNotIn("CHoCH", session_branch)

    def test_bos_structure_uses_only_the_current_market_date(self):
        evaluate_bos = self.functions["_evaluate_5m_swing_bos"]
        self.assertIn("_bos_session_date = _bos_day_key(_session_date(mode))", evaluate_bos)
        self.assertIn('work["_ts"].dt.strftime("%Y%m%d").eq(_bos_session_date)', evaluate_bos)
        self.assertIn("이전 날짜 분봉은 EMA 워밍업 전용", evaluate_bos)
        self.assertIn('"session_5m_bars": int(len(bars))', evaluate_bos)

    def test_bos_choch_owns_direction_and_ema_is_the_entry_confirmation(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn("_evaluate_5m_swing_bos(", calculate)
        self.assertIn("_risk_primary_direction = direction", calculate)
        self.assertIn('"BOS_CHOCH_5M_ALGORITHM_ENABLED": True', self.source)
        self.assertIn("allow_structural_direction=_bos_choch_algorithm_enabled", self.source)
        self.assertIn('quant_result.get("BOS_CHOCH_5M_AUTHORITY_ACTIVE", False)', self.source)
        self.assertIn('get("BOS_EMA_ENTRY_ALLOWED", False)', self.functions["execute_decision"])
        self.assertIn("BOS_CHOCH_5M_PRIORITY_LATCH", self.helper_source)

    def test_existing_execution_and_risk_protections_remain(self):
        execute = self.functions["execute_decision"]
        self.assertIn("if exit_only:", execute)
        self.assertIn('if _sell_verify_status != "SOLD":', execute)
        self.assertIn("MANUAL_PROTECTED_TICKERS", execute)
        self.assertIn("update_ema_whipsaw_state(", self.source)
        self.assertIn("stop_loss_thread(", self.source)


    def test_day_session_filters_in_kst_but_restores_ny_time_for_event_keys(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        day_start = calculate.index('if session == "DAY":')
        day_end = calculate.index('else:\n                    # PREMARKET / AFTER remain isolated', day_start)
        day_block = calculate[day_start:day_end]
        self.assertIn('.tz_convert("Asia/Seoul")', day_block)
        self.assertIn('day_minute_of_day >= day_start_minute', day_block)
        self.assertIn('.tz_localize("Asia/Seoul")', day_block)
        self.assertIn('.tz_convert("America/New_York")', day_block)
        self.assertIn('work["_ts"] = (', day_block)

    def test_session_direction_notice_has_no_legacy_ma120_or_structure_details(self):
        start = self.source.index('_direction_notice_session_text = (')
        end = self.source.index('log_to_file(_direction_notice_message)', start)
        notice = self.source[start:end]
        self.assertIn('SESSION_EMA_SESSION', notice)
        self.assertIn('SESSION_EMA_PERIOD', notice)
        self.assertIn('SESSION_EMA_INTERVAL_MINUTES', notice)
        self.assertTrue('최종 방향' in notice or '5분 기준 추세' in notice or '마지막 저장 확정 추세' in notice)
        self.assertNotIn('이전 방향', notice)
        self.assertNotIn('MA120', notice)
        self.assertNotIn('BOS', notice)
        self.assertNotIn('CHoCH', notice)
        self.assertNotIn('build_ema_telegram_evidence', notice)

    def test_legacy_candidate_story_processing_is_not_in_the_live_server(self):
        self.assertNotIn('from ema_cross_alert import', self.source)
        self.assertNotIn('update_ema_candidate_story_state(', self.source)
        self.assertNotIn('build_ema_candidate_story_message(', self.source)

    def test_entry_event_and_display_use_the_active_session_interval(self):
        self.assertIn(
            '"interval": str(max(1, int(quant_result.get("SESSION_EMA_INTERVAL_MINUTES") or 1)))',
            self.source,
        )
        self.assertIn('interval_minutes=max(', self.source)


    def test_neutral_band_does_not_reset_last_confirmed_direction_baseline(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn('previous_confirmed_direction = _direction(', calculate)
        self.assertIn('confirmation_state.get("last_confirmed_direction")', calculate)
        self.assertIn(
            '"SESSION_EMA_PREVIOUS_CONFIRMED_DIRECTION": previous_confirmed_direction',
            calculate,
        )
        self.assertIn(
            '"EMA520_ACTIONABLE_PREVIOUS_DIRECTION": previous_direction',
            calculate,
        )
        self.assertIn('"EMA520_REQUIRED_CONFIRM_BARS": 2', calculate)
        helper = self.helper_functions["update_ema_direction_confirmation"]
        self.assertIn('if candidate == "NEUTRAL":', helper)
        self.assertIn('if pending_count >= required:', helper)
        self.assertIn('key != last_bar_key', helper)

    def test_same_direction_gainz_setup_does_not_bypass_telegram_dedupe(self):
        start = self.source.index("            timing_alert_allowed = (")
        end = self.source.index("\n\n            # 11.10.17", start)
        timing_gate = self.source[start:end]
        self.assertIn("not timing_same_direction and real_flip", timing_gate)
        self.assertIn("_gainz_new_signal_event", timing_gate)
        self.assertNotIn("or _gainz_new_signal_event", timing_gate)

if __name__ == "__main__":
    unittest.main()
