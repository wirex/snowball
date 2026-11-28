import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from usa_soxx_opening_range_strategy import (
    BUILTIN_EVENT_BLACKOUTS,
    default_state,
    entry_lock_reason,
    event_blackout_at,
    evaluate,
    record_daily_stop,
    _risk_session_reset,
    DEFAULT_CONFIG,
    _regime,
)


NY = ZoneInfo("America/New_York")


def make_history(include_trigger=True, omit_opening_minute=False):
    rows = []
    dates = [
        datetime(2026, 11, 23, tzinfo=NY).date(),
        datetime(2026, 11, 24, tzinfo=NY).date(),
        datetime(2026, 11, 25, tzinfo=NY).date(),
        datetime(2026, 11, 26, tzinfo=NY).date(),
    ]
    for day_index, day in enumerate(dates):
        start = datetime.combine(day, datetime.min.time(), tzinfo=NY).replace(
            hour=9, minute=30
        )
        for minute_index in range(390):
            stamp = start + timedelta(minutes=minute_index)
            if day_index == 3 and omit_opening_minute and minute_index == 8:
                continue

            # Prior sessions and the current 09:30-10:00 range have a gentle
            # bullish drift. The current session breaks only after 10:00.
            base = 100.0 + day_index * 1.0 + minute_index * 0.002
            if day_index == 3:
                if minute_index < 30:
                    base = 104.0 + (minute_index % 5) * 0.002
                elif minute_index < 35:
                    base = 104.25 + (minute_index - 30) * 0.035
                elif minute_index < 40:
                    # A bullish retest candle: first-minute low tags the
                    # opening-range boundary, while the completed 5m close
                    # remains above its open and holds the breakout level.
                    retest_prices = (104.245, 104.255, 104.275, 104.295, 104.305)
                    base = retest_prices[minute_index - 35]
                elif minute_index < 45:
                    base = 104.27 + (minute_index - 40) * 0.055
                else:
                    base = 104.55 + (minute_index - 45) * 0.01

            opn = base - 0.002
            close = base
            high = max(opn, close) + 0.015
            low = min(opn, close) - 0.015
            volume = 1000.0
            if day_index == 3 and 30 <= minute_index < 35:
                volume = 1800.0
            if day_index == 3 and 40 <= minute_index < 45:
                volume = 1600.0
            if day_index == 3 and 45 <= minute_index < 50:
                volume = 1700.0
            rows.append({
                "minute_key": stamp.strftime("%Y%m%d%H%M"),
                "session_date": stamp.strftime("%Y%m%d"),
                "session": "REG",
                "stck_oprc": opn,
                "stck_hgpr": high,
                "stck_lwpr": low,
                "stck_prpr": close,
                "volume": volume,
            })

    if not include_trigger:
        rows = [
            row for row in rows
            if not (
                row["minute_key"][:8] == "20261126"
                and "1000" <= row["minute_key"][8:12] < "1015"
            )
        ]
    return pd.DataFrame(rows)


def inject_orb_cycle(frame, start_minute):
    """Create one complete SOXX breakout -> retest -> continuation cycle."""
    for offset in range(15):
        minute_index = int(start_minute) + offset
        stamp = datetime(2026, 11, 26, 9, 30, tzinfo=NY) + timedelta(minutes=minute_index)
        key = stamp.strftime("%Y%m%d%H%M")
        matches = frame.index[frame["minute_key"].astype(str).eq(key)]
        if len(matches) != 1:
            raise AssertionError(f"Expected one source minute for {key}")
        row_index = matches[0]
        stage = offset // 5
        within = offset % 5
        if stage == 0:
            base = 104.35 + within * 0.002
            volume = 1800.0
            low = base - 0.015
        elif stage == 1:
            base = 104.04 + within * 0.001
            volume = 1000.0
            # Pull back to the original range boundary but close above it.
            low = 104.01
        else:
            base = 104.35 + within * 0.01
            volume = 1600.0
            low = base - 0.015
        frame.loc[row_index, "stck_oprc"] = base - 0.003
        frame.loc[row_index, "stck_hgpr"] = base + 0.015
        frame.loc[row_index, "stck_lwpr"] = low
        frame.loc[row_index, "stck_prpr"] = base
        frame.loc[row_index, "volume"] = volume
    return frame


