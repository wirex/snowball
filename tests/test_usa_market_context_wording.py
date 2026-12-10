"""Regression checks for current Decision Engine market inputs."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class TestDecisionEngineMarketContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = (ROOT / "server.py").read_text(encoding="utf-8")
        cls.market_data = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")
        cls.runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        cls.strategy = (ROOT / "market_regime_strategy.py").read_text(encoding="utf-8")
        cls.forecast = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")

    def test_decision_engine_is_the_single_direction_authority(self):
        self.assertIn("DECISION_ENGINE.evaluate_minute(", self.runtime)
        self.assertIn("def fetch_simple_us_market_snapshot(", self.strategy)
        self.assertNotIn("def score_usa_market_regime(", self.strategy)
        self.assertNotIn("def _calculate_session_ema_direction(", self.server)
        self.assertNotIn("BOS_CHOCH_5M_AUTHORITY_ACTIVE", self.server)

    def test_kor_and_usa_share_one_forecast_engine_with_partial_scoring(self):
        forecast = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
        decision = (ROOT / "decision_engine.py").read_text(encoding="utf-8")
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        self.assertIn("def score_market_forecast(", forecast)
        self.assertIn('self._forecast_scorer("KOR", snapshot)', decision)
        self.assertIn('self._forecast_scorer("USA", snapshot)', decision)
        self.assertIn("TREND_WEIGHT = 0.60", forecast)
        self.assertIn("MOMENTUM_WEIGHT = 0.40", forecast)
        self.assertIn("MIN_DIRECTION_CONFIDENCE = 60.0", forecast)
        self.assertIn("def _partial_result(", forecast)
        self.assertIn("allow_trend_only=True", forecast)
        self.assertIn('score_is_usable = status in {"READY", "PARTIAL"}', decision)
        self.assertIn('status in {"READY", "PARTIAL"}', runtime)
        self.assertIn("score is not None", runtime)
        self.assertIn("confidence >= 60.0", runtime)
        self.assertIn("directional_ready =", runtime)
        self.assertIn("neutral_ready =", runtime)

    def test_missing_factors_use_zero_weight_and_core_inputs_still_gate(self):
        forecast = (ROOT / "forecast_engine.py").read_text(encoding="utf-8")
        self.assertIn("weighted_values = {", forecast)
        self.assertIn("for key in weights", forecast)
        self.assertIn("primary_missing =", forecast)
        self.assertIn("for key in USA_CORE_ETF_KEYS", forecast)
        self.assertIn("if primary_missing:", forecast)
        self.assertIn("# Missing optional inputs retain zero contribution", forecast)
        self.assertIn("USA_CORE_ETF_KEYS", forecast)
        self.assertIn("K200F", forecast)
        self.assertIn("if momentum is None:", forecast)

    def test_usa_macro_uses_etf_tickers_and_never_substitutes_raw_indices(self):
        for marker in ('"QQQ"', '"SOXX"', '"VIXY"', '"USO"', '"IEF"', '"UUP"'):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.forecast + self.market_data)
        for raw_symbol in ("^VIX", "^TNX", "^SOX", "NQ=F", "CL=F", "DX-Y.NYB"):
            with self.subTest(raw_symbol=raw_symbol):
                self.assertNotIn(raw_symbol, self.strategy)
                self.assertNotIn(raw_symbol, self.market_data)
                self.assertNotIn(raw_symbol, self.forecast)
        self.assertIn("required_bars", self.forecast)
        self.assertIn("USA_TREND_MIN_COMPLETED_5M_BARS = 10", self.forecast)
        self.assertIn('"QQQ": 25.0', self.forecast)
        self.assertIn("KIS OpenAPI only", self.strategy)
        self.assertIn('if not source_name.upper().startswith("KIS"):', self.strategy)
        self.assertNotIn("fetch_yahoo_intraday_snapshot", self.strategy)
        self.assertNotIn("fetch_alpaca_intraday_snapshot", self.strategy)
        simple_start = self.strategy.index("def fetch_simple_us_market_snapshot(")
        simple_end = len(self.strategy)
        simple_fetcher = self.strategy[simple_start:simple_end]
        self.assertIn("kis_snapshot_fetcher(now_ts=now_value)", simple_fetcher)
        self.assertNotIn("_fetch_intraday_snapshot_with_fallbacks", simple_fetcher)
        self.assertIn("if count >= 49:", self.forecast)

    def test_live_usa_public_direction_uses_soxx_only_and_keeps_six_etf_reference(self):
        self.assertIn("return score_usa_decision(snapshot, now_ts=now_ts)", self.forecast)
        self.assertIn("def _market_regime_usa_structure_direction_result(", self.runtime)
        self.assertIn('output["direction_source"] = "SOXX_STRUCTURE"', self.runtime)
        swing_source = (ROOT / "swing_structure_trade.py").read_text(encoding="utf-8")
        self.assertIn('market_direction = "BULLISH"', swing_source)
        self.assertIn('market_direction = "BEARISH"', swing_source)
        self.assertIn("[SOXX STRUCTURE] 최종 방향", self.runtime)
        self.assertNotIn("require_hh_hl_lh_ll=True", self.forecast)
        self.assertNotIn("weights_override=USA_DIRECTION_WEIGHTS", self.forecast)
        self.assertIn("def _confirmed_swing_structure(", self.forecast)
        self.assertIn('structure_method="confirmed_swings"', self.strategy)
        self.assertIn("structure_high_change_pct", self.forecast)
        self.assertIn('row["structure_gate"] = "NOT_REQUIRED"', self.forecast)
        self.assertIn(
            'USA_ETF_INPUT_KEYS = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")',
            self.runtime,
        )
        self.assertIn(
            'USA_ETF_DISPLAY_ORDER = ("VIXY", "SOXX", "QQQ", "USO", "IEF", "UUP")',
            self.runtime,
        )
        self.assertIn('USA_TIMING_CORE_KEYS = ("SOXX",)', self.runtime)
        self.assertIn('USA_TIMING_PRIMARY_KEYS = ("SOXX",)', self.runtime)
        self.assertIn(
            'KOR_US_CONTEXT_KEYS = ("QQQ", "SOXX", "VIXY", "USO", "IEF", "UUP")',
            self.runtime,
        )
        self.assertIn("USA_ADAPTIVE_WEIGHTS_ENABLED = False", self.server)
        self.assertIn("Gemini 자동 문의 중단", self.server)
        self.assertIn("if USA_ADAPTIVE_WEIGHTS_ENABLED:", self.server)
        self.assertIn("if adaptive_enabled:", self.runtime)

    def test_usa_trade_timing_uses_soxx_only_and_keeps_vixy_diagnostics(self):
        swing_start = self.runtime.index("def _market_regime_usa_swing_structure_snapshot(")
        swing_end = self.runtime.index("def _market_regime_usa_swing_exit_details(", swing_start)
        swing_reader = self.runtime[swing_start:swing_end]
        self.assertIn('for ticker in ("SOXX", "VIXY")', swing_reader)
        for other in ("QQQ", "USO", "IEF", "UUP"):
            self.assertNotIn(other, swing_reader)

        from_start = self.runtime.index("def _market_regime_apply_usa_swing_structure(")
        from_end = self.runtime.index("def _market_regime_usa_tick(", from_start)
        trade_path = self.runtime[from_start:from_end]
        self.assertIn('trade_signal = signal.get("trade_signal")', trade_path)
        self.assertIn("is_strategy_signal(trade_signal)", trade_path)
        self.assertIn('strategy_marker = str(trade_signal.get("strategy_id")', trade_path)
        self.assertIn('STRATEGY_ID = "SOXX_STRUCTURE_EDGE_V1"', (ROOT / "swing_structure_trade.py").read_text(encoding="utf-8"))
        self.assertIn("STRATEGY_ID as USA_SWING_STRATEGY_ID", self.runtime)
        installer_start = self.runtime.index("def install_market_regime_runtime(")
        installer = self.runtime[installer_start:]
        self.assertIn('"USA_SWING_STRATEGY_ID": USA_SWING_STRATEGY_ID', installer)
        self.assertIn('"analyze_usa_swing_trade_structure": analyze_usa_swing_trade_structure', installer)
        self.assertIn('trade_signal.get("exit_by_direction")', trade_path)
        self.assertIn('exit_spec.get("signal_direction")', trade_path)
        self.assertIn("direction=event_direction,", trade_path)
        self.assertIn("_market_regime_apply_direction(\"USA\", trade_result", trade_path)
        self.assertNotIn("VIXY", trade_path)
        self.assertIn("dispatch_trade_event(", trade_path)
        self.assertIn("_market_regime_notify_usa_swing_structure(", trade_path)
        self.assertNotIn("swing_lh_watch_active", trade_path)
        self.assertIn('"structure_confirmed": True', trade_path)
        self.assertIn("새 SOXX {pattern} 구조 확정", trade_path)
        self.assertNotIn("서로 다른 완료 1분봉 종가 2회 연속 돌파 확인", trade_path)
        notice_start = self.runtime.index("def _market_regime_notify_usa_swing_structure(")
        notice_end = self.runtime.index("def _market_regime_apply_usa_swing_structure(", notice_start)
        notice = self.runtime[notice_start:notice_end]
        self.assertIn("[SOXX STRUCTURE CONFIRMED]", notice)
        self.assertIn("last_swing_structure_notice_key", notice)
        self.assertIn("SOXL 매수 (BUY)", notice)
        self.assertIn("SOXS 매수 (BUY)", notice)
        self.assertNotIn("BOS 대기", notice)
        self.assertIn("send_telegram_message", notice)
        self.assertIn('"_market_regime_notify_usa_swing_structure"', self.runtime)
        self.assertNotIn("send_telegram_message(", trade_path)
        self.assertNotIn('signal.get("entry_direction")', trade_path)
        self.assertNotIn('signal.get("exit_bullish_position")', trade_path)
        self.assertNotIn('signal.get("exit_bearish_position")', trade_path)

        tick_start = self.runtime.index("def _market_regime_usa_tick(")
        tick_end = self.runtime.index("def usa_market_regime_thread(", tick_start)
        tick = self.runtime[tick_start:tick_end]
        self.assertIn("_market_regime_usa_swing_structure_snapshot(", tick)
        self.assertIn("_market_regime_apply_usa_swing_structure(", tick)
        self.assertNotIn('_market_regime_apply_direction("USA", result', tick)

        publish_start = self.runtime.index("def _market_regime_publish_status(")
        publish_end = self.runtime.index("def _market_regime_try_buy(", publish_start)
        publish = self.runtime[publish_start:publish_end]
        self.assertIn(
            '_market_regime_notify_direction_change(mode, result, now_kst=now_kst)',
            publish,
        )
        self.assertIn('if mode in ("KOR", "USA"):', publish)
        self.assertNotIn('if mode != "USA":', publish)

        bos_start = self.runtime.index("def _market_regime_notify_structure_break(")
        bos_end = self.runtime.index("def _market_regime_publish_status(", bos_start)
        bos_observer = self.runtime[bos_start:bos_end]
        self.assertNotIn("send_telegram_message", bos_observer)
        self.assertIn("log_to_file", bos_observer)

    def test_kor_context_keeps_k200f_samsung_hynix_and_us_context(self):
        self.assertIn("def _fetch_kis_kor_decision_snapshot(", self.market_data)
        self.assertIn("inquire-time-fuopchartprice", self.market_data)
        self.assertIn('"futures": None', self.market_data)
        self.assertIn('"stocks": {"SAMSUNG": None, "SK_HYNIX": None}', self.market_data)
        self.assertIn('"K200F"', self.market_data)
        self.assertIn('"005930"', self.market_data)
        self.assertIn('"000660"', self.market_data)
        self.assertIn('("SAMSUNG", "005930")', self.market_data)
        self.assertIn('("SK_HYNIX", "000660")', self.market_data)
        self.assertIn("fetch_simple_us_market_snapshot", self.market_data)
        self.assertIn("def _market_regime_fetch_kor_us_context(", self.market_data)
        self.assertIn("def _refresh_usa_symbol_market_db(", self.market_data)
        self.assertIn("def _market_regime_fetch_shared_usa_snapshot(", self.market_data)
        self.assertIn("_market_regime_fetch_shared_usa_snapshot(", self.market_data)
        self.assertNotIn('"us_market_snapshot"', self.market_data)
        self.assertIn("symbol_market_db", self.server)

    def test_all_usa_etf_route_fetch_diagnostics_are_reported(self):
        runtime = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
        market_data = (ROOT / "market_data_runtime.py").read_text(encoding="utf-8")

        # USA direction diagnostics cover QQQ/SOXX/VIXY; the separate KOR
        # context may still use the legacy macro ETF rows.
        self.assertIn('if isinstance(route_diagnostics, list):', runtime)
        self.assertIn('("5m", "five_minute_fetch")', runtime)
        self.assertIn('("1m", "one_minute_fetch")', runtime)
        self.assertIn('source_errors.get(f"ETF:{key}")', runtime)
        self.assertIn('elif exchange_errors:', market_data)
        self.assertIn('대체 경로 사용/일부 조회 실패', market_data)

    def test_retired_parallel_trade_and_local_ai_workers_are_absent(self):
        for marker in (
            "def _evaluate_usa_nq_soxl_entry_risk(",
            "def _evaluate_usa_macro_stall_filter(",
            "usa_macro_mood_monitor_thread",
            "def run_local_ai_brain(",
            "google.generativeai",
            "generativelanguage",
        ):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.server)

    def test_usa_structure_direction_overrides_conflicting_composite_direction(self):
        from market_regime_runtime import _market_regime_usa_structure_direction_result

        result = _market_regime_usa_structure_direction_result({
            "direction": "BEARISH",
            "status": "PARTIAL",
            "score": -28.5,
            "confidence": 75.0,
            "swing_structure_trade": {
                "market_direction": "BULLISH",
                "market_direction_reason": "SOXX HH/HL",
                "source_key": "SOXX:100",
            },
        })
        self.assertEqual(result["direction"], "BULLISH")
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["direction_source"], "SOXX_STRUCTURE")
        self.assertEqual(result["data_key"], "SOXX:100")
        self.assertEqual(result["composite_reference"]["direction"], "BEARISH")
        self.assertEqual(result["composite_reference"]["score"], -28.5)

    def test_usa_structure_direction_waits_when_soxx_is_unconfirmed(self):
        from market_regime_runtime import _market_regime_usa_structure_direction_result

        result = _market_regime_usa_structure_direction_result({
            "direction": "BEARISH",
            "status": "READY",
            "score": -30.0,
            "confidence": 80.0,
            "swing_structure_trade": {
                "market_direction": "WAIT",
                "reason": "SOXX 구조 불일치/미확정",
            },
        })
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["status"], "WAIT")
        self.assertEqual(result["composite_reference"]["direction"], "BEARISH")

    def test_version_matches_the_source_declaration(self):
        version_line = next(line for line in self.server.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", self.server.splitlines()[:10])
        for source in (
            (ROOT / "decision_engine.py").read_text(encoding="utf-8"),
            (ROOT / "forecast_engine.py").read_text(encoding="utf-8"),
        ):
            self.assertIn(f'VERSION = "{version}"', source)


    def test_vixy_cache_policy_is_bounded_to_same_cycle_and_five_minutes(self):
        self.assertIn("USA_SWING_VIXY_CACHE_MAX_BAR_AGE_SEC = 300.0", self.runtime)
        self.assertIn("USA_SWING_VIXY_LIVE_MAX_BAR_AGE_SEC = 180.0", self.runtime)
        self.assertIn("cycle_key=cycle_key", self.runtime)
        self.assertIn("이전 거래일 데이터 재사용 차단", self.runtime)
        self.assertIn("vixy_price_is_fresh=vixy_price_is_fresh", self.runtime)
        self.assertIn("공식 방향·진입·청산 판정에는 미반영", self.runtime)
        self.assertIn("참고 표시 전용", self.runtime)
        strategy = (ROOT / "swing_structure_trade.py").read_text(encoding="utf-8")
        self.assertIn('if not vixy_price_is_fresh:', strategy)
        self.assertIn('vixy["break_above_hh"] = False', strategy)
        self.assertIn('vixy["break_below_ll"] = False', strategy)

    def test_usa_swing_trade_basis_helper_is_exported_to_server_namespace(self):
        from market_regime_runtime import install_market_regime_runtime

        namespace = {}
        namespace.update(install_market_regime_runtime(namespace))
        helper = namespace.get("_market_regime_usa_swing_trade_basis_line")
        self.assertTrue(callable(helper))
        line = helper({
            "market_direction": "BULLISH",
            "soxx": {
                "structure_pattern": "HH_HL",
                "bullish_setup": True,
                "bullish_breakout": False,
                "latest_hh": {"price": 100.0},
            },
            "vixy": {"structure_pattern": "LH_LL", "bearish_setup": True},
            "trade_signal": {"entry": {}, "exit_by_direction": {}},
        })
        self.assertIn("BULLISH", line)
        self.assertIn("SOXX=HH/HL", line)

    def test_usa_status_log_shows_soxx_vixy_structure_trade_basis(self):
        from market_regime_runtime import _market_regime_usa_swing_trade_basis_line

        signal = {
            "ready": True,
            "entry_direction": "BEARISH",
            "exit_bullish_position": False,
            "exit_bearish_position": False,
            "soxx": {
                "ready": True,
                "structure_pattern": "LH_LL",
                "bearish_setup": True,
                "bearish_breakdown": True,
                "latest_ll": {"price": 129.25},
            },
            "vixy": {
                "ready": True,
                "structure_pattern": "HH_HL",
                "bullish_setup": True,
            },
            "trade_signal": {
                "entry": {"direction": "BEARISH", "ticker": "SOXS"},
                "exit_by_direction": {},
            },
        }
        line = _market_regime_usa_swing_trade_basis_line(signal)

        self.assertIn("SOXX=LH/LL(LL $129.25 구조 확정)", line)
        self.assertIn("VIXY=HH/HL(참고 HH/HL 구조·방향 판정 미반영)", line)
        self.assertIn("SOXX 순방향 신호=매도 (BEARISH)", line)
        self.assertIn("매수 대상 ETF=SOXS (새 구조 확정 즉시 신호)", line)
        self.assertEqual(len(line.splitlines()), 1)
        self.assertIn(
            '_market_regime_usa_swing_trade_basis_line(',
            self.runtime,
        )
        self.assertIn('if mode == "USA":', self.runtime)

    def test_usa_status_log_explains_unconfirmed_structure_and_inverse_vixy(self):
        from market_regime_runtime import _market_regime_usa_swing_trade_basis_line

        signal = {
            "ready": True,
            "entry_direction": "",
            "exit_bullish_position": False,
            "exit_bearish_position": False,
            "soxx": {
                "ready": True,
                "structure_pattern": "LH_LL",
                "bearish_setup": False,
                "bearish_breakdown": False,
                "latest_ll": {"price": 129.25},
            },
            "vixy": {
                "ready": True,
                "structure_pattern": "LH_LL",
                "bearish_setup": True,
            },
            "trade_signal": {"entry": {}, "exit_by_direction": {}},
        }
        line = _market_regime_usa_swing_trade_basis_line(signal)

        self.assertIn("SOXX=LH/LL(공식 방향 구조 미확정:", line)
        self.assertIn("VIXY=LH/LL(참고 LH/LL 구조·방향 판정 미반영)", line)
        self.assertIn("신규 진입 대기(SOXX 구조 미확정)", line)

    def test_usa_status_log_includes_triggered_structure_exit_reason(self):
        from market_regime_runtime import _market_regime_usa_swing_trade_basis_line

        signal = {
            "ready": True,
            "entry_direction": "",
            "exit_bullish_position": False,
            "exit_bearish_position": True,
            "soxx": {
                "ready": True,
                "structure_pattern": "LH_LL",
                "bearish_setup": True,
                "bearish_breakdown": False,
                "latest_ll": {"price": 129.25},
            },
            "vixy": {"ready": True, "structure_pattern": "HH_HL", "bullish_setup": True},
            "trade_signal": {
                "entry": {},
                "exit_by_direction": {
                    "BEARISH": {
                        "triggered": True,
                        "reason": "SOXX 최근 LH 저항선 상향 돌파 $131.20",
                    }
                },
            },
        }
        line = _market_regime_usa_swing_trade_basis_line(signal)

        self.assertIn("SOXS 청산조건=SOXX 최근 LH 저항선 상향 돌파 $131.20", line)


if __name__ == "__main__":
    unittest.main()
