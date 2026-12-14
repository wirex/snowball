"""KOR pre-entry risk adapter using completed KODEX 200 OHLC candles."""
from __future__ import annotations

VERSION = "12.14.02"
ENGINE_ID = "KOR_ENTRY_LOSS_PREVENTION_V1"


def evaluate_kor_entry_risk(bars, direction, *, now_ts=None, minimum_bars=30):
    from entry_loss_prevention import evaluate_usa_entry_risk

    result = dict(evaluate_usa_entry_risk(
        bars, direction, now_ts=now_ts, minimum_bars=minimum_bars
    ) or {})
    result["engine"] = ENGINE_ID
    result["version"] = VERSION
    return result
