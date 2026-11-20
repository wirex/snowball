import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "server.py"
USA_TIME = ROOT / "usa_market_time.py"


def _function(tree, name):
    return next(
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == name
    )


def _contains_call(node, name):
    return any(
        isinstance(child, ast.Call)
        and isinstance(child.func, ast.Name)
        and child.func.id == name
        for child in ast.walk(node)
    )


class TestEMAPrimarySafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVER.read_text(encoding="utf-8")
        cls.time_source = USA_TIME.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)

    def test_long_structure_locks_are_diagnostic_only(self):
        ema = _function(self.tree, "_calculate_ema520_cross_1m")
        source = ast.get_source_segment(self.source, ema)
        self.assertIn("BULLISH_STRUCTURE_OBSERVE_ONLY", source)
        self.assertIn("BEARISH_STRUCTURE_OBSERVE_ONLY", source)
        self.assertNotIn("force_bullish_lock", source)
        self.assertNotIn("force_bearish_lock", source)
        self.assertNotIn("and not bullish_structure_blocked", source)
        self.assertNotIn("and not bearish_structure_blocked", source)
        self.assertNotIn('aligned == "BULLISH" and bullish_structure_blocked', source)
        self.assertNotIn('aligned == "BEARISH" and bearish_structure_blocked', source)

    def test_ema_primary_direction_uses_5m_bos_only_as_reversal_backup(self):
        self.assertIn('"SWING_BOS_5M_FILTER_ENABLED": False', self.source)
        self.assertIn('"SWING_BOS_5M_FINAL_DIRECTION_ENABLED": False', self.source)
        self.assertIn('_bos_final_authority_enabled = False', self.source)
        self.assertIn('MAIN_SIGNAL_SOURCE != "EMA520"', self.source)
        self.assertIn("update_final_direction_event_state(", self.source)
        self.assertIn('"FINAL_DIRECTION_EVENT_STATE"', self.source)
        self.assertIn('quant_result["BOS_DIRECTION_AUTHORITY"] = "EMA520_CROSS_1M_WITH_5M_BOS_BACKUP"', self.source)
        self.assertIn('"DIRECTION_EVENT_SOURCE":"EMA520_CROSS"', self.source)
        self.assertIn('"SWING30_FINAL_AUTHORITY":False', self.source)
        self.assertIn('apply_5m_direction_backup(', self.source)
        self.assertIn("allow_structural_direction=False", self.source)
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith("VERSION = ")
        )
        current_version = version_line.split('"')[1]
        self.assertIn(f"# Version: {current_version}", self.source.splitlines()[:10])
        self.assertIn("evaluate_adaptive_fast_reversal(", self.source)
        self.assertIn('USA_EMA520_ADAPTIVE_FAST_ENABLED', self.source)
        self.assertIn('USA_EMA520_ADAPTIVE_FAST_CHOP_WINDOW_MINUTES', self.source)
        self.assertIn('trigger = f"EMA520_FAST_BLOCKED_{cross}_1/{required_confirm}"', self.source)
        self.assertIn('trigger = f"EMA520_ADAPTIVE_CONFIRM_{cross}_1/{required_confirm}"', self.source)
        self.assertIn("usa_session_from_kst", self.source)
        self.assertIn("def usa_session_from_kst(now_kst: datetime)", self.time_source)
        self.assertIn('day_end = "1700" if bool(current_ny.dst()) else "1800"', self.time_source)
        self.assertIn('if "1000" <= kst_hm < day_end', self.time_source)
        self.assertIn('"GAP": "KST 07:00~10:00', self.source)
        self.assertIn("KST 05:00~07:00 익일 (서머타임)", self.source)

    def test_three_vote_is_observation_only_and_cannot_veto_ema_direction(self):
        ema = _function(self.tree, "_calculate_ema520_cross_1m")
        source = ast.get_source_segment(self.source, ema)
        bos = _function(self.tree, "_evaluate_5m_swing_bos")
        bos_source = ast.get_source_segment(self.source, bos)
        self.assertIn('"EMA520_SWING_3VOTE_ENABLED": True', self.source)
        self.assertIn("evaluate_three_vote_swing_direction(", bos_source)
        self.assertIn("swing_vote_conflict = bool(", source)
        self.assertIn("EMA520 SWING 3-VOTE OBSERVE ONLY", source)
        self.assertIn("swing_vote_blocked = False", source)
        self.assertNotIn("EMA520_SWING_3VOTE_WAIT_", source)
        # The 30-minute hold may restore the previous direction; 3-vote itself may not.
        vote_section_start = source.index("swing_vote_conflict = bool(")
        vote_section_end = source.index("# 11.18.09: Mid-term anti-whipsaw hold.", vote_section_start)
        vote_section = source[vote_section_start:vote_section_end]
        self.assertNotIn("if swing_vote_blocked:", vote_section)
        self.assertNotIn("EMA520_SWING_3VOTE_WAIT_", source)
        self.assertIn("SWING_3VOTE_BULLISH", source)
        self.assertIn("SWING_3VOTE_BEARISH", source)

    def test_fixed_direction_hold_is_disabled_and_adaptive_confirmation_remains(self):
        ema = _function(self.tree, "_calculate_ema520_cross_1m")
        source = ast.get_source_segment(self.source, ema)
        self.assertIn('"EMA520_MIN_DIRECTION_HOLD_MINUTES": 0', self.source)
        self.assertIn("adaptive_fast_reversal_approved", source)
        self.assertIn("usa_bearish_fast_confirmed", source)
        self.assertIn('"CHOP_BREAKER_WINDOW_MINUTES": 60', self.source)

    def test_saved_engine_state_restore_defines_ai_direction_before_restoring(self):
        restore = _function(self.tree, "apply_saved_engine_state")
        source = ast.get_source_segment(self.source, restore)
        assignment = source.index("saved_ai_direction = _ai_norm_direction(")
        use = source.index('LIVE_CONFIG["AI_TREND_DIRECTION"] = saved_ai_direction')
        self.assertLess(assignment, use)
        self.assertIn('saved.get("AI_FINAL_DIRECTION", saved.get("AI_TREND_DIRECTION"', source)

    def test_manual_ai_and_premarket_snapshots_are_removed(self):
        self.assertNotIn("_claim_local_ai_session_once", self.source)
        self.assertNotIn("_run_scheduled_preopen_ai", self.source)
        self.assertNotIn("LOCAL_AI_MANUAL_ONLY", self.source)
        self.assertNotIn('elif cmd in ["/ai"]:', self.source)
        self.assertNotIn("def run_local_ai_brain(", self.source)
        self.assertNotIn("collect_premarket_snapshot(", self.source)
        self.assertNotIn("PREMARKET_FINAL_SIGNAL", self.source)
        self.assertNotIn("PREMARKET_HOLD_ACTIVE", self.source)
        self.assertNotIn("_local_ai_recheck", self.source)
        premarket = _function(self.tree, "check_pre_market_time")
        source = ast.get_source_segment(self.source, premarket)
        self.assertNotIn("PREMARKET_HISTORY", source)
        self.assertNotIn("Local AI", source)
        self.assertNotIn("장전 리포트", source)

    def test_5m_structure_is_reversal_backup_and_is_compared_at_event_time(self):
        ema = _function(self.tree, "_calculate_ema520_cross_1m")
        ema_source = ast.get_source_segment(self.source, ema)
        self.assertIn("ema520_5m_structure_gate_enabled = True", ema_source)
        self.assertIn("ema520_5m_structure_gate_blocked = _five_minute_backup_blocked", ema_source)
        self.assertIn('_five_minute_backup_status == "CONFIRMED"', ema_source)
        self.assertIn("apply_5m_direction_backup(", ema_source)
        self.assertIn("EMA520_5M_BACKUP_READY", ema_source)
        self.assertNotIn("EMA520_5M_STRUCTURE_WAIT_", ema_source)
        self.assertIn("ema_direction=direction", ema_source)
        self.assertIn("bos_ema_reference_direction=", self.source)

        bos = _function(self.tree, "_evaluate_5m_swing_bos")
        bos_source = ast.get_source_segment(self.source, bos)
        self.assertIn("classify_bos_ema_relation(", bos_source)
        self.assertIn('"ema520_direction_at_event"', bos_source)
        self.assertIn('"ema520_relation_at_event"', bos_source)
        self.assertIn('"ema520_context_event_type"', bos_source)
        self.assertIn("SWING_BOS_5M_EMA520_DIRECTION_AT_EVENT", self.source)
        self.assertIn("EMA_PRIMARY_COUNTERTREND_STRUCTURE_OBSERVATION", self.source)

    def test_quant_direction_diagnostics_use_labeled_multiline_fields(self):
        source = self.source
        self.assertIn('f"최종 방향:', source)
        self.assertIn('f"방향 근거:', source)
        self.assertIn('f"EMA520 확정 방향:', source)
        self.assertIn('f"5분 BOS 구조 방향:', source)
        self.assertIn('f"EMA520 대비 구조 관계:', source)
        self.assertIn('f"• 방향 변화:', source)
        self.assertIn('f"• 완료봉 수:', source)
        self.assertIn('f"• 시장: {mode}\\n"', source)
        self.assertIn('f"구조 상세:\\n{_ema_reason_detail}"', source)
        self.assertIn('f"{_quant_diagnostic_reason}"', source)
        self.assertIn('quant_result["REASON"] = reason', source)
        self.assertNotIn('EMA 후보={_ema_final_direction}', source)

    def test_kor_and_usa_share_adaptive_ema_reversal_policy(self):
        ema = _function(self.tree, "_calculate_ema520_cross_1m")
        source = ast.get_source_segment(self.source, ema)

        self.assertIn('mode in ("KOR", "USA") and fast', source)
        self.assertIn('LIVE_CONFIG.get("EMA520_ADAPTIVE_FAST_ENABLED", True)', source)
        self.assertIn('LIVE_CONFIG.get("EMA520_ADAPTIVE_FAST_SCORE_THRESHOLD", 8)', source)
        self.assertIn('LIVE_CONFIG.get("EMA520_ADAPTIVE_FAST_CHOP_WINDOW_MINUTES", 10)', source)
        self.assertIn('adaptive_fast_mode != "FAST" or not fast_candidate_ok', source)
        self.assertIn("kor_reversal_blocked = False", source)
        self.assertNotIn("KOR_BEARISH_FAST_1BAR", source)
        self.assertNotIn("KOR_BULLISH_FAST_1BAR", source)
        self.assertNotIn("KOR_BEARISH_EARLY_2BAR", source)

    def test_whipsaw_liquidation_does_not_bypass_auto_off(self):
        fn = _function(self.tree, "_force_ema_whipsaw_auto_off_and_liquidate")
        self.assertIn("is_observation_mode()", ast.get_source_segment(self.source, fn))
        order_calls = [
            child for child in ast.walk(fn)
            if isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
            and child.func.id == "execute_order"
        ]
        self.assertTrue(order_calls)
        for call in order_calls:
            kwargs = {kw.arg: kw.value for kw in call.keywords}
            self.assertIsInstance(kwargs.get("is_manual"), ast.Constant)
            self.assertIs(kwargs["is_manual"].value, False)
            self.assertIsInstance(kwargs.get("is_market_close"), ast.Constant)
            self.assertIs(kwargs["is_market_close"].value, False)

    def test_invalid_usa_early_bar_key_cannot_emit_gainz_event(self):
        self.assertIn("if _early_bar_open_kst is None:", self.source)
        self.assertIn("_early_candidate_ok = False", self.source)
        self.assertIn("if _early_candidate_ok and _early_price > 0:", self.source)

    def test_usa_gap_does_not_present_stale_kis_quote_as_live(self):
        fetch_price = _function(self.tree, "fetch_current_price")
        source = ast.get_source_segment(self.source, fetch_price)
        helper = _function(self.tree, "_format_usa_gap_data_context")
        helper_source = ast.get_source_segment(self.source, helper)
        self.assertIn('if mode == "USA" and usa_session == "GAP":', source)
        self.assertIn("return 0.0", source)
        self.assertIn("GAP 구간에는 새 KIS 실시간가를 조회하지 않음", source)
        self.assertIn("조회=", helper_source)
        self.assertIn("실시간 아님", helper_source)
        self.assertIn("마지막 완료 KIS 1분봉", helper_source)

    def test_signal_message_distinguishes_direction_notice_from_order_and_fill(self):
        self.assertIn("EMA 방향 신호이며 실제 주문·체결과는 별도입니다.", self.source)
        self.assertIn('"EMA_PRIMARY_DIRECTION" if _is_ema_primary_entry_event else', self.source)

    def test_status_does_not_claim_auto_sell_when_auto_is_off(self):
        self.assertIn(
            "휩소 보호: 신규매수 잠금 / AUTO OFF — 자동 매도·손절 실주문 없음",
            self.source,
        )

    def test_order_status_distinguishes_time_gate_from_other_execution_guards(self):
        self.assertIn(
            "def is_regular_auto_trade_session(mode=None, side=None, now_kst=None)",
            self.source,
        )
        self.assertIn("_order_gate_now_kst = _as_kst_datetime()", self.source)
        self.assertIn(
            "mode, execution_side, now_kst=_order_gate_now_kst",
            self.source,
        )
        self.assertIn(
            "elif not _session_order_time_allowed:",
            self.source,
        )
        self.assertIn(
            "elif not execute_time_allowed:",
            self.source,
        )
        self.assertNotIn(
            'f"⏰ {_session_display} 주문 가능 시간 아님 · 주문 없음"',
            self.source,
        )


    def test_confirmed_opposite_bos_has_exit_only_execution_path(self):
        execute = _function(self.tree, "execute_decision")
        execute_source = ast.get_source_segment(self.source, execute)
        self.assertIn("exit_only: bool = False", execute_source)
        self.assertIn('initial_entry_signal = "NEUTRAL"', execute_source)
        self.assertIn("initial_entry_allowed = False", execute_source)
        self.assertIn("MANUAL_PROTECTED_TICKERS", execute_source)
        self.assertIn("sell_positions = list(positions)", execute_source)
        self.assertIn('source="BOS_STRUCTURE_EXIT" if exit_only else "AI_SWITCH"', execute_source)
        self.assertIn("if exit_only:", execute_source)
        self.assertIn("opposite BUY skipped", execute_source)
        self.assertIn('elif _ema_primary_bos_exit_only:', self.source)
        self.assertIn("execute_decision(", self.source)
        self.assertIn("exit_only=True,", self.source)
        version_line = next(
            line for line in self.source.splitlines()
            if line.startswith("VERSION = ")
        )
        current_version = version_line.split('"')[1]
        self.assertIn(f"# Version: {current_version}", self.source.splitlines()[:10])
        pending_notice_start = execute_source.index(
            "기존 주문을 유지하며 최대 30초 체결 확인 중"
        )
        self.assertIn(
            "+ (",
            execute_source[pending_notice_start:pending_notice_start + 120],
        )

if __name__ == "__main__":
    unittest.main()
