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

    def test_hard_stop_and_partial_profit_are_distinct(self):
        frame = make_history()
        now = datetime(2026, 11, 26, 10, 15, tzinfo=NY)
        base = evaluate(frame, now=now, state=default_state())
        risk = base["risk_distance"]
        entry = base["soxx_price"]
        position_state = base["state"]
        position_state["active_trade"] = {
            "direction": "BULLISH",
            "entry_soxx_price": entry,
            "risk_distance": risk,
            "max_favorable_price": entry,
            "stage_filled": 1,
            "tp1_done": False,
            "tp1_triggered": False,
        }
        # Append a fresh minute well above +1.5R.
        last = frame.iloc[-1].to_dict()
        stamp = datetime.strptime(last["minute_key"], "%Y%m%d%H%M").replace(tzinfo=NY) + timedelta(minutes=1)
        last["minute_key"] = stamp.strftime("%Y%m%d%H%M")
        last["session_date"] = "20261126"
        last["stck_oprc"] = entry + risk * 1.55
        last["stck_hgpr"] = entry + risk * 1.60
        last["stck_lwpr"] = entry + risk * 1.50
        last["stck_prpr"] = entry + risk * 1.55
        frame = pd.concat([frame, pd.DataFrame([last])], ignore_index=True)
        profit = evaluate(
            frame,
            now=stamp + timedelta(minutes=1),
            state=position_state,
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
        last["minute_key"] = (stamp + timedelta(minutes=1)).strftime("%Y%m%d%H%M")
        last["stck_oprc"] = entry - risk * 1.05
        last["stck_hgpr"] = entry - risk * 1.00
        last["stck_lwpr"] = entry - risk * 1.10
        last["stck_prpr"] = entry - risk * 1.05
        stopped = evaluate(
            pd.concat([frame.iloc[:-1], pd.DataFrame([last])], ignore_index=True),
            now=stamp + timedelta(minutes=2),
            state=stop_state,
        )
        self.assertEqual(stopped["action"], "EXIT_STOP")


if __name__ == "__main__":
    unittest.main()
