import unittest

from soxl_loop_manager import (
    apply_buy_fill,
    apply_sell_fill,
    build_tranche_budgets,
    create_cycle_state,
    next_buy_stage,
    next_exit_action,
    target_quantity,
    ticker_for_direction,
)


class TestSOXLLoopManager(unittest.TestCase):
    def test_tranches_use_whole_account_equity(self):
        result = build_tranche_budgets(
            600_000, max_alloc_pct=100, buy1_pct=25, buy2_pct=35, buy3_pct=40
        )
        self.assertTrue(result["ready"])
        self.assertEqual(result["tranches_krw"]["BUY1"], 150_000)
        self.assertEqual(result["tranches_krw"]["BUY2"], 210_000)
        self.assertEqual(result["tranches_krw"]["BUY3"], 240_000)
        self.assertEqual(result["allocated_total_krw"], 600_000)

    def test_ticker_mapping_uses_both_leveraged_directions(self):
        self.assertEqual(ticker_for_direction("BULLISH"), "SOXL")
        self.assertEqual(ticker_for_direction("BEARISH"), "SOXS")
        self.assertEqual(ticker_for_direction("NEUTRAL"), "")

    def test_tranche_weights_must_sum_to_one_hundred(self):
        result = build_tranche_budgets(600_000, 100, 25, 35, 35)
        self.assertFalse(result["ready"])
        self.assertEqual(result["reason"], "BUY_STAGE_WEIGHTS_MUST_SUM_TO_100")

    def test_quantity_uses_krw_budget_usd_price_and_fx(self):
        self.assertEqual(target_quantity(150_000, 25.0, 1_500), 4)
        self.assertEqual(target_quantity(10_000, 25.0, 1_500), 0)

    def test_buy_stages_are_sequential_and_do_not_skip(self):
        budgets = build_tranche_budgets(600_000)
        state = create_cycle_state(
            cycle_id="test", ticker="SOXL", direction="BULLISH",
            budgets=budgets, started_at="2026-11-25T00:00:00+09:00", paper=True,
        )
        full_signal = {"ready": True, "stage": 4, "entry_risk_block": False}
        self.assertEqual(next_buy_stage(state, full_signal), "BUY1")
        state["last_stage"] = 2
        self.assertEqual(next_buy_stage(state, full_signal), "BUY2")
        state["last_stage"] = 3
        self.assertEqual(next_buy_stage(state, full_signal), "BUY3")
        state["last_stage"] = 4
        self.assertIsNone(next_buy_stage(state, full_signal))

    def test_tp1_tp2_tp3_sell_one_third_of_reference_quantity(self):
        budgets = build_tranche_budgets(600_000)
        state = create_cycle_state(
            cycle_id="test", ticker="SOXL", direction="BULLISH",
            budgets=budgets, started_at="2026-11-25T00:00:00+09:00", paper=True,
        )
        apply_buy_fill(state, 30, 100)
        tp1 = next_exit_action(state, 108, "BULLISH", 1_400)
        self.assertEqual((tp1["action"], tp1["qty"]), ("TP1", 10))
        state["tp1_done"] = True
        state["exit_started"] = True
        apply_sell_fill(state, 10, 108, 1_400)
        tp2 = next_exit_action(state, 115, "BULLISH", 1_400)
        self.assertEqual((tp2["action"], tp2["qty"]), ("TP2", 10))
        state["tp2_done"] = True
        apply_sell_fill(state, 10, 115, 1_400)
        tp3 = next_exit_action(state, 122, "BULLISH", 1_400)
        self.assertEqual((tp3["action"], tp3["qty"]), ("TP3", 10))

    def test_total_account_loss_limit_exits_whole_position(self):
        budgets = build_tranche_budgets(600_000)
        state = create_cycle_state(
            cycle_id="test", ticker="SOXS", direction="BEARISH",
            budgets=budgets, started_at="2026-11-25T00:00:00+09:00", paper=True,
        )
        apply_buy_fill(state, 30, 100)
        action = next_exit_action(
            state, 99.7, "BEARISH", 1_400, max_cycle_loss_pct=2.0
        )
        self.assertEqual(action["action"], "MAX_CYCLE_LOSS")
        self.assertEqual(action["qty"], 30)

    def test_opposite_confirmed_direction_exits_position(self):
        budgets = build_tranche_budgets(600_000)
        state = create_cycle_state(
            cycle_id="test", ticker="SOXS", direction="BEARISH",
            budgets=budgets, started_at="2026-11-25T00:00:00+09:00", paper=True,
        )
        apply_buy_fill(state, 10, 10)
        action = next_exit_action(state, 10.2, "BULLISH", 1_400)
        self.assertEqual(action["action"], "DIRECTION_REVERSED")
        self.assertEqual(action["qty"], 10)


if __name__ == "__main__":
    unittest.main()
