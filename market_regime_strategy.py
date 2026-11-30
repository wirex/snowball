# -*- coding: utf-8 -*-
"""Market-regime scoring for SnowBall.

Direction is derived only from weighted SOXX constituents and macro-market inputs.
No EMA, stochastic, BOS, or candle-pattern calculation is performed here.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from urllib.parse import quote

import requests


# Latest verified issuer holdings snapshot; dynamically refreshed once per New York
# calendar day from BlackRock's official CSV. Fallback is the Nov. 27, 2026 snapshot.
# Source: https://www.ishares.com/us/products/239705/ishares-semiconductor-etf/latest-holdings.csv
SOXX_WEIGHTS_AS_OF = "2026-11-27"
SOXX_HOLDINGS_URL = "https://www.ishares.com/us/products/239705/ishares-semiconductor-etf/latest-holdings.csv"
SOXX_CONSTITUENTS = {
    "AMD": 9.10, "AVGO": 8.51, "NVDA": 6.88, "MU": 6.81, "INTC": 6.47,
    "TXN": 5.45, "QCOM": 5.31, "ADI": 4.82, "MPWR": 4.18, "NXPI": 4.13,
    "KLAC": 4.05, "AMAT": 3.54, "MRVL": 3.35, "TSM": 3.29, "LRCX": 3.22,
    "SKHY": 2.80, "TER": 2.41, "MCHP": 2.25, "ALAB": 2.05, "ON": 1.80,
    "ASML": 1.51, "ENTG": 1.44, "CRDO": 1.36, "MTSI": 1.04, "TSEM": 0.95,
    "ASX": 0.89, "CBRS": 0.64, "UMC": 0.52, "STM": 0.45, "ARM": 0.42,
}
_SOXX_HOLDINGS_CACHE = dict(SOXX_CONSTITUENTS)
_SOXX_HOLDINGS_CACHE_DATE = SOXX_WEIGHTS_AS_OF
_SOXX_HOLDINGS_CACHE_FETCH_DAY = ""

# USA: SOXX constituents 80 points; non-duplicative macro risk context 20 points.
USA_MACRO_WEIGHTS = {
    "US10Y": 10.0,
    "VIX": 5.0,
    "DXY": 3.0,
    "WTI": 2.0,
}
USA_CONSTITUENT_WEIGHT = 80.0
USA_BULLISH_THRESHOLD = 18.0
USA_BEARISH_THRESHOLD = -18.0
USA_MIN_COMPONENT_COVERAGE = 0.80
USA_MIN_MACRO_WEIGHT_COVERAGE = 15.0
USA_REQUIRED_MACRO_KEYS = ("US10Y", "VIX")

# KOR also uses the previous US semiconductor session and live Nasdaq futures.
KOR_US_MARKET_WEIGHTS = {"SOX": 8.0, "SOXX": 4.0, "NQ": 4.0, "US10Y": 2.0, "VIX": 2.0}
KOR_US_MARKET_MAX_AGE_SEC = 259200.0
KOR_US_FUTURES_MAX_AGE_SEC = 180.0
KOR_MIN_US_MARKET_WEIGHT_COVERAGE = 6.0
YAHOO_CHART_BASE = "https://query1.finance.yahoo.com/v8/finance/chart/"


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


def _scaled(value, scale):
    if value is None or scale <= 0:
        return None
    # Smooth bounded score; linear near zero and resistant to outliers.
    return math.tanh(float(value) / float(scale))


def _pct_change(current, reference):
    current = _number(current)
    reference = _number(reference)
    if current is None or reference is None or reference <= 0:
        return None
    return (current / reference - 1.0) * 100.0



def _ema_values(values, period):
    values = list(values or [])
    if not values:
        return []
    alpha = 2.0 / (float(period) + 1.0)
    output = [float(values[0])]
    for value in values[1:]:
        output.append(alpha * float(value) + (1.0 - alpha) * output[-1])
    return output


def analyze_trend(values):
    """Score completed-bar trend structure, not a raw price rise/fall."""
    closes = []
    for value in list(values or [])[-240:]:
        number = _number(value)
        if number is not None and number > 0:
            closes.append(float(number))
    if len(closes) < 55:
        return {"ready": False, "trend_score": None, "trend_direction": "WAIT"}
    ema20 = _ema_values(closes, 20)
    ema50 = _ema_values(closes, 50)
    spread = _pct_change(ema20[-1], ema50[-1])
    fast_slope = _pct_change(ema20[-1], ema20[-6])
    slow_slope = _pct_change(ema50[-1], ema50[-16])
    fast_turn = _pct_change(ema20[-1], ema20[-4])
    price_vs_ema20 = _pct_change(closes[-1], ema20[-1])
    alignment = 1.0 if spread > 0.04 else -1.0 if spread < -0.04 else 0.0
    score = (
        alignment * 30.0
        + 25.0 * math.tanh(fast_slope / 0.18)
        + 25.0 * math.tanh(slow_slope / 0.45)
        + 10.0 * math.tanh((fast_slope - slow_slope) / 0.25)
        + 10.0 * math.tanh(price_vs_ema20 / 0.45)
    )
    # A sharp EMA bend can reverse the trend score before EMA20/EMA50 cross.
    if alignment > 0 and fast_turn <= -0.28 and fast_slope < -0.12:
        score = min(score, -24.0)
    elif alignment < 0 and fast_turn >= 0.28 and fast_slope > 0.12:
        score = max(score, 24.0)
    score = max(-100.0, min(100.0, score))
    direction = "BULLISH" if score >= 22.0 else "BEARISH" if score <= -22.0 else "WAIT"
    return {
        "ready": True,
        "trend_score": round(score, 2),
        "trend_direction": direction,
        "ema20": round(ema20[-1], 6),
        "ema50": round(ema50[-1], 6),
        "ema20_ema50_spread_pct": round(spread, 4),
        "ema20_slope_5_pct": round(fast_slope, 4),
        "ema50_slope_15_pct": round(slow_slope, 4),
        "fast_turn_pct": round(fast_turn, 4),
        "price_vs_ema20_pct": round(price_vs_ema20, 4),
        "bars_used": len(closes),
    }


def _extract_chart_snapshot(payload, now_ts=None):
    chart = (payload or {}).get("chart") or {}
    results = chart.get("result") or []
    if not results or not isinstance(results[0], dict):
        error = chart.get("error") or "empty chart result"
        raise ValueError(f"Yahoo chart data unavailable: {error}")

    result = results[0]
    meta = result.get("meta") or {}
    timestamps = result.get("timestamp") or []
    quote_rows = ((result.get("indicators") or {}).get("quote") or [{}])
    quote_row = quote_rows[0] if quote_rows and isinstance(quote_rows[0], dict) else {}
    closes = quote_row.get("close") or []
    volumes = quote_row.get("volume") or []

    now_ts = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    # Yahoo timestamps identify the minute's opening instant. Keep only candles
    # whose full one-minute interval has elapsed; never use a forming minute.
    bars = []
    for idx, stamp in enumerate(timestamps):
        if idx >= len(closes):
            continue
        close = _number(closes[idx])
        if close is None or close <= 0:
            continue
        try:
            stamp = float(stamp)
        except (TypeError, ValueError, OverflowError):
            continue
        if stamp + 60.0 > now_ts:
            continue
        volume = _number(volumes[idx] if idx < len(volumes) else None, 0.0) or 0.0
        bars.append((stamp, close, max(0.0, volume)))

    bars.sort(key=lambda item: item[0])
    if not bars:
        raise ValueError("Yahoo chart contains no completed one-minute candles")

    latest_ts, latest, latest_volume = bars[-1]
    previous_close = _number(
        meta.get("chartPreviousClose")
        or meta.get("previousClose")
        or meta.get("regularMarketPreviousClose")
    )
    if previous_close is None or previous_close <= 0:
        raise ValueError("Yahoo chart previous close unavailable")

    change_5m = _pct_change(latest, bars[-6][1]) if len(bars) >= 6 else None
    change_15m = _pct_change(latest, bars[-16][1]) if len(bars) >= 16 else None
    day_change = _pct_change(latest, previous_close)

    prior_volumes = [
        volume for _, _, volume in bars[-21:-1]
        if volume is not None and volume > 0
    ]
    average_volume_20 = (
        sum(prior_volumes) / len(prior_volumes)
        if prior_volumes else 0.0
    )
    volume_ratio_20 = (
        latest_volume / average_volume_20
        if average_volume_20 > 0 else None
    )

    return {
        "last": latest,
        "previous_close": previous_close,
        "day_change_pct": day_change,
        "change_5m_pct": change_5m,
        "change_15m_pct": change_15m,
        "volume": latest_volume,
        "average_volume_20": average_volume_20,
        "volume_ratio_20": volume_ratio_20,
        "timestamp": latest_ts,
        "age_sec": max(0.0, now_ts - (latest_ts + 60.0)),
        "completed_bars": len(bars),
        "trend": analyze_trend([row[1] for row in bars]),
        "trend_score": analyze_trend([row[1] for row in bars]).get("trend_score"),
        "trend_direction": analyze_trend([row[1] for row in bars]).get("trend_direction"),
    }


def fetch_yahoo_intraday_snapshot(symbol, now_ts=None, timeout=(4, 9), range_period="1d"):
    """Fetch a fresh completed 1-minute snapshot from Yahoo Finance chart."""
    symbol = str(symbol or "").strip()
    if not symbol:
        raise ValueError("empty Yahoo symbol")
    url = YAHOO_CHART_BASE + quote(symbol, safe="^=.-")
    response = requests.get(
        url,
        params={
            "range": str(range_period or "1d"),
            "interval": "1m",
            "includePrePost": "true",
            "events": "history",
        },
        headers={"User-Agent": "Mozilla/5.0 SnowBall MarketRegime/1"},
        timeout=timeout,
    )
    response.raise_for_status()
    return _extract_chart_snapshot(response.json(), now_ts=now_ts)


def fetch_soxx_constituents(timeout=(4, 12)):
    """Refresh issuer holdings once per NY day; fall back to the last verified weights."""
    global _SOXX_HOLDINGS_CACHE, _SOXX_HOLDINGS_CACHE_DATE, _SOXX_HOLDINGS_CACHE_FETCH_DAY
    ny_date = datetime.now(timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo("America/New_York")
    ).date().isoformat()
    if _SOXX_HOLDINGS_CACHE and _SOXX_HOLDINGS_CACHE_FETCH_DAY == ny_date:
        return dict(_SOXX_HOLDINGS_CACHE), _SOXX_HOLDINGS_CACHE_DATE
    try:
        response = requests.get(
            SOXX_HOLDINGS_URL,
            headers={"User-Agent": "Mozilla/5.0 SnowBall SOXX Holdings"},
            timeout=timeout,
        )
        response.raise_for_status()
        lines = str(response.text or "").splitlines()
        header_index = next(
            index for index, line in enumerate(lines)
            if line.startswith("Ticker,Name,Sector,Asset Class,")
        )
        reader = __import__("csv").DictReader(lines[header_index:])
        refreshed = {}
        for row in reader:
            ticker = str(row.get("Ticker") or "").strip().upper()
            asset_class = str(row.get("Asset Class") or "").strip().upper()
            weight = _number(row.get("Weight (%)"))
            if not ticker or asset_class != "EQUITY" or weight is None or weight <= 0:
                continue
            refreshed[ticker] = float(weight)
        if len(refreshed) < 20:
            raise ValueError(f"issuer holdings incomplete: {len(refreshed)} equity rows")
        date_line = next((line for line in lines if line.startswith('Fund Holdings as of,')), "")
        as_of = date_line.split(",", 1)[1].strip().strip('"') if date_line else ny_date
        _SOXX_HOLDINGS_CACHE = refreshed
        _SOXX_HOLDINGS_CACHE_DATE = as_of
        _SOXX_HOLDINGS_CACHE_FETCH_DAY = ny_date
    except Exception:
        # Keep a known-good, date-labelled snapshot rather than replacing it with
        # an empty/partial universe. Coverage checks still decide DATA_WAIT.
        if not _SOXX_HOLDINGS_CACHE:
            _SOXX_HOLDINGS_CACHE = dict(SOXX_CONSTITUENTS)
            _SOXX_HOLDINGS_CACHE_DATE = SOXX_WEIGHTS_AS_OF
        _SOXX_HOLDINGS_CACHE_FETCH_DAY = ny_date
    return dict(_SOXX_HOLDINGS_CACHE), _SOXX_HOLDINGS_CACHE_DATE


def fetch_usa_market_snapshot(now_ts=None, max_workers=10, range_period="1d"):
    """Fetch SOXX equity holdings and macro indicators from the selected intraday window."""
    constituents, holdings_as_of = fetch_soxx_constituents()
    symbols = {
        **{ticker: ticker for ticker in constituents},
        "US10Y": "^TNX",
        "WTI": "CL=F",
        "DXY": "DX-Y.NYB",
        "VIX": "^VIX",
        "NQ": "NQ=F",
    }
    snapshots = {
        "components": {}, "macro": {}, "errors": {},
        "weights": constituents, "weights_as_of": holdings_as_of,
    }
    with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as pool:
        future_map = {
            pool.submit(
                fetch_yahoo_intraday_snapshot, symbol, now_ts, (4, 9), range_period
            ): (key, symbol)
            for key, symbol in symbols.items()
        }
        for future in as_completed(future_map):
            key, symbol = future_map[future]
            try:
                snap = future.result()
                if key in constituents:
                    snapshots["components"][key] = snap
                else:
                    snapshots["macro"][key] = snap
            except Exception as exc:
                snapshots["errors"][key] = f"{type(exc).__name__}: {str(exc)[:160]}"
    snapshots["fetched_at"] = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    return snapshots


def fetch_kor_us_market_snapshot(now_ts=None, max_workers=3):
    """Fetch US semiconductor, Nasdaq futures, Treasury-yield and VIX context.

    SOX, SOXX, US10Y and VIX use a five-day 1-minute window so the previous
    completed US cash session remains available during Korean daytime/weekends.
    Nasdaq futures use a one-day window and must be fresh at scoring time.
    """
    symbols = {
        "SOX": ("^SOX", "5d"),
        "SOXX": ("SOXX", "5d"),
        "NQ": ("NQ=F", "1d"),
        "US10Y": ("^TNX", "5d"),
        "VIX": ("^VIX", "5d"),
    }
    result = {"errors": {}, "fetched_at": float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )}
    with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as pool:
        future_map = {
            pool.submit(
                fetch_yahoo_intraday_snapshot,
                symbol,
                now_ts,
                (4, 9),
                range_period,
            ): (key, symbol)
            for key, (symbol, range_period) in symbols.items()
        }
        for future in as_completed(future_map):
            key, symbol = future_map[future]
            try:
                result[key] = future.result()
            except Exception as exc:
                result["errors"][key] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return result


def _component_score(snapshot):
    if not isinstance(snapshot, dict):
        return None
    trend = _number(snapshot.get("trend_score"))
    if trend is None:
        trend = _number((snapshot.get("trend") or {}).get("trend_score"))
    return _clamp(trend / 100.0) if trend is not None else None


def _macro_score(key, snapshot):
    """Use the completed-bar EMA trend of the macro instrument."""
    if not isinstance(snapshot, dict):
        return None
    trend = _number(snapshot.get("trend_score"))
    if trend is None:
        trend = _number((snapshot.get("trend") or {}).get("trend_score"))
    if trend is None:
        return None
    normalized = _clamp(trend / 100.0)
    if key in ("US10Y", "DXY", "VIX"):
        return -normalized
    if key == "WTI":
        return _clamp(-0.55 * normalized)
    if key == "NQ":
        return normalized
    return None


def score_usa_market_regime(snapshot, params=None):
    """Return the USA directional score using the supplied USA-only parameters.

    The score is a directional composite, not a probability. Missing or stale
    sources are excluded; insufficient portfolio or macro coverage returns WAIT.
    """
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    params = params if isinstance(params, dict) else {}
    macro_weights = params.get("macro_weights")
    if not isinstance(macro_weights, dict):
        macro_weights = USA_MACRO_WEIGHTS
    macro_weights = {
        str(key).upper(): max(0.0, _number(value, 0.0) or 0.0)
        for key, value in macro_weights.items()
    }
    constituent_weight = max(
        0.0, min(100.0, _number(params.get("constituent_weight"), USA_CONSTITUENT_WEIGHT))
    )
    bullish_threshold = _number(params.get("bullish_threshold"), USA_BULLISH_THRESHOLD)
    bearish_threshold = _number(params.get("bearish_threshold"), USA_BEARISH_THRESHOLD)
    min_component_coverage = max(
        0.0, min(1.0, _number(params.get("min_component_coverage"), USA_MIN_COMPONENT_COVERAGE))
    )
    min_macro_weight_coverage = max(
        0.0, _number(params.get("min_macro_weight_coverage"), USA_MIN_MACRO_WEIGHT_COVERAGE)
    )
    max_data_age_sec = max(1.0, _number(params.get("max_data_age_sec"), 180.0))
    if bool(snapshot.get("off_session")):
        max_data_age_sec = max(
            max_data_age_sec,
            _number(params.get("off_session_max_data_age_sec"), 604800.0),
        )
    required_macro_keys = tuple(
        str(key).upper()
        for key in (params.get("required_macro_keys") or USA_REQUIRED_MACRO_KEYS)
    )
    components = snapshot.get("components") if isinstance(snapshot.get("components"), dict) else {}
    macro = snapshot.get("macro") if isinstance(snapshot.get("macro"), dict) else {}
    errors = snapshot.get("errors") if isinstance(snapshot.get("errors"), dict) else {}

    weights = snapshot.get("weights") if isinstance(snapshot.get("weights"), dict) else SOXX_CONSTITUENTS
    weights = {str(k).upper(): _number(v, 0.0) or 0.0 for k, v in weights.items()}
    weights = {k: v for k, v in weights.items() if v > 0}
    total_component_weight = sum(weights.values())
    weighted_component_total = 0.0
    available_component_weight = 0.0
    advancing_weight = 0.0
    declining_weight = 0.0
    component_rows = []

    for ticker, weight in weights.items():
        snap = components.get(ticker)
        score = _component_score(snap)
        if score is None:
            continue
        if _number((snap or {}).get("age_sec"), 1e9) > max_data_age_sec:
            continue
        available_component_weight += weight
        weighted_component_total += weight * score
        if score > 0.10:
            advancing_weight += weight
        elif score < -0.10:
            declining_weight += weight
        component_rows.append({
            "ticker": ticker,
            "weight_pct": weight,
            "score": round(score, 4),
            "day_change_pct": _number(snap.get("day_change_pct")),
            "change_15m_pct": _number(snap.get("change_15m_pct")),
        })

    component_coverage = (
        available_component_weight / total_component_weight
        if total_component_weight > 0 else 0.0
    )
    if available_component_weight > 0:
        weighted_score = weighted_component_total / available_component_weight
        breadth_score = (advancing_weight - declining_weight) / available_component_weight
        component_score = _clamp(0.70 * weighted_score + 0.30 * breadth_score)
    else:
        component_score = 0.0

    macro_weighted_total = 0.0
    available_macro_weight = 0.0
    macro_scores = {}
    macro_rows = {}
    for key, weight in macro_weights.items():
        snap = macro.get(key)
        score = _macro_score(key, snap)
        if score is None:
            continue
        if _number((snap or {}).get("age_sec"), 1e9) > max_data_age_sec:
            continue
        macro_weighted_total += weight * score
        available_macro_weight += weight
        macro_scores[key] = round(score, 4)
        macro_rows[key] = {
            "day_change_pct": _number(snap.get("day_change_pct")),
            "change_15m_pct": _number(snap.get("change_15m_pct")),
            "age_sec": _number(snap.get("age_sec")),
        }

    macro_coverage = available_macro_weight
    # Require the 10-year yield and VIX. DXY/WTI are optional risk context;
    # Nasdaq futures are reported separately and are not scored a second time.
    required_macro = all(key in macro_scores for key in required_macro_keys)
    ready = (
        component_coverage >= min_component_coverage
        and macro_coverage >= min_macro_weight_coverage
        and required_macro
    )

    # Missing macro inputs keep their configured share neutral; they are not
    # re-scaled into the weight of the sources that happened to be available.
    configured_macro_weight = sum(macro_weights.values())
    macro_score = (
        macro_weighted_total / configured_macro_weight
        if configured_macro_weight > 0 else 0.0
    )

    # Nasdaq futures remain visible as a market reference, but are not scored
    # again because the SOXX constituent basket already captures much of NQ.
    reference_macro_scores = {}
    reference_macro = {}
    for key in ("NQ",):
        snap = macro.get(key)
        reference_score = _macro_score(key, snap)
        if (
            reference_score is not None
            and _number((snap or {}).get("age_sec"), 1e9) <= max_data_age_sec
        ):
            reference_macro_scores[key] = round(reference_score, 4)
            reference_macro[key] = {
                "day_change_pct": _number(snap.get("day_change_pct")),
                "change_15m_pct": _number(snap.get("change_15m_pct")),
                "age_sec": _number(snap.get("age_sec")),
            }

    # Scale each independently-normalized group by its agreed portfolio weight.
    composite_score = (
        component_score * constituent_weight
        + macro_score * (100.0 - constituent_weight)
    )

    if not ready:
        direction = "WAIT"
        status = "DATA_WAIT"
        reason = (
            f"자료 부족: SOXX 비중 커버리지 {component_coverage * 100:.1f}% "
            f"(필요 {min_component_coverage * 100:.0f}%), "
            f"거시지표 가중치 {macro_coverage:.1f}/{sum(macro_weights.values()):.1f}, "
            f"필수 US10Y·VIX 입력={'OK' if required_macro else 'MISSING'}"
        )
    elif composite_score >= bullish_threshold:
        direction = "BULLISH"
        status = "READY"
        reason = "SOXX 구성종목 가중 상승과 거시 위험선호가 같은 방향"
    elif composite_score <= bearish_threshold:
        direction = "BEARISH"
        status = "READY"
        reason = "SOXX 구성종목 가중 하락과 거시 위험회피가 같은 방향"
    else:
        direction = "WAIT"
        status = "READY"
        reason = "구성종목과 거시지표의 우위가 충분히 벌어지지 않음"

    nq_reference = reference_macro.get("NQ")
    if nq_reference:
        reason += (
            f" | NQ 참고 {nq_reference.get('day_change_pct', 0.0):+.2f}%"
            f"/15분 {nq_reference.get('change_15m_pct', 0.0):+.2f}%"
            " (별도 가중치 미적용)"
        )

    component_rows.sort(key=lambda row: abs(row["score"] * row["weight_pct"]), reverse=True)
    source_minutes = sorted(
        int(_number((item or {}).get("timestamp"), 0.0) or 0) // 60
        for item in list(components.values()) + list(macro.values())
        if isinstance(item, dict)
        and _number(item.get("timestamp"), 0.0) is not None
        and _number(item.get("age_sec"), 1e9) <= max_data_age_sec
    )
    source_minute = source_minutes[len(source_minutes) // 2] if source_minutes else 0
    return {
        "direction": direction,
        "status": status,
        "score": round(composite_score, 2),
        "trend_basis": "EMA20/EMA50 alignment + EMA slope + fast-turn reversal",
        "component_score": round(component_score * 100.0, 2),
        "macro_score": round(macro_score * 100.0, 2),
        "component_coverage_pct": round(component_coverage * 100.0, 1),
        "macro_coverage_points": round(macro_coverage, 1),
        "required_macro_ready": required_macro,
        "reason": reason,
        "macro_scores": macro_scores,
        "macro": macro_rows,
        "reference_macro_scores": reference_macro_scores,
        "reference_macro": reference_macro,
        "top_component_contributors": component_rows[:8],
        "component_scores_by_ticker": [
            {
                "ticker": row["ticker"],
                "score": round(row["score"] * 100.0, 2),
                "weight_pct": round(row["weight_pct"], 2),
                "day_change_pct": row.get("day_change_pct"),
                "change_15m_pct": row.get("change_15m_pct"),
            }
            for row in component_rows
        ],
        "errors": errors,
        "weights_as_of": snapshot.get("weights_as_of") or SOXX_WEIGHTS_AS_OF,
        "data_key": str(source_minute),
    }


def fetch_kor_bluechip_snapshots(now_ts=None, max_workers=2, range_period="1d"):
    """Fetch completed one-minute Samsung Electronics and SK hynix quotes."""
    symbols = {
        "SAMSUNG": "005930.KS",
        "SK_HYNIX": "000660.KS",
    }
    result = {"components": {}, "errors": {}, "fetched_at": float(
        now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
    )}
    with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as pool:
        futures = {
            pool.submit(
                fetch_yahoo_intraday_snapshot, symbol, now_ts, (4, 9), range_period
            ): key
            for key, symbol in symbols.items()
        }
        for future in as_completed(futures):
            key = futures[future]
            try:
                result["components"][key] = future.result()
            except Exception as exc:
                result["errors"][key] = f"{type(exc).__name__}: {str(exc)[:160]}"
    return result


def _kor_bluechip_score(snapshot, max_data_age_sec=180.0):
    """Use EMA trend structure, not a raw daily or intraday percentage change."""
    if not isinstance(snapshot, dict):
        return None
    if _number(snapshot.get("age_sec"), 1e9) > max_data_age_sec:
        return None
    trend = _number(snapshot.get("trend_score"))
    if trend is None:
        trend = _number((snapshot.get("trend") or {}).get("trend_score"))
    return _clamp(trend / 100.0) if trend is not None else None


def score_kor_market_regime(market, current_flow, previous_flow, fx, bluechips, params=None):
    """Score KOR domestic flow/leaders with US SOX, SOXX, NQ, US10Y and VIX context."""
    params = params if isinstance(params, dict) else {}
    flow_weight = max(0.0, _number(params.get("flow_context_weight"), 40.0))
    samsung_weight = max(0.0, _number(params.get("samsung_weight"), 20.0))
    hynix_weight = max(0.0, _number(params.get("hynix_weight"), 20.0))
    us_market_weight = max(0.0, _number(params.get("us_market_weight"), 20.0))
    us_market_weights = params.get("us_market_weights")
    if not isinstance(us_market_weights, dict):
        us_market_weights = KOR_US_MARKET_WEIGHTS
    us_market_weights = {
        str(key).upper(): max(0.0, _number(value, 0.0) or 0.0)
        for key, value in us_market_weights.items()
    }
    total_weight = flow_weight + samsung_weight + hynix_weight + us_market_weight
    if total_weight <= 0:
        flow_weight, samsung_weight, hynix_weight, us_market_weight = 40.0, 20.0, 20.0, 20.0
        total_weight = 100.0

    bullish_threshold = _number(params.get("bullish_threshold"), 18.0)
    bearish_threshold = _number(params.get("bearish_threshold"), -18.0)
    max_data_age_sec = max(1.0, _number(params.get("max_data_age_sec"), 180.0))
    if bool(market.get("off_session")):
        max_data_age_sec = max(
            max_data_age_sec,
            _number(params.get("off_session_max_data_age_sec"), 604800.0),
        )
    us_market_max_age_sec = max(
        60.0, _number(params.get("us_market_max_age_sec"), KOR_US_MARKET_MAX_AGE_SEC)
    )
    if bool(market.get("off_session")):
        us_market_max_age_sec = max(us_market_max_age_sec, 604800.0)
    us_futures_max_age_sec = max(
        60.0, _number(params.get("us_futures_max_age_sec"), KOR_US_FUTURES_MAX_AGE_SEC)
    )
    min_us_market_weight_coverage = max(
        0.0,
        _number(
            params.get("min_us_market_weight_coverage"),
            KOR_MIN_US_MARKET_WEIGHT_COVERAGE,
        ),
    )

    market = market if isinstance(market, dict) else {}
    current_flow = current_flow if isinstance(current_flow, dict) else {}
    previous_flow = previous_flow if isinstance(previous_flow, dict) else {}
    fx = fx if isinstance(fx, dict) else {}
    bluechips = bluechips if isinstance(bluechips, dict) else {}
    components = bluechips.get("components") if isinstance(bluechips.get("components"), dict) else {}
    us_market = bluechips.get("us_market") if isinstance(bluechips.get("us_market"), dict) else {}

    samsung = components.get("SAMSUNG")
    hynix = components.get("SK_HYNIX")
    samsung_score = _kor_bluechip_score(samsung, max_data_age_sec=max_data_age_sec)
    hynix_score = _kor_bluechip_score(hynix, max_data_age_sec=max_data_age_sec)

    required_flow_ok = (
        bool(market.get("ready"))
        and bool(current_flow.get("futures_ok"))
        and bool(current_flow.get("spot_ok"))
        and _number(current_flow.get("timestamp"), 0.0) > 0
        and _number(previous_flow.get("timestamp"), 0.0) > 0
        and fx.get("status") == "READY"
    )
    if not required_flow_ok or samsung_score is None or hynix_score is None:
        missing = []
        if not required_flow_ok:
            missing.append("선물·현물 수급/VWAP/환율")
        if samsung_score is None:
            missing.append("삼성전자")
        if hynix_score is None:
            missing.append("SK하이닉스")
        return {
            "direction": "WAIT",
            "score": 0.0,
            "status": "DATA_WAIT",
            "reason": "필수 평가 데이터 부족: " + ", ".join(missing),
            "bull_score": 0.0,
            "bear_score": 0.0,
            "data_key": "",
            "component_scores": {
                "FLOW_FX_PRICE": None,
                "SAMSUNG": round(samsung_score * 100.0, 2) if samsung_score is not None else None,
                "SK_HYNIX": round(hynix_score * 100.0, 2) if hynix_score is not None else None,
                "US_MARKET": None,
            },
            "components": {
                "FLOW_FX_PRICE": None,
                "SAMSUNG": samsung_score,
                "SK_HYNIX": hynix_score,
                "US_MARKET": None,
            },
        }

    us_market_scores = {}
    us_market_rows = {}
    us_market_weighted_total = 0.0
    available_us_market_weight = 0.0
    for key, weight in us_market_weights.items():
        snap = us_market.get(key)
        max_age = us_futures_max_age_sec if key == "NQ" else us_market_max_age_sec
        if not isinstance(snap, dict):
            continue
        if _number(snap.get("age_sec"), 1e9) > max_age:
            continue
        value = (
            _macro_score(key, snap)
            if key in ("NQ", "US10Y", "VIX")
            else _component_score(snap)
        )
        if value is None:
            continue
        us_market_scores[key] = round(value * 100.0, 2)
        us_market_weighted_total += weight * value
        available_us_market_weight += weight
        us_market_rows[key] = {
            "day_change_pct": _number(snap.get("day_change_pct")),
            "change_15m_pct": _number(snap.get("change_15m_pct")),
            "age_sec": _number(snap.get("age_sec")),
            "weight": weight,
        }

    has_us_semiconductor_source = any(
        key in us_market_scores for key in ("SOX", "SOXX")
    )
    if (
        not has_us_semiconductor_source
        or available_us_market_weight < min_us_market_weight_coverage
    ):
        return {
            "direction": "WAIT",
            "score": 0.0,
            "status": "DATA_WAIT",
            "reason": (
                "미국 시장자료 부족: SOX 또는 SOXX의 직전 정규장 데이터와 "
                "최소 미국시장 비중 커버리지가 필요"
            ),
            "bull_score": 0.0,
            "bear_score": 0.0,
            "data_key": "",
            "component_scores": {
                "FLOW_FX_PRICE": None,
                "SAMSUNG": round(samsung_score * 100.0, 2),
                "SK_HYNIX": round(hynix_score * 100.0, 2),
                "US_MARKET": None,
            },
            "components": {
                "FLOW_FX_PRICE": None,
                "SAMSUNG": round(samsung_score, 4),
                "SK_HYNIX": round(hynix_score, 4),
                "US_MARKET": None,
            },
            "us_market_coverage_points": round(available_us_market_weight, 1),
            "us_market_scores": us_market_scores,
        }

    bull = 0.0
    bear = 0.0
    reasons = []

    def add_signed(value, bull_points=1.0, bear_points=1.0):
        nonlocal bull, bear
        if value is None or value == 0:
            return
        if value > 0:
            bull += bull_points
        else:
            bear += bear_points

    # Cumulative positioning and its one-minute change both matter.
    for key, weight in (
        ("futures_foreign_net_qty", 2.0),
        ("futures_institution_net_qty", 1.0),
        ("spot_foreign_net_qty", 1.0),
        ("spot_institution_net_qty", 1.0),
        ("program_net_buy_amt", 1.0),
    ):
        current = _number(current_flow.get(key))
        previous = _number(previous_flow.get(key))
        if current is not None:
            add_signed(current, weight, weight)
        if current is not None and previous is not None:
            add_signed(current - previous, 0.75, 0.75)

    fx_values = [
        _number(item.get("close"))
        for item in (fx.get("points") or [])
        if isinstance(item, dict) and _number(item.get("close")) is not None
    ]
    fx_trend = analyze_trend(fx_values) if len(fx_values) >= 55 else {}
    fx_trend_score = _number(fx.get("trend_score"))
    if fx_trend_score is None:
        fx_trend_score = _number(fx_trend.get("trend_score"))
    if fx_trend_score is not None and abs(fx_trend_score) >= 15.0:
        # USD/KRW rising is a headwind for Korean risk assets.
        add_signed(-fx_trend_score / 100.0, 1.0, 1.0)
        reasons.append(f"USD/KRW EMA 추세점수 {fx_trend_score:+.1f} (역방향 반영)")

    flow_context_score = _clamp(
        (bull - bear) / max(1.0, bull + bear)
    ) * 100.0
    samsung_component_score = samsung_score * 100.0
    hynix_component_score = hynix_score * 100.0
    configured_us_market_weight = sum(us_market_weights.values())
    # A missing SOX/SOXX/NQ source leaves only its own share neutral; it does
    # not inflate the weight of the remaining US-market inputs.
    us_market_score = (
        us_market_weighted_total / configured_us_market_weight
        if configured_us_market_weight > 0 else 0.0
    ) * 100.0

    score = (
        flow_context_score * (flow_weight / total_weight)
        + samsung_component_score * (samsung_weight / total_weight)
        + hynix_component_score * (hynix_weight / total_weight)
        + us_market_score * (us_market_weight / total_weight)
    )
    score = max(-100.0, min(100.0, score))

    if score >= bullish_threshold:
        direction = "BULLISH"
    elif score <= bearish_threshold:
        direction = "BEARISH"
    else:
        direction = "WAIT"

    samsung_day = _number((samsung or {}).get("day_change_pct"))
    samsung_15m = _number((samsung or {}).get("change_15m_pct"))
    if samsung_15m is None:
        samsung_15m = _number((samsung or {}).get("change_5m_pct"))
    hynix_day = _number((hynix or {}).get("day_change_pct"))
    hynix_15m = _number((hynix or {}).get("change_15m_pct"))
    if hynix_15m is None:
        hynix_15m = _number((hynix or {}).get("change_5m_pct"))
    samsung_vol = _number((samsung or {}).get("volume_ratio_20"))
    hynix_vol = _number((hynix or {}).get("volume_ratio_20"))
    reasons.extend([
        f"삼성전자 EMA 추세점수 {samsung_component_score:+.1f}",
        f"SK하이닉스 EMA 추세점수 {hynix_component_score:+.1f}",
    ])
    if samsung_vol is not None:
        reasons.append(f"삼성전자 거래량/최근20분 {samsung_vol:.2f}배")
    if hynix_vol is not None:
        reasons.append(f"하이닉스 거래량/최근20분 {hynix_vol:.2f}배")
    us_parts = []
    for key in ("SOX", "SOXX", "NQ", "US10Y", "VIX"):
        snap = us_market.get(key)
        if key in us_market_scores and isinstance(snap, dict):
            us_parts.append(f"{key} EMA 추세점수 {us_market_scores[key]:+.1f}")
    if us_parts:
        reasons.insert(0, "미국시장 " + " | ".join(us_parts))

    flow_ts = int(_number(current_flow.get("timestamp"), 0.0) or 0)
    fx_points = fx.get("points") or []
    fx_ts = (
        int(_number(fx_points[-1].get("timestamp"), 0.0) or 0)
        if fx_points and isinstance(fx_points[-1], dict) else 0
    )
    samsung_ts = int(_number((samsung or {}).get("timestamp"), 0.0) or 0)
    hynix_ts = int(_number((hynix or {}).get("timestamp"), 0.0) or 0)
    us_keys = ":".join(
        f"{key}={int(_number((us_market.get(key) or {}).get('timestamp'), 0.0) or 0) // 60}"
        for key in ("SOX", "SOXX", "NQ", "US10Y", "VIX")
    )
    bar_key = str(market.get("last_three_minute_bar_key") or market.get("last_bar_key") or "")
    data_key = (
        f"{flow_ts // 60}:{fx_ts // 60}:"
        f"{samsung_ts // 60}:{hynix_ts // 60}:{bar_key}:US:{us_keys}"
    )
    return {
        "direction": direction,
        "score": round(score, 2),
        "status": "READY",
        "reason": " / ".join(reasons) if reasons else "국내 수급·미국 시장 방향 우위 불충분",
        "bull_score": round(bull, 2),
        "bear_score": round(bear, 2),
        "data_key": data_key,
        "component_scores": {
            "FLOW_FX_PRICE": round(flow_context_score, 2),
            "SAMSUNG": round(samsung_component_score, 2),
            "SK_HYNIX": round(hynix_component_score, 2),
            "US_MARKET": round(us_market_score, 2),
        },
        "us_market_coverage_points": round(available_us_market_weight, 1),
        "us_market_scores": us_market_scores,
        "details": {
            "flow_context_score": round(flow_context_score, 2),
            "fx_trend_score": round(fx_trend_score, 2) if fx_trend_score is not None else None,
            "flow_inputs": {
                key: _number(current_flow.get(key))
                for key in (
                    "futures_foreign_net_qty",
                    "futures_institution_net_qty",
                    "spot_foreign_net_qty",
                    "spot_institution_net_qty",
                    "program_net_buy_amt",
                )
            },
            "samsung_day_change_pct": samsung_day,
            "samsung_15m_change_pct": samsung_15m,
            "samsung_volume_ratio_20": samsung_vol,
            "hynix_day_change_pct": hynix_day,
            "hynix_15m_change_pct": hynix_15m,
            "hynix_volume_ratio_20": hynix_vol,
            "us_market_scores": us_market_scores,
            "us_market_coverage_points": round(available_us_market_weight, 1),
        },
    }

