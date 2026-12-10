"""Tests for SOXX-only official direction with optional VIXY diagnostics."""
import unittest

from swing_structure_trade import (
    analyze_swing_structure,
    analyze_usa_swing_trade_structure,
)
from trade_signal_contract import format_strategy_snapshot, is_strategy_signal


def _bars(closes, start=1_800_000_000.0):
    return [
        {
            "timestamp": start + index * 60.0,
            "open": close,
            "high": close + 0.10,
            "low": close - 0.10,
            "close": close,
            "volume": 1000.0,
        }
        for index, close in enumerate(closes)
    ]


def _mirror(closes, base=200.0):
    return [base - value for value in closes]


def _pivot_bars(previous_high, latest_high, previous_low=128.20, latest_low=128.04):
    rows = []
    for index in range(13):
        high = 128.30
        low = 128.25
        if index == 3:
            high = previous_high
        elif index == 9:
            high = latest_high
        if index == 5:
            low = previous_low
        elif index == 11:
            low = latest_low
        rows.append({
            "timestamp": 1_800_000_000.0 + index * 60.0,
            "open": 128.275,
            "high": high,
            "low": low,
            "close": 128.275,
            "volume": 1000.0,
        })
    return rows


class SwingStructureTradeTests(unittest.TestCase):
    def setUp(self):
        # A confirmed HH is followed by a higher low. Price above 105 is the
        # breakout point shown in the user's chart.
        self.soxx_bullish = _bars([
            100, 101, 103, 101, 100, 101, 102, 105, 102, 101, 102, 101, 100,
        ])
        # VIXY forms LH/LL here; it is retained only as reference evidence.
        self.vixy_bullish = _bars([
            30, 32, 33, 31, 30, 29, 30, 31, 32, 30, 29, 28, 27,
            28, 29, 28.5, 28, 27.5, 27, 26, 25,
        ])

    def test_bullish_entry_uses_confirmed_soxx_hh_hl_structure(self):
        signal = analyze_usa_swing_trade_structure(
            self.soxx_bullish,
            self.vixy_bullish,
            soxx_price=105.20,
            vixy_price=25.50,
        )
        self.assertTrue(signal["ready"])
        self.assertEqual(signal["soxx"]["structure_pattern"], "HH_HL")
        self.assertEqual(signal["vixy"]["structure_pattern"], "LH_LL")
        self.assertTrue(signal["soxx"]["bullish_setup"])
        self.assertEqual(signal["market_direction"], "BULLISH")
        self.assertEqual(signal["market_direction_reason"], "SOXX HH/HL")
        self.assertEqual(signal["entry_direction"], "BULLISH")
        self.assertEqual(signal["vixy_market_direction"], "BULLISH")

    def test_completed_swing_analysis_returns_the_common_strategy_contract(self):
        signal = analyze_usa_swing_trade_structure(
            self.soxx_bullish,
            self.vixy_bullish,
            soxx_price=105.20,
            vixy_price=25.50,
            source_key="SOXX:1800000000",
        )
        strategy_signal = signal["trade_signal"]
        self.assertTrue(is_strategy_signal(strategy_signal))
        self.assertEqual(
            strategy_signal["strategy_id"],
            "SOXX_STRUCTURE_EDGE_V1",
        )
        self.assertEqual(strategy_signal["source_key"], "SOXX:1800000000")
        self.assertEqual(strategy_signal["entry"]["direction"], "BULLISH")
        self.assertEqual(strategy_signal["entry"]["ticker"], "SOXL")
        self.assertEqual(strategy_signal["exit_by_direction"]["BULLISH"]["reason_code"], "")
        self.assertFalse(signal["exit_bullish_position"])
        self.assertEqual(
            [item["symbol"] for item in strategy_signal["evidence"]["observations"]],
            ["SOXX"],
        )

    def test_wait_signal_keeps_the_same_strategy_identifier(self):
        signal = analyze_usa_swing_trade_structure(
            self.soxx_bullish[:8],
            self.vixy_bullish,
            soxx_price=105.20,
            vixy_price=25.50,
            source_key="",
        )
        strategy_signal = signal["trade_signal"]
        self.assertTrue(is_strategy_signal(strategy_signal))
        self.assertEqual(strategy_signal["strategy_id"], "SOXX_STRUCTURE_EDGE_V1")
        self.assertEqual(strategy_signal["status"], "WAIT")

    def test_bullish_entry_does_not_wait_for_hh_bos(self):
        signal = analyze_usa_swing_trade_structure(
            self.soxx_bullish,
            self.vixy_bullish,
            soxx_price=104.90,
            vixy_price=25.50,
        )
        self.assertEqual(signal["soxx"]["structure_pattern"], "HH_HL")
        self.assertFalse(signal["soxx"]["bullish_breakout"])
        self.assertEqual(signal["market_direction"], "BULLISH")
        self.assertEqual(signal["entry_direction"], "BULLISH")
        self.assertEqual(
            signal["trade_signal"]["entry"]["reason_code"],
            "SOXX_HH_HL_STRUCTURE",
        )

    def test_vixy_structure_disagreement_does_not_change_soxx_direction(self):
        signal = analyze_usa_swing_trade_structure(
            self.soxx_bullish,
            self.soxx_bullish,
            soxx_price=104.90,
            vixy_price=104.90,
        )
        self.assertEqual(signal["market_direction"], "BULLISH")
        self.assertEqual(signal["market_direction_reason"], "SOXX HH/HL")
        self.assertEqual(signal["vixy_market_direction"], "BEARISH")
        self.assertEqual(signal["entry_direction"], "BULLISH")

    def test_vixy_structure_does_not_gate_soxx_breakout(self):
        signal = analyze_usa_swing_trade_structure(
            self.soxx_bullish,
            self.soxx_bullish,
            soxx_price=105.20,
            vixy_price=105.20,
        )
        self.assertTrue(signal["soxx"]["bullish_breakout"])
        self.assertNotEqual(signal["vixy_market_direction"], "BULLISH")
        self.assertEqual(signal["entry_direction"], "BULLISH")

    def test_bearish_entry_uses_confirmed_soxx_lh_ll_without_bos(self):
        soxx_bearish = _bars(_mirror([100, 101, 103, 101, 100, 101, 102, 105, 102, 101, 102, 101, 100]))
        vixy_bearish = _bars(_mirror([
            30, 32, 33, 31, 30, 29, 30, 31, 32, 30, 29, 28, 27,
            28, 29, 28.5, 28, 27.5, 27, 26, 25,
        ]))
        signal = analyze_usa_swing_trade_structure(
            soxx_bearish,
            vixy_bearish,
            soxx_price=95.20,
            vixy_price=174.50,
        )
        self.assertTrue(signal["ready"])
        self.assertEqual(signal["soxx"]["structure_pattern"], "LH_LL")
        self.assertEqual(signal["vixy"]["structure_pattern"], "HH_HL")
        self.assertTrue(signal["soxx"]["bearish_setup"])
        self.assertEqual(signal["market_direction"], "BEARISH")
        self.assertEqual(signal["market_direction_reason"], "SOXX LH/LL")
        self.assertEqual(signal["entry_direction"], "BEARISH")
        self.assertFalse(signal["soxx"]["bearish_breakdown"])
        self.assertEqual(
            signal["trade_signal"]["entry"]["reason_code"],
            "SOXX_LH_LL_STRUCTURE",
        )
        self.assertIn("ORDER_BEAR=PASS", signal["soxx"]["diagnostic"])
        self.assertIn("BOS_LL=WAIT", signal["soxx"]["diagnostic"])
        formatted = format_strategy_snapshot(signal["trade_signal"])
        self.assertIn("SOXX_PIVOT LH_LL", formatted)
        self.assertIn("ORDER_BEAR=PASS", formatted)
        self.assertIn("BOS_LL=WAIT", formatted)

    def test_hl_support_price_break_alone_does_not_create_sell_signal(self):
        signal = analyze_usa_swing_trade_structure(
            self.soxx_bullish,
            self.vixy_bullish,
            soxx_price=100.70,
            vixy_price=25.50,
        )
        self.assertEqual(signal["soxx"]["structure_pattern"], "HH_HL")
        self.assertTrue(signal["soxx"]["break_below_hl"])
        self.assertFalse(signal["exit_bullish_position"])

    def test_lh_ll_is_ready_even_when_latest_ll_occurs_after_latest_lh(self):
        # H1(3) -> L1(6) -> H2(8) -> L2(14): chronology is diagnostic only.
        bars = _bars([
            100, 102, 106, 110, 107, 103, 99, 101, 105,
            104, 100, 94, 96, 92, 88, 90, 87,
        ])
        result = analyze_swing_structure(bars, 89.0)

        self.assertEqual(result["structure_pattern"], "LH_LL")
        self.assertTrue(result["bearish_setup"])
        self.assertTrue(result["ready"])
        self.assertFalse(result["pivot_order"]["bearish"])
        self.assertIn("ORDER_BEAR=NON_BLOCKING(PH=3<LL=14<LH=8)", result["diagnostic"])
        self.assertIn("BOS_LL=WAIT", result["diagnostic"])

        trade = analyze_usa_swing_trade_structure(
            bars, [], soxx_price=89.0, vixy_price=None,
            vixy_price_is_fresh=False,
        )
        self.assertEqual(trade["market_direction"], "BEARISH")
        self.assertEqual(trade["entry_direction"], "BEARISH")
        self.assertEqual(trade["trade_signal"]["entry"]["ticker"], "SOXS")

    def test_hh_hl_is_ready_even_when_latest_hh_occurs_after_latest_hl(self):
        # Mirrored pivots produce HH/HL labels with non-canonical chronology.
        bars = _bars(_mirror([
            100, 102, 106, 110, 107, 103, 99, 101, 105,
            104, 100, 94, 96, 92, 88, 90, 87,
        ]))
        result = analyze_swing_structure(bars, 111.0)

        self.assertEqual(result["structure_pattern"], "HH_HL")
        self.assertTrue(result["bullish_setup"])
        self.assertTrue(result["ready"])
        self.assertFalse(result["pivot_order"]["bullish"])
        self.assertIn("ORDER_BULL=NON_BLOCKING", result["diagnostic"])

        trade = analyze_usa_swing_trade_structure(
            bars, [], soxx_price=111.0, vixy_price=None,
            vixy_price_is_fresh=False,
        )
        self.assertEqual(trade["market_direction"], "BULLISH")
        self.assertEqual(trade["entry_direction"], "BULLISH")
        self.assertEqual(trade["trade_signal"]["entry"]["ticker"], "SOXL")

    def _soxx_bearish_bars(self):
        return _bars(_mirror([
            100, 101, 103, 101, 100, 101, 102, 105, 102, 101, 102, 101, 100,
        ]))

    def test_soxx_intrabar_lh_reclaim_is_observation_only(self):
        soxx_bearish = self._soxx_bearish_bars()[:-1]
        signal = analyze_usa_swing_trade_structure(
            soxx_bearish,
            [],
            soxx_price=99.20,
            vixy_price=None,
            vixy_price_is_fresh=False,
        )
        self.assertEqual(signal["soxx"]["structure_pattern"], "LH_LL")
        self.assertTrue(signal["soxx"]["break_above_lh_intrabar"])
        self.assertEqual(signal["soxx"]["break_above_lh_close_count"], 0)
        self.assertTrue(signal["soxx"]["break_above_lh_observation"])
        self.assertFalse(signal["soxx"]["break_above_lh"])
        self.assertFalse(signal["exit_bearish_position"])

    def test_one_completed_close_above_lh_is_only_first_confirmation(self):
        soxx_bearish = self._soxx_bearish_bars()
        signal = analyze_usa_swing_trade_structure(
            soxx_bearish,
            [],
            soxx_price=99.20,
            vixy_price=None,
            vixy_price_is_fresh=False,
        )
        self.assertTrue(signal["soxx"]["break_above_lh_intrabar"])
        self.assertEqual(signal["soxx"]["break_above_lh_close_count"], 1)
        self.assertTrue(signal["soxx"]["break_above_lh_candidate"])
        self.assertFalse(signal["soxx"]["break_above_lh"])
        self.assertFalse(signal["exit_bearish_position"])

    def test_two_completed_closes_above_lh_do_not_replace_hh_hl_structure(self):
        soxx_bearish = self._soxx_bearish_bars()
        last = soxx_bearish[-1]
        soxx_bearish.append({
            "timestamp": last["timestamp"] + 60.0,
            "open": 100.1,
            "high": 100.3,
            "low": 100.1,
            "close": 100.2,
            "volume": 1000.0,
        })
        signal = analyze_usa_swing_trade_structure(
            soxx_bearish,
            [],
            soxx_price=100.2,
            vixy_price=None,
            vixy_price_is_fresh=False,
        )
        self.assertEqual(signal["soxx"]["break_above_lh_close_count"], 2)
        self.assertTrue(signal["soxx"]["break_above_lh"])
        self.assertFalse(signal["exit_bearish_position"])
        self.assertEqual(
            signal["trade_signal"]["exit_by_direction"]["BEARISH"]["reason_code"],
            "",
        )

    def test_return_below_lh_cancels_live_reclaim_observation(self):
        signal = analyze_usa_swing_trade_structure(
            self._soxx_bearish_bars(),
            [],
            soxx_price=99.00,
            vixy_price=None,
            vixy_price_is_fresh=False,
        )
        self.assertEqual(signal["soxx"]["break_above_lh_close_count"], 1)
        self.assertFalse(signal["soxx"]["break_above_lh_intrabar"])
        self.assertFalse(signal["soxx"]["break_above_lh_candidate"])
        self.assertFalse(signal["soxx"]["break_above_lh_observation"])
        self.assertFalse(signal["exit_bearish_position"])

    def test_hh_hl_structure_does_not_exit_soxl_position(self):
        mixed_vixy = _bars([
            30, 32, 33, 31, 30, 31, 32, 31, 29, 30, 31, 29, 28,
        ])
        signal = analyze_usa_swing_trade_structure(
            self.soxx_bullish,
            mixed_vixy,
            soxx_price=100.70,
            vixy_price=29.50,
        )
        self.assertTrue(signal["ready"])
        self.assertEqual(signal["soxx"]["structure_pattern"], "HH_HL")
        self.assertNotIn(signal["vixy"]["structure_pattern"], {"HH_HL", "LH_LL"})
        self.assertFalse(signal["exit_bullish_position"])

    def test_missing_or_stale_style_inputs_fail_closed(self):
        signal = analyze_usa_swing_trade_structure(
            self.soxx_bullish[:8],
            self.vixy_bullish,
            soxx_price=105.20,
            vixy_price=25.50,
        )
        self.assertFalse(signal["ready"])
        self.assertEqual(signal["entry_direction"], "")

    def test_cached_vixy_structure_does_not_change_soxx_direction(self):
        soxx_bearish = _bars(_mirror([
            100, 101, 103, 101, 100, 101, 102, 105, 102, 101, 102, 101, 100,
        ]))
        vixy_higher_high_higher_low = _bars(_mirror([
            30, 32, 33, 31, 30, 29, 30, 31, 32, 30, 29, 28, 27,
            28, 29, 28.5, 28, 27.5, 27, 26, 25,
        ]))
        fresh = analyze_usa_swing_trade_structure(
            soxx_bearish, vixy_higher_high_higher_low,
            soxx_price=94.80, vixy_price=999.0, vixy_price_is_fresh=True,
        )
        cached = analyze_usa_swing_trade_structure(
            soxx_bearish, vixy_higher_high_higher_low,
            soxx_price=94.80, vixy_price=999.0, vixy_price_is_fresh=False,
        )
        self.assertEqual(cached["market_direction"], "BEARISH")
        self.assertEqual(cached["entry_direction"], "BEARISH")
        self.assertTrue(fresh["vixy"]["break_above_hh"])
        self.assertFalse(cached["vixy"]["break_above_hh"])
        self.assertFalse(cached["vixy"]["price_exit_enabled"])

    def test_missing_vixy_keeps_soxx_opposite_structure_exit_for_both_sides(self):
        soxx_bearish = _bars(_mirror([
            100, 101, 103, 101, 100, 101, 102, 105, 102, 101, 102, 101, 100,
        ]))
        long_exit = analyze_usa_swing_trade_structure(
            soxx_bearish, [], soxx_price=94.80, vixy_price=None,
            vixy_price_is_fresh=False,
        )
        self.assertEqual(long_exit["market_direction"], "BEARISH")
        self.assertEqual(long_exit["entry_direction"], "BEARISH")
        self.assertTrue(long_exit["exit_bullish_position"])
        bearish_signal_exit = long_exit["trade_signal"]["exit_by_direction"]["BULLISH"]
        self.assertEqual(bearish_signal_exit["reason_code"], "SOXX_OPPOSITE_STRUCTURE")
        self.assertEqual(bearish_signal_exit["signal_direction"], "BEARISH")
        self.assertTrue(bearish_signal_exit["signal_key"].startswith("BEARISH:LH_LL:"))
        self.assertNotIn(":0:0.00000000", bearish_signal_exit["signal_key"])

        short_exit = analyze_usa_swing_trade_structure(
            self.soxx_bullish, [], soxx_price=105.20, vixy_price=None,
            vixy_price_is_fresh=False,
        )
        self.assertEqual(short_exit["market_direction"], "BULLISH")
        self.assertEqual(short_exit["entry_direction"], "BULLISH")
        self.assertTrue(short_exit["exit_bearish_position"])
        bearish_exit = short_exit["trade_signal"]["exit_by_direction"]["BEARISH"]
        self.assertEqual(bearish_exit["reason_code"], "SOXX_OPPOSITE_STRUCTURE")
        self.assertEqual(bearish_exit["signal_direction"], "BULLISH")
        self.assertTrue(bearish_exit["signal_key"].startswith("BULLISH:HH_HL:"))
        self.assertNotIn(":0:0.00000000", bearish_exit["signal_key"])
        self.assertEqual(
            [item["symbol"] for item in short_exit["trade_signal"]["evidence"]["observations"]],
            ["SOXX"],
        )
    def test_vixy_breakout_does_not_trigger_soxx_position_exit(self):
        signal = analyze_usa_swing_trade_structure(
            self.soxx_bullish,
            self.soxx_bullish,
            soxx_price=104.90,
            vixy_price=105.20,
        )
        self.assertTrue(signal["vixy"]["bullish_breakout"])
        self.assertEqual(signal["market_direction"], "BULLISH")
        self.assertFalse(signal["exit_bullish_position"])

    def test_mixed_structure_does_not_create_entry_or_exit(self):
        mixed = _bars([100, 101, 103, 101, 100, 101, 102, 104, 102, 100, 103, 101, 99])
        result = analyze_swing_structure(mixed, 102.0)
        self.assertNotEqual(result["structure_pattern"], "HH_HL")
        self.assertNotEqual(result["structure_pattern"], "LH_LL")
        self.assertFalse(result["bullish_breakout"])
        self.assertFalse(result["bearish_breakdown"])
        self.assertIsNotNone(result["high_change_pct"])
        self.assertIsNotNone(result["low_change_pct"])
        self.assertEqual(result["minimum_pivot_change_pct"], 0.05)
        self.assertIn("ΔH=", result["diagnostic"])
        self.assertIn("ΔL=", result["diagnostic"])
        self.assertIn("HH≥+0.0500%", result["diagnostic"])
        self.assertIn("LL≤-0.0500%", result["diagnostic"])
        self.assertNotEqual(result["reason"], "스윙 방향 불일치 또는 피벗 순서 미완성")

    def test_exact_one_sided_ll_structure_explains_missing_lh(self):
        result = analyze_swing_structure(
            _pivot_bars(128.3800, 128.3551),
            128.5200,
        )
        self.assertEqual(result["structure_pattern"], "MIXED")
        self.assertEqual(result["high_structure"], "UNCONFIRMED")
        self.assertEqual(result["low_structure"], "LL")
        self.assertAlmostEqual(result["high_change_pct"], -0.0194, places=4)
        self.assertAlmostEqual(result["low_change_pct"], -0.1248, places=4)
        self.assertIn("고점 LH 미확정", result["reason"])
        self.assertIn("저점 LL만 확정", result["reason"])
        self.assertIn("ΔH=-0.0194%", result["diagnostic"])
        self.assertIn("ΔL=-0.1248%", result["diagnostic"])
        self.assertFalse(result["bearish_setup"])

    def test_exact_hh_ll_mismatch_names_both_opposing_swings(self):
        result = analyze_swing_structure(
            _pivot_bars(128.3551, 128.6100),
            128.6400,
        )
        self.assertEqual(result["structure_pattern"], "MIXED")
        self.assertEqual(result["high_structure"], "HH")
        self.assertEqual(result["low_structure"], "LL")
        self.assertIn("고점 HH·저점 LL 방향 불일치", result["reason"])
        self.assertIn("ΔH=+0.1986%", result["diagnostic"])
        self.assertIn("ΔL=-0.1248%", result["diagnostic"])


if __name__ == "__main__":
    unittest.main()
