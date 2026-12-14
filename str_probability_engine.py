"""SOXL-only STR probability model for forward 1/3/5/10 minute direction.

The model uses completed SOXL candles only. Each training row uses features
available at that row's close, while its label is a later close. At inference
time, only labels whose full horizon has already completed are eligible.
It never reads SOXX or relies on any sub-minute lead/latency assumption.
"""
from __future__ import annotations

import math

VERSION = "12.14.18"

HORIZONS = (1, 3, 5, 10)
HORIZON_NOISE_BANDS_PCT = {1: 0.05, 3: 0.10, 5: 0.15, 10: 0.20}
HORIZON_WEIGHTS = {1: 0.10, 3: 0.20, 5: 0.30, 10: 0.40}
CLASS_ORDER = ("DOWN", "FLAT", "UP")
FEATURE_LOOKBACK = 20
MAX_SAMPLES_PER_HORIZON = 1800
MIN_TRAIN_SAMPLES = 100
MIN_VALIDATION_SAMPLES = 20
VALIDATION_FRACTION = 0.20
FIT_EPOCHS = 28
FIT_LEARNING_RATE = 0.12
FIT_L2 = 0.04
MIN_DIRECTION_PROBABILITY = 0.45
MAX_FLAT_PROBABILITY = 0.50
MIN_MEDIUM_HORIZON_PROBABILITY = 0.40


def _number(value, default=None):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


def _clamp(value, low=-5.0, high=5.0):
    return max(low, min(high, float(value)))


def _clean_bars(candles):
    selected = {}
    for row in list(candles or []):
        if not isinstance(row, dict):
            continue
        stamp = _number(row.get("timestamp"))
        open_price = _number(row.get("open"))
        high = _number(row.get("high"))
        low = _number(row.get("low"))
        close = _number(row.get("close"))
        if (
            stamp is None or stamp <= 0
            or open_price is None or high is None or low is None or close is None
            or min(open_price, high, low, close) <= 0
            or high < max(open_price, close)
            or low > min(open_price, close)
            or high < low
        ):
            continue
        selected[int(stamp)] = {
            "timestamp": float(int(stamp)),
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": max(0.0, _number(row.get("volume"), 0.0) or 0.0),
        }
    return [selected[key] for key in sorted(selected)]


def _ema(values, period):
    alpha = 2.0 / (float(period) + 1.0)
    result = []
    current = None
    for value in values:
        current = float(value) if current is None else alpha * float(value) + (1.0 - alpha) * current
        result.append(current)
    return result


def _pct_change(current, previous):
    if previous <= 0:
        return 0.0
    return (current / previous - 1.0) * 100.0


def _build_feature_rows(bars):
    closes = [bar["close"] for bar in bars]
    ema9 = _ema(closes, 9)
    ema20 = _ema(closes, 20)
    rows = []
    for index in range(FEATURE_LOOKBACK, len(bars)):
        # Never build a feature vector across a session break or missing minute.
        if any(
            int(bars[pos]["timestamp"] - bars[pos - 1]["timestamp"]) != 60
            for pos in range(index - FEATURE_LOOKBACK + 1, index + 1)
        ):
            continue
        candle = bars[index]
        close = closes[index]
        span = max(1e-12, candle["high"] - candle["low"])
        path = sum(
            abs(closes[pos] - closes[pos - 1])
            for pos in range(index - 7, index + 1)
        )
        efficiency = (
            abs(close - closes[index - 8]) / path if path > 1e-12 else 0.0
        )
        range_pct = (candle["high"] - candle["low"]) / close * 100.0
        body_pct = (candle["close"] - candle["open"]) / close * 100.0
        close_location = (
            (2.0 * (close - candle["low"]) / span) - 1.0
        )
        features = [
            _clamp(_pct_change(close, closes[index - 1])),
            _clamp(_pct_change(close, closes[index - 3])),
            _clamp(_pct_change(close, closes[index - 5])),
            _clamp(_pct_change(close, closes[index - 10])),
            _clamp((close / ema9[index] - 1.0) * 100.0),
            _clamp((close / ema20[index] - 1.0) * 100.0),
            _clamp(_pct_change(ema9[index], ema9[index - 3])),
            _clamp(efficiency, 0.0, 1.0),
            _clamp(body_pct / max(range_pct, 1e-9), -1.0, 1.0),
            _clamp(close_location, -1.0, 1.0),
            _clamp(range_pct, 0.0, 5.0),
        ]
        rows.append((index, features))
    return rows


