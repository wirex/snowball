"""Tests for the extracted KIS market-data adapter installer."""
import unittest

from market_data_runtime import install_market_data_runtime


EXPECTED = {
    "_kis_market_regime_pick", "_kis_market_regime_float", "_kis_market_regime_parse_bars", "_kis_market_regime_api_get", "_usa_market_regime_history_default", "_usa_market_regime_history_load", "_usa_market_regime_history_save", "_usa_market_regime_history_merge", "_fetch_kis_usa_instrument_snapshot", "_fetch_kis_usa_macro_etf_snapshots", "_fetch_kis_usa_simple_snapshot", "_fetch_kis_usa_market_regime_snapshot", "fetch_usa_kis_minute_dataframe", "fetch_market_dataframe"
}


class MarketDataRuntimeTests(unittest.TestCase):
    def test_installer_exports_all_kis_data_adapters(self):
        namespace = {"CONFIG": {"URL_BASE": "https://example.invalid"}}
        installed = install_market_data_runtime(namespace)
        namespace.update(installed)
        self.assertEqual(set(installed), EXPECTED)
        self.assertTrue(all(callable(function) for function in installed.values()))
        self.assertTrue(
            all(function.__globals__ is namespace for function in installed.values())
        )

    def test_pure_kis_row_helpers(self):
        namespace = {}
        installed = install_market_data_runtime(namespace)
        namespace.update(installed)
        pick = installed["_kis_market_regime_pick"]
        to_float = installed["_kis_market_regime_float"]
        self.assertEqual(pick({"SYMB": "SOXX"}, ["symb"]), "SOXX")
        self.assertEqual(to_float({"close": "1,234.50"}, ["close"]), 1234.5)
        self.assertIsNone(to_float({"close": "N/A"}, ["close"]))
    

if __name__ == "__main__":
    unittest.main()
