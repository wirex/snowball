"""Regression checks for the retired automatic Naver observer path."""

from pathlib import Path
import unittest


class TestAutomaticNaverObserverRemoved(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server_source = (
            Path(__file__).resolve().parents[1] / "server.py"
        ).read_text(encoding="utf-8")

    def test_ema_cross_does_not_queue_naver_briefing(self):
        self.assertNotIn("_queue_naver_ai_cross_briefing", self.server_source)
        self.assertNotIn("[NAVER CROSS BRIEFING]", self.server_source)

    def test_gainz_events_do_not_queue_naver_rechecks(self):
        self.assertNotIn("_queue_gainzalgo_naver_recheck", self.server_source)
        self.assertNotIn("_GAINZALGO_NAVER_RECHECK_QUEUE", self.server_source)

    def test_naver_background_observer_is_not_started(self):
        self.assertNotIn("naver_signal_observer_thread", self.server_source)
        self.assertNotIn("NaverSignalObserver", self.server_source)

    def test_manual_ai_naver_context_is_removed(self):
        self.assertNotIn("def _fetch_naver_ai_briefing_for_manual_ai(", self.server_source)
        self.assertNotIn("_fetch_naver_ai_briefing_for_manual_ai(", self.server_source)


if __name__ == "__main__":
    unittest.main()
