"""Shared KOR/USA forecast calculation and strict input-quality gates.

Market-specific collectors provide KIS completed-bar trend and momentum features.
This module owns the common 70/30 signal blend, weighted score, consensus
confidence, and DATA_WAIT contract. It never issues orders or falls back to
missing chart inputs.
"""
from __future__ import annotations

import math


VERSION = "12.02.06"

# The two markets have separate input profiles, but use exactly the same
# scoring and confidence calculation below.
SIMPLE_KOR_WEIGHTS = {
    "K200F": 40.0,
    "SAMSUNG": 20.0,
    "SK_HYNIX": 20.0,
    "US_MARKET": 20.0,
}
SIMPLE_US_WEIGHTS = {
    "QQQ": 30.0,
    "SOXX": 30.0,
    "VIXY": 12.0,
    "USO": 8.0,
    "IEF": 12.0,
    "UUP": 8.0,
}

TREND_WEIGHT = 0.70
MOMENTUM_WEIGHT = 0.30
BULLISH_THRESHOLD = 10.0
BEARISH_THRESHOLD = -10.0
MIN_DIRECTION_CONFIDENCE = 60.0

# The same momentum horizons and sensitivity are applied to every factor.
_MOMENTUM_COMPONENTS = (
    ("change_1m_pct", 0.20, 0.12),
    ("change_5m_pct", 0.50, 0.35),
    ("change_15m_pct", 0.30, 0.75),
)
_INVERSE_FACTORS = frozenset({"VIXY", "USO", "UUP"})


def _number(value, default=None):
    try:
        if value is None:
            return default
        result = float(value)
        if not math.isfinite(result):
            return default
        return result
    except (TypeError, ValueError, OverflowError):
        return default


def _clamp(value, low=-1.0, high=1.0):
    value = _number(value, 0.0)
    return max(low, min(high, value))


def _pct_change(current, previous):
    current = _number(current)
    previous = _number(previous)
    if current is None or previous is None or previous <= 0:
        return None
    return (current / previous - 1.0) * 100.0


def momentum_features_from_closes(values):
    """Build 1m/5m/15m features from chronological completed 1m closes.

    These are required forecast inputs. Missing horizons remain None and cause
    DATA_WAIT; the scorer never substitutes the historical trend score alone.
    """
    closes = []
    for value in list(values or []):
        number = _number(value)
        if number is not None and number > 0:
            closes.append(number)
    if len(closes) < 16:
        return {
            "change_1m_pct": None,
            "change_5m_pct": None,
            "change_15m_pct": None,
        }
    return {
        "change_1m_pct": _pct_change(closes[-1], closes[-2]),
        "change_5m_pct": _pct_change(closes[-1], closes[-6]),
        "change_15m_pct": _pct_change(closes[-1], closes[-16]),
    }


def _snapshot_age(snapshot, now_ts):
    if not isinstance(snapshot, dict):
        return None
    age = _number(snapshot.get("age_sec"))
    if age is not None:
        return max(0.0, age)
    stamp = _number(snapshot.get("timestamp"))
    if stamp is None or stamp <= 0:
        return None
    return max(0.0, float(now_ts) - stamp)


def _snapshot_trend_score(snapshot):
    if not isinstance(snapshot, dict):
        return None
    nested = snapshot.get("trend")
    if isinstance(nested, dict) and nested.get("ready") is False:
        return None
    trend = _number(snapshot.get("trend_score"))
    if trend is None and isinstance(nested, dict):
        trend = _number(nested.get("trend_score"))
    return trend


def _momentum_score(snapshot):
    if not isinstance(snapshot, dict):
        return None
    weighted = 0.0
    for field, weight, scale_pct in _MOMENTUM_COMPONENTS:
        change = _number(snapshot.get(field))
        if change is None:
            return None
        weighted += weight * math.tanh(change / scale_pct)
    return _clamp(weighted)


