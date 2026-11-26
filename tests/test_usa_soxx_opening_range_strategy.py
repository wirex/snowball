import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from usa_soxx_opening_range_strategy import default_state, evaluate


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
                    base = 104.30 - (minute_index - 35) * 0.025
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


class TestUSASOXXOpeningRange(unittest.TestCase):
    def test_waits_for_all_thirty_opening_range_minutes(self):
        frame = make_history(omit_opening_minute=True)
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        result = evaluate(frame, now=now, state=default_state())
        self.assertEqual(result["action"], "WAIT")
        self.assertIn("레인지 데이터 부족", result["reason"])

    def test_completed_breakout_retest_and_rebreak_generates_entry(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        result = evaluate(frame, now=now, state=default_state())
        self.assertEqual(result["regime"]["direction"], "BULLISH")
        self.assertEqual(result["action"], "ENTRY_1")
        self.assertGreater(result["risk_distance"], 0)
        self.assertEqual(result["direction"], "BULLISH")

    def test_same_completed_bar_is_not_replayed(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        first = evaluate(frame, now=now, state=default_state())
        replay = evaluate(frame, now=now, state=first["state"])
        self.assertEqual(first["action"], "ENTRY_1")
        self.assertEqual(replay["action"], "WAIT")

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

    def test_hard_stop_and_partial_profit_are_distinct(self):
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
        next_stamp = now

        profit_state = base["state"]
        profit_state["active_trade"] = {
            "direction": "BULLISH",
            "entry_soxx_price": entry,
            "risk_distance": risk,
            "max_favorable_price": entry,
            "stage_filled": 1,
            "tp1_done": False,
            "tp1_triggered": False,
        }
        profit_row = base_frame.iloc[-1].to_dict()
        profit_row["minute_key"] = next_stamp.strftime("%Y%m%d%H%M")
        profit_row["stck_oprc"] = entry + risk * 1.55
        profit_row["stck_hgpr"] = entry + risk * 1.60
        profit_row["stck_lwpr"] = entry + risk * 1.50
        profit_row["stck_prpr"] = entry + risk * 1.55
        profit_frame = pd.concat([base_frame, pd.DataFrame([profit_row])], ignore_index=True)
        profit = evaluate(
            profit_frame,
            now=next_stamp + timedelta(minutes=1),
            state=profit_state,
        )
        self.assertEqual(profit["action"], "TP1_PARTIAL")

        stop_state = base["state"]
        stop_state["active_trade"] = {
            "direction": "BULLISH",
            "entry_soxx_price": entry,
            "risk_distance": risk,
            "max_favorable_price": entry,
            "stage_filled": 1,
            "tp1_done": False,
            "tp1_triggered": False,
        }
        stop_row = base_frame.iloc[-1].to_dict()
        stop_row["minute_key"] = (next_stamp + timedelta(minutes=1)).strftime("%Y%m%d%H%M")
        stop_row["stck_oprc"] = entry - risk * 1.05
        stop_row["stck_hgpr"] = entry - risk * 1.00
        stop_row["stck_lwpr"] = entry - risk * 1.10
        stop_row["stck_prpr"] = entry - risk * 1.05
        stop_frame = pd.concat([base_frame, pd.DataFrame([stop_row])], ignore_index=True)
        stopped = evaluate(
            stop_frame,
            now=next_stamp + timedelta(minutes=2),
            state=stop_state,
        )
        self.assertEqual(stopped["action"], "EXIT_STOP")

    def test_daily_stop_count_locks_new_entries(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        state = default_state()
        state["daily_stop_count"] = 2
        state["session_date"] = "20261126"
        result = evaluate(frame, now=now, state=state)
        self.assertEqual(result["action"], "WAIT")
        self.assertIn("일일 손절 2회", result["reason"])

    def test_event_blackout_blocks_new_entries(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        result = evaluate(
            frame, now=now, state=default_state(),
            config={"event_blackout_dates": "2026-11-26"},
        )
        self.assertEqual(result["action"], "WAIT")
        self.assertIn("블랙아웃", result["reason"])

    def test_sox_confirmation_is_optional_guard_not_direction_source(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        result = evaluate(
            frame, now=now, state=default_state(),
            config={"use_sox_confirmation": True},
            sox_context={"direction": "BEARISH", "age_minutes": 1.0},
        )
        self.assertEqual(result["action"], "WAIT")
        self.assertEqual(result["regime"]["direction"], "BULLISH")
        self.assertIn("SOX 보조확인 미통과", result["reason"])

    def test_new_session_resets_daily_stop_counter(self):
        state = default_state()
        state.update({"session_date": "20261125", "daily_stop_count": 2})
        frame = make_history()
        result = evaluate(
            frame,
            now=datetime(2026, 11, 26, 9, 45, tzinfo=NY),
            state=state,
        )
        self.assertEqual(result["state"]["daily_stop_count"], 0)

    def test_session_vwap_alignment_blocks_counter_vwap_breakout(self):
        frame = make_history()
        frame.loc[
            frame["minute_key"].str.startswith("20261126")
            & (frame["minute_key"].str[8:12] >= "1010"),
            "stck_prpr"
        ] = 103.0
        frame.loc[
            frame["minute_key"].str.startswith("20261126")
            & (frame["minute_key"].str[8:12] >= "1010"),
            "close"
        ] = 103.0
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        result = evaluate(frame, now=now, state=default_state())
        self.assertIn("session_vwap", result)
        self.assertNotEqual(result["action"], "ENTRY_1")

    def test_existing_position_exit_is_not_suppressed_by_event_blackout(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        base = evaluate(frame, now=now, state=default_state())
        state = base["state"]
        state["active_trade"] = {
            "direction": "BULLISH",
            "entry_soxx_price": base["soxx_price"] + 5.0,
            "risk_distance": 0.5,
            "max_favorable_price": base["soxx_price"] + 5.0,
            "tp1_done": False,
            "tp1_triggered": False,
            "stage_filled": 1,
        }
        result = evaluate(
            frame, now=now, state=state,
            config={"event_blackout_dates": "2026-11-26"},
        )
        self.assertEqual(result["action"], "EXIT_STOP")

    def test_abnormal_five_minute_impulse_pauses_fresh_entry(self):
        frame = make_history()
        mask = (
            frame["minute_key"].str.startswith("20261126")
            & (frame["minute_key"].str[8:12] >= "1000")
        )
        frame.loc[mask, "stck_hgpr"] = frame.loc[mask, "stck_hgpr"] + 3.0
        frame.loc[mask, "high"] = frame.loc[mask, "high"] + 3.0
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        result = evaluate(frame, now=now, state=default_state())
        self.assertNotEqual(result["action"], "ENTRY_1")

    def test_vwap_and_rvol_filter_blocks_low_quality_entries(self):
        frame = make_history()
        frame.loc[
            frame["minute_key"].str.startswith("20261126")
            & (frame["minute_key"].str[8:12] >= "1000"),
            "volume",
        ] = 1.0
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        result = evaluate(frame, now=now, state=default_state())
        self.assertNotEqual(result["action"], "ENTRY_1")

if __name__ == "__main__":
    unittest.main()