def _label_for_return(return_pct, horizon):
    threshold = HORIZON_NOISE_BANDS_PCT[horizon]
    if return_pct > threshold:
        return "UP"
    if return_pct < -threshold:
        return "DOWN"
    return "FLAT"


def _softmax(scores):
    maximum = max(scores)
    values = [math.exp(max(-40.0, min(0.0, score - maximum))) for score in scores]
    total = sum(values)
    if total <= 0.0:
        return [1.0 / len(scores)] * len(scores)
    return [value / total for value in values]


def _fit_scaler(rows):
    width = len(rows[0][0])
    means = []
    scales = []
    for column in range(width):
        values = [row[0][column] for row in rows]
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / max(1, len(values))
        means.append(mean)
        scales.append(max(math.sqrt(variance), 1e-6))
    return means, scales


def _scale_features(features, means, scales):
    return [
        _clamp((value - mean) / scale, -5.0, 5.0)
        for value, mean, scale in zip(features, means, scales)
    ]


def _predict_probabilities(features, weights, means, scales):
    scaled = _scale_features(features, means, scales)
    vector = [1.0, *scaled]
    return _softmax([
        sum(weight * value for weight, value in zip(class_weights, vector))
        for class_weights in weights
    ])


def _fit_softmax(rows):
    means, scales = _fit_scaler(rows)
    classes = list(CLASS_ORDER)
    counts = {name: 0 for name in classes}
    for _features, label in rows:
        counts[label] += 1
    total = float(len(rows))
    weights = []
    for name in classes:
        prior = max(1e-4, counts[name] / total)
        weights.append([math.log(prior), *([0.0] * len(means))])

    scaled_rows = [
        (_scale_features(features, means, scales), classes.index(label))
        for features, label in rows
    ]
    width = len(means) + 1
    for epoch in range(FIT_EPOCHS):
        gradients = [[0.0] * width for _ in classes]
        for features, actual in scaled_rows:
            vector = [1.0, *features]
            probabilities = _softmax([
                sum(weight * value for weight, value in zip(class_weights, vector))
                for class_weights in weights
            ])
            for class_index in range(len(classes)):
                error = probabilities[class_index] - (1.0 if class_index == actual else 0.0)
                for column, value in enumerate(vector):
                    gradients[class_index][column] += error * value
        learning_rate = FIT_LEARNING_RATE / (1.0 + epoch * 0.015)
        inverse_count = 1.0 / total
        for class_index in range(len(classes)):
            for column in range(width):
                gradient = gradients[class_index][column] * inverse_count
                if column:
                    gradient += FIT_L2 * weights[class_index][column]
                weights[class_index][column] -= learning_rate * gradient
    return weights, means, scales


def _evaluate_validation(rows, model):
    weights, means, scales = model
    correct = 0
    losses = []
    brier_total = 0.0
    counts = {name: 0 for name in CLASS_ORDER}
    for features, actual in rows:
        counts[actual] += 1
        probabilities = _predict_probabilities(features, weights, means, scales)
        predicted = CLASS_ORDER[max(range(3), key=lambda index: probabilities[index])]
        correct += int(predicted == actual)
        actual_index = CLASS_ORDER.index(actual)
        losses.append(-math.log(max(1e-12, probabilities[actual_index])))
        brier_total += sum(
            (probabilities[index] - (1.0 if index == actual_index else 0.0)) ** 2
            for index in range(3)
        )
    size = len(rows)
    baseline_accuracy = max(counts.values()) / size if size else 0.0
    return {
        "accuracy_pct": round(100.0 * correct / size, 2) if size else None,
        "majority_baseline_pct": round(100.0 * baseline_accuracy, 2) if size else None,
        "log_loss": round(sum(losses) / size, 5) if size else None,
        "brier_score": round(brier_total / size, 5) if size else None,
        "sample_count": size,
        "class_counts": counts,
    }