def _factor_signal(
    key,
    snapshot,
    *,
    now_ts,
    max_age_sec,
    inverse=False,
):
    """Return a common 70/30 signal only from a complete fresh KIS input."""
    row = {
        "score": None,
        "trend_score": None,
        "momentum_score": None,
        "last_value": _number((snapshot or {}).get("last")) if isinstance(snapshot, dict) else None,
        "age_sec": _snapshot_age(snapshot, now_ts),
        "freshness_limit_sec": float(max_age_sec),
        "freshness_ok": None,
        "timestamp": _number((snapshot or {}).get("timestamp")) if isinstance(snapshot, dict) else None,
        "source": str((snapshot or {}).get("source") or "") if isinstance(snapshot, dict) else "",
        "symbol": str((snapshot or {}).get("symbol") or (snapshot or {}).get("source_symbol") or "") if isinstance(snapshot, dict) else "",
        "proxy_symbol": str((snapshot or {}).get("proxy_symbol") or "") if isinstance(snapshot, dict) else "",
        "source_frequency": str((snapshot or {}).get("source_frequency") or "") if isinstance(snapshot, dict) else "",
        "trend_ready": False,
        "trend_bars": 0,
        "trend_required_bars": 0,
        "missing_fields": [],
    }
    if not isinstance(snapshot, dict):
        row["missing_fields"] = ["snapshot"]
        return None, row, "데이터 없음"

    source = row["source"].upper()
    if not source.startswith("KIS"):
        row["missing_fields"].append("KIS source")
    age = row["age_sec"]
    row["freshness_ok"] = age is not None and age <= float(max_age_sec)
    if age is None:
        row["missing_fields"].append("timestamp/age")
    elif age > float(max_age_sec):
        row["missing_fields"].append("stale")

    nested = snapshot.get("trend")
    if isinstance(nested, dict):
        row["trend_ready"] = bool(nested.get("ready", True))
        row["trend_bars"] = int(_number(nested.get("five_minute_bars"), 0) or 0)
        row["trend_required_bars"] = int(_number(nested.get("required_bars"), 0) or 0)
    trend = _snapshot_trend_score(snapshot)
    if trend is None:
        row["missing_fields"].append("completed trend score")
    else:
        row["trend_score"] = round(_clamp(trend / 100.0) * 100.0, 2)

    momentum = _momentum_score(snapshot)
    if momentum is None:
        row["missing_fields"].append("1m/5m/15m momentum")
    else:
        row["momentum_score"] = round(momentum * 100.0, 2)

    if row["missing_fields"]:
        if "stale" in row["missing_fields"]:
            reason = f"오래된 데이터({age:.0f}s > {float(max_age_sec):.0f}s)"
        elif "KIS source" in row["missing_fields"]:
            reason = f"KIS 데이터가 아님({row['source'] or '출처 없음'})"
        else:
            reason = "필수 완료봉 추세/모멘텀 입력 부족"
        return None, row, reason

    trend_signal = _clamp(trend / 100.0)
    signal = _clamp(
        TREND_WEIGHT * trend_signal + MOMENTUM_WEIGHT * momentum
    )
    if inverse or key in _INVERSE_FACTORS:
        signal = -signal
    row["score"] = round(signal * 100.0, 2)
    return signal, row, ""


def _weighted_summary(values, weights):
    score = _clamp(sum(float(weights[key]) * float(values[key]) for key in weights) / 100.0)
    bullish_weight = sum(
        float(weights[key]) for key in weights if values[key] > 0
    )
    bearish_weight = sum(
        float(weights[key]) for key in weights if values[key] < 0
    )
    confidence = max(bullish_weight, bearish_weight)
    if score >= BULLISH_THRESHOLD / 100.0 and bullish_weight >= MIN_DIRECTION_CONFIDENCE:
        direction = "BULLISH"
    elif score <= BEARISH_THRESHOLD / 100.0 and bearish_weight >= MIN_DIRECTION_CONFIDENCE:
        direction = "BEARISH"
    else:
        direction = "NEUTRAL"
    return round(score * 100.0, 2), direction, round(confidence, 2)


def _missing_result(
    market,
    reason,
    *,
    weights,
    component_scores,
    factor_rows,
    missing,
    extra=None,
):
    result = {
        "market": market,
        "status": "DATA_WAIT",
        "direction": "WAIT",
        "score": None,
        "confidence": 0.0,
        "confidence_threshold": MIN_DIRECTION_CONFIDENCE,
        "confidence_basis": "weighted_directional_consensus_pct",
        "reason": reason,
        "component_scores": component_scores,
        "factor_weights": dict(weights),
        "factor_rows": factor_rows,
        "missing": list(missing),
        "data_key": "",
    }
    if isinstance(extra, dict):
        result.update(extra)
    return result


