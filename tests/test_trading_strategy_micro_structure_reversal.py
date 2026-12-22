import unittest

from trading_strategy import evaluate_strategy


START = 1_800_000_000

BASE_LH_LL = [
    (10.2, 9.8, 10.0), (10.6, 9.9, 10.2), (12.0, 10.0, 11.5),
    (11.0, 9.5, 10.0), (10.8, 9.0, 9.5), (11.3, 9.4, 10.2),
    (11.5, 9.3, 10.5), (10.9, 8.8, 9.7), (10.5, 9.1, 9.6),
    (10.2, 9.2, 9.5), (10.1, 9.0, 9.8), (10.0, 9.0, 9.45),
]

MICRO_BULLISH_BARS = [
    (10.4, 9.5, 9.9),
    (10.8, 9.7, 10.5),
    (11.4, 10.2, 11.1),
]


def make_micro_bullish_rows(last_closes=(10.8, 10.95, 11.1)):
    candles = BASE_LH_LL + MICRO_BULLISH_BARS
    rows = []
    for index, (high, low, close) in enumerate(candles):
        bucket = START + index * 180
        minute_closes = (
            list(last_closes) if index == len(candles) - 1 else [close] * 3
        )
        for minute, minute_close in enumerate(minute_closes):
            rows.append({
                "timestamp": bucket + minute * 60,
                "open": minute_close,
                "high": max(high, minute_close),
                "low": min(low, minute_close),
                "close": minute_close,
                "volume": 100,
            })
    return rows


def make_micro_bearish_rows():
    rows = []
    candles = [
        (10.8, 10.0, 10.5),
        (10.4, 9.8, 10.1),
        (10.0, 9.2, 9.4),
    ]
    for index, (high, low, close) in enumerate(candles):
        bucket = START + index * 180
        closes = [close] * 3
        for minute, minute_close in enumerate(closes):
            rows.append({
                "timestamp": bucket + minute * 60,
                "open": minute_close,
                "high": max(high, minute_close),
                "low": min(low, minute_close),
                "close": minute_close,
                "volume": 100,
            })
    return rows


def make_wait_5m():
    return [
        {"timestamp": START + index * 300, "close": 100.0}
        for index in range(20)
    ]


def make_bearish_5m():
    return [
        {"timestamp": START + index * 300, "close": 120.0 - index}
        for index in range(20)
    ]


def append_next_minute(rows, close):
    last = rows[-1]
    return rows + [{
        "timestamp": last["timestamp"] + 60,
        "open": close,
        "high": close + 0.05,
        "low": close - 0.05,
        "close": close,
        "volume": 100,
    }]


