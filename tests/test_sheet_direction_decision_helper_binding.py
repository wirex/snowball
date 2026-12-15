"""Regression coverage for TRADING direction worksheet helper binding."""
import unittest

from telegram_notification_runtime import install_telegram_notification_runtime


class TestSheetDirectionDecisionHelperBinding(unittest.TestCase):
    def test_helper_is_exported_into_shared_server_namespace(self):
        namespace = {"__name__": "test_server_runtime"}
        installed = install_telegram_notification_runtime(namespace)
        namespace.update(installed)

        self.assertIn("_sheet_direction_decision_value", installed)
        self.assertIs(
            installed["log_to_all"].__globals__["_sheet_direction_decision_value"],
            installed["_sheet_direction_decision_value"],
        )

    def test_official_direction_maps_to_worksheet_action(self):
        namespace = {"__name__": "test_server_runtime"}
        installed = install_telegram_notification_runtime(namespace)
        namespace.update(installed)
        helper = installed["_sheet_direction_decision_value"]

        self.assertEqual(helper("BULLISH", True), "BUY")
        self.assertEqual(helper("BEARISH", True), "SELL")
        self.assertEqual(helper("WAIT", True), "WAIT")
        self.assertEqual(helper("BULLISH", False), "")


if __name__ == "__main__":
    unittest.main()