def _ready_result(
    market,
    values,
    weights,
    *,
    component_rows,
    data_key,
    reason,
    extra=None,
    consensus_values=None,
    consensus_weights=None,
):
    score, direction, confidence = _weighted_summary(values, weights)
    if isinstance(consensus_values, dict) and isinstance(consensus_weights, dict):
        _, direction, confidence = _weighted_summary(
            consensus_values, consensus_weights
        )
    result = {
        "market": market,
        "status": "READY",
        "direction": direction,
        "score": score,
        "confidence": confidence,
        "confidence_threshold": MIN_DIRECTION_CONFIDENCE,
        "confidence_basis": "weighted_directional_consensus_pct",
        "reason": reason,
        "component_scores": {
            key: round(values[key] * 100.0, 2) for key in weights
        },
        "factor_weights": dict(weights),
        "factor_rows": component_rows,
        "missing": [],
        "data_key": str(data_key or ""),
    }
    if isinstance(extra, dict):
        result.update(extra)
    return result


def _data_key(*snapshots):
    stamps = []
    for item in snapshots:
        stamp = _number((item or {}).get("timestamp")) if isinstance(item, dict) else None
        stamps.append(str(int(stamp // 60)) if stamp is not None and stamp > 0 else "NA")
    return ":".join(stamps)


def score_kor_decision(snapshot, now_ts=None):
    """KOR adapter: domestic futures/bluechips plus a complete six-ETF US group."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    now_value = _number(now_ts, None)
    if now_value is None:
        import time
        now_value = time.time()
    off_session = bool(snapshot.get("off_session"))
    domestic_limit = 86400.0 if off_session else 180.0
    # The latest U.S. completed session is context for KOR; allow weekends and
    # short exchange holidays, but never a week-old ETF candle.
    us_context_limit = 259200.0

    stocks = snapshot.get("stocks") if isinstance(snapshot.get("stocks"), dict) else {}
    us_market = snapshot.get("us_market") if isinstance(snapshot.get("us_market"), dict) else {}
    missing = []
    top_values = {}
    top_rows = {}
    all_snapshots = []

    for key, source_snapshot, limit in (
        ("K200F", snapshot.get("futures"), domestic_limit),
        ("SAMSUNG", stocks.get("SAMSUNG"), domestic_limit),
        ("SK_HYNIX", stocks.get("SK_HYNIX"), domestic_limit),
    ):
        signal, row, reason = _factor_signal(
            key, source_snapshot, now_ts=now_value, max_age_sec=limit
        )
        top_rows[key] = row
        all_snapshots.append(source_snapshot)
        if signal is None:
            missing.append(f"{key} ({reason})")
        else:
            top_values[key] = signal

    us_values = {}
    us_rows = {}
    for key in SIMPLE_US_WEIGHTS:
        source_snapshot = us_market.get(key)
        signal, row, reason = _factor_signal(
            key, source_snapshot, now_ts=now_value,
            max_age_sec=us_context_limit,
            inverse=key in _INVERSE_FACTORS,
        )
        us_rows[key] = row
        all_snapshots.append(source_snapshot)
        if signal is None:
            missing.append(f"US_{key} ({reason})")
        else:
            us_values[key] = signal

    if len(us_values) == len(SIMPLE_US_WEIGHTS):
        us_group_score, _us_group_direction, us_group_confidence = _weighted_summary(
            us_values, SIMPLE_US_WEIGHTS
        )
        top_values["US_MARKET"] = us_group_score / 100.0
        top_rows["US_MARKET"] = {
            "score": us_group_score,
            "confidence": us_group_confidence,
            "members": {key: dict(us_rows[key]) for key in SIMPLE_US_WEIGHTS},
        }
    else:
        missing.append("US_MARKET (6개 미국 ETF 전체 필요)")

    component_scores = {
        key: round(top_values[key] * 100.0, 2) if key in top_values else None
        for key in SIMPLE_KOR_WEIGHTS
    }
    us_market_scores = {
        key: round(us_values[key] * 100.0, 2) if key in us_values else None
        for key in SIMPLE_US_WEIGHTS
    }
    extra = {
        "us_market_scores": us_market_scores,
        "us_market_weights": dict(SIMPLE_US_WEIGHTS),
        "us_market_rows": us_rows,
        "source_errors": dict(snapshot.get("errors") or {}),
    }
    if missing or len(top_values) != len(SIMPLE_KOR_WEIGHTS):
        return _missing_result(
            "KOR",
            "국내 선물·대형주와 미국 보조 ETF의 필수 KIS 추세 및 1m/5m/15m 모멘텀 입력이 모두 충족되지 않아 방향 판정을 보류합니다.",
            weights=SIMPLE_KOR_WEIGHTS,
            component_scores=component_scores,
            factor_rows=top_rows,
            missing=missing or ["KOR 필수 입력"],
            extra=extra,
        )

    key = _data_key(*all_snapshots)
    return _ready_result(
        "KOR",
        top_values,
        SIMPLE_KOR_WEIGHTS,
        component_rows=top_rows,
        data_key=key,
        reason=(
            "공통 예측 계산: 완료봉 추세 70% + 1m/5m/15m 모멘텀 30%; "
            "KOSPI200 40% · 삼성전자 20% · SK하이닉스 20% · 미국 ETF 묶음 20%"
        ),
        extra=extra,
        consensus_values={
            "K200F": top_values["K200F"],
            "SAMSUNG": top_values["SAMSUNG"],
            "SK_HYNIX": top_values["SK_HYNIX"],
            **{f"US_{key}": us_values[key] for key in SIMPLE_US_WEIGHTS},
        },
        consensus_weights={
            "K200F": 40.0,
            "SAMSUNG": 20.0,
            "SK_HYNIX": 20.0,
            **{
                f"US_{key}": SIMPLE_KOR_WEIGHTS["US_MARKET"] * inner_weight / 100.0
                for key, inner_weight in SIMPLE_US_WEIGHTS.items()
            },
        },
    )


def score_usa_decision(snapshot, now_ts=None):
    """USA adapter: all six KIS ETF inputs pass through the same KOR forecast formula."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    now_value = _number(now_ts, None)
    if now_value is None:
        import time
        now_value = time.time()
    off_session = bool(snapshot.get("off_session"))
    values = {}
    rows = {}
    missing = []
    for key in SIMPLE_US_WEIGHTS:
        item = snapshot.get(key)
        source_frequency = str((item or {}).get("source_frequency") or "1m").lower() if isinstance(item, dict) else "1m"
        source_delay = max(
            0.0,
            _number((item or {}).get("source_delay_minutes"), 0.0) or 0.0,
        ) * 60.0 if isinstance(item, dict) else 0.0
        limit = 180.0
        if off_session:
            if key == "QQQ":
                limit = 7200.0
            elif key == "SOXX":
                limit = 180.0 + source_delay + (120.0 if source_frequency == "5m" else 0.0)
            else:
                limit = 86400.0
        elif key == "SOXX":
            limit = 180.0 + source_delay + (120.0 if source_frequency == "5m" else 0.0)

        signal, row, reason = _factor_signal(
            key,
            item,
            now_ts=now_value,
            max_age_sec=limit,
            inverse=key in _INVERSE_FACTORS,
        )
        rows[key] = row
        if signal is None:
            missing.append(f"{key} ({reason})")
        else:
            values[key] = signal

    component_scores = {
        key: round(values[key] * 100.0, 2) if key in values else None
        for key in SIMPLE_US_WEIGHTS
    }
    extra = {"source_errors": dict(snapshot.get("errors") or {})}
    if missing or len(values) != len(SIMPLE_US_WEIGHTS):
        return _missing_result(
            "USA",
            "QQQ·SOXX·VIXY·USO·IEF·UUP 전체가 신선한 KIS 완료봉 추세와 1m/5m/15m 모멘텀을 제공하지 않아 방향 판정을 보류합니다.",
            weights=SIMPLE_US_WEIGHTS,
            component_scores=component_scores,
            factor_rows=rows,
            missing=missing or ["USA 필수 입력"],
            extra=extra,
        )

    return _ready_result(
        "USA",
        values,
        SIMPLE_US_WEIGHTS,
        component_rows=rows,
        data_key=_data_key(*(snapshot.get(key) for key in SIMPLE_US_WEIGHTS)),
        reason=(
            "공통 예측 계산: 완료봉 추세 70% + 1m/5m/15m 모멘텀 30%; "
            "QQQ 30% · SOXX 30% · VIXY 12% · USO 8% · IEF 12% · UUP 8%"
        ),
        extra=extra,
    )


def score_market_forecast(market, snapshot, now_ts=None):
    """Public single scoring entry point; market modules only select input shape."""
    market_code = str(market or "").upper().strip()
    if market_code == "KOR":
        return score_kor_decision(snapshot, now_ts=now_ts)
    if market_code == "USA":
        return score_usa_decision(snapshot, now_ts=now_ts)
    raise ValueError("market must be 'KOR' or 'USA'")