def _fit_horizon(feature_rows, bars, horizon):
    labelled = []
    for index, features in feature_rows:
        future_index = index + horizon
        if future_index >= len(bars):
            continue
        # A horizon is measured in consecutive 1-minute bars, not simply the
        # next N rows. This avoids spanning overnight/session/data gaps.
        if any(
            int(bars[pos]["timestamp"] - bars[pos - 1]["timestamp"]) != 60
            for pos in range(index + 1, future_index + 1)
        ):
            continue
        future_return = _pct_change(
            bars[future_index]["close"], bars[index]["close"]
        )
        labelled.append(
            (index, features, _label_for_return(future_return, horizon))
        )
    labelled = labelled[-MAX_SAMPLES_PER_HORIZON:]
    sample_count = len(labelled)
    if sample_count:
        validation_start_index = labelled[
            min(sample_count - 1, int(sample_count * (1.0 - VALIDATION_FRACTION)))
        ][0]
    else:
        validation_start_index = 0
    # Purge training rows whose forward label would overlap the validation
    # interval. Validation remains chronologically later than every train label.
    training = [
        (features, label)
        for index, features, label in labelled
        if index + horizon < validation_start_index
    ]
    validation = [
        (features, label)
        for index, features, label in labelled
        if index >= validation_start_index
    ]
    if (
        len(training) < MIN_TRAIN_SAMPLES
        or len(validation) < MIN_VALIDATION_SAMPLES
    ):
        return {
            "status": "DATA_WAIT",
            "sample_count": sample_count,
            "training_count": len(training),
            "validation_count": len(validation),
            "reason": (
                f"연속분 데이터 또는 학습/검증 표본 부족"
                f"(train={len(training)}, validation={len(validation)})"
            ),
        }, None

    validation_model = _fit_softmax(training)
    metrics = _evaluate_validation(validation, validation_model)
    # Once the chronological holdout has been scored, refit the deployment
    # model on every fully-labeled historical row. At inference time these
    # are all past observations, so no future candle information is involved.
    deployment_rows = [
        (features, label) for _index, features, label in labelled
    ]
    deployment_model = _fit_softmax(deployment_rows)
    return {
        "status": "READY",
        "sample_count": sample_count,
        "training_count": len(training),
        "validation": metrics,
    }, deployment_model


def evaluate_str_probabilities(candles):
    """Fit chronological horizon models and estimate the next SOXL direction."""
    bars = _clean_bars(candles)
    if len(bars) < FEATURE_LOOKBACK + MIN_TRAIN_SAMPLES + MIN_VALIDATION_SAMPLES + max(HORIZONS):
        return {
            "version": VERSION,
            "engine": "STR_PROBABILITY_V1",
            "status": "DATA_WAIT",
            "reason": f"SOXL 완료 1분봉 부족({len(bars)}개)",
            "bar_timestamp": bars[-1]["timestamp"] if bars else None,
            "horizons": {},
        }

    feature_rows = _build_feature_rows(bars)
    latest_features = feature_rows[-1][1] if feature_rows and feature_rows[-1][0] == len(bars) - 1 else None
    if latest_features is None:
        return {
            "version": VERSION,
            "engine": "STR_PROBABILITY_V1",
            "status": "DATA_WAIT",
            "reason": "최신 SOXL 완료봉 특징 계산 불가",
            "bar_timestamp": bars[-1]["timestamp"],
            "horizons": {},
        }

    horizon_results = {}
    weighted = {name: 0.0 for name in CLASS_ORDER}
    total_weight = 0.0
    validation_weighted_accuracy = 0.0
    validation_weighted_baseline = 0.0
    validation_weight = 0.0

    for horizon in HORIZONS:
        model_result, model = _fit_horizon(feature_rows, bars, horizon)
        key = f"{horizon}m"
        if model is None:
            horizon_results[key] = model_result
            continue
        probabilities = _predict_probabilities(
            latest_features, model[0], model[1], model[2]
        )
        horizon_results[key] = {
            **model_result,
            "probabilities": {
                name.lower(): round(probabilities[index] * 100.0, 2)
                for index, name in enumerate(CLASS_ORDER)
            },
        }
        weight = HORIZON_WEIGHTS[horizon]
        total_weight += weight
        for index, name in enumerate(CLASS_ORDER):
            weighted[name] += probabilities[index] * weight
        validation = model_result["validation"]
        if validation.get("accuracy_pct") is not None:
            validation_weighted_accuracy += validation["accuracy_pct"] * weight
            validation_weighted_baseline += validation["majority_baseline_pct"] * weight
            validation_weight += weight

    if total_weight < 0.999:
        return {
            "version": VERSION,
            "engine": "STR_PROBABILITY_V1",
            "status": "DATA_WAIT",
            "reason": "일부 예측 구간의 검증 표본 부족 — 신규 진입 보류",
            "bar_timestamp": bars[-1]["timestamp"],
            "sample_bar_count": len(bars),
            "horizons": horizon_results,
        }

    probabilities = {
        name.lower(): round(value / total_weight * 100.0, 2)
        for name, value in weighted.items()
    }
    validation_summary = {
        "accuracy_pct": round(validation_weighted_accuracy / validation_weight, 2)
        if validation_weight else None,
        "majority_baseline_pct": round(validation_weighted_baseline / validation_weight, 2)
        if validation_weight else None,
    }
    best_class = max(probabilities, key=probabilities.get)
    return {
        "version": VERSION,
        "engine": "STR_PROBABILITY_V1",
        "status": "READY",
        "reason": "SOXL 과거 완료봉 순차 학습 및 1/3/5/10분 확률 계산 완료",
        "bar_timestamp": bars[-1]["timestamp"],
        "sample_bar_count": len(bars),
        "probabilities": probabilities,
        "dominant_class": best_class.upper(),
        "validation": validation_summary,
        "horizons": horizon_results,
    }