class MicroStructureReversalTests(unittest.TestCase):
    def _evaluate(self, rows, state=None, bars_5m=None):
        return evaluate_strategy(
            "USA",
            rows,
            bars_5m if bars_5m is not None else make_bearish_5m(),
            {
                "now_ts": rows[-1]["timestamp"] + 61,
                "state": state or {"last_accepted_direction": "BEARISH"},
            },
        )

    def test_recent_higher_highs_higher_lows_override_stale_lh_ll_pivots(self):
        rows = make_micro_bullish_rows()
        result = self._evaluate(rows)
        d = result["diagnostics"]

        self.assertIn(d["swing_structure"], {"LH+HL", "LH+LL"})
        self.assertNotEqual(d["pivot_structural_candidate_direction"], "BULLISH")
        self.assertEqual(d["micro_structure"], "HH+HL")
        self.assertEqual(d["micro_structure_direction"], "BULLISH")
        self.assertEqual(d["micro_structure_trigger"], "MICRO_BOS_UP")
        self.assertAlmostEqual(d["micro_structure_breakout_level"], 10.8)
        self.assertGreaterEqual(d["micro_structure_breakout_pct"], 0.10)
        self.assertEqual(d["structural_candidate_source"], "MICRO_3M")
        self.assertEqual(d["structural_candidate_direction"], "BULLISH")
        self.assertTrue(d["structural_candidate_active"])
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["previous_direction"], "BEARISH")
        self.assertFalse(result["entry_allowed"])

    def test_micro_bullish_candidate_confirms_after_completed_1m_followthrough(self):
        rows = make_micro_bullish_rows()
        first = self._evaluate(rows)
        self.assertTrue(first["diagnostics"]["micro_structure_pending"])
        self.assertEqual(first["direction"], "WAIT")

        continued = append_next_minute(rows, 11.25)
        result = self._evaluate(continued, state=first["state"])
        d = result["diagnostics"]

        self.assertTrue(d["micro_structure_confirmed"])
        self.assertGreaterEqual(d["micro_structure_continuation_pct"], 0.10)
        self.assertEqual(result["candidate_direction"], "BULLISH")
        self.assertEqual(result["direction"], "BULLISH")
        self.assertTrue(result["signal_event"])
        self.assertTrue(result["entry_allowed"])
        self.assertEqual(result["state"]["last_accepted_direction"], "BULLISH")
        self.assertNotIn("rapid_structure_candidate", result["state"])

    def test_micro_structure_suppresses_old_bearish_decision_even_before_1m_alignment(self):
        rows = make_micro_bullish_rows(last_closes=(10.8, 11.1, 11.0))
        result = self._evaluate(rows)
        d = result["diagnostics"]

        self.assertEqual(d["micro_structure_direction"], "BULLISH")
        self.assertEqual(d["one_minute_momentum_direction"], "WAIT")
        self.assertFalse(d["micro_structure_pending"])
        self.assertTrue(d["structural_candidate_active"])
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])

    def test_failed_micro_followthrough_keeps_wait_not_stale_bearish(self):
        rows = make_micro_bullish_rows()
        first = self._evaluate(rows)
        bounced = append_next_minute(rows, 11.05)
        result = self._evaluate(bounced, state=first["state"])
        d = result["diagnostics"]

        self.assertFalse(d["micro_structure_confirmed"])
        self.assertTrue(d["structural_candidate_active"])
        self.assertEqual(result["direction"], "WAIT")
        self.assertEqual(result["previous_direction"], "BEARISH")
        self.assertFalse(result["entry_allowed"])

    def test_micro_structure_invalidates_when_new_three_minute_sequence_breaks(self):
        rows = make_micro_bullish_rows()
        first = self._evaluate(rows)
        # Complete another 3-minute bar with a lower high and lower low.
        bucket = START + len(BASE_LH_LL + MICRO_BULLISH_BARS) * 180
        extra = []
        for minute, close in enumerate((10.9, 10.85, 10.8)):
            extra.append({
                "timestamp": bucket + minute * 60,
                "open": close,
                "high": 10.95,
                "low": 10.7,
                "close": close,
                "volume": 100,
            })
        changed = rows + extra
        result = self._evaluate(changed, state=first["state"])
        d = result["diagnostics"]

        self.assertNotEqual(d["micro_structure_direction"], "BULLISH")
        self.assertFalse(d["micro_structure_pending"])
        self.assertFalse(d["micro_structure_confirmed"])
        self.assertEqual(result["direction"], "BEARISH")
        self.assertEqual(result["candidate_direction"], "WAIT")
        self.assertFalse(result["signal_event"])
        self.assertFalse(result["entry_allowed"])

    def test_micro_bearish_mirror_requires_lower_highs_lower_lows_and_close_break(self):
        # Extend a neutral baseline with three declining completed 3m bars.
        base = [(12.0, 11.5, 11.8), (11.8, 11.4, 11.6), (11.7, 11.3, 11.5),
                (11.6, 11.2, 11.4), (11.5, 11.1, 11.3), (11.4, 11.0, 11.2),
                (11.3, 10.9, 11.0), (11.2, 10.8, 10.9)]
        candles = base + [(11.0, 10.6, 10.8), (10.8, 10.4, 10.5), (10.5, 10.0, 10.1)]
        rows = []
        for index, (high, low, close) in enumerate(candles):
            bucket = START + index * 180
            closes = [close] * 3
            if index == len(candles) - 1:
                closes = [10.3, 10.2, 10.1]
            for minute, minute_close in enumerate(closes):
                rows.append({
                    "timestamp": bucket + minute * 60,
                    "open": minute_close,
                    "high": max(high, minute_close),
                    "low": min(low, minute_close),
                    "close": minute_close,
                    "volume": 100,
                })
        result = self._evaluate(rows, state={"last_accepted_direction": "BULLISH"})
        d = result["diagnostics"]

        self.assertEqual(d["micro_structure"], "LH+LL")
        self.assertEqual(d["micro_structure_direction"], "BEARISH")
        self.assertEqual(d["micro_structure_trigger"], "MICRO_BOS_DOWN")
        self.assertEqual(result["direction"], "WAIT")
        self.assertFalse(result["entry_allowed"])


if __name__ == "__main__":
    unittest.main()