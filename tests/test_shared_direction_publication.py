"""Regression tests for one shared official direction event across Telegram and TRADING."""
import ast
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
TELEGRAM = (ROOT / "telegram_notification_runtime.py").read_text(encoding="utf-8")
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")


def _top_level_function(source, name, namespace=None):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == name
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = dict(namespace or {})
    exec(compile(module, f"<{name}>", "exec"), namespace)
    return namespace[name]


def _block(source, start, end):
    begin = source.index(start)
    finish = source.index(end, begin)
    return source[begin:finish]


class SharedDirectionPublicationTests(unittest.TestCase):
    def test_official_direction_to_decision_mapping_is_bidirectional(self):
        action = _top_level_function(REGIME, "_market_regime_direction_action")
        self.assertEqual(action("BULLISH"), "BUY")
        self.assertEqual(action("BEARISH"), "SELL")
        self.assertEqual(action("BULLISH", "USA"), "BUY SOXL")
        self.assertEqual(action("BEARISH", "USA"), "BUY SOXS")
        self.assertEqual(action("WAIT", "USA"), "WAIT")
        self.assertEqual(action("BULLISH", "KOR"), "BUY")
        self.assertEqual(action("BEARISH", "KOR"), "SELL")
        self.assertEqual(action("WAIT"), "WAIT")
        self.assertEqual(action("NEUTRAL"), "WAIT")

    def test_status_builder_prints_action_for_both_official_directions(self):
        self.assertIn('f"매매 = {target} | {symbol} {price:,.2f} | "', REGIME)
        self.assertIn('"SOXL BUY" if direction == "BULLISH" else "SOXS BUY"', REGIME)
        self.assertIn('"KODEX 레버리지 BUY" if direction == "BULLISH" else "KODEX 인버스 BUY"', REGIME)

    def test_publisher_fans_out_the_same_message_object_to_sheet_and_telegram(self):
        publisher = _block(
            REGIME,
            "def _market_regime_publish_status(",
            "\ndef _market_regime_try_buy(",
        )
        self.assertIn("message,", publisher)
        self.assertIn("sheet_writer(", publisher)
        self.assertIn("telegram_sender(message, apply_direction_light=False)", publisher)
        self.assertIn("_DIRECTION_CANONICAL_MESSAGES", publisher)
        self.assertIn("_DIRECTION_TELEGRAM_LAST_SIGNATURES", publisher)
        self.assertIn("_DIRECTION_TELEGRAM_PENDING_SIGNATURES", publisher)

    def test_kor_data_wait_direction_rows_have_five_minute_regular_session_heartbeat(self):
        publisher = _block(
            REGIME,
            "def _market_regime_publish_status(",
            "\ndef _market_regime_try_buy(",
        )
        self.assertIn('"_DIRECTION_SHEET_LAST_WRITE_TS"', publisher)
        self.assertIn('publication_status == "DATA_WAIT"', publisher)
        self.assertIn("now_write_ts - last_write_ts >= 300.0", publisher)
        self.assertIn("now_kst.weekday() < 5", publisher)
        self.assertIn('now_kst.strftime("%Y-%m-%d") not in KOR_HOLIDAYS', publisher)
        self.assertIn("dtime(9, 0)", publisher)
        self.assertIn("dtime(15, 30)", publisher)
        self.assertIn("signature_changed", publisher)
        self.assertIn("or kor_data_wait_heartbeat", publisher)
        self.assertIn("last_write_timestamps[mode] = now_write_ts", publisher)

    def test_usa_ready_and_data_wait_direction_rows_have_five_minute_heartbeat(self):
        publisher = _block(
            REGIME,
            "def _market_regime_publish_status(",
            "\ndef _market_regime_try_buy(",
        )
        self.assertIn('mode == "USA"', publisher)
        self.assertIn('publication_status in {"READY", "DATA_WAIT"}', publisher)
        self.assertIn("now_write_ts - last_write_ts >= 300.0", publisher)
        self.assertIn("signature_changed", publisher)
        self.assertIn("or kor_data_wait_heartbeat", publisher)
        self.assertIn("or usa_direction_heartbeat", publisher)
        self.assertIn("last_write_timestamps[mode] = now_write_ts", publisher)

    def test_official_direction_uses_one_shared_status_message_without_legacy_timing_notifier(self):
        publisher = _block(
            REGIME,
            "def _market_regime_publish_status(",
            "\ndef _market_regime_try_buy(",
        )
        self.assertNotIn("def _market_regime_notify_direction_change(", REGIME)
        self.assertNotIn("_market_regime_notify_direction_change(", publisher)
        self.assertIn("_market_regime_status_message(", publisher)
        self.assertIn("sheet_writer(", publisher)
        self.assertIn("telegram_sender(message, apply_direction_light=False)", publisher)

    def test_telegram_and_sheet_allow_single_strategy_plugin_direction_status(self):
        telegram_allow = _top_level_function(
            TELEGRAM, "_is_telegram_official_direction_status"
        )
        sheet_allow = _top_level_function(
            TELEGRAM, "_is_official_direction_sheet_row", {"re": re}
        )
        message = (
            "🟢 [KOR] [DIRECTION] [KOR_BOS_3M_ONLY_V1] 공식 방향: BULLISH\n"
            "• 매매 결정: KODEX 레버리지 BUY"
        )
        self.assertTrue(telegram_allow(message))
        self.assertTrue(sheet_allow(message))
        self.assertTrue(
            telegram_allow("🔴 [USA] [DIRECTION] [USA_BOS_3M_ONLY_V1] 공식 방향: BEARISH")
        )
        self.assertTrue(
            telegram_allow("🟢 [KOR] [DIRECTION] [KOR_BOS_3M_ONLY_V1] 공식 방향: BULLISH")
        )
        self.assertTrue(
            sheet_allow("🔴 [KOR] [DIRECTION] [KOR_BOS_3M_ONLY_V1] 공식 방향: BEARISH")
        )
        for icon, direction in (("🟢", "BULLISH"), ("🔴", "BEARISH"), ("🟡", "WAIT"), ("🔵", "WAIT")):
            message = (
                f"{icon} [USA] [DIRECTION] "
                f"[USA_BOS_3M_ONLY_V1] 공식 방향: {direction}"
            )
            self.assertTrue(telegram_allow(message), message)
            self.assertTrue(sheet_allow(message), message)
        rapid_message = (
            "⚠️ [USA SOXX RAPID RISK] 관찰방향=BEARISH — 공식 방향 아님"
        )
        self.assertFalse(telegram_allow(rapid_message))
        self.assertFalse(sheet_allow(rapid_message))
        retired_rapid_message = (
            "🚨 [USA] [DIRECTION] [USA_RAPID_FIRST_CONSENSUS_V1] 공식 방향: BULLISH"
        )
        self.assertFalse(telegram_allow(retired_rapid_message))
        self.assertFalse(sheet_allow(retired_rapid_message))
        self.assertFalse(
            telegram_allow("ℹ️ [USA] [MARKET CONTEXT] COMMON_PATTERN_ENGINE_V1")
        )
        self.assertFalse(
            sheet_allow("ℹ️ [USA] [MARKET CONTEXT] COMMON_PATTERN_ENGINE_V1")
        )

    def test_usa_status_builder_emits_the_engine_marker_required_by_both_destinations(self):
        self.assertIn(
            'f"{direction_light} [{mode}] [DIRECTION] [{algorithm}]',
            REGIME,
        )
        self.assertIn('"USA_BOS_3M_ONLY_V1"', REGIME)
        self.assertIn('"KOR_BOS_3M_ONLY_V1"', REGIME)

    def test_sheet_decision_formatter_is_exported_to_the_rebound_server_namespace(self):
        tree = ast.parse(TELEGRAM)
        installer = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "install_telegram_notification_runtime"
        )
        names = next(
            node.value for node in installer.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "names" for target in node.targets)
        )
        exported = {
            item.value for item in names.elts
            if isinstance(item, ast.Constant) and isinstance(item.value, str)
        }
        self.assertIn("_sheet_direction_decision_value", exported)


    def test_sheet_direction_algorithm_uses_market_specific_bos_identifier(self):
        classifier = _block(
            TELEGRAM,
            "    def _sheet_direction_algorithm_for_message(message):",
            "    sheet_direction_algorithm = _sheet_direction_algorithm_for_message(log_msg)",
        )
        self.assertIn("or is_buy_signal_row", classifier)
        self.assertIn("is_direction_row or is_market_timing_row", classifier)
        self.assertIn("return title_match.group(1).upper()", classifier)
        self.assertIn("return strategy_match.group(1).upper()", classifier)
        self.assertNotIn("DECISION_ENGINE", classifier)
        self.assertNotIn('return "PATTERN_DETECT_V1"', classifier)
        self.assertNotIn('return "COMMON_PATTERN_ENGINE_V1"', classifier)
        self.assertNotIn('return "VERTEX_DETECTION_V3"', classifier)

    def test_startup_restore_is_a_worksheet_direction_row_with_wait_trade_action(self):
        self.assertIn('re.search(r"\\[STARTUP DIRECTION\\]", log_msg, flags=re.IGNORECASE)', TELEGRAM)
        self.assertIn("or is_start_direction_row", TELEGRAM)
        self.assertIn('sheet_decision_direction = "WAIT" if is_start_direction_row else event_trend_direction', TELEGRAM)
    def test_version_declarations_match_release(self):
        version_line = next(line for line in SERVER.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        expected = (
            "market_regime_runtime.py",
            "telegram_notification_runtime.py",
            "strategy_plugin.py",
            "trading_strategy.py",
        )
        for path in expected:
            source = (ROOT / path).read_text(encoding="utf-8")
            self.assertIn(f'VERSION = "{version}"', source, path)
        self.assertIn(f"# Version: {version}", SERVER.splitlines()[:10])


if __name__ == "__main__":
    unittest.main()