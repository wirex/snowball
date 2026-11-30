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


# Top 25 SOXX holdings. Together these represented 97.11% of the fund on
# 2026-11-25. Review weights against the latest iShares holdings CSV periodically.
# Source: https://www.ishares.com/us/products/239705/ishares-semiconductor-etf-soxx
SOXX_WEIGHTS_AS_OF = "2026-11-25"
SOXX_CONSTITUENTS = {
    "AMD": 9.12,
    "AVGO": 8.59,
    "NVDA": 7.15,
    "MU": 6.63,
    "INTC": 6.43,
    "TXN": 5.48,
    "QCOM": 5.23,
    "ADI": 4.86,
    "NXPI": 4.57,
    "MPWR": 4.14,
    "KLAC": 4.05,
    "AMAT": 3.59,
    "TSM": 3.34,
    "MRVL": 3.27,
    "LRCX": 3.24,
    "SKHY": 2.73,
    "TER": 2.41,
    "MCHP": 2.25,
    "ALAB": 1.98,
    "ON": 1.78,
    "ASML": 1.55,
    "ENTG": 1.43,
    "CRDO": 1.32,
    "MTSI": 1.04,
    "TSEM": 0.93,
}

# Macro weight allocations sum to 35 points; semiconductor constituents carry 65.
USA_MACRO_WEIGHTS = {
    "US10Y": 15.0,
    "WTI": 5.0,
    "DXY": 5.0,
    "VIX": 5.0,
    "NQ": 5.0,
}
USA_CONSTITUENT_WEIGHT = 65.0
USA_BULLISH_THRESHOLD = 18.0
USA_BEARISH_THRESHOLD = -18.0
USA_MIN_COMPONENT_COVERAGE = 0.80
USA_MIN_MACRO_WEIGHT_COVERAGE = 25.0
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

    return {
        "last": latest,
        "previous_close": previous_close,
        "day_change_pct": day_change,
        "change_5m_pct": change_5m,
        "change_15m_pct": change_15m,
        "volume": latest_volume,
        "timestamp": latest_ts,
        "age_sec": max(0.0, now_ts - (latest_ts + 60.0)),
        "completed_bars": len(bars),
    }


def fetch_yahoo_intraday_snapshot(symbol, now_ts=None, timeout=(4, 9)):
    """Fetch a fresh completed 1-minute snapshot from Yahoo Finance chart."""
    symbol = str(symbol or "").strip()
    if not symbol:
        raise ValueError("empty Yahoo symbol")
    url = YAHOO_CHART_BASE + quote(symbol, safe="^=.-")
    response = requests.get(
        url,
        params={
            "range": "1d",
            "interval": "1m",
            "includePrePost": "true",
            "events": "history",
        },
        headers={"User-Agent": "Mozilla/5.0 SnowBall MarketRegime/1"},
        timeout=timeout,
    )
    response.raise_for_status()
    return _extract_chart_snapshot(response.json(), now_ts=now_ts)


def fetch_usa_market_snapshot(now_ts=None, max_workers=10):
    """Fetch SOXX constituents and macro indicators concurrently."""
    symbols = {
        **{ticker: ticker for ticker in SOXX_CONSTITUENTS},
        "US10Y": "^TNX",
        "WTI": "CL=F",
        "DXY": "DX-Y.NYB",
        "VIX": "^VIX",
        "NQ": "NQ=F",
    }
    snapshots = {"components": {}, "macro": {}, "errors": {}}
    with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as pool:
        future_map = {
            pool.submit(fetch_yahoo_intraday_snapshot, symbol, now_ts): (key, symbol)
            for key, symbol in symbols.items()
        }
        for future in as_completed(future_map):
            key, symbol = future_map[future]
            try:
                snap = future.result()
                if key in SOXX_CONSTITUENTS:
                    snapshots["components"][key] = snap
                else:
                    snapshots["macro"][key] = snap
            except Exception as exc:
                snapshots["errors"][key] = f"{type(exc).__name__}: {str(exc)[:160]}"
    snapshots["fetched_at"] = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    return snapshots


def _component_score(snapshot):
    if not isinstance(snapshot, dict):
        return None
    day_pct = _number(snapshot.get("day_change_pct"))
    intraday_pct = _number(snapshot.get("change_15m_pct"))
    if intraday_pct is None:
        intraday_pct = _number(snapshot.get("change_5m_pct"))
    if day_pct is None or intraday_pct is None:
        return None
    # The daily move captures the session bias; the latest 5–15 minute move
    # captures whether that bias is strengthening or fading.
    day_score = _scaled(day_pct, 2.0)
    intraday_score = _scaled(intraday_pct, 0.45)
    return _clamp(0.60 * day_score + 0.40 * intraday_score)


