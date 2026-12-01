"""Regression tests for legacy position adoption into the Decision Engine ledger."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "server.py").read_text(encoding="utf-8")


class LegacyPositionAdoptionTests(unittest.TestCase):
    def test_version_is_current(self):
        version_line = next(line for line in SOURCE.splitlines() if line.startswith('VERSION = "'))
        version = version_line.split('"')[1]
        self.assertRegex(version, r"^\d{1,2}\.\d{2}\.\d{2}$")
        self.assertIn(f"# Version: {version}", SOURCE.splitlines()[:10])

    def test_monitor_calls_the_migration_before_reading_managed_position(self):
        poll = SOURCE[SOURCE.index("def _decision_engine_poll_positions("):]
        self.assertLess(
            poll.index("_daily_single_trade_adopt_legacy_position(mode, state, now_kst)"),
            poll.index('position = (state.get("positions") or {}).get(mode)'),
        )

    def test_migration_uses_market_specific_legacy_ledgers(self):
        start = SOURCE.index("def _daily_single_trade_adopt_legacy_position(")
        end = SOURCE.index("def _decision_engine_poll_positions(", start)
        helper = SOURCE[start:end]
        self.assertIn('_legacy_kor_position_state_load()', helper)
        self.assertIn('_usa_soxx_orb_load_state()', helper)
        self.assertIn('_usa_soxx_orb_reconcile_pending(legacy_state)', helper)

    def test_legacy_kor_state_is_read_only_and_keeps_the_original_file_for_migration(self):
        self.assertIn('LEGACY_KOR_POSITION_STATE_PATH = os.path.join(SYS_DIR, "kor_vwap_strategy_state.json")', SOURCE)
        loader_start = SOURCE.index("def _legacy_kor_position_state_load():")
        loader_end = SOURCE.index("def _kor_account_holdings(", loader_start)
        loader = SOURCE[loader_start:loader_end]
        self.assertIn("read_json_state_file(LEGACY_KOR_POSITION_STATE_PATH)", loader)
        self.assertNotIn("write_json_state_file_atomic", loader)

    def test_manual_positions_and_unverified_holdings_are_never_adopted(self):
        start = SOURCE.index("def _daily_single_trade_adopt_legacy_position(")
        end = SOURCE.index("def _decision_engine_poll_positions(", start)
        helper = SOURCE[start:end]
        self.assertIn("ticker in manual_tickers or ticker in protected_tickers", helper)
        self.assertIn("holdings = _decision_engine_market_holdings(mode)", helper)
        self.assertIn("if actual_qty <= 0:", helper)
        self.assertIn("if entry_price <= 0:", helper)

    def test_migration_persists_a_single_live_position_without_replacing_pending_orders(self):
        start = SOURCE.index("def _daily_single_trade_adopt_legacy_position(")
        end = SOURCE.index("def _decision_engine_poll_positions(", start)
        helper = SOURCE[start:end]
        self.assertIn('if isinstance((state.get("pending_orders") or {}).get(mode), dict):', helper)
        self.assertIn('state["positions"][mode] = position', helper)
        self.assertIn("if not _decision_engine_trade_state_save():", helper)
        self.assertIn('"legacy_source": legacy_source', helper)


if __name__ == "__main__":
    unittest.main()
