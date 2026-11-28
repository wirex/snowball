import ast
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
HELPER = ROOT / "ema_primary_bos_manager.py"


def _tree_functions(source):
    tree = ast.parse(source)
    return {
        node.name: ast.get_source_segment(source, node)
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


class TestEMA20PrimarySafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.helper_source = HELPER.read_text(encoding="utf-8")
        cls.functions = _tree_functions(cls.source)
        cls.helper_functions = _tree_functions(cls.helper_source)

    def test_session_ema_is_fallback_until_a_bos_latch_exists(self):
        self.assertIn('MAIN_SIGNAL_SOURCE = "SESSION_EMA"', self.source)
        self.assertIn("def _calculate_session_ema_direction(", self.source)
        self.assertNotIn("def _calculate_ema520_cross_1m(", self.source)
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn("classify_ema20_angle_direction(", calculate)
        self.assertIn("span=ema_period", calculate)
        self.assertIn('("KOR", "REGULAR"): (20, 5)', calculate)
        self.assertIn('("USA", "REGULAR"): (20, 5)', calculate)
        self.assertIn('("USA", "AFTER"): (20, 5)', calculate)
        self.assertIn('("USA", "DAY"): (20, 5)', calculate)
        self.assertIn('("USA", "PREMARKET"): (20, 5)', calculate)
        self.assertIn('engine_name = f"EMA{ema_period}_{interval_minutes}M"', calculate)
        self.assertIn('algorithm_name = "EMA20_5M_1M_HYBRID"', calculate)
        self.assertIn('"EMA20_1M_ANGLE_DEG": entry_angle_degrees', calculate)
        self.assertIn('"EMA20_5M_DIRECTION": direction if interval_minutes == 5 and ema_period == 20 else "NEUTRAL"', calculate)
        self.assertIn('"SESSION_EMA_ANGLE_DEG"', calculate)
        self.assertNotIn("grouped_5m", calculate)

    def test_direction_path_uses_only_the_active_session_timeframe(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn("drop_forming_bar(", calculate)
        self.assertIn("ema_pct_slope_angle_degrees(", calculate)
        self.assertIn("classify_ema20_angle_direction(", calculate)
        self.assertIn("interval_minutes", calculate)
        self.assertIn('grouped["count"].eq(interval_minutes)', calculate)
        self.assertIn("_evaluate_5m_swing_bos(", calculate)
        self.assertIn('"SWING_BOS_5M_FILTER_ENABLED": False', calculate)
        self.assertNotIn("direction_5m", calculate)
        self.assertIn("angle_degrees=entry_angle_degrees", calculate)
        self.assertIn("minimum_confirmed_angle_degrees=entry_angle_threshold_degrees", calculate)
        self.assertNotIn("EMA20_5M_CONFIRMED", calculate)
        self.assertIn("classify_ema_trend_persistence(", calculate)
        self.assertIn("EMA_TREND_PERSISTENCE_STATUS", calculate)
        execute = self.functions["execute_decision"]
        self.assertIn("EMA_TREND_PERSISTENCE", execute)
        self.assertIn("not exit_only", execute)


    def test_trade_decision_is_wait_when_structural_and_entry_directions_conflict(self):
        data_thread = self.functions["data_thread"]
        self.assertIn("resolve_bos_trade_decision(", data_thread)
        self.assertIn('quant_result["STRUCTURE_DIRECTION"]', data_thread)
        self.assertIn('quant_result["TRADE_DIRECTION"]', data_thread)
        self.assertIn('quant_result["DIRECTION_DECISION_STATUS"]', data_thread)
        self.assertIn('else "WAIT (방향·진입 확인)"', data_thread)

    def test_usa_regular_orb_keeps_direction_monitoring_with_unmanaged_holdings(self):
        orb = self.functions["_run_usa_soxx_opening_range_strategy"]
        self.assertIn("unmanaged_holdings = []", orb)
        self.assertLess(orb.index("result = evaluate_usa_soxx_orb("), orb.index("if unmanaged_holdings:"))
        self.assertIn("SOXX 방향 감시는 계속", orb)
        self.assertIn('LIVE_CONFIG["USA_DIRECTION_AUTHORITY"] = "USA_SOXX_ORB"', orb)

    def test_kor_independent_vwap_publishes_market_scoped_direction_decision(self):
        run_kor = self.functions["run_kor_session_vwap_strategy"]
        self.assertIn('market.get("three_minute_trend_direction")', run_kor)
        self.assertIn('market.get("three_minute_bos_latched_direction")', run_kor)
        self.assertIn('_kor_direction_map["KOR"]', run_kor)
        self.assertIn('"source": "KOR_3M_BOS_HH_HL_LH_LL"', run_kor)

    def test_trading_status_keeps_structure_direction_separate_from_wait_target(self):
        update_status = self.functions["update_trading_status"]
        self.assertIn('decision.get("structure_direction")', update_status)
        self.assertIn('direction_status != "ALLOW"', update_status)
        self.assertIn("주구조=", update_status)
        self.assertIn("매매판정=", update_status)

    def test_kor_entry_and_exit_signals_are_sent_before_auto_or_order_gates(self):
        entry = self.functions["_kor_vwap_submit_entry"]
        self.assertIn("[KOR 매매 신호 발생]", entry)
        self.assertIn("# Signal lifecycle is independent from /auto.", entry)
        self.assertLess(
            entry.index("# Signal lifecycle is independent from /auto."),
            entry.index("if is_observation_mode():"),
        )
        self.assertLess(
            entry.index("if is_observation_mode():"),
            entry.index("if BUY_DISABLED or TRADING_SHUTDOWN_TODAY:"),
        )
        self.assertIn("last_entry_block_notice_key", entry)
        self.assertIn("[KOR 실제 매수 체결 확인]", entry)

        exit_fn = self.functions["_kor_vwap_submit_exit"]
        self.assertIn("[KOR VWAP 청산 신호 발생]", exit_fn)
        self.assertLess(
            exit_fn.index("[KOR VWAP 청산 신호 발생]"),
            exit_fn.index("if is_observation_mode():"),
        )
        self.assertIn("[KOR 실제 매도 체결 확인]", exit_fn)

    def test_usa_orb_candidate_is_preserved_when_order_permissions_block(self):
        orb = self.functions["_run_usa_soxx_opening_range_strategy"]
        self.assertIn('result.get("signal_action")', orb)
        self.assertIn('result.get("signal_event_key")', orb)
        self.assertIn("entry_block_reason", orb)
        self.assertIn("_usa_orb_unmanaged_holdings_unavailable", orb)
        self.assertIn("_usa_orb_managed_holdings_unavailable", orb)
        self.assertIn("_signal_result", orb)
        self.assertIn("Execution is a separate event.", orb)

    def test_unmanaged_usa_holdings_do_not_suppress_orb_entry_signal_alerts(self):
        orb = self.functions["_run_usa_soxx_opening_range_strategy"]
        self.assertIn("_orb_signal_blocked_by_holdings", orb)
        self.assertIn('"ENTRY SIGNAL" if _orb_signal_action == "ENTRY_1"', orb)
        self.assertIn("_signal_result", orb)
        self.assertIn("기존 미등록 보유", orb)
        self.assertIn("자동 인수하거나 매도하지 않습니다", orb)
        self.assertIn("Continue through WAIT/WATCH", orb)
        self.assertIn('if action in ("WAIT", "WATCH"):', orb)
        self.assertIn("SOXX REGIME CONFIRMED", orb)

    def test_quant_diagnostic_uses_bos_final_direction_as_its_authority(self):
        self.assertIn("build_bos_authority_quant_reason(", self.source)
        self.assertIn("if _bos_final_authority_for_quant:", self.source)
        self.assertIn('5분 EMA20 방향=', self.source)
        self.assertIn('({_quant_final_direction_source})', self.source)
        data_thread = self.functions["data_thread"]
        self.assertIn("classify_ema_direction_alignment(", data_thread)
        self.assertIn("primary_direction=new_signal", data_thread)
        self.assertIn("entry_direction=_quant_1m_direction", data_thread)
        self.assertIn('_quant_alignment_label = "BOS/1분 EMA 정렬"', data_thread)
        self.assertIn('_quant_alignment_label = "EMA 방향 정렬(5분/1분)"', data_thread)

    def test_bos_direction_requires_1m_ema_entry_alignment_without_5m_ema_veto(self):
        calculate = self.functions["_calculate_session_ema_direction"]
        self.assertIn("resolve_ema_published_direction(", calculate)
        self.assertIn("classify_ema_direction_alignment", self.source)
        self.assertIn('entry_raw_direction == direction', calculate)
        self.assertIn('_ema_direction_alignment == "ALIGNED"', calculate)
        self.assertIn("primary_direction=_risk_primary_direction", calculate)
        self.assertIn("threshold_degrees=entry_angle_threshold_degrees", calculate)
        self.assertIn('"EMA_TREND_DIRECTION_ALIGNMENT": _ema_direction_alignment', calculate)
        self.assertIn('"EMA_TREND_DIRECTION_ALIGNMENT_REASON": _ema_direction_alignment_reason', calculate)

        execute = self.functions["execute_decision"]
        self.assertIn('get("BOS_EMA_ENTRY_ALLOWED", False)', execute)
        self.assertIn('get("EMA20_1M_DIRECTION") or "NEUTRAL"', execute)
        self.assertIn("if exit_only:", execute)
        self.assertIn("MANUAL_PROTECTED_TICKERS", execute)

        data_thread = self.functions["data_thread"]
        self.assertIn('get("EMA_TREND_DIRECTION_ALIGNMENT") or "DATA_WAIT"', data_thread)
        self.assertIn("1분 반대추세 경계 — 신규진입 차단", data_thread)


    def test_bos_choch_manager_is_exit_only_and_never_selects_opposite_side(self):
        actions = self.helper_functions["resolve_ema_primary_bos_actions"]
        self.assertIn("countertrend_structure_observation", actions)
        self.assertIn("choch_observation", actions)
        self.assertIn("bos_exit_only", actions)
        self.assertIn("ema_entry = bool(", actions)
        self.assertIn("not bos_exit_only", actions)
        self.assertIn('"BOS_EXIT_ONLY"', self.source)
        execute = self.functions["execute_decision"]
        self.assertIn("if exit_only:", execute)
        self.assertIn("opposite BUY skipped", self.source)

    def test_direction_event_state_is_keyed_to_session_ema(self):
        updater = self.helper_functions["update_final_direction_event_state"]
        self.assertIn('direction_event_source: object = "SESSION_EMA"', updater)
        self.assertIn("SESSION_EMA_ONLY", updater)
        self.assertIn("SESSION_EMA_ANGLE", updater)
        self.assertIn("SESSION_EMA_ONLY", updater)
        self.assertIn("allow_structural_direction=_bos_choch_algorithm_enabled", self.source)
        self.assertIn(
            'direction_event_source=str(quant_result.get("DIRECTION_EVENT_SOURCE") or "SESSION_EMA")',
            self.source,
        )

    def test_neutral_result_cannot_be_replaced_by_old_saved_final_direction(self):
        fallback_start = self.source.index("if not _gainz_new_signal_event:")
        fallback_end = self.source.index("\n            # ", fallback_start)
        fallback = self.source[fallback_start:fallback_end]
        self.assertIn('new_signal = "NEUTRAL"', fallback)
        self.assertNotIn("prev_signal", fallback)
        final_start = self.source.index("_ema_final_direction = normalize_bos_direction(")
        final_end = self.source.index("_bos_observer_direction = normalize_bos_direction(", final_start)
        final_selection = self.source[final_start:final_end]
        self.assertIn('_ema_final_direction = "NEUTRAL"', final_selection)
        self.assertNotIn("prev_signal", final_selection)

    def test_stop_loss_and_single_position_verified_switch_remain(self):
        self.assertIn("def stop_loss_thread(", self.source)
        execute = self.functions["execute_decision"]
        self.assertIn("MANUAL_PROTECTED_TICKERS", execute)
        self.assertIn('if _sell_verify_status != "SOLD":', execute)
        self.assertIn("buy_ok = execute_buy(", execute)
        sell_index = execute.index('if _sell_verify_status != "SOLD":')
        buy_index = execute.index("buy_ok = execute_buy(", sell_index)
        self.assertLess(sell_index, buy_index)

    def test_percentage_soft_stop_is_removed_but_emergency_hard_stop_remains(self):
        stop = self.functions["stop_loss_thread"]
        self.assertIn("if current_ret <= hard_stop_pct:", stop)
        self.assertIn('LIVE_CONFIG.get("HARD_STOP_PERCENT_USA", 3.00)', stop)
        self.assertIn('LIVE_CONFIG.get("STOP_LOSS_COOLDOWN_SEC"', stop)
        self.assertIn('"HARD_STOP_PERCENT_USA": 3.00', self.source)
        self.assertIn('parse_num(row["HARD_STOP_PERCENT_USA"], 3.00)', self.source)
        self.assertIn('LIVE_CONFIG.get("HARD_STOP_PERCENT_USA", 3.00)', self.source)
        self.assertNotIn('HARD_STOP_PERCENT_USA", 1.00', self.source)
        for removed_key in (
            "SOFT_STOP_PERCENT",
            "SOFT_STOP_PERCENT_USA",
            "SOFT_STOP_HOLD_SEC",
        ):
            self.assertNotIn(removed_key, self.source)
        self.assertNotIn("check_market_trend_reversal", self.source)
        self.assertNotIn("hold_timers", stop)
        self.assertNotIn("soft_stop", stop.lower())

    def test_daily_whipsaw_limit_and_reset_are_unified(self):
        self.assertIn('"MAX_DAILY_TRADES": 6', self.source)
        self.assertIn('daily_whipsaw_count', self.source)
        self.assertIn('EMA520_WHIPSAW_SHUTDOWN', self.source)
        self.assertIn('if _whipsaw_new_completed_cycle:', self.source)
        self.assertIn('send_telegram_message(_whipsaw_message)', self.source)
        self.assertIn('reset_market_signal_state(\n                _reset_mode,', self.source)
        self.assertIn('notify=False', self.source)
        self.assertIn('if _active_whipsaw_daily_shutdown', self.source)
        self.assertIn('신규 자동진입은 /reset 전까지 계속 차단', self.source)
        self.assertIn('시장별 초기화 명령은 제거되었습니다.', self.source)

    def test_whipsaw_protection_respects_max_daily_trades_and_auto_off(self):
        self.assertIn("update_ema_whipsaw_state(", self.source)
        self.assertIn('max_daily_trades=int(LIVE_CONFIG.get("MAX_DAILY_TRADES", 6) or 6)', self.source)
        liquidation = self.functions["_force_ema_whipsaw_auto_off_and_liquidate"]
        self.assertIn("is_observation_mode()", liquidation)
        calls = [
            node for node in ast.walk(_function_ast(self.source, "_force_ema_whipsaw_auto_off_and_liquidate"))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "execute_order"
        ]
        self.assertTrue(calls)
        for call in calls:
            kwargs = {kw.arg: kw.value for kw in call.keywords}
            self.assertIsInstance(kwargs.get("is_manual"), ast.Constant)
            self.assertIs(kwargs["is_manual"].value, False)
            self.assertIsInstance(kwargs.get("is_market_close"), ast.Constant)
            self.assertIs(kwargs["is_market_close"].value, False)

    def test_legacy_external_ai_pipeline_remains_removed(self):
        self.assertNotRegex(self.source, re.compile(r"vertex|gemini", re.IGNORECASE))
        self.assertNotIn("def run_local_ai_brain(", self.source)
        self.assertNotIn('elif cmd in ["/ai"]:', self.source)


def _function_ast(source, name):
    tree = ast.parse(source)
    return next(
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    )


if __name__ == "__main__":
    unittest.main()