def _macro_score(key, snapshot):
    if not isinstance(snapshot, dict):
        return None
    day_pct = _number(snapshot.get("day_change_pct"))
    intraday_pct = _number(snapshot.get("change_15m_pct"))
    if intraday_pct is None:
        intraday_pct = _number(snapshot.get("change_5m_pct"))

    if key == "US10Y":
        # Yahoo ^TNX is quoted in tenths of a yield percentage point:
        # one index-point change corresponds to roughly 10 basis points.
        last = _number(snapshot.get("last"))
        prior = _number(snapshot.get("previous_close"))
        if last is None or prior is None:
            return None
        day_bps = (last - prior) * 10.0
        # Higher Treasury yields are a headwind for long-duration growth stocks.
        return _clamp(-0.65 * _scaled(day_bps, 8.0) - 0.35 * _scaled(
            _number(intraday_pct, 0.0), 0.12
        ))

    if day_pct is None:
        return None

    if key == "WTI":
        # Moderate easing in oil can relieve inflation pressure; a sharp collapse
        # is treated as demand-risk rather than automatically bullish.
        if day_pct >= 2.0:
            daily_score = -0.85
        elif day_pct >= 0.8:
            daily_score = -0.45
        elif day_pct <= -2.0:
            daily_score = -0.30
        elif day_pct <= -0.8:
            daily_score = 0.35
        else:
            daily_score = 0.0
        short_score = -0.25 * _scaled(_number(intraday_pct, 0.0), 0.75)
        return _clamp(0.75 * daily_score + short_score)

    if key == "DXY":
        return _clamp(-0.65 * _scaled(day_pct, 0.45) - 0.35 * _scaled(
            _number(intraday_pct, 0.0), 0.15
        ))

    if key == "VIX":
        return _clamp(-0.55 * _scaled(day_pct, 8.0) - 0.45 * _scaled(
            _number(intraday_pct, 0.0), 3.0
        ))

    if key == "NQ":
        return _clamp(0.55 * _scaled(day_pct, 1.25) + 0.45 * _scaled(
            _number(intraday_pct, 0.0), 0.40
        ))

    return None


def score_usa_market_regime(snapshot):
    """Return BULLISH/BEARISH/NEUTRAL from weighted SOXX constituents + macro.

    The score is a directional composite, not a probability. Missing or stale
    sources are excluded; insufficient portfolio or macro coverage returns WAIT.
    """
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    components = snapshot.get("components") if isinstance(snapshot.get("components"), dict) else {}
    macro = snapshot.get("macro") if isinstance(snapshot.get("macro"), dict) else {}
    errors = snapshot.get("errors") if isinstance(snapshot.get("errors"), dict) else {}

    total_component_weight = sum(SOXX_CONSTITUENTS.values())
    weighted_component_total = 0.0
    available_component_weight = 0.0
    advancing_weight = 0.0
    declining_weight = 0.0
    component_rows = []

    for ticker, weight in SOXX_CONSTITUENTS.items():
        snap = components.get(ticker)
        score = _component_score(snap)
        if score is None:
            continue
        if _number((snap or {}).get("age_sec"), 1e9) > 180.0:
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
    for key, weight in USA_MACRO_WEIGHTS.items():
        snap = macro.get(key)
        score = _macro_score(key, snap)
        if score is None:
            continue
        if _number((snap or {}).get("age_sec"), 1e9) > 180.0:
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
    # Require the actual 10-year yield, WTI, and Nasdaq futures inputs. DXY/VIX
    # improve confidence but a single provider outage need not halt the engine.
    required_macro = all(key in macro_scores for key in ("US10Y", "WTI", "NQ"))
    ready = (
        component_coverage >= USA_MIN_COMPONENT_COVERAGE
        and macro_coverage >= USA_MIN_MACRO_WEIGHT_COVERAGE
        and required_macro
    )

    if available_macro_weight > 0:
        macro_score = macro_weighted_total / available_macro_weight
    else:
        macro_score = 0.0

    # Scale each independently-normalized group by its agreed portfolio weight.
    composite_score = (
        component_score * USA_CONSTITUENT_WEIGHT
        + macro_score * (100.0 - USA_CONSTITUENT_WEIGHT)
    )

    if not ready:
        direction = "NEUTRAL"
        status = "DATA_WAIT"
        reason = (
            f"자료 부족: SOXX 비중 커버리지 {component_coverage * 100:.1f}% "
            f"(필요 {USA_MIN_COMPONENT_COVERAGE * 100:.0f}%), "
            f"거시지표 가중치 {macro_coverage:.1f}/35, "
            f"필수 금리·WTI·나스닥 입력={'OK' if required_macro else 'MISSING'}"
        )
    elif composite_score >= USA_BULLISH_THRESHOLD:
        direction = "BULLISH"
        status = "READY"
        reason = "SOXX 구성종목 가중 상승과 거시 위험선호가 같은 방향"
    elif composite_score <= USA_BEARISH_THRESHOLD:
        direction = "BEARISH"
        status = "READY"
        reason = "SOXX 구성종목 가중 하락과 거시 위험회피가 같은 방향"
    else:
        direction = "NEUTRAL"
        status = "READY"
        reason = "구성종목과 거시지표의 우위가 충분히 벌어지지 않음"

    component_rows.sort(key=lambda row: abs(row["score"] * row["weight_pct"]), reverse=True)
    return {
        "direction": direction,
        "status": status,
        "score": round(composite_score, 2),
        "component_score": round(component_score * 100.0, 2),
        "macro_score": round(macro_score * 100.0, 2),
        "component_coverage_pct": round(component_coverage * 100.0, 1),
        "macro_coverage_points": round(macro_coverage, 1),
        "required_macro_ready": required_macro,
        "reason": reason,
        "macro_scores": macro_scores,
        "macro": macro_rows,
        "top_component_contributors": component_rows[:8],
        "errors": errors,
        "weights_as_of": SOXX_WEIGHTS_AS_OF,
    }
