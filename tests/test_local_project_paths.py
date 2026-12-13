from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")


class LocalProjectPathTests(unittest.TestCase):
    def test_runtime_root_is_derived_from_server_file_location(self):
        self.assertIn('SYS_DIR = os.path.dirname(os.path.abspath(__file__))', SERVER)
        for name in ("CONFIG_PATH", "SERVICE_ACCOUNT", "STATE_PATH", "DAILY_RISK_STATE_PATH", "LOG_DIR", "AUTO_MODE_STATE_PATH"):
            self.assertRegex(SERVER, rf"{name} = os.path.join\(SYS_DIR,")

    def test_usa_buffer_is_stored_under_project_root(self):
        self.assertIn('BUFFER_FILE = os.path.join(SYS_DIR, "usa_buffer.json")', SERVER)

    def test_legacy_report_defaults_to_project_root_not_user_home(self):
        source = (ROOT / "old" / "ai_impact_report_v3.py").read_text(encoding="utf-8")
        self.assertIn('PROJECT_DIR = Path(__file__).resolve().parents[1]', source)
        self.assertIn('PROJECT_DIR / "kis_csv_data"', source)
        self.assertNotIn('Path.home() / "src" / "trading"', source)

    def test_backtest_config_defaults_to_project_root(self):
        source = (ROOT / "scripts" / "backtests" / "daymarket_afterhours_backtest.py").read_text(encoding="utf-8")
        self.assertIn('PROJECT_DIR = Path(__file__).resolve().parents[2]', source)
        self.assertIn('default=str(PROJECT_DIR / "config.json")', source)

    def test_no_machine_specific_path_in_active_runtime_sources(self):
        active = [p for p in ROOT.glob("*.py") if p.name != "server.py"] + [ROOT / "server.py"]
        for path in active:
            self.assertNotIn("/Users/wirex/src/trading", path.read_text(encoding="utf-8"), str(path))


if __name__ == "__main__":
    unittest.main()