class TestUSASOXXOpeningRange(unittest.TestCase):
    def test_ema20_publishes_direction_from_20_to_49_bars_without_ema50(self):
        for count in (20, 24, 49):
            with self.subTest(count=count):
                bars = pd.DataFrame({
                    "close": [100.0 + index * 0.25 for index in range(count)]
                })
                regime = _regime(bars, DEFAULT_CONFIG)
                self.assertEqual(regime["direction"], "BULLISH")
                self.assertEqual(regime["warmup_mode"], "EMA20_ONLY")
                self.assertTrue(regime["ema20_ready"])
                self.assertFalse(regime["ema50_confirmation_ready"])
                self.assertFalse(regime["full_warmup_ready"])
                self.assertIsNone(regime["ema50"])
                self.assertIn(f"{count}/50", regime["reason"])

    def test_ema50_becomes_additional_confirmation_at_50_completed_bars(self):
        bars = pd.DataFrame({
            "close": [100.0 + index * 0.25 for index in range(50)]
        })
        regime = _regime(bars, DEFAULT_CONFIG)
        self.assertEqual(regime["direction"], "BULLISH")
        self.assertEqual(regime["warmup_mode"], "EMA20_50_CONFIRM")
        self.assertTrue(regime["ema50_confirmation_ready"])
        self.assertTrue(regime["full_warmup_ready"])
        self.assertEqual(regime["ema50_confirmation_bars_required"], 50)

    def test_less_than_20_completed_15m_bars_stays_neutral(self):
        bars = pd.DataFrame({
            "close": [100.0 + index * 0.25 for index in range(19)]
        })
        regime = _regime(bars, DEFAULT_CONFIG)
        self.assertEqual(regime["direction"], "NEUTRAL")
        self.assertEqual(regime["warmup_mode"], "WAIT")
        self.assertIn("초기 워밍업 부족(19/20)", regime["reason"])

    def test_waits_for_all_thirty_opening_range_minutes(self):
        frame = make_history(omit_opening_minute=True)
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        result = evaluate(frame, now=now, state=default_state())
        self.assertEqual(result["action"], "WAIT")
        self.assertIn("레인지 데이터 부족", result["reason"])

    def test_two_hard_stops_lock_entries_until_next_ny_session(self):
        state = default_state()
        now = datetime(2026, 11, 26, 10, 0, tzinfo=NY)

        self.assertTrue(record_daily_stop(
            state, "STOP:POSITION-1", now, max_daily_stops=2, cooldown_minutes=10
        ))
        self.assertFalse(record_daily_stop(
            state, "STOP:POSITION-1", now + timedelta(minutes=1),
            max_daily_stops=2, cooldown_minutes=10
        ))
        self.assertEqual(state["daily_stop_count"], 1)
        self.assertIn("재진입 대기", entry_lock_reason(
            state, now + timedelta(minutes=5), max_daily_stops=2
        ))
        self.assertEqual(entry_lock_reason(
            state, now + timedelta(minutes=11), max_daily_stops=2
        ), "")

        self.assertTrue(record_daily_stop(
            state, "STOP:POSITION-2", now + timedelta(minutes=12),
            max_daily_stops=2, cooldown_minutes=10
        ))
        self.assertEqual(state["daily_stop_count"], 2)
        self.assertIn("2/2회", entry_lock_reason(
            state, now + timedelta(minutes=30), max_daily_stops=2
        ))
        self.assertTrue(state["daily_stop_shutdown"])

        _risk_session_reset(state, "20261127")
        self.assertEqual(state["daily_stop_count"], 0)
        self.assertFalse(state["daily_stop_shutdown"])
        self.assertEqual(entry_lock_reason(
            state, datetime(2026, 11, 27, 10, 0, tzinfo=NY), max_daily_stops=2
        ), "")

    def test_daily_stop_blocks_order_but_preserves_technical_entry_signal(self):
        frame = make_history()
        state = default_state()
        state.update({
            "risk_session_date": "20261126",
            "daily_stop_count": 2,
            "daily_stop_shutdown": True,
        })
        result = evaluate(
            frame,
            now=datetime(2026, 11, 26, 10, 15, tzinfo=NY),
            state=state,
        )
        self.assertEqual(result["action"], "WAIT")
        self.assertEqual(result["signal_action"], "ENTRY_1")
        self.assertTrue(result["signal_event_key"])
        self.assertIn("당일 하드스탑", result["entry_block_reason"])

    def test_official_fomc_and_cpi_windows_are_recognized_in_new_york_time(self):
        cpi_before_open = event_blackout_at(
            datetime(2026, 12, 10, 9, 45, tzinfo=NY), BUILTIN_EVENT_BLACKOUTS
        )
        self.assertIsNotNone(cpi_before_open)
        self.assertEqual(cpi_before_open["name"], "CPI")
        self.assertIsNotNone(event_blackout_at(
            datetime(2026, 12, 10, 10, 15, tzinfo=NY), BUILTIN_EVENT_BLACKOUTS
        ))
        self.assertIsNone(event_blackout_at(
            datetime(2026, 12, 10, 10, 30, tzinfo=NY), BUILTIN_EVENT_BLACKOUTS
        ))

        fomc = event_blackout_at(
            datetime(2026, 12, 9, 14, 30, tzinfo=NY), BUILTIN_EVENT_BLACKOUTS
        )
        self.assertIsNotNone(fomc)
        self.assertEqual(fomc["name"], "FOMC")

        revised_2027_fomc = event_blackout_at(
            datetime(2027, 11, 17, 14, 15, tzinfo=NY), BUILTIN_EVENT_BLACKOUTS
        )
        self.assertIsNotNone(revised_2027_fomc)
        self.assertEqual(revised_2027_fomc["name"], "FOMC")
        strategy_meeting = event_blackout_at(
            datetime(2027, 10, 27, 14, 15, tzinfo=NY), BUILTIN_EVENT_BLACKOUTS
        )
        self.assertIsNotNone(strategy_meeting)
        self.assertEqual(strategy_meeting["name"], "FOMC STRATEGY SESSION")

    def test_custom_nvda_earnings_window_can_span_overnight(self):
        events = [{
            "name": "NVDA_EARNINGS",
            "start_at": "2027-02-24T15:30:00",
            "end_at": "2027-02-25T10:00:00",
        }]
        self.assertIsNotNone(event_blackout_at(
            datetime(2027, 2, 25, 9, 45, tzinfo=NY), events
        ))
        self.assertIsNone(event_blackout_at(
            datetime(2027, 2, 25, 10, 0, tzinfo=NY), events
        ))

    def test_completed_breakout_retest_and_rebreak_generates_entry(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        result = evaluate(frame, now=now, state=default_state())
        self.assertEqual(result["regime"]["direction"], "BULLISH")
        self.assertEqual(result["action"], "ENTRY_1")
        self.assertGreater(result["risk_distance"], 0)
        self.assertEqual(result["direction"], "BULLISH")

    def test_active_event_blackout_suppresses_new_entry_signal(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        events = [{
            "date": "2026-11-26", "time": "10:15", "name": "TEST CPI",
            "pre_minutes": 30, "post_minutes": 30,
        }]
        result = evaluate(
            frame, now=now, state=default_state(),
            config={"event_blackouts": events},
        )
        self.assertEqual(result["action"], "WAIT")
        self.assertIn("이벤트 블랙아웃", result["reason"])
        self.assertEqual(result["event_blackout"]["name"], "TEST CPI")

    def test_event_blackout_does_not_suppress_existing_position_hard_stop(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        events = [{
            "date": "2026-11-26", "time": "10:15", "name": "TEST EVENT",
            "pre_minutes": 30, "post_minutes": 30,
        }]
        state = default_state()
        state["active_trade"] = {
            "direction": "BULLISH",
            "ticker": "SOXL",
            "entry_soxx_price": 200.0,
            "risk_distance": 1.0,
            "max_favorable_price": 200.0,
            "stage_filled": 1,
            "tp1_done": False,
            "tp1_triggered": False,
            "exit_triggered": False,
            "paper": True,
        }
        first = evaluate(
            frame, now=now, state=state,
            config={"event_blackouts": events},
        )
        self.assertEqual(first["action"], "EXIT_STOP")
        self.assertEqual(first["daily_stop_count"], 1)
        self.assertTrue(first["stop_counted"])
        self.assertTrue(first["event_blackout"])

        # A later completed bar may repeat the stop condition while the exit is
        # being reconciled; it is still the same stopped position and counts once.
        second = evaluate(
            frame,
            now=datetime(2026, 11, 26, 10, 25, tzinfo=NY),
            state=first["state"],
            config={"event_blackouts": events},
        )
        self.assertEqual(second["action"], "EXIT_STOP")
        self.assertEqual(second["daily_stop_count"], 1)
        self.assertFalse(second["stop_counted"])

    def test_same_completed_bar_is_not_replayed(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        first = evaluate(frame, now=now, state=default_state())
        replay = evaluate(frame, now=now, state=first["state"])
        self.assertEqual(first["action"], "ENTRY_1")
        self.assertEqual(first["signal_action"], "ENTRY_1")
        self.assertEqual(replay["action"], "WAIT")
        self.assertEqual(replay["signal_action"], "")

    def test_stale_soxx_data_blocks_new_entries(self):
        frame = make_history()
        frame = frame[
            ~(
                frame["minute_key"].str.startswith("20261126")
                & (frame["minute_key"].str[8:12] >= "1019")
            )
        ].copy()
        now = datetime(2026, 11, 26, 10, 25, tzinfo=NY)
        result = evaluate(frame, now=now, state=default_state())
        self.assertEqual(result["action"], "WAIT")
        self.assertIn("지연", result["reason"])

    def test_countertrend_completed_five_minute_structure_break_exits(self):
        frame = make_history()
        frame = frame[
            ~(
                frame["minute_key"].str.startswith("20261126")
                & (frame["minute_key"].str[8:12] >= "1015")
            )
        ].copy()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        base = evaluate(frame, now=now, state=default_state())
        self.assertEqual(base["action"], "ENTRY_1")

        position_state = base["state"]
        position_state["active_trade"] = {
            "direction": "BULLISH",
            "entry_soxx_price": base["soxx_price"],
            "risk_distance": 2.0,
            "max_favorable_price": base["soxx_price"],
            "stage_filled": 1,
            "tp1_done": False,
            "tp1_triggered": False,
        }
        rows = []
        for minute in range(15, 20):
            stamp = datetime(2026, 11, 26, 10, minute, tzinfo=NY)
            rows.append({
                "minute_key": stamp.strftime("%Y%m%d%H%M"),
                "session_date": "20261126",
                "session": "REG",
                "stck_oprc": 103.82,
                "stck_hgpr": 103.86,
                "stck_lwpr": 103.74,
                "stck_prpr": 103.80,
                "volume": 1800.0,
            })
        frame = pd.concat([frame, pd.DataFrame(rows)], ignore_index=True)
        result = evaluate(
            frame,
            now=datetime(2026, 11, 26, 10, 20, tzinfo=NY),
            state=position_state,
        )
        self.assertEqual(result["action"], "EXIT_STRUCTURE")
        self.assertIn("CHoCH", result["reason"])

    def test_profit_threshold_arms_trailing_without_partial_sale_and_exits_full_position(self):
        full_history = make_history()
        base_frame = full_history[
            ~(
                full_history["minute_key"].str.startswith("20261126")
                & (full_history["minute_key"].str[8:12] >= "1015")
            )
        ].copy()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        base = evaluate(base_frame, now=now, state=default_state())
        self.assertEqual(base["action"], "ENTRY_1")
        risk = base["risk_distance"]
        entry = base["soxx_price"]

        profit_state = base["state"]
        profit_state["active_trade"] = {
            "direction": "BULLISH",
            "entry_soxx_price": entry,
            "risk_distance": risk,
            "max_favorable_price": entry,
            "stage_filled": 1,
            "trailing_active": False,
        }
        profit_row = base_frame.iloc[-1].to_dict()
        profit_row["minute_key"] = now.strftime("%Y%m%d%H%M")
        profit_row["stck_oprc"] = entry + risk * 1.55
        profit_row["stck_hgpr"] = entry + risk * 1.60
        profit_row["stck_lwpr"] = entry + risk * 1.50
        profit_row["stck_prpr"] = entry + risk * 1.55
        profit_frame = pd.concat([base_frame, pd.DataFrame([profit_row])], ignore_index=True)
        armed = evaluate(
            profit_frame,
            now=now + timedelta(minutes=1),
            state=profit_state,
        )
        self.assertEqual(armed["action"], "WAIT")
        self.assertTrue(armed["state"]["active_trade"]["trailing_active"])

        trail_row = profit_row.copy()
        trail_row["minute_key"] = (now + timedelta(minutes=1)).strftime("%Y%m%d%H%M")
        trail_row["stck_oprc"] = entry + risk * 0.45
        trail_row["stck_hgpr"] = entry + risk * 0.50
        trail_row["stck_lwpr"] = entry + risk * 0.35
        trail_row["stck_prpr"] = entry + risk * 0.40
        trail_frame = pd.concat([profit_frame, pd.DataFrame([trail_row])], ignore_index=True)
        trailed = evaluate(
            trail_frame,
            now=now + timedelta(minutes=2),
            state=armed["state"],
        )
        self.assertEqual(trailed["action"], "EXIT_TRAIL")

        stop_state = base["state"]
        stop_state["active_trade"] = {
            "direction": "BULLISH",
            "entry_soxx_price": entry,
            "risk_distance": risk,
            "max_favorable_price": entry,
            "stage_filled": 1,
            "trailing_active": False,
        }
        stop_row = base_frame.iloc[-1].to_dict()
        stop_row["minute_key"] = (now + timedelta(minutes=1)).strftime("%Y%m%d%H%M")
        stop_row["stck_oprc"] = entry - risk * 1.05
        stop_row["stck_hgpr"] = entry - risk * 1.00
        stop_row["stck_lwpr"] = entry - risk * 1.10
        stop_row["stck_prpr"] = entry - risk * 1.05
        stop_frame = pd.concat([base_frame, pd.DataFrame([stop_row])], ignore_index=True)
        stopped = evaluate(
            stop_frame,
            now=now + timedelta(minutes=2),
            state=stop_state,
        )
        self.assertEqual(stopped["action"], "EXIT_STOP")

    def test_fresh_afternoon_entry_and_reentry_are_allowed_after_1130(self):
        frame = make_history(include_trigger=False)
        inject_orb_cycle(frame, 120)  # 11:30–11:44 ET

        first = evaluate(
            frame,
            now=datetime(2026, 11, 26, 11, 50, tzinfo=NY),
            state=default_state(),
        )
        self.assertEqual(first["action"], "ENTRY_1")
        self.assertEqual(first["direction"], "BULLISH")

        # Simulate a fully closed first position. The next distinct 5m
        # breakout/retest/continuation is allowed to start a new cycle.
        state = first["state"]
        state["active_trade"] = None
        inject_orb_cycle(frame, 150)  # 12:00–12:14 ET

        second = evaluate(
            frame,
            now=datetime(2026, 11, 26, 12, 20, tzinfo=NY),
            state=state,
        )
        self.assertEqual(second["action"], "ENTRY_1")
        self.assertNotEqual(
            second["event_key"], first["event_key"],
        )

    def test_morning_entry_is_not_replayed_after_new_york_1130_without_a_new_setup(self):
        frame = make_history()
        result = evaluate(
            frame,
            now=datetime(2026, 11, 26, 11, 35, tzinfo=NY),
            state=default_state(),
        )
        # The old 10:00 setup is not replayed. Only a fresh post-11:30
        # breakout/retest/continuation sequence can create an afternoon entry.
        self.assertNotEqual(result["action"], "ENTRY_1")

    def test_afternoon_add_requires_latest_completed_bar_after_new_york_1130(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 11, 35, tzinfo=NY)
        state = default_state()
        state["active_trade"] = {
            "direction": "BULLISH",
            "ticker": "SOXL",
            "entry_soxx_price": 104.0,
            "risk_distance": 0.50,
            "max_favorable_price": 104.0,
            "stage_filled": 1,
            "trailing_active": False,
        }
        state["last_processed_5m_key"] = "202611261125"
        result = evaluate(frame, now=now, state=state)
        self.assertNotEqual(result["action"], "ADD_2")

if __name__ == "__main__":
    unittest.main()
