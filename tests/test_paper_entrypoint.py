import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PaperEntrypointTests(unittest.TestCase):
    def test_paper_is_versioned_clone_and_does_not_start_live_workers(self):
        paper = (ROOT / "paper.py").read_text(encoding="utf-8")
        server = (ROOT / "server.py").read_text(encoding="utf-8")

        self.assertIn('VERSION = "12.04.11"', paper)
        self.assertIn('VERSION = "12.04.10"', server)
        self.assertIn("PAPER_ONLY = True", paper)
        self.assertIn("paper_orb_engine", paper)
        self.assertIn("fetch_usa_kis_minute_dataframe(", paper)
        self.assertIn("_blocked_live_order", paper)

        main = paper.rsplit('if __name__ == "__main__":', 1)[1]
        self.assertIn("_paper_orb_run()", main)
        self.assertNotIn("t_kor_decision.start()", main)
        self.assertNotIn("t_usa_regime.start()", main)
        self.assertNotIn("telegram_command_thread.start()", main)
        self.assertNotIn("execute_buy(", main)
        self.assertNotIn("execute_order(", main)

    def test_paper_uses_paper_specific_state_and_logging_paths(self):
        paper = (ROOT / "paper.py").read_text(encoding="utf-8")
        self.assertIn('"paper_orb_state.json"', paper)
        self.assertIn('"paper_orb.log"', paper)
        self.assertIn('"TELEGRAM_TOKEN"', paper)
        self.assertIn('"CHAT_ID"', paper)


if __name__ == "__main__":
    unittest.main()
