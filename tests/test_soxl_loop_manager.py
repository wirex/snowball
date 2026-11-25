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

    def _new_state(self, qty=30):
        budgets = build_tranche_budgets(600_000)
        state = create_cycle_state(
            cycle_id="test", ticker="SOXL", direction="BULLISH",
            budgets=budgets, started_at="2026-11-26T00:00:00+09:00", paper=True,
        )
        apply_buy_fill(state, qty, 100)
        return state

    def test_tp1_to_tp5_sell_twenty_percent_each(self):
        state = self._new_state(30)
        cases = [(108.0, "TP1", 6), (111.5, "TP2", 6), (115.0, "TP3", 6),
                 (118.5, "TP4", 6), (122.0, "TP5", 6)]
        for price, expected_action, expected_qty in cases:
            action = next_exit_action(state, price, "BULLISH", 1_400)
            self.assertEqual((action["action"], action["qty"]), (expected_action, expected_qty))
            apply_sell_fill(state, expected_qty, price, 1_400, staged=True)
        self.assertEqual(state["qty"], 0)
        self.assertEqual(state["exit_sold_qty"], 30)
        self.assertTrue(all(state[f"tp{i}_done"] for i in range(1, 6)))

    def test_partial_fill_retries_same_tp_without_advancing(self):
        state = self._new_state(30)
        action = next_exit_action(state, 108.0, "BULLISH", 1_400)
        self.assertEqual((action["action"], action["qty"]), ("TP1", 6))
        apply_sell_fill(state, 3, 108.0, 1_400, staged=True)
        retry = next_exit_action(state, 108.0, "BULLISH", 1_400)
        self.assertEqual((retry["action"], retry["qty"]), ("TP1", 3))
        apply_sell_fill(state, 3, 108.0, 1_400, staged=True)
        self.assertTrue(state["tp1_done"])
        tp2 = next_exit_action(state, 111.5, "BULLISH", 1_400)
        self.assertEqual((tp2["action"], tp2["qty"]), ("TP2", 6))

    def test_price_jump_still_executes_stages_in_order(self):
        state = self._new_state(30)
        for stage in range(1, 6):
            action = next_exit_action(state, 122.0, "BULLISH", 1_400)
            self.assertEqual(action["action"], f"TP{stage}")
            apply_sell_fill(state, action["qty"], 122.0, 1_400, staged=True)
        self.assertEqual(state["qty"], 0)

    def test_exact_float_threshold_does_not_miss_tp2(self):
        state = self._new_state(10)
        tp1 = next_exit_action(state, 108.0, "BULLISH", 1_400)
        apply_sell_fill(state, tp1["qty"], 108.0, 1_400, staged=True)
        tp2 = next_exit_action(state, 111.5, "BULLISH", 1_400)
        self.assertEqual(tp2["action"], "TP2")

    def test_tp_sell_percentages_must_sum_to_100(self):
        state = self._new_state(30)
        action = next_exit_action(
            state, 108.0, "BULLISH", 1_400,
            tp1_sell_pct=10, tp2_sell_pct=20, tp3_sell_pct=20,
            tp4_sell_pct=20, tp5_sell_pct=20,
        )
        self.assertIsNone(action)

    def test_active_cycle_latches_tp_plan(self):
        state = self._new_state(30)
        first = next_exit_action(state, 108.0, "BULLISH", 1_400)
        self.assertEqual(first["action"], "TP1")
        apply_sell_fill(state, first["qty"], 108.0, 1_400, staged=True)
        second = next_exit_action(state, 111.5, "BULLISH", 1_400, tp2_pct=19.0)
        self.assertEqual(second["action"], "TP2")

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
