"""KODEX 200-only wrapper around the shared chronological STR probability model."""
from __future__ import annotations

VERSION = "12.13.06"
ENGINE_ID = "KOR_STR_PROBABILITY_V1"


def evaluate_kor_str_probabilities(candles):
    from str_probability_engine import evaluate_str_probabilities

    result = dict(evaluate_str_probabilities(candles) or {})
    result["version"] = VERSION
    result["engine"] = ENGINE_ID
    result["source"] = "KODEX_200_069500_KIS_COMPLETED_1M_ONLY"
    return result


def evaluate_kor_probability_gate(probability_result, direction):
    from str_probability_engine import evaluate_probability_gate

    result = dict(evaluate_probability_gate(probability_result, direction) or {})
    result["engine"] = ENGINE_ID
    return result
