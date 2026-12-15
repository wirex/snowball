"""Regression tests for one shared official direction event across Telegram and TRADING."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
REGIME = (ROOT / "market_regime_runtime.py").read_text(encoding="utf-8")
TELEGRAM = (ROOT / "telegram_notification_runtime.py").read_text(encoding="utf-8")


def _top_level_function(source, name):
    tree = ast.parse(source)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == name
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {}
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
        self.assertEqual(action("WAIT"), "WAIT")
        self.assertEqual(action("NEUTRAL"), "WAIT")

    def test_status_builder_prints_action_for_both_official_directions(self):
        self.assertIn('f"• 매매 결정: {_market_regime_direction_action(final_signal)}"', REGIME)
        self.assertIn('f"• 매매 결정: {_market_regime_direction_action(direction)}"', REGIME)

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

    def test_official_direction_does_not_emit_a_separate_timing_message(self):
        notifier = _block(
            REGIME,
            "def _market_regime_notify_direction_change(",
            "\ndef _market_regime_publish_status(",
        )
        self.assertIn('direction_source == "PATTERN_DETECT_V1"', notifier)
        self.assertIn('direction_source == "VERTEX_DETECTION_V3"', notifier)
        self.assertIn("return False", notifier)

    def test_telegram_allows_official_direction_rows_and_keeps_bearish_soxs_context(self):
        sender = _block(
            TELEGRAM,
            "def send_telegram_message(",
            "\ndef _sheet_direction_decision_value(",
        )
        self.assertIn("or _telegram_decision_status", sender)
        self.assertIn("and not _telegram_decision_status", sender)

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

    def test_startup_restore_is_a_worksheet_direction_row_with_wait_trade_action(self):
        self.assertIn('re.search(r"\\[STARTUP DIRECTION\\]", log_msg, flags=re.IGNORECASE)', TELEGRAM)
        self.assertIn("or is_start_direction_row", TELEGRAM)
        self.assertIn('sheet_decision_direction = "WAIT" if is_start_direction_row else event_trend_direction', TELEGRAM)
    def test_version_declarations_match_release(self):
        for path in (
            "server.py",
            "decision_engine.py",
            "forecast_engine.py",
            "market_regime_runtime.py",
            "market_regime_sheet_runtime.py",
            "telegram_notification_runtime.py",
        ):
            source = (ROOT / path).read_text(encoding="utf-8")
            self.assertIn('VERSION = "12.15.25"', source, path)
        server = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("# Version: 12.15.25", server)


if __name__ == "__main__":
    unittest.main()
