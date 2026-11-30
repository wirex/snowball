"""Regression tests for 24-hour Decision Engine operation and startup notices."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
DECISION = (ROOT / "decision_engine.py").read_text(encoding="utf-8")
EXIT = (ROOT / "position_exit_runtime.py").read_text(encoding="utf-8")
TRADES = (ROOT / "order_execution_runtime.py").read_text(encoding="utf-8")
SCORES = (ROOT / "market_regime_strategy.py").read_text(encoding="utf-8")


class DecisionEngine24HourAndStartupTests(unittest.TestCase):
    def test_all_runtime_versions_are_aligned(self):
        self.assertIn('VERSION = "11.30.41"', SERVER)
        self.assertIn('# Version: 11.30.41', SERVER.splitlines()[:10])
        self.assertIn('VERSION = "11.30.41"', DECISION)

    def test_kor_worker_runs_minute_evaluation_without_session_window_exit(self):
        worker_start = SERVER.index("def kor_session_vwap_thread():")
        worker_end = SERVER.index("DECISION_EXIT_POLL_LOCK =", worker_start)
        worker = SERVER[worker_start:worker_end]
        strategy_start = SERVER.index("def run_kor_session_vwap_strategy(")
        strategy_end = SERVER.index("def run_kor_session_vwap_strategy_serialized(", strategy_start)
        strategy = SERVER[strategy_start:strategy_end]
        self.assertIn("while True:", worker)
        self.assertIn("run_kor_session_vwap_strategy_serialized(", worker)
        self.assertNotIn("in_kor_monitor_window", worker)
        self.assertNotIn("if now.weekday() >= 5", strategy)
        self.assertIn("return _market_regime_kor_tick(now_kst=now, market=market)", strategy)

    def test_kor_scorer_does_not_return_before_1030_or_on_weekends(self):
        start = REGIME.index("def _market_regime_kor_tick(")
        end = REGIME.index("def _market_regime_fetch_usa_snapshot(", start)
        tick = REGIME[start:end]
        self.assertNotIn("now_kst.weekday() >=", tick)
        self.assertNotIn("dtime(10, 30)", tick)
        self.assertIn('DECISION_ENGINE.evaluate_minute(\n            "KOR"', REGIME)

    def test_usa_worker_evaluates_each_minute_even_when_session_is_closed(self):
        start = REGIME.index("def usa_market_regime_thread():")
        end = REGIME.index("def install_market_regime_runtime(", start)
        worker = REGIME[start:end]
        self.assertIn("while True:", worker)
        self.assertIn("_market_regime_usa_tick(", worker)
        self.assertIn("allow_fetch=True", worker)
        self.assertIn('range_period = "1d" if market_data_session else "5d"', REGIME)
        self.assertNotIn("if session in (", worker)
        self.assertIn("off_session_max_data_age_sec", SCORES)
        self.assertIn("604800.0", SCORES)

    def test_real_orders_remain_gated_to_regular_session_and_auto_on(self):
        self.assertIn("if local_clock < entry_start or local_clock >= close_start:", REGIME)
        self.assertIn("if not is_regular_auto_trade_session(mode, \"BUY\", now_kst):", REGIME + SERVER)
        self.assertIn("if not is_regular_auto_trade_session(mode, \"SELL\", now_kst):", EXIT)
        self.assertIn("if is_observation_mode():", SERVER)

    def test_startup_and_session_notices_are_called_and_dual_delivered(self):
        self.assertGreaterEqual(SERVER.count("notify_market_session_boundaries()"), 3)
        notice_start = SERVER.index("def notify_market_session_boundaries():")
        notice_end = SERVER.index("def is_usa_open_warmup_active(", notice_start)
        notice = SERVER[notice_start:notice_end]
        self.assertIn("send_telegram_message(", notice)
        self.assertIn("log_to_sheet_col(COL_SUMM, message", notice)
        self.assertIn('("TELEGRAM", "SHEET")', notice)
        self.assertIn("notify_market_session_boundaries()", SERVER[SERVER.index("_system_start_msg ="):])

    def test_session_and_boot_messages_pass_the_telegram_background_filter(self):
        start = SERVER.index("def send_telegram_message(")
        end = SERVER.index("def ", start + 10)
        send = SERVER[start:end]
        self.assertIn("_telegram_session_boundary", send)
        self.assertIn("_telegram_startup_notice", send)
        self.assertIn("not _telegram_startup_notice", send)


    def test_status_output_is_score_first_and_contains_factor_breakdown(self):
        self.assertIn("[DECISION ENGINE] [{mode}] 총점", REGIME)
        self.assertIn("항목별 평가 점수", REGIME)
        self.assertIn("SOXX 구성종목별 EMA 추세점수", REGIME)
        self.assertIn("거시 항목별 역방향 반영 점수", REGIME)
        self.assertIn("국내 수급·환율", REGIME)
        self.assertIn("component_scores_by_ticker", SCORES)

    def test_telegram_direction_changes_are_confirmed_and_session_independent(self):
        start = REGIME.index("def _market_regime_notify_direction_change(")
        end = REGIME.index("def _market_regime_publish_status(", start)
        notifier = REGIME[start:end]
        self.assertIn("candidate_count >= MARKET_REGIME_REVERSAL_CONFIRM_MINUTES", notifier)
        self.assertIn("send_telegram_message(message", notifier)
        self.assertNotIn("is_regular_auto_trade_session", notifier)
        self.assertIn("notifications[mode]", notifier)

    def test_auto_and_manual_fills_are_always_marked_as_execution_alerts(self):
        send_start = SERVER.index("def send_telegram_message(")
        send_end = SERVER.index("def ", send_start + 10)
        send_fn = SERVER[send_start:send_end]
        self.assertIn("execution_fill=False", send_fn)
        self.assertIn("bool(execution_fill)", send_fn)
        self.assertIn('side_kor=("🟢▶️ [수동] 매수"', TRADES)
        self.assertIn('else ("🟢▶️ 매수"', TRADES)
        self.assertIn("send_telegram_message(fill_msg, execution_fill=True)", TRADES)
        self.assertIn("• 매수 체결시각:", TRADES)
        self.assertIn("• 매도 체결시각:", TRADES)

    def test_detailed_sheet_status_is_throttled_without_delaying_direction_changes(self):
        start = REGIME.index("def _market_regime_publish_status(")
        end = REGIME.index("def _market_regime_try_buy(", start)
        publish = REGIME[start:end]
        self.assertIn("direction_changed = _market_regime_notify_direction_change", publish)
        self.assertIn("time.time() - last_ts < 300.0 and not direction_changed", publish)


    def test_kor_daily_rollover_preserves_recent_seven_day_flow_and_fx_inputs(self):
        start = SERVER.index("def kor_vwap_reset_for_session(")
        end = SERVER.index("def kor_vwap_analyze_usdkrw_series(", start)
        rollover = SERVER[start:end]
        self.assertIn("cutoff_ts = time.time() - 7.0 * 86400.0", rollover)
        self.assertIn('next_state["flow_history"]', rollover)
        self.assertIn('next_state["fx_points"]', rollover)
        self.assertIn('next_state["flow_last_poll_ts"]', rollover)
        self.assertIn('next_state["fx_last_poll_ts"]', rollover)


if __name__ == "__main__":
    unittest.main()
