"""Regression tests for the extracted server runtime modules."""
import unittest

from server_runtime_binding import bind_server_function
from runtime_loop import install_runtime_loop
from telegram_commands_runtime import install_telegram_commands
from market_regime_runtime import install_market_regime_runtime
from position_exit_runtime import install_position_exit_runtime
from order_execution_runtime import install_order_execution_runtime


class ServerRuntimeModuleTests(unittest.TestCase):
    def test_rebound_function_uses_the_original_server_namespace(self):
        source_globals = {"SHARED_VALUE": "module"}
        exec("def read_value():\n    return SHARED_VALUE\n", source_globals)
        server_namespace = {"SHARED_VALUE": "server"}
        rebound = bind_server_function(source_globals["read_value"], server_namespace)

        self.assertIs(rebound.__globals__, server_namespace)
        self.assertEqual(rebound(), "server")

    def test_runtime_loop_installs_data_thread(self):
        installed = install_runtime_loop({})
        self.assertEqual(set(installed), {"data_thread"})
        self.assertEqual(installed["data_thread"].__name__, "data_thread")

    def test_telegram_module_installs_command_handler(self):
        installed = install_telegram_commands({})
        self.assertEqual(set(installed), {"handle_telegram_command"})
        self.assertEqual(installed["handle_telegram_command"].__name__, "handle_telegram_command")

    def test_market_regime_runtime_installs_both_market_workers(self):
        installed = install_market_regime_runtime({})
        self.assertIn("_market_regime_kor_tick", installed)
        self.assertIn("_market_regime_usa_tick", installed)
        self.assertIn("_market_regime_apply_direction", installed)
        self.assertIn("usa_market_regime_thread", installed)

    def test_position_exit_module_installs_bos_exit_handler(self):
        installed = install_position_exit_runtime({})
        self.assertEqual(set(installed), {"_fast_stochastic_process_live_exit"})

    def test_order_module_installs_broker_execution_functions(self):
        installed = install_order_execution_runtime({})
        self.assertEqual(
            set(installed),
            {"execute_buy", "execute_decision", "_execute_order_impl", "execute_order"},
        )


if __name__ == "__main__":
    unittest.main()