def evaluate_probability_gate(probability_result, direction):
    """Gate new entries only; callers must keep protective exits independent."""
    result = probability_result if isinstance(probability_result, dict) else {}
    requested = str(direction or "").upper().strip()
    class_name = "up" if requested == "BULLISH" else "down" if requested == "BEARISH" else ""
    if requested not in {"BULLISH", "BEARISH"}:
        return {
            "allowed": False,
            "status": "INVALID_DIRECTION",
            "direction": requested,
            "reason": "유효하지 않은 STR 진입 방향",
        }
    if str(result.get("status") or "").upper() != "READY":
        return {
            "allowed": False,
            "status": "DATA_WAIT",
            "direction": requested,
            "reason": str(result.get("reason") or "PROB 검증 데이터 대기"),
        }

    values = result.get("probabilities") if isinstance(result.get("probabilities"), dict) else {}
    directional = _number(values.get(class_name), 0.0) or 0.0
    opposite_key = "down" if class_name == "up" else "up"
    opposite = _number(values.get(opposite_key), 0.0) or 0.0
    flat = _number(values.get("flat"), 100.0) or 0.0
    horizons = result.get("horizons") if isinstance(result.get("horizons"), dict) else {}
    medium_values = []
    for key in ("3m", "5m", "10m"):
        details = horizons.get(key) if isinstance(horizons.get(key), dict) else {}
        probs = details.get("probabilities") if isinstance(details.get("probabilities"), dict) else {}
        medium_values.append(_number(probs.get(class_name), 0.0) or 0.0)
    medium_average = sum(medium_values) / len(medium_values) if medium_values else 0.0
    reasons = []
    if directional < MIN_DIRECTION_PROBABILITY * 100.0:
        reasons.append(
            f"종합 {requested} 확률 {directional:.1f}% < "
            f"{MIN_DIRECTION_PROBABILITY * 100.0:.0f}%"
        )
    if directional <= opposite:
        reasons.append(f"반대 방향 확률({opposite:.1f}%) 우위")
    if flat > MAX_FLAT_PROBABILITY * 100.0:
        reasons.append(f"횡보 확률 {flat:.1f}% > {MAX_FLAT_PROBABILITY * 100.0:.0f}%")
    if medium_average < MIN_MEDIUM_HORIZON_PROBABILITY * 100.0:
        reasons.append(
            f"3/5/10분 평균 방향 확률 {medium_average:.1f}% < "
            f"{MIN_MEDIUM_HORIZON_PROBABILITY * 100.0:.0f}%"
        )
    return {
        "allowed": not reasons,
        "status": "ALLOW" if not reasons else "BLOCK",
        "direction": requested,
        "direction_probability_pct": round(directional, 2),
        "opposite_probability_pct": round(opposite, 2),
        "flat_probability_pct": round(flat, 2),
        "medium_horizon_probability_pct": round(medium_average, 2),
        "reason": "PROB 방향 확률 확인" if not reasons else " / ".join(reasons),
    }

[executed on device: Minion-2.local (d1dbae32-33e0-4961-956a-171b60460776)]