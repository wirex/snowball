"""Startup must apply the worksheet-selected KOR/USA market to runtime globals."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SERVER = (ROOT / "server.py").read_text(encoding="utf-8")


class StartupMarketModeRestoreTests(unittest.TestCase):
    def test_startup_syncs_sheet_settings_before_resolving_runtime_market_mode(self):
        start = SERVER.index('if __name__ == "__main__":')
        startup = SERVER[start:]
        sync_at = startup.index("sync_sheet_settings()")
        mode_at = startup.index("update_hybrid_market_mode()")
        self.assertLess(sync_at, mode_at)
        self.assertIn("update_hybrid_market_mode()", startup[:startup.index("except Exception as _startup_setting_error:")])
        self.assertIn('LIVE_CONFIG["CURRENT_MODE"]', SERVER)


if __name__ == "__main__":
    unittest.main()
